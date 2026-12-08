# Results package (FR-12)

_Built 2026-12-08. This file is also the package's own `README.md`._

The results package is one archive, `pragmatic-intent-results.tar.gz`, holding everything behind the
paper's numbers. It is **private**: the predictions, the analysis report, the error-audit sheet and
the demo hold DIRECT and MultiWOZ text or test example IDs, and DIRECT has no license that permits
redistribution ([data sources](data_sources.md)). Only its manifest is in git:
[`results/package/MANIFEST.json`](../results/package/MANIFEST.json), with each file's path, size and
SHA-256 and the commit it was built from. It holds no text from the data.

## Contents (under `pragmatic-intent-results/`)

| Path | What it is | Source |
|---|---|---|
| `README.md` | This file | `docs/results_package.md` |
| `MANIFEST.json` | Path, size and SHA-256 of every other file; repo commit; evidence-archive hashes | written by the build |
| `paper/main.pdf` | The paper | `tectonic -X compile main.tex` at the manifest's commit |
| `paper/main.tex`, `paper/references.bib`, `paper/generated/`, `paper/figures/` | Paper source, generated tables and Figure 1 | repo |
| `docs/datasheet.md` | The data: sources, labels, splits, contexts, exclusions, licensing, reconstruction | repo |
| `docs/reproduction.md` | Fresh clone to PDF, step by step | repo |
| `configs/` | Stage 1, LLM and analysis configs, prompts | repo |
| `data/manifests/` | Freeze record, split audit, context manifests | repo |
| `results/analysis/test/` | Every aggregate test table (H1–H5, Holm, figure data, transfer) | repo |
| `results/error_audit/` | Error-audit codes and counts | repo |
| `results/stage1-test.jsonl` | The 32 Stage 1 test run rows | repo |
| `runs/wp09-test-evidence/` | TF-IDF, DeBERTa-v3-large, Qwen and hybrid test outputs: predictions, metrics, resolved configs, logs, provenance | evidence archive (WP-09 nights 1–2, commit `37c71c0`) |
| `runs/wp09-test-evidence-base/` | DeBERTa-v3-base test outputs | evidence archive (job 468) |
| `runs/wp09-test-analysis/` | The test analysis, including the private `report.json` | evidence archive (job 469) |
| `evidence/wp09/`, `evidence/wp10/` | The 32-row run log, archive commits, the error-audit sample and coded sheet | evidence folder |
| `demo/walkthrough.{txt,html}` | The two-stage walkthrough (below) | `python -m src.demo` |

Every evidence archive is checked against its `.sha256` sidecar before it is unpacked. The manifest's
`sources` list records those hashes.

## Verify a copy

```bash
python -m src.paper.package verify --package pragmatic-intent-results.tar.gz \
    --manifest results/package/MANIFEST.json
```

It prints `OK` or lists every changed, missing or extra file. The archive is deterministic, so a
rebuild from the same inputs gives the same bytes. Its own SHA-256 is in the `.sha256` file next to it.

## Rebuild it

From a clean checkout of the manifest's commit, with the paper built and the demo written:

```bash
python -m src.demo --examples 6 --text outputs/demo/walkthrough.txt --html outputs/demo/walkthrough.html
python -m src.paper.package build --evidence ~/pragmatic-intent-evidence --pdf paper/main.pdf \
    --demo outputs/demo --out ~/pragmatic-intent-evidence/package/pragmatic-intent-results.tar.gz \
    --manifest results/package/MANIFEST.json
```

The build refuses uncommitted repository inputs, a checksum mismatch, links or paths that escape the
archive, and any package path that looks like a dialogue ID.

## The demo

`python -m src.demo` walks a few test examples through the hybrid, one context condition at a time.
For each condition it shows the context, the router's decision (DeBERTa-v3-large, with its
probability) and the interpreter's reading (Qwen2.5-7B-Instruct), each against the gold labels. It
reads the saved predictions, so it needs no GPU and runs in a few seconds. The examples are a seeded
uniform draw (`--seed`), not picked by outcome; `--example-id` shows named ones. `--html` writes a
self-contained page. Both outputs must stay under the git-ignored `outputs/` folder.

## Sharing

Share the archive only with people the course allows to see DIRECT test data (the course professor).
Never post it, attach it to a public issue or upload it to a public host.
