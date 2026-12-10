# Reproducing the paper, from a fresh clone to the PDF (FR-12)

_Written 2026-12-08. This is the one end-to-end path. The detailed runbooks it draws on stay the
reference for each step:
[WP-09 test grid](wp09_single_gpu_runbook.md), [Qwen lab runbook](llm_lab_runbook.md),
[freeze](freeze.md), [error audit](error_audit_runbook.md), [Stage 1](stage1_baselines.md),
[Stage 2 scoring](stage2_scoring.md) and [paper/README.md](../paper/README.md).
The data itself is described in the [datasheet](datasheet.md)._

**What this reproduces.** Every test number in the paper comes from the frozen record
(`data/manifests/freeze.json`, frozen 2026-11-09, two amendments). The dev work that chose the
recipes (the dev grids and the P1/P2 prompt selection) happened before the freeze, and its results
are pinned in the record. Reproducing the paper doesn't redo it. To audit it, see the runbooks.

## Overview

| Step | Where | GPU | Wall clock (recorded) |
|---|---|---|---|
| 1. Environment and data | lab or any Linux machine | no | ~45 min (Session 0, WP-09 runbook) |
| 2. Freeze verify | same | no | seconds |
| 3. Stage 2 test inputs | same | no | minutes |
| 4. TF-IDF + Qwen test run (main and transfer) | lab | **yes** | ~45 min, mostly model load (Session 1) |
| 5. DeBERTa-v3-large, 15 runs | lab | **yes** | 11.3 h (job 456, 2026-11-19) |
| 6. DeBERTa-v3-base, 15 runs | lab | **yes** | 2.3 h (job 468, 2026-11-22) |
| 7. Compose the hybrid, score Stage 2 and transfer | lab | no | minutes (job 467) |
| 8. Test analysis | lab or Mac | no | 4 min (job 469) |
| 9. Non-request rates, error audit | lab, then by hand | no | ~15 min + ~1 h of coding |
| 10. Paper tables, figure, PDF | Mac or any machine | no | minutes |

The wall clocks come from `specs/001-pragmatic-intent-study/roadmap.md` (WP-09 entries) and the
runbooks.

## 0. Lab notes (CBU RTX 5090s)

Read these before step 1 if you run on the lab:

- **Architectures differ.** The login server is aarch64 and the GPU machines are x86_64. Build
  every environment inside a job on a GPU machine, never on the login server.
- **Batch jobs lack `HOME` and `USER`.** Under `set -u` both are unset. Set them first in every
  Slurm script: `export HOME=/lab/home/<you>` and `export USER=$(id -un)`. `uv` isn't on the system
  PATH. Install it to `~/.local/bin` and add that to PATH in the script.
- **vLLM needs `VLLM_USE_FLASHINFER_SAMPLER=0`.** The GPU machines have no `nvcc`, and without it
  vLLM's warmup crashes after about 20 minutes on a cold cache.
- **Quota.** One GPU job at a time. Each job may have at most 8 CPUs, 1 GPU, **24G memory** and 2
  days. Above that, Slurm rejects it with `QOSMaxMemoryPerJob`. Qwen under vLLM runs fine at 24G.
- **Chaining.** Chain the GPU steps with `#SBATCH --dependency=afterok:<id>` and
  `--kill-on-invalid-dep=yes`, so one failure cancels the rest.
- **vLLM memory share.** vLLM takes 0.80 of the card. Never run it next to an encoder on the
  same GPU.
- **Disk.** `/lab/home` was 98% full on 2026-11-22. `CHECKPOINT_EVERY=0` turns encoder
  checkpoints off. It doesn't change results, but an interrupted run then restarts from step 0.

## 1. Environment and data

Python 3.12 (`pyproject.toml`: `>=3.12,<3.14`) and `uv`. The dependency groups:

| Group | For | Notes |
|---|---|---|
| (none) | data, freeze, scoring, analysis, paper tables | standard library only |
| `classical` | TF-IDF baselines | numpy, scikit-learn |
| `gpu` | DeBERTa encoders | includes `classical`; torch 2.11 (CUDA 12.8) |
| `llm` | Qwen under vLLM 0.32.0 | Linux only; conflicts with `gpu` and `classical`, so it gets its own environment |
| `figures` | Figure 1 | matplotlib |

```bash
set -euo pipefail
git clone --branch main https://github.com/sandythomas1/Pragmatic-Intent.git pi-test
cd pi-test
git log -1 --format='%H %s'
unset UV_PROJECT_ENVIRONMENT                     # Stage 1 uses the project .venv
uv sync --locked --group gpu
PY="uv run --locked --no-sync python -E -s"
$PY -m src.data.download_sources --only direct multiwoz indirect_requests
$PY -m src.data.build_direct_dataset > /dev/null
$PY -m src.llm.prompt_gen render --out outputs/llm/prompts/p2.txt   # pinned, git-ignored
```

