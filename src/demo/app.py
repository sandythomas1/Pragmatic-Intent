"""Interactive demo for the final presentation: ``python -m src.demo.app`` (needs ``gradio``).

Two tabs:

* **Test set, side by side**: real test examples and the real saved predictions. Pick or draw an
  example and see, under each context condition, what the DeBERTa router, the hybrid, Qwen alone
  and TF-IDF did, each against gold. Draws are uniform within the filter, never by outcome.
* **Try your own**: Qwen2.5-7B-Instruct with the frozen prompt and schema on text typed live
  (``src.demo.live``), run once without and once with the context so the effect of context shows.

Local only: the replay tab shows DIRECT and MultiWOZ text, so the server binds to 127.0.0.1 and
nothing is written to disk.
"""

from __future__ import annotations

import html
import random
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import gradio as gr

from src.data.direct_dataset import Turn, load_dialogues, load_items
from src.demo import walkthrough as wt
from src.demo.live import Interpreter, LiveError, Reading, load_interpreter
from src.evaluation import interpretation as ip
from src.llm.schema import MainAnswer
from src.stage1.data import build_examples

QWEN_ROUTED = Path("outputs/stage2/qwen2.5-7b-instruct/test/routed.jsonl")
TFIDF_PREDICTIONS = Path("outputs/stage1-test/tfidf-context/train-full/seed13/predictions.jsonl")
ANY = "any"
LEVELS = (ANY, "L0", "L1", "L2", "L3")
PARAPHRASES = (ANY, "direct", "indirect")
MARKS = {"right": "✅ right", "partly right": "🟡 partly right", "wrong": "❌ wrong"}

# Made up for the demo, not taken from any dataset.
PRESETS: dict[str, tuple[str, str]] = {
    "Indirect: running late for a meeting": (
        "System: There are trains at 9:15, 11:15 and 13:15 to London on Friday.",
        "My meeting starts at noon, so that middle one is cutting it far too fine."),
    "Indirect: a family with a dog": (
        "User: We need somewhere to stay in the north for two nights.\n"
        "System: I have four guesthouses there. Any other preferences?",
        "We're bringing our golden retriever, and the kids will want to park the car right outside."),
    "Direct: book a table": (
        "System: Golden Curry has a table available. Shall I book it?",
        "Yes please, book it for 4 people at 7pm on Saturday."),
    "Context-dependent: 'that one'": (
        "System: Pizza Hut City Centre is cheap and Midsummer House is expensive. Both are in the centre.",
        "Let's go with the pricier one. What's the phone number?"),
    "Not a request: thanks": (
        "System: Your taxi is booked, a red Toyota. The driver will text you on arrival.",
        "Great, that's everything. Thanks so much!"),
    "Edge case: sarcasm": (
        "System: The only hotel left in the centre is 400 pounds a night.",
        "Oh perfect, exactly what a student budget dreams of."),
}


@dataclass(frozen=True)
class Replay:
    """Everything the replay tab reads, loaded once at start-up."""

    examples: Mapping[str, Any]  # example_id -> Stage1Example, scored test examples only
    items: Sequence[Any]
    dialogues: Mapping[str, list[Turn]]
    routed: Mapping[str, Mapping[wt.Key, Mapping[str, Any]]]
    router: Mapping[str, Mapping[wt.Key, Mapping[str, Any]]]
    qwen: Mapping[wt.Key, Mapping[str, Any]]
    tfidf: Mapping[wt.Key, Mapping[str, Any]]
    levels: Mapping[str, str]


def load_replay() -> Replay:
    items = load_items(Path("data/interim/direct/items.jsonl"))
    examples, _ = build_examples(items, wt.SPLIT, require_context=True)
    routed, router = wt.load_runs(Path("outputs/stage1-test"), Path("outputs/stage2"), 13)
    scored = {example_id for example_id, _ in routed["full"]}
    by_id = {example.example_id: example for example in examples if example.example_id in scored}
    levels = wt.rule_slices(list(by_id.values()), items)["rule_level"]
    return Replay(by_id, items, load_dialogues(Path("data/interim/direct/dialogues.jsonl")), routed, router,
                  wt.index_rows(wt.read_jsonl(QWEN_ROUTED), "qwen"),
                  wt.index_rows(wt.read_jsonl(TFIDF_PREDICTIONS), "tfidf"), levels)


