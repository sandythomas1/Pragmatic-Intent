"""The December results package: one verifiable archive of everything behind the paper (spec 001 FR-12).

Run from the repository root, on a clean checkout of the commit the paper was built from::

    python -m src.paper.package build --evidence ~/pragmatic-intent-evidence \\
        --pdf paper/main.pdf --demo outputs/demo \\
        --out ~/pragmatic-intent-evidence/package/pragmatic-intent-results.tar.gz \\
        --manifest results/package/MANIFEST.json
    python -m src.paper.package verify \\
        --package ~/pragmatic-intent-evidence/package/pragmatic-intent-results.tar.gz \\
        --manifest results/package/MANIFEST.json

**What goes in** (under ``pragmatic-intent-results/``): the paper PDF, its generated tables and
figure; the committed configs, manifests, analysis tables, error-audit counts, datasheet and
reproduction guide; every test run's predictions, metrics and provenance, unpacked from the
checksummed evidence archives into ``runs/<archive>/``; the loose evidence files; and the local
demo. ``docs/results_package.md`` becomes the package's ``README.md``.

**Private by design.** Predictions and the demo hold DIRECT/MultiWOZ-derived text, so the archive
stays outside git. Only ``MANIFEST.json`` is committed: paths, sizes and SHA-256, no text. It lets
anyone holding the archive prove it is the one the paper describes.

**Fail closed.** An evidence archive whose SHA-256 disagrees with its ``.sha256`` sidecar, a member
that is not a regular file or escapes its folder, a dirty or untracked repository input, two files
claiming the same package path, or a manifest path that looks like a dialogue ID stops the build.
The archive is deterministic: sorted members, fixed owner, mode and timestamp (the commit time).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable

ROOT = "pragmatic-intent-results"
MANIFEST = "MANIFEST.json"
SCHEMA = "results-package-v1"
README_SOURCE = "docs/results_package.md"
REPO_PATHS = ("configs", "data/manifests", "docs/datasheet.md", "docs/reproduction.md", "paper/generated",
              "paper/figures", "paper/main.tex", "paper/references.bib", "results/analysis", "results/error_audit",
              "results/stage1-test.jsonl")
EVIDENCE_ARCHIVES = ("wp09/wp09-test-evidence.tar.gz", "wp09/wp09-test-evidence-base.tar.gz",
                     "wp09/wp09-test-analysis.tar.gz")
EVIDENCE_FILES = ("wp09/stage1-test-32rows.jsonl", "wp09/wp09-test-evidence.commit",
                  "wp09/wp09-test-evidence-base.commit", "wp10/error_audit_sample.json",
                  "wp10/error_audit_sheet.csv", "wp10/error_audit_sheet.pristine.csv")
DIALOGUE_ID = re.compile(r"(?:P?MUL|S?SNG|WOZ)\d{3,}", re.IGNORECASE)
CHUNK = 1 << 20

Reader = Callable[[], bytes]


class PackageError(ValueError):
    """A package input or archive that fails a check; the message names it."""


@dataclass(frozen=True)
class Entry:
    path: str  # relative to ROOT, POSIX
    read: Reader
    origin: str  # where it came from, for error messages


@dataclass(frozen=True)
class Source:
    name: str
    sha256: str


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_path(name: str) -> str:
    """A normalized relative POSIX path, or an error if it is absolute or climbs out."""
    path = PurePosixPath(name)
    if path.is_absolute() or not path.parts or any(part in ("..", "") for part in path.parts):
        raise PackageError(f"unsafe path in package: {name!r}")
    return path.as_posix()


def check_archive(path: Path) -> Source:
    """The archive's SHA-256, after checking it against its ``.sha256`` sidecar."""
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise PackageError(f"missing evidence archive or its .sha256: {path}")
    expected = sidecar.read_text(encoding="utf-8").split()[0].lower()
    actual = sha256_file(path)
    if actual != expected:
        raise PackageError(f"{path.name}: SHA-256 {actual} does not match its sidecar {expected}")
    return Source(path.name, actual)


def archive_entries(path: Path, prefix: str) -> list[Entry]:
    """Every regular file in a tar archive, placed under ``prefix``. Links and devices are refused."""
    entries = []
    with tarfile.open(path, "r:*") as archive:
        for member in archive.getmembers():
            if member.isdir():
                continue
            if not member.isfile():
                raise PackageError(f"{path.name}: {member.name!r} is not a regular file")
            name = safe_path(member.name)
            entries.append(Entry(f"{prefix}/{name}", _member_reader(path, member.name), f"{path.name}:{name}"))
    return entries