The test grid ran at commit `37c71c0` and the test analysis at `60b7af6`. Any later checkout is
usable only if the freeze check in step 2 passes. It recomputes every pinned file, including the
code covered by amendment 2 (the Figure 1 legend).

## 2. Freeze verify

```bash
$PY -m src.data.freeze verify       # must print "verified"
git status --short                  # must print nothing
GPU=0 scripts/stage1_test_grid.sh lab-5090 --dry-run   # must end with "32 run(s) planned"
```

Stop if any of the three fails. If `data.items` or `data.dialogues` differ, the rebuild is not the
frozen data. **Do not amend.** Every test entry point below refuses to run without a verifying
freeze (`docs/freeze.md`).

## 3. Stage 2 test inputs (CPU)

The LLM steps run in a separate environment, inside a subshell, so `UV_PROJECT_ENVIRONMENT` never
leaks into the Stage 1 launcher. The launcher refuses to run while that variable is set.

```bash
(
  export UV_PROJECT_ENVIRONMENT=$HOME/.venvs/pi-llm
  PI="uv run --locked --no-sync python -E -s"
  uv sync --locked --group llm
  mkdir -p data/interim/stage2 outputs/verification
  $PI -m src.evaluation.stage2 inputs --split test --allow-test --mode routed \
    --out data/interim/stage2/test_routed_inputs.jsonl
  $PI -m src.evaluation.stage2 inputs --split test --allow-test --mode oracle \
    --out data/interim/stage2/test_oracle_inputs.jsonl
  $PI -m src.evaluation.transfer inputs --split test --allow-test \
    --out data/interim/stage2/indirect_requests_test_inputs.jsonl
  sha256sum data/interim/stage2/test_*_inputs.jsonl data/interim/stage2/indirect_requests_test_inputs.jsonl
)
```

The recorded checksums start with routed `dfd9d469…` (52,181 rows), oracle `f1c5c627…` (20,205)
and IndirectRequests `76959478…` (194). See the roadmap, WP-09 night 1.

## 4. TF-IDF and the Qwen test run (GPU)

```bash
GPU=0 SYSTEMS="tfidf-utterance tfidf-context" scripts/stage1_test_grid.sh lab-5090

(
  export UV_PROJECT_ENVIRONMENT=$HOME/.venvs/pi-llm TOKENIZERS_PARALLELISM=false
  export VLLM_USE_FLASHINFER_SAMPLER=0 CUDA_VISIBLE_DEVICES=0      # the same card as GPU=
  PI="uv run --locked --no-sync python -E -s"
  $PI -m src.llm.run run --recipe configs/llm/qwen2.5-7b-instruct.toml --split test --task main \
    2>&1 | tee -a outputs/verification/llm-test-main.log
  $PI -m src.llm.run run --recipe configs/llm/qwen2.5-7b-instruct.toml --split test --task transfer \
    2>&1 | tee -a outputs/verification/llm-test-transfer.log
)
```

- A test run always uses the recipe's selected prompt (P2) on every condition. `--conditions`,
  `--sample` and `--variant` are refused on test.
- Both runs are resumable from the response cache. Repeat the same command.
- Recorded: 51,148 main calls, 0 retries, 378 invalid; transfer 194/194, 0 invalid.
- Done when `outputs/stage2/qwen2.5-7b-instruct/test/provenance.main.json` and
  `provenance.transfer.json` exist.

## 5–6. DeBERTa test grid (GPU)

```bash
GPU=0 SYSTEMS="deberta-v3-large" scripts/stage1_test_grid.sh lab-5090   # 15 runs: 5 seeds × none/one/full
GPU=0 SYSTEMS="deberta-v3-base"  scripts/stage1_test_grid.sh lab-5090   # 15 runs
```

- Seeds are 13, 42, 2026, 314 and 2718 (`recipe.*.seeds` in the freeze record).
- `MAX_RUNS=N` caps one session. `touch outputs/stage1-test/STOP` ends a session after the current
  run. Rerunning the same command skips verified runs and resumes an interrupted encoder.
- Runs write to `outputs/stage1-test/` and add rows to `results/stage1-test.jsonl`. The full grid
  is 32 rows (2 TF-IDF, 15 large, 15 base).
- Recorded: DeBERTa-large train-full on `none` drops to 0.769 and 0.741 accuracy on seeds 13 and 42,
  against about 0.90 on the others. The paper reports it per seed. Expect the same.

## 7. Compose the hybrid and score (CPU)

Run this once all 15 large runs and the Qwen main run exist.

