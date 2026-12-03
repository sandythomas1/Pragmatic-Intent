# Error audit and over-inference rates (paper Section 7)

_Written 2026-12-02. This is the last human step before the paper is complete. About 1.5 hours:
15 minutes at the lab and about 1 hour of coding._

Spec 007 FR23–FR26 fixed the audit design before scoring: 60 request-interpretation errors of the
routed hybrid under `full` on test, 15 per level L0–L3, a seeded uniform draw (seed `20261020`),
one code per error and an optional questionable-reference flag. The tooling has existed since
2026-10-21 (`src/analysis/error_audit.py`). This runbook only says where to run it and how to code.

**Privacy.** The sheet holds test dialogue text. It stays in git-ignored
`data/interim/error_audit/`, on the lab or your Mac. Never paste a row, an example ID or a
dialogue ID into a chat with Claude or Codex: an ID shown to an assistant counts as one more
inspected dialogue (spec 006). Counts, paths and command output are fine. `export` writes a
text-free codes file, and only that file and the counts are committed.

## Step 1: at the lab (about 15 minutes, CPU only)

Use the `pi-test` clone on `cbu-5090-left`. It already has the test predictions, the Stage 2
score files and `outputs/analysis/test/report.json` from job 469. Check out the paper branch,
which has the new rates command (`src/paper/`, outside the freeze). The analysis code verifies
against the freeze record there: amendment 2 records the only change, the Figure 1 legend in
`figures.py`.

```bash
set -euo pipefail
cd ~/pi-test
git status --short                         # must print nothing
git fetch origin && git checkout paper/draft-v1 && git pull --ff-only
PY="uv run --locked --no-sync python -E -s"
$PY -m src.data.freeze verify              # must print "verified" (content after amendment 2)

# 1a. Over-inference: non-request false-positive rates (counts only, safe to show anyone)
$PY -m src.paper.nonrequest_rates --split test --out results/analysis/test
cat results/analysis/test/nonrequest_rates.md          # fine to paste to Claude

# 1b. Draw and register the 60 errors (prints counts and a path, never IDs)
$PY -m src.analysis error-audit sample --on "$(date +%F)" --inspector A1 \
    --inputs configs/analysis/inputs-test.toml
```

`sample` refuses to run, and changes nothing, unless the record is frozen, the analysis config is
the frozen one, `report.json` is a `frozen_test` report under that config, and the split audit is
current. If it refuses, send me the one-line error (it names a code, not an ID).

Expected output: `error audit sample: N errors; drawn L0 15/15, L1 15/15, L2 15/15, L3 x/15;
shortfall …; 60 registry rows added (post_scoring)`. A shortfall is allowed only for a level with
fewer than 15 errors.

Copy the sheet to your Mac to code it, if that's easier:

```bash
# on the Mac
scp cbu-5090-left:pi-test/data/interim/error_audit/error_audit_sheet.csv ~/Desktop/
```

## Step 2: code the 60 rows (about 1 hour)

Open `error_audit_sheet.csv` in a spreadsheet. Fill only two columns. The others are locked and
hashed, and `export` rejects the sheet if any of them changed.

- `code`: exactly one of the seven codes below.
- `gold_questionable`: `yes` if the reference (`gold_acts`) itself looks wrong or unsupported,
  otherwise leave it empty. Nothing else is accepted. It never removes the error.

Each row shows the context, the target turn, the router's type (`predicted_type`), the
interpreter's answer (`predicted_category`, `predicted_slots`, `predicted_requested_slots`,
`predicted_paraphrase`), whether that answer was invalid (`invalid_output`) and the reference
(`gold_acts`). Pick the **first** code in
this order that fits, so ties resolve the same way every time:

| Order | Code | Use when |
|---|---|---|
| 1 | `routing_failure` | The router sent a gold request down the wrong path (called it a non-request, or the wrong direct/indirect type), so the interpreter's answer was not used. |
| 2 | `malformed_response` | The interpreter's output is invalid or empty where an answer was needed. |
| 3 | `literal_reading` | The model answered the surface form (e.g. it treated "is there parking?" as a yes/no question about parking, not a request to book a place with parking). |
| 4 | `missed_cue` | The information needed is in the context or the turn, and the model left it out (missing slot or value that the dialogue supports). |
| 5 | `source_mismatch` | The value exists in the dialogue but was taken from the wrong place (a different turn, the system's offer instead of the user's choice, an earlier value that was changed). |
| 6 | `unsupported_addition` | The model added a slot or value that nothing in the dialogue supports. |
| 7 | `wrong_intent_or_slot` | Everything else: the wrong category, or the wrong slot name for a value that is right. |

These definitions also appear in the paper (Section 7, "Design"). If you change one before you
start, change the paper's wording to match. Don't change them after you've seen any rows.

Save as UTF-8 CSV with the same name and copy it back to
`~/pi-test/data/interim/error_audit/error_audit_sheet.csv`.

**Spreadsheet care.** `export` hashes every locked cell, so a spreadsheet that "helps" (turning
`1/2` into a date, dropping a leading zero, retyping a slot list) makes it fail with
`locked_column_edited` and a line number. Use LibreOffice or Excel on the Mac, not a cloud sheet,
because the text is test data. Import every column as Text. If `export` still complains, copy your
`code` and `gold_questionable` columns back into an untouched copy of the original file.

## Step 3: export, report and commit (5 minutes, at the lab)

```bash
cd ~/pi-test
PY="uv run --locked --no-sync python -E -s"
$PY -m src.analysis error-audit export     # validates every row; writes results/error_audit/codes.csv
$PY -m src.analysis error-audit report     # writes results/error_audit/summary.{json,md}
$PY -m src.data.split_audit scan           # post-scoring rows only under results/error_audit/
cat results/error_audit/summary.md         # counts only; fine to paste to Claude
git add data/annotations/inspected_test_dialogues.csv results/error_audit \
        results/analysis/test/nonrequest_rates.csv results/analysis/test/nonrequest_rates.md
git commit -m "Record the error audit and the non-request false-positive rates"
git push
```

`codes.csv` holds example IDs with codes, but no text. It is the committed, text-free record that
spec 007 FR26 requires. Don't `cat` it into a chat.

Then tell Claude it's pushed. Claude regenerates the paper tables
(`python -m src.paper.paper_tables`), which fills Table 7 and every Section 7 number, and
writes the two interpretation sentences marked `\todo` from the counts.
