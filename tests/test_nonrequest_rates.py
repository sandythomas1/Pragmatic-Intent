"""Non-request false-positive rates from Stage 2 score files (spec 007 FR25). Synthetic fixtures only."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from src.analysis import nonrequest_rates as nr
from src.analysis.config import CONDITIONS
from src.analysis.files import AnalysisError

SEEDS = (13, 42, 2026)


def score(split: str = "test", fp: int = 10, n_nonrequests: int = 200, tp: int = 780, n_requests: int = 800,
          unsupported: int | None = None) -> dict[str, object]:
    """The parts of a ``stage2 score`` file this module reads, for every condition."""
    entry = {"nonrequest_unsupported_interpretations": fp if unsupported is None else unsupported,
             "request_detection": {"n_nonrequests": n_nonrequests, "n_requests": n_requests,
                                   "false_positives": fp, "true_positives": tp}}
    return {"split": split, "conditions": {c: json.loads(json.dumps(entry)) for c in CONDITIONS}}


class RatesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.metrics = Path(self.tmp.name) / "metrics"
        (self.metrics / nr.HYBRID).mkdir(parents=True)
        self.write(f"{nr.QWEN}.test.json", score(fp=20))
        for train, base in (("none", 2), ("one", 4), ("full", 6)):
            for index, seed in enumerate(SEEDS):
                self.write(f"{nr.HYBRID}/train-{train}.seed{seed}.test.json", score(fp=base + index))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self, name: str, data: dict[str, object]) -> None:
        (self.metrics / name).write_text(json.dumps(data), encoding="utf-8")

    def row(self, system: str, line: str, condition: str) -> dict[str, object]:
        hits = [r for r in nr.build(self.metrics, "test")
                if (r["system"], r["line"], r["condition"]) == (system, line, condition)]
        self.assertEqual(len(hits), 1)
        return hits[0]

    def test_every_system_line_and_condition_gets_one_row(self) -> None:
        rows = nr.build(self.metrics, "test")
        self.assertEqual(len(rows), 3 * len(CONDITIONS))
        self.assertEqual({(r["system"], r["line"]) for r in rows},
                         {(nr.QWEN, "test_time"), (nr.HYBRID, "matched"), (nr.HYBRID, "test_time")})

    def test_the_rate_is_the_seed_mean_with_its_range(self) -> None:
        row = self.row(nr.HYBRID, "matched", "full")  # fp 6, 7, 8 of 200
        self.assertEqual(row["runs"], 3)
        self.assertAlmostEqual(row["false_positive_rate"], 7 / 200)
        self.assertAlmostEqual(row["fp_rate_min"], 6 / 200)
        self.assertAlmostEqual(row["fp_rate_max"], 8 / 200)
        self.assertAlmostEqual(row["detection_precision"], sum(780 / (780 + f) for f in (6, 7, 8)) / 3)
        self.assertAlmostEqual(row["detection_recall"], 780 / 800)

    def test_matched_genuine_conditions_use_their_own_router_and_the_rest_the_full_one(self) -> None:
        self.assertEqual(self.row(nr.HYBRID, "matched", "none")["router_trained_on"], "none")
        self.assertAlmostEqual(self.row(nr.HYBRID, "matched", "none")["false_positive_rate"], 3 / 200)
        self.assertEqual(self.row(nr.HYBRID, "matched", "one")["router_trained_on"], "one")
        self.assertEqual(self.row(nr.HYBRID, "matched", "mismatched")["router_trained_on"], "full")
        self.assertEqual(self.row(nr.HYBRID, "test_time", "none")["router_trained_on"], "full")
        self.assertAlmostEqual(self.row(nr.HYBRID, "test_time", "none")["false_positive_rate"], 7 / 200)

    def test_qwen_is_one_untrained_run(self) -> None:
        row = self.row(nr.QWEN, "test_time", "full")
        self.assertEqual((row["runs"], row["router_trained_on"]), (1, "untrained"))
        self.assertAlmostEqual(row["false_positive_rate"], 0.1)

    def test_unsupported_interpretations_are_their_own_rate(self) -> None:
        self.write(f"{nr.QWEN}.test.json", score(fp=20, unsupported=5))
        self.assertAlmostEqual(self.row(nr.QWEN, "test_time", "none")["unsupported_rate"], 5 / 200)

    def test_no_detections_leaves_precision_empty_rather_than_dividing_by_zero(self) -> None:
        self.write(f"{nr.QWEN}.test.json", score(fp=0, tp=0))
        self.assertIsNone(self.row(nr.QWEN, "test_time", "none")["detection_precision"])

    def test_a_missing_seed_fails(self) -> None:
        (self.metrics / nr.HYBRID / "train-one.seed42.test.json").unlink()
        with self.assertRaises(AnalysisError) as caught:
            nr.build(self.metrics, "test")
        self.assertEqual(caught.exception.code, "seed_mismatch")

    def test_no_hybrid_runs_fails(self) -> None:
        for path in (self.metrics / nr.HYBRID).iterdir():
            path.unlink()
        with self.assertRaises(AnalysisError) as caught:
            nr.build(self.metrics, "test")
        self.assertEqual(caught.exception.code, "seed_mismatch")

    def test_a_stray_file_name_fails(self) -> None:
        self.write(f"{nr.HYBRID}/train-full.seedX.test.json", score())
        with self.assertRaises(AnalysisError) as caught:
            nr.build(self.metrics, "test")
        self.assertEqual(caught.exception.code, "unexpected_file")

    def test_dev_files_are_not_read_for_test(self) -> None:
        self.write(f"{nr.HYBRID}/train-full.seed7.dev.json", score(split="dev"))
        self.assertEqual(self.row(nr.HYBRID, "matched", "full")["runs"], 3)

    def test_a_file_from_the_other_split_fails(self) -> None:
        self.write(f"{nr.QWEN}.test.json", score(split="dev"))
        with self.assertRaises(AnalysisError) as caught:
            nr.build(self.metrics, "test")
        self.assertEqual(caught.exception.code, "wrong_split")

    def test_a_missing_condition_fails(self) -> None:
        data = score()
        del data["conditions"]["mismatched_one"]
        self.write(f"{nr.QWEN}.test.json", data)
        with self.assertRaises(AnalysisError) as caught:
            nr.build(self.metrics, "test")
        self.assertEqual(caught.exception.code, "missing_condition")

    def test_seeds_that_disagree_on_the_population_fail(self) -> None:
        self.write(f"{nr.HYBRID}/train-full.seed42.test.json", score(n_nonrequests=199))
        with self.assertRaises(AnalysisError) as caught:
            nr.build(self.metrics, "test")
        self.assertEqual(caught.exception.code, "population_mismatch")

    def test_bad_counts_fail(self) -> None:
        cases = ((score(fp=-1), "not_a_count"), (score(fp=1.5), "not_a_count"), (score(fp=True), "not_a_count"),
                 (score(fp=201), "impossible_count"), (score(n_nonrequests=0, fp=0), "empty_population"))
        for data, code in cases:
            self.write(f"{nr.QWEN}.test.json", data)
            with self.subTest(code=code), self.assertRaises(AnalysisError) as caught:
                nr.build(self.metrics, "test")
            self.assertEqual(caught.exception.code, code)


class MainTest(unittest.TestCase):
    def test_writes_csv_and_markdown_with_counts_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            metrics, out = Path(tmp) / "metrics", Path(tmp) / "out"
            (metrics / nr.HYBRID).mkdir(parents=True)
            (metrics / f"{nr.QWEN}.dev.json").write_text(json.dumps(score(split="dev")), encoding="utf-8")
            for train in ("none", "one", "full"):
                (metrics / nr.HYBRID / f"train-{train}.seed13.dev.json").write_text(
                    json.dumps(score(split="dev")), encoding="utf-8")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = nr.main(["--metrics", str(metrics), "--split", "dev", "--out", str(out)])
            self.assertEqual(code, 0)
            with (out / f"{nr.NAME}.csv").open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 15)
            self.assertEqual(tuple(rows[0]), nr.COLUMNS)
            self.assertIn("false_positive_rate", (out / f"{nr.NAME}.md").read_text(encoding="utf-8"))

    def test_an_error_exits_1_and_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = nr.main(["--metrics", str(Path(tmp) / "missing"), "--split", "test", "--out", str(out)])
            self.assertEqual(code, 1)
            self.assertIn("error:", stderr.getvalue())
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
