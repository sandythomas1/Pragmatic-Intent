"""Tests for the December results package (src.paper.package). Invented contents only."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from src.paper import package as pk


def make_tar(path: Path, members: dict[str, bytes], *, symlink: str | None = None) -> None:
    with tarfile.open(path, "w:gz") as archive:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        if symlink:
            info = tarfile.TarInfo(symlink)
            info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
            archive.addfile(info)


def sidecar(path: Path, digest: str | None = None) -> None:
    digest = digest or hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n")


def entry(path: str, data: bytes, origin: str = "test") -> pk.Entry:
    return pk.Entry(path, lambda: data, origin)


class Workspace(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class PathTests(unittest.TestCase):
    def test_safe_path_refuses_escapes(self):
        for name in ("/etc/passwd", "../up", "a/../../b", ""):
            with self.subTest(name=name), self.assertRaises(pk.PackageError):
                pk.safe_path(name)
        self.assertEqual(pk.safe_path("./a/b.json"), "a/b.json")

    def test_duplicate_manifest_and_dialogue_paths_are_refused(self):
        with self.assertRaisesRegex(pk.PackageError, "two inputs claim"):
            pk.check_entries([entry("a.txt", b"1", "x"), entry("a.txt", b"2", "y")])
        with self.assertRaisesRegex(pk.PackageError, "manifest"):
            pk.check_entries([entry(pk.MANIFEST, b"{}")])
        with self.assertRaisesRegex(pk.PackageError, "dialogue"):
            pk.check_entries([entry("demo/PMUL1234.txt", b"x")])

    def test_output_inside_repo_must_be_under_outputs(self):
        repo = Path("/repo")
        with self.assertRaisesRegex(pk.PackageError, "outside the repository"):
            pk.require_outside_git(repo / "results" / "p.tar.gz", repo)
        pk.require_outside_git(repo / "outputs" / "p.tar.gz", repo)
        pk.require_outside_git(Path("/elsewhere/p.tar.gz"), repo)


class ArchiveTests(Workspace):
    def test_checksum_must_match_sidecar(self):
        archive = self.root / "runs.tar.gz"
        make_tar(archive, {"outputs/a.jsonl": b"{}\n"})
        sidecar(archive)
        self.assertEqual(pk.check_archive(archive).sha256, hashlib.sha256(archive.read_bytes()).hexdigest())
        sidecar(archive, "0" * 64)
        with self.assertRaisesRegex(pk.PackageError, "does not match"):
            pk.check_archive(archive)

    def test_missing_sidecar_is_an_error(self):
        archive = self.root / "runs.tar.gz"
        make_tar(archive, {"a": b"x"})
        with self.assertRaisesRegex(pk.PackageError, "missing"):
            pk.check_archive(archive)

    def test_members_are_prefixed_and_read_lazily(self):
        archive = self.root / "runs.tar.gz"
        make_tar(archive, {"outputs/a.jsonl": b"A", "results/b.csv": b"B"})
        entries = pk.archive_entries(archive, "runs/runs")
        self.assertEqual({e.path: e.read() for e in entries},
                         {"runs/runs/outputs/a.jsonl": b"A", "runs/runs/results/b.csv": b"B"})

    def test_links_and_escaping_members_are_refused(self):
        linked = self.root / "linked.tar.gz"
        make_tar(linked, {"ok": b"x"}, symlink="outputs/link")
        with self.assertRaisesRegex(pk.PackageError, "not a regular file"):
            pk.archive_entries(linked, "runs/linked")
        escaping = self.root / "escaping.tar.gz"
        make_tar(escaping, {"../evil": b"x"})
        with self.assertRaisesRegex(pk.PackageError, "unsafe path"):
            pk.archive_entries(escaping, "runs/escaping")


class BuildVerifyTests(Workspace):
    def build(self, entries, name="p.tar.gz"):
        out = self.root / name
        manifest = pk.write_package(entries, out, commit="abc", mtime=1_700_000_000,
                                    sources=[pk.Source("runs.tar.gz", "f" * 64)])
        return out, manifest

    def entries(self):
        return [entry("b/two.csv", b"2,2\n"), entry("a/one.json", b"{}\n")]

    def test_round_trip_verifies_and_lists_sorted_files(self):
        out, manifest = self.build(self.entries())
        self.assertEqual([row["path"] for row in manifest["files"]], ["a/one.json", "b/two.csv"])
        self.assertEqual(manifest["repo_commit"], "abc")
        self.assertEqual(pk.verify(out, manifest), [])
        self.assertFalse(out.with_name(out.name + ".partial").exists())

    def test_package_is_byte_for_byte_deterministic(self):
        first, _ = self.build(self.entries(), "one.tar.gz")
        second, _ = self.build(list(reversed(self.entries())), "two.tar.gz")
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_verify_reports_changed_missing_and_extra_files(self):
        out, manifest = self.build(self.entries())
        tampered = json.loads(json.dumps(manifest))
        tampered["files"][0]["sha256"] = "0" * 64
        tampered["files"].append({"path": "c/gone.txt", "bytes": 1, "sha256": "0" * 64})
        tampered["files"] = [row for row in tampered["files"] if row["path"] != "b/two.csv"]
        problems = pk.verify(out, tampered)
        self.assertIn("changed file: a/one.json", problems)
        self.assertIn("missing file: c/gone.txt", problems)
        self.assertIn("extra file: b/two.csv", problems)
        self.assertIn("the manifest inside the package differs from the given manifest", problems)

    def test_verify_rejects_foreign_members_and_bad_schema(self):
        foreign = self.root / "foreign.tar.gz"
        make_tar(foreign, {"elsewhere/x.txt": b"x"})
        _, manifest = self.build(self.entries())
        self.assertTrue(any("unexpected member" in p for p in pk.verify(foreign, manifest)))
        self.assertEqual(len(pk.verify(foreign, {"schema": "other"})), 1)

    def test_verify_cli_exit_codes(self):
        out, manifest = self.build(self.entries())
        good = self.root / "good.json"
        good.write_bytes(pk.manifest_bytes(manifest))
        manifest["files"][0]["bytes"] += 1
        bad = self.root / "bad.json"
        bad.write_bytes(pk.manifest_bytes(manifest))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(pk.main(["verify", "--package", str(out), "--manifest", str(good)]), 0)
            self.assertEqual(pk.main(["verify", "--package", str(out), "--manifest", str(bad)]), 1)


class RepoTests(Workspace):
    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "test")
        (self.root / "configs").mkdir()
        (self.root / "configs" / "a.toml").write_text("x = 1\n")
        self.git("add", ".")
        self.git("commit", "-qm", "init")

    def test_tracked_files_are_collected_when_clean(self):
        entries = pk.repo_entries(self.root, ("configs",))
        self.assertEqual([(e.path, e.read()) for e in entries], [("configs/a.toml", b"x = 1\n")])
        commit, timestamp = pk.commit_info(self.root)
        self.assertEqual(len(commit), 40)
        self.assertGreater(timestamp, 0)

    def test_uncommitted_or_untracked_inputs_stop_the_build(self):
        (self.root / "configs" / "new.toml").write_text("y = 2\n")
        with self.assertRaisesRegex(pk.PackageError, "uncommitted"):
            pk.repo_entries(self.root, ("configs",))
        (self.root / "configs" / "new.toml").unlink()
        (self.root / "configs" / "a.toml").write_text("x = 2\n")
        with self.assertRaisesRegex(pk.PackageError, "uncommitted"):
            pk.repo_entries(self.root, ("configs",))


if __name__ == "__main__":
    unittest.main()
