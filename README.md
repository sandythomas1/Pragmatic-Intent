# Pragmatic Intent

**Pragmatic Intent Detection for AI Assistants: An Empirical Study of Conversational Context and Linguistic Ambiguity**

The project tests whether earlier dialogue helps models understand *indirect* requests ("We're
bringing the dog" meaning "find a pet-friendly hotel") more than direct ones. It scores TF-IDF,
DeBERTa-v3, Qwen2.5-7B-Instruct and a routed hybrid on MultiWOZ turns rewritten by DIRECT, with no
context, one turn, the full history, or another dialogue's history. The preregistered test found no
growth in the context benefit with indirectness. Models do use the true context, though, and the
bottleneck is interpreting a request rather than detecting it. The paper is
[`paper/main.pdf`](paper/main.pdf).

## Quick start

Python 3.12, from the repository root.

```bash
# 1. Tests (standard library only)
python -m unittest discover -s tests -t .

# 2. Data: not included (DIRECT has no redistribution license). Download and join it as described in
#    docs/data_sources.md; the sources are DIRECT (github.com/junya-takayama/DIRECT) and
#    MultiWOZ 2.1 (github.com/budzianowski/multiwoz).

# 3. Interactive demo (needs the saved test predictions under outputs/, from the private results
#    package, and Ollama serving qwen2.5:7b-instruct for the live tab)
python -m venv .venv-demo && .venv-demo/bin/pip install "gradio>=5,<6"
python -m src.llm.prompt_gen render                       # frozen P2 prompt -> outputs/llm/prompts/
OLLAMA_URL=http://localhost:11434 .venv-demo/bin/python -m src.demo.app
```

The demo opens at <http://127.0.0.1:7860> with two tabs. **Test set, side by side** draws real
test examples and shows the hybrid, Qwen alone and TF-IDF under each context condition against gold.
**Try your own** runs Qwen live with the study's frozen prompt and JSON schema on new text, without
and with context. Model weights are not included: Qwen2.5-7B-Instruct is
[on Hugging Face](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct) (`ollama pull qwen2.5:7b-instruct`
for the demo), and the DeBERTa-v3 routers are retrained by the [reproduction guide](docs/reproduction.md),
which goes from a fresh clone to the PDF.

## Research question

> How do conversational context and linguistic ambiguity interact when machine learning and language models infer a user's underlying intent?

The original question remains. The study compares detection of implied requests and recovery of
their intended meaning. Context is varied within an item; request indirectness is annotated by
wording, while ambiguity is measured separately.

## Current plan

The [research plan](docs/research_plan.md) follows the original proposal and targets one deliverable:
a **December 2026 class paper (a computer-science paper) and model results**, conducted through the
Machine & Deep Learning course (re-scoped 2026-10-12).

- Use human-authored MultiWOZ assistant dialogue, with its actual preceding context, for the main experiment.
- Exclude newly generated inputs and invented request ladders from the main benchmark.
- Compare utterance-only, one-turn, full and mismatched context; measure missed requests and
  unsupported intent inference.
- Report the published IndirectRequests set as a separate transfer test, and screened literary
  exchanges (fables, parables) as an optional, separate add-on.
- Prioritize TF-IDF, one encoder, one LLM and a small two-stage hybrid within the class schedule.

See the [collection protocol](docs/source_collection_plan.md), [draft analysis plan](docs/analysis_plan.md)
and [revision report and next steps](docs/research_revision_2026-10-09.md).
The [related-work evidence map and draft](docs/related_work.md) records the 2026-10-23 literature
search, closest comparisons and limits on novelty claims.
Read the consolidated [master specification](specs/001-pragmatic-intent-study/spec.md) or open the
[interactive research guide](specs/001-pragmatic-intent-study/spec-guide.html). The guide works offline
and embeds the version 1.0 draft (it predates the 2026-10-12 re-scope); its controls do not launch
experiments or change research files.

The [original proposal](<docs/Pragmatic_Intent_Detection_Proposal_Plain .pdf>) is preserved.
The [synthetic plan](docs/synthetic_data_plan.md) is historical and inactive.

## December deliverables (FR-12)

The test grid, the test analysis and the error audit are done, and the paper is in
[`paper/`](paper/README.md). The primary H2 contrast's interval includes 0. Around the paper:

- [Datasheet](docs/datasheet.md): sources, labels, splits, context conditions, exclusions, licensing
  and reconstruction.
- [Reproduction guide](docs/reproduction.md): from a fresh clone to the PDF.
- [Results package](docs/results_package.md): a private archive of every prediction, run record and
  analysis output; its manifest is [committed](results/package/MANIFEST.json) and
  `python -m src.paper.package verify` checks a copy.
- Demo: `python -m src.demo` walks seeded test examples through the router and interpreter under
  each context condition (`--html` for a page). It reads saved predictions, so it needs no GPU.
  `python -m src.demo.app` is the interactive version, with a live Qwen tab (see Quick start).
- [Final presentation slides](docs/presentation/Pragmatic_Intent_Final.pptx) for the CSCI 4220 final
  project, with speaker notes.
- Demo video: [`scripts/demo_video/`](scripts/demo_video/) records the interactive app (a random test
  draw, then made-up inputs on the live tab) and builds the MP4 with title and end cards; each
  script's header lists what it needs.

The status notes below are historical, from before the freeze.

## Implementation status

The existing DIRECT + MultiWOZ join, annotation tools, calibration rounds 1-3, weak-supervision
Stage 1 trainers, evaluation harness and rewrite fact-drift audit remain available. Round 2
was adjudicated on 2026-10-17. Literary editions (Aesop, King James Bible) are now pinned and have
screening tooling: families, exhaustive candidate proposals and a validated text-free
inclusion/exclusion log ([spec 002](specs/002-literary-sources/spec.md),
[usage](docs/source_collection_plan.md#screening-tooling)). No literary pilot has been screened yet.
Option A (spec 001 v1.3) uses fixed wording rules and MultiWOZ act categories; the historical
spec 003 form/context/reveal pilot is not run. The shared context renderer and committed test
manifest are built ([spec 004](specs/004-context-conditions/spec.md)). Stage 2 act/slot recovery,
separate oracle/routed scoring and the IndirectRequests transfer adapter are now available
([usage](docs/stage2_scoring.md), [spec 005](specs/005-scoring/spec.md)). `auto-v2` is frozen and
provisional pending its fresh L3 spot check; `auto-v1` remains the default. The 15-run
[DeBERTa-v3-base dev grid](docs/wsl_development_2026-10-23.md#grid-complete) is complete;
reported test runs await the freeze. The [lab readiness handoff](docs/lab_readiness_2026-10-25.md)
prepares DeBERTa-large dev runs and records the RoBERTa token-budget issue. Execution is tracked in the
[roadmap](specs/001-pragmatic-intent-study/roadmap.md).
The [DeBERTa-large lab runbook](docs/deberta_large_lab_runbook.md) gives the private
transfer package, checksum verification, lab preflight, smoke tests and resumable dev grid.

The [Stage 1 baseline guide](docs/stage1_baselines.md) covers pinned environments and weak-label
dev experiments on the RTX 5060 (WSL2) or lab RTX 4090. DIRECT variant labels are not human L0-L3
gold. See the [round 2 review](docs/round2_review.md) and [evaluation guide](src/evaluation/README.md).

## Repository layout

~~~text
docs/       research plan, source collection, analysis draft, rubric and revision report
configs/    reproducible Stage 1 model configurations
scripts/    GPU experiment grids
src/        data pipeline, annotation tools, Stage 1 trainers and evaluation
data/       committed ID/label annotations; raw/interim source text stays local
results/    reproducible run logs when experiments are performed
~~~

Data commands and source terms are in [data_sources.md](docs/data_sources.md).
Run the standard-library tests with Python 3.12 from the repository root. They pass in WSL/Linux
and on native Windows (the TOML-fixture path issue was fixed on 2026-10-10):

~~~bash
python -m unittest discover -s tests -t .
~~~

## License

Code is released under the [MIT License](LICENSE). Third-party texts retain their own terms.
Benchmark release will use permitted source text or annotations/source references with
reconstruction instructions.

## Author

Sandy Thomas. Machine & Deep Learning course project, Fall 2026.
