# Paper (FR-12)

NeurIPS 2026 style (`neurips_2026.sty`, `preprint` option) draft of the study. Every number in
the results comes from a generated fragment, not hand-typed text, so a rerun of the analysis
flows into the paper without edits.

| Path | What it is | Edit by hand? |
|---|---|---|
| `main.tex` | The paper | Yes |
| `references.bib` | Bibliography, completed from the publisher records on 2026-11-30 | Yes |
| `generated/*.tex` | Tables and `\newcommand` number macros, each with a provenance header | No — regenerate |
| `figures/context_by_level.{pdf,svg}` | Figure 1 | No — regenerate |
| `neurips_2026.sty` | Official style file, unmodified | No |

Hand-typed data-description counts (test size, exclusions, rule agreement, truncation) cite their
source in a footnote or inline: `outputs/analysis/test/report.json` (private; in the results
package) and `data/manifests/split_audit_test_summary.json`.

## Rebuild

Run from the repository root.

1. **Tables and macros** (stdlib only):

   ```
   python -m src.paper.paper_tables --tables results/analysis/test --audit results/error_audit --out paper/generated
   ```

   A missing or duplicated input row fails by name, with no partial output. Section 7 has two
   sources that arrive after the test analysis. Until each one exists, its numbers print as red
   `TODO`s:
   - `results/analysis/test/nonrequest_rates.csv` (over-inference). Make it with
     `python -m src.paper.nonrequest_rates --split test --out results/analysis/test`, run
     where the Stage 2 score files are.
   - `results/error_audit/summary.json`, from `error-audit report`.

   Both steps are in [`docs/error_audit_runbook.md`](../docs/error_audit_runbook.md).

2. **Figure** (needs the `figures` uv group for matplotlib):

   ```
   uv run --group figures python -m src.analysis.figures --data results/analysis/test/figure_data.csv --out paper/figures/context_by_level
   ```

3. **PDF.** On MiKTeX `latexmk` needs Perl, which is not installed here, so run the four steps
   yourself from `paper/`:

   ```
   pdflatex main.tex
   bibtex main
   pdflatex main.tex
   pdflatex main.tex
   ```

   With Perl installed, `latexmk -pdf main.tex` does the same thing. Build artefacts, including
   `main.pdf`, are ignored by git.

## Status (2026-12-08)

- Section 7 is filled from the error audit (coded by an LLM; the paper says so) and the tables are
  regenerated. No `\todo` remains in `main.tex`.
- The FR-12 package around the paper: [datasheet](../docs/datasheet.md),
  [reproduction guide](../docs/reproduction.md), [results package](../docs/results_package.md)
  (private archive, committed manifest) and the walkthrough demo (`python -m src.demo`).
- On the Mac, build the PDF with `tectonic -X compile main.tex` (MacTeX's `pdflatex` lacks `environ.sty`).
- The paper code lives in `src/paper/`, outside the freeze (which pins `src/analysis/*.py`), so it
  can change without an amendment. Any edit under `src/analysis/` after the freeze needs a dated
  `freeze amend`. Amendment 2 (2026-12-02) records the Figure 1 legend fix in `figures.py`.
- The `preprint` option prints the author block. For an anonymous submission, drop the option.