def matching(replay: Replay, level: str, paraphrase: str) -> list[str]:
    return sorted(example_id for example_id, example in replay.examples.items()
                  if (level == ANY or replay.levels.get(example_id) == level)
                  and (paraphrase == ANY or example.variant == paraphrase))


def _verdict(gold: ip.Reference, label: str, gold_label: str, row: Mapping[str, Any]) -> str:
    if gold_label == "no_request" or gold.exclusion is not None:
        return "right" if label == gold_label else "wrong"
    outcome = ip.outcome(gold, wt._as_scored(row))
    return "right" if outcome["exact"] else "partly right" if outcome["category"] else "wrong"


def _cell(route: str, reading: str, mark: str, extra: str = "") -> str:
    esc = html.escape
    return (f"<td><b>{esc(route)}</b>{esc(extra)}<br>{esc(reading)}"
            f"<br><span class='mark'>{esc(MARKS[mark])}</span></td>")


def replay_html(replay: Replay, example_id: str) -> str:
    """The chosen example under every context condition, with each system side by side."""
    esc = html.escape
    if example_id not in replay.examples:
        return "<p>Pick an example.</p>"
    example = replay.examples[example_id]
    [walk] = wt.build([example], replay.items, replay.dialogues, replay.routed, replay.router,
                      wt.DEFAULT_CONDITIONS)
    rows = []
    for step in walk.steps:
        key = (example_id, step.condition)
        context = "\n".join(f"{t.speaker.capitalize()}: {t.text}" for t in step.context[-4:]) or "(no context)"
        hidden = len(step.context) - min(len(step.context), 4) + step.dropped
        context = (f"… {hidden} earlier turn(s)\n" if hidden else "") + context
        hybrid = _cell(step.router, wt.model_reading(step.interpretation, step.router), wt.verdict(step),
                       wt._confidence(step))
        qwen_row = replay.qwen.get(key)
        qwen = (_cell(qwen_row["prediction"], wt.model_reading(qwen_row, qwen_row["prediction"]),
                      _verdict(walk.gold, qwen_row["prediction"], example.label, qwen_row))
                if qwen_row else "<td>—</td>")
        tfidf_row = replay.tfidf.get(key)
        tfidf = (f"<td><b>{esc(tfidf_row['prediction'])}</b><br><span class='mark'>"
                 f"{MARKS['right' if tfidf_row['prediction'] == example.label else 'wrong']}</span></td>"
                 if tfidf_row else "<td>—</td>")
        rows.append(f"<tr><th>{esc(step.condition)}<br><small>{esc(wt.CONDITION_NOTES[step.condition])}</small></th>"
                    f"<td><pre class='ctx'>{esc(context)}</pre></td>{hybrid}{qwen}{tfidf}</tr>")
    return (f"<div class='utt'>“{esc(example.text)}”</div>"
            f"<p>Written as <b>{esc(example.variant)}</b> · rule level <b>{esc(walk.rule_level)}</b> · "
            f"gold route <b>{esc(example.label)}</b> · gold reading <b>{esc(wt.gold_reading(walk.gold))}</b></p>"
            "<table class='replay'><thead><tr><th>Context condition</th><th>What the model saw (last turns)</th>"
            "<th>Hybrid<br><small>DeBERTa router → Qwen</small></th><th>Qwen alone</th>"
            "<th>TF-IDF router<br><small>baseline</small></th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table>")


def reading_html(title: str, reading: Reading, seconds: float) -> str:
    esc = html.escape
    answer = reading.answer
    if isinstance(answer, MainAnswer):
        slots = [f"{slot} = {value}" for slot, value in answer.slots] + [f"{slot} = ?" for slot in answer.requested_slots]
        body = (f"<p class='route'>Route: <b>{esc(answer.route)}</b></p><p>Category: <b>{esc(answer.category)}</b></p>"
                f"<p>Slots:</p><ul>{''.join(f'<li><code>{esc(s)}</code></li>' for s in slots) or '<li>(none)</li>'}</ul>")
    else:
        body = f"<p>❌ Invalid answer ({esc(answer.reason)}); the study counts this as wrong.</p>"
    dropped = f" · {reading.dropped} oldest line(s) cut by the 350-word budget" if reading.dropped else ""
    return (f"<div class='card'><h3>{esc(title)}</h3>{body}<p><small>{seconds:.1f}s{dropped}</small></p>"
            f"<details><summary>Raw model output</summary><pre class='ctx'>{esc(reading.raw)}</pre></details></div>")


