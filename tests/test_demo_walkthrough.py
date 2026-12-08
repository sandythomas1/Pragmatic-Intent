"""Tests for the two-stage walkthrough demo (src.demo.walkthrough). All text is invented."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from src.data.direct_dataset import Turn
from src.demo import walkthrough as wt
from src.stage1.data import build_examples

ROUTER = "deberta-v3-large"


def dialogue(stem: str) -> list[Turn]:
    return [Turn("user", f"{stem} opening line"), Turn("system", f"{stem} asks what day"),
            Turn("user", f"{stem} target"), Turn("system", f"{stem} closing line")]


def item(stem: str, *, acts: dict | None = None, donor: str | None = "DONOR.json") -> dict:
    return {
        "item_id": f"{stem}_t02", "dialogue_id": f"{stem}.json", "turn_index": 2, "split": "test",
        "target_utterance": f"{stem} target", "direct_utterance": f"{stem} please book a train on monday",
        "indirect_utterance": f"{stem} monday would suit me", "turn_domains": ["train"],
        "active_domains": ["train"], "dialogue_domains": ["train"],
        "user_acts": acts if acts is not None else {"Train-Inform": [["Day", "monday"]]},
        "quality_labels": None,
        "mismatch": None if donor is None else {"donor_dialogue_id": donor, "start": 0, "length": 2},
        "mismatch_status": "ok" if donor else "unavailable",
    }


def corpus() -> tuple[list[dict], dict[str, list[Turn]]]:
    items = [item("AAA"), item("BBB", donor=None), item("CCC", acts={"general-thank": [["none", "none"]]})]
    dialogues = {f"{stem}.json": dialogue(stem) for stem in ("AAA", "BBB", "CCC", "DONOR")}
    return items, dialogues


def routed_row(example_id: str, condition: str, **fields) -> dict:
    row = {"example_id": example_id, "condition": condition, "prediction": "indirect", "category": "travel",
           "slots": {"train.day": "monday"}, "requested_slots": []}
    row.update(fields)
    return row


def runs(example_ids, conditions=wt.ALL_CONDITIONS, overrides=None):
    """Routed rows per router training condition, each tagged so tests can see which run was read."""
    overrides = overrides or {}
    routed = {}
    for train in ("none", "one", "full"):
        rows = [routed_row(e, c, **overrides.get((train, e, c), {})) for e in example_ids for c in conditions]
        for row in rows:
            row.setdefault("slots", {})
            row["tag"] = train
        routed[train] = wt.index_rows(rows, train)
    return routed


class SelectTests(unittest.TestCase):
    def setUp(self):
        items, _ = corpus()
        self.examples, _ = build_examples(items, "test", require_context=True)
        self.ids = {e.example_id for e in self.examples}

    def test_seeded_draw_is_repeatable_sorted_and_only_from_scored(self):
        scored = self.ids - {"AAA_t02:direct"}
        first = wt.select(self.examples, scored, 3, seed=7)
        again = wt.select(self.examples, scored, 3, seed=7)
        self.assertEqual([e.example_id for e in first], [e.example_id for e in again])
        self.assertEqual([e.example_id for e in first], sorted(e.example_id for e in first))
        self.assertNotIn("AAA_t02:direct", {e.example_id for e in first})

    def test_named_examples_keep_their_order(self):
        chosen = wt.select(self.examples, self.ids, 1, 0, wanted=["CCC_t02:direct", "AAA_t02:indirect"])
        self.assertEqual([e.example_id for e in chosen], ["CCC_t02:direct", "AAA_t02:indirect"])

    def test_unknown_named_example_is_an_error(self):
        with self.assertRaisesRegex(wt.DemoError, "ZZZ"):
            wt.select(self.examples, self.ids, 1, 0, wanted=["ZZZ_t02:direct"])

    def test_count_bounds(self):
        for count in (0, wt.MAX_EXAMPLES + 1, len(self.ids) + 1):
            with self.subTest(count=count), self.assertRaises(wt.DemoError):
                wt.select(self.examples, self.ids, count, 0)


class LoadTests(unittest.TestCase):
    def test_duplicate_rows_are_rejected(self):
        rows = [routed_row("AAA_t02:direct", "none")] * 2
        with self.assertRaisesRegex(wt.DemoError, "duplicate"):
            wt.index_rows(rows, "routed")

    def test_missing_file_is_named(self):
        with self.assertRaisesRegex(wt.DemoError, "missing input"):
            wt.read_jsonl(Path("/nonexistent/routed.jsonl"))

    def test_router_label_prefers_router_file_then_routed_row(self):
        routed = routed_row("AAA_t02:direct", "none", prediction="direct")
        self.assertEqual(wt.router_label({"prediction": "indirect", "probs": {"indirect": 0.7}}, routed),
                         ("indirect", 0.7))
        self.assertEqual(wt.router_label(None, routed), ("direct", None))
        with self.assertRaisesRegex(wt.DemoError, "no router prediction"):
            wt.router_label(None, {"example_id": "AAA_t02:direct", "condition": "none", "invalid": True})


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.items, self.dialogues = corpus()
        examples, _ = build_examples(self.items, "test", require_context=True)
        self.by_id = {e.example_id: e for e in examples}

    def walk(self, example_id, routed, router=None, conditions=wt.DEFAULT_CONDITIONS):
        [walk] = wt.build([self.by_id[example_id]], self.items, self.dialogues, routed, router or {}, conditions)
        return walk

    def test_matched_line_reads_each_condition_from_its_router(self):
        walk = self.walk("AAA_t02:indirect", runs(["AAA_t02:indirect"]))
        tags = {step.condition: step.interpretation["tag"] for step in walk.steps}
        self.assertEqual(tags, {"none": "none", "one": "one", "full": "full", "mismatched": "full"})

    def test_context_follows_the_condition(self):
        walk = self.walk("AAA_t02:indirect", runs(["AAA_t02:indirect"]))
        contexts = {step.condition: [t.text for t in step.context] for step in walk.steps}
        self.assertEqual(contexts["none"], [])
        self.assertEqual(contexts["one"], ["AAA asks what day"])
        self.assertEqual(contexts["full"], ["AAA opening line", "AAA asks what day"])
        self.assertEqual(contexts["mismatched"], ["DONOR opening line", "DONOR asks what day"])

    def test_condition_without_a_donor_is_skipped(self):
        walk = self.walk("BBB_t02:indirect", runs(["BBB_t02:indirect"]))
        self.assertEqual([step.condition for step in walk.steps], ["none", "one", "full"])

    def test_exact_reading_is_right_and_wrong_category_keeps_slot_credit(self):
        overrides = {("one", "AAA_t02:indirect", "one"): {"category": "booking"}}
        walk = self.walk("AAA_t02:indirect", runs(["AAA_t02:indirect"], overrides=overrides))
        steps = {step.condition: step for step in walk.steps}
        self.assertEqual(wt.verdict(steps["none"]), "right")
        self.assertEqual(wt.verdict(steps["one"]), "wrong")
        self.assertIn("category wrong, 1/1 gold slots", wt.verdict_detail(steps["one"]))

    def test_invalid_output_counts_as_wrong_and_router_file_supplies_the_route(self):
        key = ("AAA_t02:indirect", "none")
        routed = runs(["AAA_t02:indirect"])
        routed["none"][key] = {"example_id": key[0], "condition": "none", "invalid": True, "tag": "none"}
        router = {"none": {key: {"prediction": "indirect", "probs": {"indirect": 0.91}}}}
        step = self.walk("AAA_t02:indirect", routed, router).steps[0]
        self.assertEqual((step.router, step.confidence), ("indirect", 0.91))
        self.assertEqual(wt.verdict(step), "wrong")
        self.assertEqual(wt.model_reading(step.interpretation, step.router), "invalid output (counts as wrong)")

    def test_non_request_is_judged_on_stage_one_only(self):
        overrides = {(t, "CCC_t02:direct", c): {"prediction": "no_request", "category": None, "slots": {}}
                     for t in ("none", "one", "full") for c in wt.ALL_CONDITIONS}
        walk = self.walk("CCC_t02:direct", runs(["CCC_t02:direct"], overrides=overrides))
        self.assertEqual(walk.example.label, "no_request")
        self.assertTrue(all(step.end_to_end is None and step.stage1_correct for step in walk.steps))
        self.assertEqual(wt.verdict_detail(walk.steps[0]), "right (stage 1 only)")

    def test_missing_hybrid_row_is_an_error(self):
        routed = runs(["AAA_t02:indirect"], conditions=("none", "full"))
        with self.assertRaisesRegex(wt.DemoError, "under one"):
            self.walk("AAA_t02:indirect", routed)


class RenderTests(unittest.TestCase):
    def setUp(self):
        items, dialogues = corpus()
        items[0]["indirect_utterance"] = "<script>alert(1)</script> monday"
        examples, _ = build_examples(items, "test", require_context=True)
        example = next(e for e in examples if e.example_id == "AAA_t02:indirect")
        overrides = {("none", example.example_id, "none"): {"slots": {"train.day": "<img src=x onerror=1>"}}}
        self.walks = wt.build([example], items, dialogues, runs([example.example_id], overrides=overrides), {},
                              wt.DEFAULT_CONDITIONS)

    def test_html_escapes_corpus_and_model_text(self):
        page = wt.render_html(self.walks, wt.selection_note(5, 1))
        self.assertNotIn("<script>alert", page)
        self.assertNotIn("<img src=x", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("Local only", page)
        self.assertTrue(page.startswith("<!DOCTYPE html>"))

    def test_text_limits_context_turns_and_counts_the_rest(self):
        text = wt.render_text(self.walks, "note", max_turns=1)
        self.assertIn("... 1 earlier turn(s) not shown", text)
        self.assertIn("AAA asks what day", text)

    def test_selection_note_says_how_examples_were_chosen(self):
        self.assertIn("not chosen by outcome", wt.selection_note(5, 2))
        self.assertIn("--example-id", wt.selection_note(None, 2))


class MainTests(unittest.TestCase):
    def test_output_outside_ignored_folders_is_refused_before_reading(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = wt.main(["--html", "/tmp/walkthrough.html", "--items", "/nonexistent.jsonl"])
        self.assertEqual(code, 1)
        self.assertIn("git-ignored", stderr.getvalue())

    def test_end_to_end_from_files(self):
        items, dialogues = corpus()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "items.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items))
            (root / "dialogues.jsonl").write_text("".join(
                json.dumps({"dialogue_id": d, "turns": [{"speaker": t.speaker, "text": t.text} for t in turns]}) + "\n"
                for d, turns in dialogues.items()))
            ids = ["AAA_t02:direct", "AAA_t02:indirect", "BBB_t02:direct", "BBB_t02:indirect"]
            for train, rows in runs(ids).items():
                path = root / "s2" / "hybrid" / "test" / f"train-{train}" / "seed13" / "routed.jsonl"
                path.parent.mkdir(parents=True)
                path.write_text("".join(json.dumps(r) + "\n" for r in rows.values()))
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = wt.main(["--items", str(root / "items.jsonl"), "--dialogues", str(root / "dialogues.jsonl"),
                                "--stage1-root", str(root / "s1"), "--stage2-root", str(root / "s2"),
                                "--examples", "2", "--seed", "1"])
        self.assertEqual(code, 0)
        self.assertIn("drawn uniformly at random (seed 1)", stdout.getvalue())
        self.assertEqual(stdout.getvalue().count("\n[") + stdout.getvalue().startswith("["), 2)


if __name__ == "__main__":
    unittest.main()