```bash
(
  export UV_PROJECT_ENVIRONMENT=$HOME/.venvs/pi-llm
  PI="uv run --locked --no-sync python -E -s"
  Q=outputs/stage2/qwen2.5-7b-instruct/test
  $PI -m src.llm.compose compose --split test \
    --router-root outputs/stage1-test/deberta-v3-large --interpreter $Q \
    2>&1 | tee outputs/verification/llm-test-compose.log
  $PI -m src.evaluation.stage2 score --split test --allow-test --predictions $Q/routed.jsonl \
    --oracle-predictions $Q/oracle.jsonl --out outputs/stage2/metrics/qwen2.5-7b-instruct.test.json
  $PI -m src.evaluation.transfer score --split test --allow-test --predictions $Q/transfer.jsonl \
    --model-family qwen --out outputs/stage2/metrics/qwen2.5-7b-instruct.transfer-test.json
  for c in none one full; do for s in 13 42 2026 314 2718; do
    H=outputs/stage2/hybrid/test/train-$c/seed$s
    $PI -m src.evaluation.stage2 score --split test --allow-test --predictions $H/routed.jsonl \
      --oracle-predictions $H/oracle.jsonl --out outputs/stage2/metrics/hybrid/train-$c.seed$s.test.json
  done; done
)
```

`compose` checks every router run and the Qwen run against the freeze before it writes anything.
Recorded: 782,715 composed rows, 5,604 invalid, and all 17 `score` calls exited 0.

## 8. Test analysis (CPU, standard library)

```bash
$PY -m src.analysis run --split test --inputs configs/analysis/inputs-test.toml --allow-test
```

- It writes the aggregate tables to `results/analysis/test/` (committed) and `report.json` to
  `outputs/analysis/test/` (private: it is the error audit's input).
- Recorded: exited 0 in 4 minutes. Every gate passed: 6 systems, 48 runs, 0 not run, 0 sparse or
  unstable statistics.
- Expected headline: the primary H2 contrast (hybrid, matched) is −0.005 [−0.027, 0.018], p 0.686,
  so the interval includes 0.

## 9. Non-request rates and the error audit

```bash
$PY -m src.paper.nonrequest_rates --split test --out results/analysis/test   # reads outputs/stage2/metrics
$PY -m src.analysis error-audit sample --on "$(date +%F)" --inspector A1 \
    --inputs configs/analysis/inputs-test.toml
# code the 60 rows of data/interim/error_audit/error_audit_sheet.csv (see the runbook), then:
$PY -m src.analysis error-audit export      # writes results/error_audit/codes.csv
$PY -m src.analysis error-audit report      # writes results/error_audit/summary.{json,md}
```

- `sample` draws 60 hybrid errors under `full`, 15 per level, with seed `20261020`. It registers
  their dialogues as `post_scoring`.
- **Re-coding gives new codes.** The committed audit was coded by an LLM, not by the author (paper,
  Section 7 and Ethics). The draw is deterministic; the codes are a judgment. To reproduce the
  paper's Table 7 exactly, keep the committed `results/error_audit/`. Rerun this step only to
  audit it.
- The sheet holds test text. Keep it in the git-ignored `data/interim/error_audit/`.

## 10. Paper tables, figure and PDF

```bash
python -m src.paper.paper_tables --tables results/analysis/test --audit results/error_audit --out paper/generated
uv run --group figures python -m src.analysis.figures --data results/analysis/test/figure_data.csv \
  --out paper/figures/context_by_level
```

Each generated fragment records its command, the SHA-256 of every input and the analysis config
hash in its header. A missing or duplicated input row fails by name, and nothing is written.

Build the PDF from `paper/`:

| Machine | Command |
|---|---|
| Mac | `tectonic -X compile main.tex` (MacTeX's `pdflatex` lacks `environ.sty`) |
| Elsewhere | `pdflatex main.tex && bibtex main && pdflatex main.tex && pdflatex main.tex`, or `latexmk -pdf main.tex` with Perl |

## Verify the results package

The predictions, run provenance and metrics behind the paper are in a private archive outside git.
Its manifest, with a SHA-256 per file, is committed. Check an archive against it:

```bash
python -m src.paper.package verify --package <tar.gz> --manifest results/package/MANIFEST.json
```

## What never goes in git or a chat

- `predictions.jsonl`, the Stage 2 streams, the response cache and `report.json`. They hold test
  example IDs, model-emitted values or corpus text.
- The error-audit sheet.
- Anything under `data/raw/` or `data/interim/`. DIRECT has no license (`docs/data_sources.md`).

Logs, `metrics.json`, `results/stage1-test.jsonl`, checksums and the `results/analysis/` tables
hold aggregates and hashes only. Those are safe to share.
