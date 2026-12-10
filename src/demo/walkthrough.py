"""Two-stage task walkthrough: a small, local demo of the study (spec 001 FR-12, "December package").

Run from the repository root, where the test predictions are (the lab, or the evidence archive
extracted into ``outputs/``)::

    python -m src.demo --examples 6 --seed 20261208 \\
        --text outputs/demo/walkthrough.txt --html outputs/demo/walkthrough.html

For a few DIRECT test examples it shows the task as the hybrid sees it, one context condition at a
time: the rendered context (``render-v1``, the D-06 budget), the router's Stage 1 decision
(DeBERTa-v3-large, with its probability), the interpreter's Stage 2 reading (Qwen2.5-7B-Instruct)
and both against the gold labels. It reads saved predictions only; it runs no model and needs no GPU.

**Honest selection.** Examples are drawn uniformly, with a fixed seed, from the scored test
examples, never by outcome, so the demo can't be cherry-picked. ``--example-id`` shows named
examples instead, and the output says which selection was used.

**Matched line.** Each genuine condition ``c`` is read from the router trained on ``c``; the
mismatched conditions from the full-trained router (``src.llm.compose.router_train_condition``),
as in the paper's primary analysis.

**Local only.** The output holds DIRECT and MultiWOZ text, so it must stay under the git-ignored
``outputs/`` or ``data/interim/`` folders. All text is HTML-escaped in the page.
"""

from __future__ import annotations

import argparse
import html
import json
import random
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.data.contexts import render
from src.data.direct_dataset import Item, Turn, load_dialogues, load_items
from src.evaluation import interpretation as ip
from src.evaluation.stage1 import rule_slices
from src.llm.compose import ROUTER_NAME, router_train_condition
from src.stage1.data import Stage1Example, build_examples

DEFAULT_CONDITIONS = ("none", "one", "full", "mismatched")
ALL_CONDITIONS = ("none", "one", "full", "mismatched", "mismatched_one")
CONDITION_NOTES = {
    "none": "the utterance alone",
    "one": "the system turn just before it",
    "full": "every earlier turn, within the 350-word budget",
    "mismatched": "the same number of turns from an unrelated dialogue (control for full)",
    "mismatched_one": "the last turn of that unrelated window (control for one)",
}
SPLIT = "test"
MAX_EXAMPLES = 50

Key = tuple[str, str]  # (example_id, condition)


@dataclass(frozen=True)
class Step:
    """What the hybrid did with one example under one context condition."""

    condition: str
    context: tuple[Turn, ...]
    dropped: int  # oldest turns removed by the word budget
    router: str  # the router's Stage 1 label
    confidence: float | None  # the router's probability for that label, when recorded
    interpretation: Mapping[str, Any]  # the hybrid's routed row
    stage1_correct: bool
    end_to_end: Mapping[str, Any] | None  # ip.outcome against the gold reference; None if unscored


@dataclass(frozen=True)
class Walkthrough:
    example: Stage1Example
    rule_level: str
    gold: ip.Reference
    steps: tuple[Step, ...]


class DemoError(ValueError):
    """A missing or inconsistent input; the message names it."""


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise DemoError(f"missing input: {path}")
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def index_rows(rows: Iterable[Mapping[str, Any]], label: str) -> dict[Key, Mapping[str, Any]]:
    """Rows keyed by (example_id, condition); a duplicate key is an error, not a silent overwrite."""
    indexed: dict[Key, Mapping[str, Any]] = {}
    for row in rows:
        key = (row["example_id"], row["condition"])
        if key in indexed:
            raise DemoError(f"{label}: duplicate row for {key[0]} under {key[1]}")
        indexed[key] = row
    return indexed


def select(examples: Sequence[Stage1Example], scored: set[str], count: int, seed: int,
           wanted: Sequence[str] = ()) -> list[Stage1Example]:
    """Named examples in the order given, or a seeded uniform draw from the scored ones."""
    by_id = {example.example_id: example for example in examples if example.example_id in scored}
    if wanted:
        missing = [example_id for example_id in wanted if example_id not in by_id]
        if missing:
            raise DemoError(f"not a scored {SPLIT} example: {', '.join(missing)}")
        return [by_id[example_id] for example_id in wanted]
    if not 1 <= count <= MAX_EXAMPLES:
        raise DemoError(f"--examples must be between 1 and {MAX_EXAMPLES}")
    pool = sorted(by_id)
    if count > len(pool):
        raise DemoError(f"asked for {count} examples but only {len(pool)} are scored")
    return [by_id[example_id] for example_id in sorted(random.Random(seed).sample(pool, count))]