CSS = """
.utt{font-size:1.5rem;font-weight:700;margin:.5rem 0}
table.replay{border-collapse:collapse;width:100%}
table.replay th,table.replay td{border:1px solid var(--border-color-primary);padding:.45rem;vertical-align:top;text-align:left}
.ctx{white-space:pre-wrap;font-size:.8rem;margin:0;max-width:26rem}
.mark{font-weight:600}.card{border:1px solid var(--border-color-primary);border-radius:8px;padding:.75rem 1rem}
.route{font-size:1.2rem}
"""

INTRO = """# Does context help an assistant understand indirect requests?
A user tells a booking assistant something. **Stage 1** decides if it is a *direct* request, an *indirect*
one, or *no request*. **Stage 2** reads what is wanted: a category and slot values. We compare what models
do with **no context**, **the previous turn**, the **full history**, and a **mismatched** history from another dialogue."""

LIVE_NOTE = """Runs **Qwen2.5-7B-Instruct** live with the study's frozen prompt and JSON schema, temperature 0.
Differences from the paper: a 4-bit quantized build served by Ollama (the paper used bf16 on vLLM), and Qwen
routes on its own here (the paper's hybrid uses a DeBERTa router). Inputs are made up, not from the test set."""


def build_app(replay: Replay, interpreter: Interpreter | None, interpreter_error: str = "") -> gr.Blocks:
    with gr.Blocks(title="Pragmatic intent demo", css=CSS) as app:
        gr.Markdown(INTRO)
        with gr.Tab("Test set, side by side"):
            gr.Markdown("Real held-out test examples and the models' real saved predictions (seed 13). "
                        "**Draw** picks uniformly at random within the filter, never by outcome.")
            with gr.Row():
                level = gr.Dropdown(LEVELS, value=ANY, label="Rule-based indirectness level")
                paraphrase = gr.Dropdown(PARAPHRASES, value=ANY, label="Written as")
                draw = gr.Button("🎲 Draw an example", variant="primary")
            choices = matching(replay, ANY, ANY)
            picked = gr.Dropdown(choices, value=None, label=f"Or pick one ({len(choices)} examples)")
            table = gr.HTML()

            def refilter(level_value: str, paraphrase_value: str) -> Any:
                ids = matching(replay, level_value, paraphrase_value)
                return gr.update(choices=ids, value=None, label=f"Or pick one ({len(ids)} examples)")

            def draw_one(level_value: str, paraphrase_value: str) -> Any:
                ids = matching(replay, level_value, paraphrase_value)
                return gr.update(value=random.SystemRandom().choice(ids)) if ids else gr.update(value=None)

            level.change(refilter, [level, paraphrase], picked)
            paraphrase.change(refilter, [level, paraphrase], picked)
            draw.click(draw_one, [level, paraphrase], picked)
            picked.change(lambda example_id: replay_html(replay, example_id) if example_id else "", picked, table)

        with gr.Tab("Try your own"):
            gr.Markdown(LIVE_NOTE)
            if interpreter is None:
                gr.Markdown(f"**Live model unavailable:** {interpreter_error}")
            preset = gr.Dropdown(list(PRESETS), value=None, label="Start from a made-up scenario (or type your own)")
            context = gr.Textbox(lines=4, label="Earlier turns (one per line, starting 'User:' or 'System:')")
            target = gr.Textbox(lines=2, label="What the user says now")
            go = gr.Button("Interpret, without and with context", variant="primary", interactive=interpreter is not None)
            with gr.Row():
                without_box, with_box = gr.HTML(), gr.HTML()

            preset.change(lambda name: PRESETS.get(name, ("", "")), preset, [context, target])

            def interpret(context_text: str, target_text: str) -> tuple[str, str]:
                if interpreter is None:
                    raise gr.Error(interpreter_error)
                try:
                    start = time.perf_counter()
                    bare = interpreter.read(target_text, "")
                    middle = time.perf_counter()
                    full = interpreter.read(target_text, context_text)
                    end = time.perf_counter()
                except LiveError as error:
                    raise gr.Error(str(error)) from None
                return (reading_html("Utterance only (no context)", bare, middle - start),
                        reading_html("With the earlier turns", full, end - middle))

            go.click(interpret, [context, target], [without_box, with_box])
    return app


def main() -> None:
    replay = load_replay()
    try:
        interpreter, error = load_interpreter(), ""
    except LiveError as problem:
        interpreter, error = None, str(problem)
    build_app(replay, interpreter, error).launch(server_name="127.0.0.1", inbrowser=True)


if __name__ == "__main__":
    main()