def _member_reader(path: Path, name: str) -> Reader:
    def read() -> bytes:
        with tarfile.open(path, "r:*") as archive:
            handle = archive.extractfile(name)
            if handle is None:
                raise PackageError(f"{path.name}: cannot read {name!r}")
            return handle.read()
    return read


def file_entry(path: Path, dest: str) -> Entry:
    if not path.is_file():
        raise PackageError(f"missing package input: {path}")
    return Entry(safe_path(dest), path.read_bytes, str(path))


def tree_entries(directory: Path, prefix: str) -> list[Entry]:
    if not directory.is_dir():
        raise PackageError(f"missing package folder: {directory}")
    return [file_entry(path, f"{prefix}/{path.relative_to(directory).as_posix()}")
            for path in sorted(directory.rglob("*")) if path.is_file() and not path.is_symlink()]


# ---------------------------------------------------------------- repository inputs

def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise PackageError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def repo_entries(repo: Path, pathspecs: Sequence[str]) -> list[Entry]:
    """Tracked files under ``pathspecs``, refusing any uncommitted change so the commit describes them."""
    dirty = _git(repo, "status", "--porcelain", "--untracked-files=all", "--", *pathspecs).strip()
    if dirty:
        raise PackageError(f"repository inputs have uncommitted changes; commit them first:\n{dirty}")
    names = [name for name in _git(repo, "ls-files", "-z", "--", *pathspecs).split("\0") if name]
    if not names:
        raise PackageError("no tracked repository inputs found")
    return [file_entry(repo / name, name) for name in names]


def commit_info(repo: Path) -> tuple[str, int]:
    commit, timestamp = _git(repo, "log", "-1", "--format=%H %ct").split()
    return commit, int(timestamp)


# ---------------------------------------------------------------- building and verifying

def check_entries(entries: Sequence[Entry]) -> list[Entry]:
    """Entries sorted by path; duplicate paths and dialogue-ID-like paths are refused."""
    seen: dict[str, str] = {}
    for entry in entries:
        if entry.path == MANIFEST:
            raise PackageError(f"{entry.origin} would overwrite the package manifest")
        if entry.path in seen:
            raise PackageError(f"two inputs claim {entry.path}: {seen[entry.path]} and {entry.origin}")
        if DIALOGUE_ID.search(entry.path):
            raise PackageError(f"package path looks like it names a dialogue: {entry.path}")
        seen[entry.path] = entry.origin
    return sorted(entries, key=lambda entry: entry.path)