def router_label(row: Mapping[str, Any] | None, routed: Mapping[str, Any]) -> tuple[str, float | None]:
    """The router's label and probability, from its own prediction file when available.

    A routed row whose interpretation was invalid carries no route, so the router's file is the
    authority; without it the routed row's ``prediction`` is used.
    """
    if row is not None:
        probs = row.get("probs") or {}
        return row["prediction"], probs.get(row["prediction"])
    if "prediction" not in routed:
        raise DemoError(f"no router prediction for {routed['example_id']} under {routed['condition']}")
    return routed["prediction"], None


def build(examples: Sequence[Stage1Example], items: Sequence[Item], dialogues: dict[str, list[Turn]],
          routed: Mapping[str, Mapping[Key, Mapping[str, Any]]],
          router: Mapping[str, Mapping[Key, Mapping[str, Any]]],
          conditions: Sequence[str]) -> list[Walkthrough]:
    """One walkthrough per example.

    ``routed`` and ``router`` map a router training condition (``none``/``one``/``full``) to that
    run's rows; ``router`` may lack a training condition, ``routed`` may not.
    """
    by_id = {item["item_id"]: item for item in items}
    levels = rule_slices(examples, items)["rule_level"]
    walks = []
    for example in examples:
        item = by_id[example.item_id]
        gold = ip.reference(item)
        steps = []
        for condition in conditions:
            rendered = render(item, example.text, dialogues, condition)
            if rendered is None:
                continue  # no mismatch donor for this item
            train = router_train_condition(condition)
            key = (example.example_id, condition)
            if train not in routed or key not in routed[train]:
                raise DemoError(f"no hybrid row for {key[0]} under {condition} (router trained on {train})")
            row = routed[train][key]
            label, confidence = router_label(router.get(train, {}).get(key), row)
            scored = example.label != "no_request" and gold.exclusion is None
            steps.append(Step(
                condition=condition, context=rendered.turns, dropped=rendered.dropped, router=label,
                confidence=confidence, interpretation=row, stage1_correct=label == example.label,
                end_to_end=ip.outcome(gold, _as_scored(row)) if scored else None,
            ))
        walks.append(Walkthrough(example, levels.get(example.example_id, "?"), gold, tuple(steps)))
    return walks


def _as_scored(row: Mapping[str, Any]) -> dict[str, Any]:
    """A routed row in the shape ``ip.outcome`` expects (an invalid row has no slots)."""
    if row.get("invalid"):
        return {"invalid": True}
    return {"category": row.get("category"), "slots": dict(row.get("slots") or {}),
            "requested_slots": list(row.get("requested_slots") or [])}


# ---------------------------------------------------------------- rendering

def _slots(slots: Mapping[str, str], requested: Iterable[str]) -> str:
    parts = [f"{key}={value}" for key, value in sorted(slots.items())]
    parts += [f"{key}=?" for key in sorted(requested)]
    return ", ".join(parts) or "(none)"


def gold_reading(gold: ip.Reference) -> str:
    if gold.exclusion:
        return f"not scored ({gold.exclusion})"
    return f"{gold.category or 'no category'}: {_slots(gold.slots, gold.requested_slots)}"


def model_reading(row: Mapping[str, Any], router: str) -> str:
    if row.get("invalid"):
        return "invalid output (counts as wrong)"
    if router == "no_request":
        return "nothing to interpret (routed as no request)"
    return f"{row.get('category') or 'no category'}: {_slots(row.get('slots') or {}, row.get('requested_slots') or [])}"


def verdict(step: Step) -> str:
    """``right``, ``partly right`` (category only) or ``wrong``; Stage 1 alone for a non-request."""
    if step.end_to_end is None:
        return "right" if step.stage1_correct else "wrong"
    if step.end_to_end["exact"]:
        return "right"
    return "partly right" if step.end_to_end["category"] else "wrong"


def verdict_detail(step: Step) -> str:
    """The verdict with its slot count, so a wrong category with right slots stays visible."""
    if step.end_to_end is None:
        return f"{verdict(step)} (stage 1 only)"
    slots = step.end_to_end["slots"]
    category = "category right" if step.end_to_end["category"] else "category wrong"
    return f"{verdict(step)}: {category}, {slots['correct']}/{slots['gold']} gold slots, {slots['predicted']} predicted"


def _confidence(step: Step) -> str:
    return "" if step.confidence is None else f" (p={step.confidence:.2f})"


def selection_note(seed: int | None, count: int) -> str:
    if seed is None:
        return f"{count} named example(s), chosen with --example-id."
    return (f"{count} example(s) drawn uniformly at random (seed {seed}) from the scored {SPLIT} examples. "
            "They were not chosen by outcome.")


