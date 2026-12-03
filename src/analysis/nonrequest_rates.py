"""Over-inference: how often a system finds a request in a gold non-request (spec 007 FR25).

Run from the repository root, where the Stage 2 score files are (the lab or the evidence archive)::

    python -m src.analysis.nonrequest_rates --metrics outputs/stage2/metrics --split test \\
        --out results/analysis/test

The error audit samples only interpretation errors on gold requests, so it can never see
over-inference. FR25 reports it instead as the non-request false-positive rate. The rate is already
counted, per run and condition, in the ``stage2 score`` files
(``conditions.<c>.request_detection``). This module only gathers those counts into one table:

- Qwen2.5-7B (``qwen2.5-7b-instruct.<split>.json``): one untrained run, ``test_time`` line.
- The routed hybrid (``hybrid/train-<c>.seed<s>.<split>.json``): on the ``matched`` line each
  genuine condition is read from the router trained on it and each mismatched condition from the
  full-trained router; on the ``test_time`` line every condition comes from the full-trained router
  (``src.analysis.inputs.train_condition_for``).

Seed runs share the same gold non-requests, so the seed mean of the rates is the pooled rate. The
table is descriptive: the score files hold counts, not per-example outcomes, so no bootstrap
interval is possible here, and the seed range is shown instead.

**Fail closed.** A missing or extra seed, a wrong split, a count that isn't a whole number, or two
seeds that disagree on the number of non-requests stops the run. The score files hold only counts,
and the output holds only counts and rates.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.analysis.config import CONDITIONS, GENUINE_CONDITIONS
from src.analysis.files import AnalysisError, parse_json, read_bounded
from src.analysis.report import csv_bytes, markdown_bytes, write_atomic

MAX_METRICS_BYTES = 64 << 20
SPLITS = ("dev", "test")
QWEN = "qwen2.5-7b-instruct"
HYBRID = "hybrid"
NAME = "nonrequest_rates"
COLUMNS = ("system", "line", "condition", "router_trained_on", "runs", "n_nonrequests", "false_positive_rate",
           "fp_rate_min", "fp_rate_max", "unsupported_rate", "detection_precision", "detection_recall", "sources_sha256")
_HYBRID_RUN = re.compile(r"^train-(none|one|full)\.seed([0-9]{1,9})\.(dev|test)\.json$")


@dataclass(frozen=True)
class Run:
    """One score file: its train condition and seed, its hash and the per-condition counts."""

    train: str
    seed: int
    sha256: str
    conditions: Mapping[str, Mapping[str, Any]]


def _whole(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise AnalysisError("not_a_count", f"{label} is not a whole number")
    return value


def load_run(path: Path, split: str, train: str, seed: int) -> Run:
    data = read_bounded(path, MAX_METRICS_BYTES)
    scored = parse_json(data, path.name)
    if not isinstance(scored, dict) or scored.get("split") != split:
        raise AnalysisError("wrong_split", f"{path.name} is not a {split} score file")
    conditions = scored.get("conditions")
    if not isinstance(conditions, dict) or set(conditions) != set(CONDITIONS):
        raise AnalysisError("missing_condition", f"{path.name} does not score exactly {list(CONDITIONS)}")
    return Run(train, seed, hashlib.sha256(data).hexdigest(), conditions)


def discover_hybrid(directory: Path, split: str) -> list[Run]:
    """Every hybrid run of the split; each train condition must carry the same seeds."""
    found: dict[str, dict[int, Path]] = {c: {} for c in GENUINE_CONDITIONS}
    for path in sorted(directory.glob(f"train-*.{split}.json")):
        match = _HYBRID_RUN.match(path.name)
        if match is None:
            raise AnalysisError("unexpected_file", f"{path.name} is not a hybrid score file name")
        found[match.group(1)][int(match.group(2))] = path
    seeds = {c: frozenset(paths) for c, paths in found.items()}
    if not seeds["full"] or len(set(seeds.values())) != 1:
        raise AnalysisError("seed_mismatch", f"hybrid {split} runs need the same seeds for each of "
                                             f"{list(GENUINE_CONDITIONS)}; found { {c: sorted(s) for c, s in seeds.items()} }")
    return [load_run(path, split, train, seed) for train, paths in found.items() for seed, path in sorted(paths.items())]


def counts(run: Run, condition: str, label: str) -> dict[str, int]:
    entry = run.conditions[condition]
    detection = entry.get("request_detection") if isinstance(entry, dict) else None
    if not isinstance(detection, dict):
        raise AnalysisError("missing_counts", f"{label}: no request_detection counts")
    values = {"n_nonrequests": _whole(detection.get("n_nonrequests"), f"{label} n_nonrequests"),
              "n_requests": _whole(detection.get("n_requests"), f"{label} n_requests"),
              "false_positives": _whole(detection.get("false_positives"), f"{label} false_positives"),
              "true_positives": _whole(detection.get("true_positives"), f"{label} true_positives"),
              "unsupported": _whole(entry.get("nonrequest_unsupported_interpretations"), f"{label} unsupported")}
    if values["n_nonrequests"] == 0 or values["n_requests"] == 0:
        raise AnalysisError("empty_population", f"{label}: no gold non-requests or requests")
    if values["false_positives"] > values["n_nonrequests"] or values["unsupported"] > values["n_nonrequests"] \
            or values["true_positives"] > values["n_requests"]:
        raise AnalysisError("impossible_count", f"{label}: a count exceeds its population")
    return values


def summarize(system: str, line: str, condition: str, router: str, runs: Sequence[Run]) -> dict[str, Any]:
    """Seed means of the rates; the seeds share one population, so the mean is the pooled rate."""
    per_run = [counts(run, condition, f"{system} train-{run.train} seed {run.seed} {condition}") for run in runs]
    populations = {c["n_nonrequests"] for c in per_run}
    if len(populations) != 1:
        raise AnalysisError("population_mismatch", f"{system} {condition}: seeds disagree on the non-request count")
    fp = [c["false_positives"] / c["n_nonrequests"] for c in per_run]
    detected = [c["true_positives"] + c["false_positives"] for c in per_run]
    precision = [c["true_positives"] / d for c, d in zip(per_run, detected) if d]
    mean = lambda values: sum(values) / len(values)  # noqa: E731 - three uses, all on non-empty lists
    return {"system": system, "line": line, "condition": condition, "router_trained_on": router,
            "runs": len(runs), "n_nonrequests": populations.pop(), "false_positive_rate": mean(fp),
            "fp_rate_min": min(fp), "fp_rate_max": max(fp),
            "unsupported_rate": mean([c["unsupported"] / c["n_nonrequests"] for c in per_run]),
            "detection_precision": mean(precision) if len(precision) == len(per_run) else None,
            "detection_recall": mean([c["true_positives"] / c["n_requests"] for c in per_run]),
            "sources_sha256": hashlib.sha256("".join(sorted(r.sha256 for r in runs)).encode()).hexdigest()[:12]}


def hybrid_router(line: str, condition: str) -> str:
    """The train condition of the router scored on ``condition`` (mirrors inputs.train_condition_for)."""
    return condition if line == "matched" and condition in GENUINE_CONDITIONS else "full"


def build(metrics: Path, split: str) -> list[dict[str, Any]]:
    if split not in SPLITS:
        raise AnalysisError("bad_split", f"--split must be one of {list(SPLITS)}")
    qwen = load_run(metrics / f"{QWEN}.{split}.json", split, "untrained", 0)
    rows = [summarize(QWEN, "test_time", c, "untrained", [qwen]) for c in CONDITIONS]
    hybrid = discover_hybrid(metrics / HYBRID, split)
    for line in ("matched", "test_time"):
        for condition in CONDITIONS:
            router = hybrid_router(line, condition)
            rows.append(summarize(HYBRID, line, condition, router, [r for r in hybrid if r.train == router]))
    return rows


NOTES = (
    "Over-inference (spec 007 FR25): the share of gold non-requests in which the system detects a request.",
    "Seed means over runs that share one population (= pooled rate); descriptive, no interval: the score "
    "files hold counts, not per-example outcomes. fp_rate_min/max are the seed range.",
    "unsupported_rate: non-requests given a request category or any slot. Source: stage2 score files "
    "(conditions.<c>.request_detection); sources_sha256 hashes their sorted SHA-256s.",
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Non-request false-positive rates from the Stage 2 score files.")
    parser.add_argument("--metrics", type=Path, default=Path("outputs/stage2/metrics"))
    parser.add_argument("--split", choices=SPLITS, required=True)
    parser.add_argument("--out", type=Path, required=True, help="results/analysis/<split>")
    args = parser.parse_args(argv)
    try:
        rows = build(args.metrics, args.split)
    except AnalysisError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    write_atomic(args.out / f"{NAME}.csv", csv_bytes(COLUMNS, rows))
    write_atomic(args.out / f"{NAME}.md", markdown_bytes(
        f"Non-request false-positive rates ({args.split})", COLUMNS, rows, NOTES))
    print(f"wrote {len(rows)} rows to {(args.out / NAME).as_posix()}.{{csv,md}}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