def _tarinfo(name: str, size: int, mtime: int) -> tarfile.TarInfo:
    info = tarfile.TarInfo(f"{ROOT}/{name}")
    info.size, info.mtime, info.mode = size, mtime, 0o644
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def write_package(entries: Sequence[Entry], out: Path, *, commit: str, mtime: int,
                  sources: Sequence[Source]) -> dict:
    """Write the deterministic ``.tar.gz`` and return its manifest (also stored inside it)."""
    ordered = check_entries(entries)
    files = []
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_name(out.name + ".partial")
    with partial.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped, \
            tarfile.open(fileobj=zipped, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for entry in ordered:
            data = entry.read()
            files.append({"path": entry.path, "bytes": len(data), "sha256": sha256_bytes(data)})
            archive.addfile(_tarinfo(entry.path, len(data), mtime), io.BytesIO(data))
        manifest = {"schema": SCHEMA, "root": ROOT, "repo_commit": commit,
                    "sources": [{"name": s.name, "sha256": s.sha256} for s in sorted(sources, key=lambda s: s.name)],
                    "files": files}
        body = manifest_bytes(manifest)
        archive.addfile(_tarinfo(MANIFEST, len(body), mtime), io.BytesIO(body))
    partial.replace(out)
    return manifest


def manifest_bytes(manifest: dict) -> bytes:
    return (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")


def iter_package(path: Path) -> Iterator[tuple[str, bytes]]:
    """(path relative to ROOT, bytes) for every member, refusing anything but regular files under ROOT."""
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            if member.isdir():
                continue
            name = safe_path(member.name)
            if not member.isfile() or not name.startswith(ROOT + "/"):
                raise PackageError(f"unexpected member {member.name!r}")
            handle = archive.extractfile(member)
            assert handle is not None
            yield name[len(ROOT) + 1:], handle.read()


def verify(package: Path, manifest: dict) -> list[str]:
    """Every difference between the archive and the manifest; empty means it verifies."""
    if manifest.get("schema") != SCHEMA:
        return [f"manifest schema is {manifest.get('schema')!r}, expected {SCHEMA!r}"]
    expected = {row["path"]: (row["bytes"], row["sha256"]) for row in manifest["files"]}
    problems, seen = [], set()
    try:
        for name, data in iter_package(package):
            if name == MANIFEST:
                if json.loads(data) != manifest:
                    problems.append("the manifest inside the package differs from the given manifest")
                continue
            seen.add(name)
            if name not in expected:
                problems.append(f"extra file: {name}")
            elif expected[name] != (len(data), sha256_bytes(data)):
                problems.append(f"changed file: {name}")
    except (tarfile.TarError, OSError, EOFError, PackageError) as error:
        return problems + [f"unreadable package: {error}"]
    problems += [f"missing file: {name}" for name in sorted(set(expected) - seen)]
    return problems


def gather(repo: Path, evidence: Path, pdf: Path | None, demo: Path | None) -> tuple[list[Entry], list[Source]]:
    entries = repo_entries(repo, REPO_PATHS)
    entries.append(file_entry(repo / README_SOURCE, "README.md"))
    sources = []
    for relative in EVIDENCE_ARCHIVES:
        archive = evidence / relative
        sources.append(check_archive(archive))
        entries += archive_entries(archive, f"runs/{archive.name.removesuffix('.tar.gz')}")
    entries += [file_entry(evidence / relative, f"evidence/{relative}") for relative in EVIDENCE_FILES]
    if pdf is not None:
        entries.append(file_entry(pdf, "paper/main.pdf"))
    if demo is not None:
        entries += tree_entries(demo, "demo")
    return entries, sources


def require_outside_git(out: Path, repo: Path) -> None:
    """The private archive may live in the repo only under the git-ignored ``outputs/``."""
    target, root = out.resolve(), repo.resolve()
    if target.is_relative_to(root) and not target.is_relative_to(root / "outputs"):
        raise PackageError("the package holds private text; write it outside the repository or under outputs/")


# ---------------------------------------------------------------- CLI

def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m src.paper.package", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="assemble the package and write its manifest")
    build.add_argument("--repo", type=Path, default=Path("."))
    build.add_argument("--evidence", type=Path, required=True, help="the evidence folder (wp09/, wp10/)")
    build.add_argument("--pdf", type=Path, help="the built paper PDF")
    build.add_argument("--demo", type=Path, help="the demo output folder (outputs/demo)")
    build.add_argument("--out", type=Path, required=True, help="the .tar.gz to write (outside git)")
    build.add_argument("--manifest", type=Path, required=True, help="where to write the committed manifest copy")
    check = commands.add_parser("verify", help="check a package against a manifest")
    check.add_argument("--package", type=Path, required=True)
    check.add_argument("--manifest", type=Path, required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.command == "verify":
            problems = verify(args.package, json.loads(args.manifest.read_text(encoding="utf-8")))
            for problem in problems:
                print(f"package: {problem}", file=sys.stderr)
            if not problems:
                print(f"OK: {args.package} matches {args.manifest}")
            return 1 if problems else 0
        args.out = args.out.expanduser()
        require_outside_git(args.out, args.repo)
        entries, sources = gather(args.repo, args.evidence.expanduser(), args.pdf, args.demo)
        commit, mtime = commit_info(args.repo)
        manifest = write_package(entries, args.out.expanduser(), commit=commit, mtime=mtime, sources=sources)
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_bytes(manifest_bytes(manifest))
        digest = sha256_file(args.out.expanduser())
        args.out.expanduser().with_name(args.out.name + ".sha256").write_text(f"{digest}  {args.out.name}\n")
        total = sum(row["bytes"] for row in manifest["files"])
        print(f"{len(manifest['files'])} files, {total / 1e6:.1f} MB from commit {commit[:12]} -> {args.out}"
              f"\nsha256 {digest}\nmanifest -> {args.manifest}")
        return 0
    except (PackageError, OSError, json.JSONDecodeError, KeyError) as error:
        print(f"package: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