def render_text(walks: Sequence[Walkthrough], note: str, max_turns: int) -> str:
    lines = ["Two-stage request understanding: a walkthrough of the hybrid", note, ""]
    for number, walk in enumerate(walks, 1):
        example = walk.example
        lines += [f"[{number}] {example.example_id}   paraphrase: {example.variant}   rule level: {walk.rule_level}",
                  f"    Utterance:  {example.text}",
                  f"    Gold:       stage 1 = {example.label}; reading = {gold_reading(walk.gold)}"]
        for step in walk.steps:
            lines.append(f"  - {step.condition}: {CONDITION_NOTES[step.condition]}")
            shown = step.context[-max_turns:] if max_turns else ()
            hidden = len(step.context) - len(shown) + step.dropped
            if hidden:
                lines.append(f"        ... {hidden} earlier turn(s) not shown")
            lines += [f"        {turn.speaker.capitalize()}: {turn.text}" for turn in shown]
            if not step.context:
                lines.append("        (no context)")
            lines += [f"      router:      {step.router}{_confidence(step)}",
                      f"      interpreter: {model_reading(step.interpretation, step.router)}",
                      f"      result:      {verdict_detail(step)}"]
        lines.append("")
    return "\n".join(lines)


_CSS = """
body{font:16px/1.5 system-ui,-apple-system,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#1b1b1f;background:#fff}
h1{font-size:1.6rem;margin-bottom:.25rem}h2{font-size:1.2rem;margin-top:2.5rem}
.note{background:#fff4e5;border-left:4px solid #b35c00;padding:.5rem .75rem}
.pipeline{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center;margin:1rem 0}
.box{border:1px solid #888;border-radius:6px;padding:.4rem .7rem;background:#f5f5f7}
table{border-collapse:collapse;width:100%;margin-top:.5rem}
th,td{border:1px solid #ccc;padding:.4rem .5rem;text-align:left;vertical-align:top}
th{background:#f0f0f3}caption{text-align:left;font-weight:600;padding:.3rem 0}
.utt{font-size:1.1rem;font-weight:600}.ctx{font-family:ui-monospace,monospace;font-size:.85rem;white-space:pre-wrap;margin:0}
.right{color:#0a6b2d}.wrong{color:#a4161a}.partly{color:#8a5300}
@media (prefers-color-scheme:dark){body{background:#151518;color:#e8e8ec}.box,th{background:#24242a}
.note{background:#33260f}td,th{border-color:#444}.right{color:#5fd38a}.wrong{color:#ff7b7f}.partly{color:#f0b35a}}
"""

_MARK = {"right": ("right", "✓ right"), "partly right": ("partly", "◐ partly right"), "wrong": ("wrong", "✗ wrong")}


def _context_html(step: Step) -> str:
    if not step.context:
        return "<em>no context</em>"
    text = "\n".join(f"{turn.speaker.capitalize()}: {turn.text}" for turn in step.context)
    dropped = f"<br><small>{step.dropped} older turn(s) cut by the budget</small>" if step.dropped else ""
    return (f"<details><summary>{len(step.context)} turn(s)</summary>"
            f"<pre class=\"ctx\">{html.escape(text)}</pre></details>{dropped}")


def render_html(walks: Sequence[Walkthrough], note: str) -> str:
    esc = html.escape
    parts = [
        "<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        "<title>Two-stage request understanding: walkthrough</title>", f"<style>{_CSS}</style></head><body><main>",
        "<h1>Two-stage request understanding</h1>",
        "<p>A user says something to a booking assistant. <strong>Stage 1</strong> decides whether it is a "
        "<em>direct</em> request, an <em>indirect</em> one, or no request at all. <strong>Stage 2</strong> "
        "reads what is wanted: the intent category and its slot values. The study asks whether earlier "
        "dialogue context helps more as requests get less direct.</p>",
        '<div class="pipeline" aria-label="Pipeline"><span class="box">context + utterance</span>→'
        '<span class="box">router: DeBERTa-v3-large</span>→<span class="box">interpreter: Qwen2.5-7B-Instruct</span>→'
        '<span class="box">category + slots</span></div>',
        f'<p class="note"><strong>Local only.</strong> This page quotes DIRECT and MultiWOZ text. Keep it out of '
        f"git and don't publish it. {esc(note)}</p>",
        "<p>The result is <em>right</em> when the category and every slot match the gold reading, "
        "<em>partly right</em> when only the category matches. For a non-request it is Stage 1 alone.</p>",
    ]
    for number, walk in enumerate(walks, 1):
        example = walk.example
        parts += [
            f"<section><h2>{number}. {esc(example.example_id)}</h2>",
            f'<p class="utt">“{esc(example.text)}”</p>',
            f"<p>Paraphrase: {esc(example.variant)} · rule level: {esc(walk.rule_level)} · "
            f"gold stage 1: <strong>{esc(example.label)}</strong> · gold reading: {esc(gold_reading(walk.gold))}</p>",
            f"<table><caption>Example {number} under each context condition</caption><thead><tr>"
            "<th scope=\"col\">Condition</th><th scope=\"col\">Context shown</th><th scope=\"col\">Router</th>"
            "<th scope=\"col\">Interpreter</th><th scope=\"col\">Result</th></tr></thead><tbody>",
        ]
        for step in walk.steps:
            css, label = _MARK[verdict(step)]
            parts.append(
                f"<tr><th scope=\"row\">{esc(step.condition)}<br><small>{esc(CONDITION_NOTES[step.condition])}</small></th>"
                f"<td>{_context_html(step)}</td><td>{esc(step.router)}{esc(_confidence(step))}</td>"
                f"<td>{esc(model_reading(step.interpretation, step.router))}</td>"
                f'<td class="{css}">{label}<br><small>{esc(verdict_detail(step).split(": ", 1)[-1])}</small></td></tr>')
        parts.append("</tbody></table></section>")
    parts.append("</main></body></html>")
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------- CLI

def _write_local(path: Path, text: str) -> None:
    ip.require_local_text_output(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def load_runs(stage1_root: Path, stage2_root: Path, seed: int
              ) -> tuple[dict[str, dict[Key, Mapping[str, Any]]], dict[str, dict[Key, Mapping[str, Any]]]]:
    """The hybrid's routed rows and the router's predictions, per router training condition."""
    routed, router = {}, {}
    for train in ("none", "one", "full"):
        run = Path(f"train-{train}") / f"seed{seed}"
        routed[train] = index_rows(read_jsonl(stage2_root / "hybrid" / SPLIT / run / "routed.jsonl"), f"routed {run}")
        predictions = stage1_root / ROUTER_NAME / run / "predictions.jsonl"
        if predictions.is_file():
            router[train] = index_rows(read_jsonl(predictions), f"router {run}")
    return routed, router


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m src.demo", description=__doc__.split("\n\n")[0])
    parser.add_argument("--items", type=Path, default=Path("data/interim/direct/items.jsonl"))
    parser.add_argument("--dialogues", type=Path, default=Path("data/interim/direct/dialogues.jsonl"))
    parser.add_argument("--stage1-root", type=Path, default=Path("outputs/stage1-test"))
    parser.add_argument("--stage2-root", type=Path, default=Path("outputs/stage2"))
    parser.add_argument("--run-seed", type=int, default=13, help="the router/hybrid seed to show (default 13)")
    parser.add_argument("--examples", type=int, default=6, help=f"how many to draw (1-{MAX_EXAMPLES})")
    parser.add_argument("--seed", type=int, default=20261208, help="seed for the uniform draw")
    parser.add_argument("--example-id", action="append", default=[], help="show this example (repeatable)")
    parser.add_argument("--conditions", nargs="+", choices=ALL_CONDITIONS, default=list(DEFAULT_CONDITIONS))
    parser.add_argument("--context-turns", type=int, default=3, help="context turns printed per condition")
    parser.add_argument("--text", type=Path, help="also write the text walkthrough here (under outputs/)")
    parser.add_argument("--html", type=Path, help="write the HTML page here (under outputs/)")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        for path in (args.text, args.html):
            if path is not None:
                ip.require_local_text_output(path)
        items = load_items(args.items)
        examples, _ = build_examples(items, SPLIT, require_context=True)
        routed, router = load_runs(args.stage1_root, args.stage2_root, args.run_seed)
        scored = {example_id for example_id, _ in routed["full"]}
        chosen = select(examples, scored, args.examples, args.seed, args.example_id)
        walks = build(chosen, items, load_dialogues(args.dialogues), routed, router, args.conditions)
    except (DemoError, ValueError, KeyError, OSError) as error:
        print(f"demo: {error}", file=sys.stderr)
        return 1
    note = selection_note(None if args.example_id else args.seed, len(walks))
    text = render_text(walks, note, max(args.context_turns, 0))
    print(text)
    if args.text:
        _write_local(args.text, text)
    if args.html:
        _write_local(args.html, render_html(walks, note))
        print(f"HTML walkthrough -> {args.html}", file=sys.stderr)
    return 0
