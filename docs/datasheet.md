# Datasheet: the frozen Pragmatic-Intent test data (FR-12)

_Written 2026-12-08 for the December results package. It follows the questions of Gebru et al.,
"Datasheets for Datasets". It describes the data the paper's test numbers come from, frozen on
2026-11-09 (`data/manifests/freeze.json`, `freeze_date`)._

**Every count here comes from a committed file, cited inline.** One file is local only:
`data/interim/direct/build_info.json`. The builder writes it, it is git-ignored, and a rebuild
from the pinned sources reproduces it (see [Reconstruction](#reconstruction)). Where a number
isn't in any file, this sheet leaves it out.

## 1. Motivation

- **Purpose.** The study tests whether dialogue context helps models detect and interpret
  indirect requests, and whether that help grows with indirectness (spec 001, H1–H5). The data
  pairs each MultiWOZ user turn with a direct and an indirect paraphrase. Each pair is shown under
  graded context conditions.
- **Who made it.** Sandy Thomas, for the Fall 2026 Machine & Deep Learning course at California
  Baptist University. The underlying corpora were made by others (section 3). Claude wrote tooling
  only. It is never a gold annotator (spec 001, owner key in the roadmap).
- **Funding.** None. Compute was the CBU lab's RTX 5090s.

## 2. Composition

### Instances

One **item** is one DIRECT row: a MultiWOZ user turn (`target_utterance`), its crowd-written
`direct_utterance` and `indirect_utterance`, the MultiWOZ user acts of that turn, and a pointer
to its dialogue. One **Stage 1 example** is one paraphrase of one item (`<item_id>:direct` or
`<item_id>:indirect`). The original target utterance is never scored, because DIRECT gives it no
directness label (`src/stage1/data.py`).

### Size

| What | Count | Source |
|---|---|---|
| DIRECT rows read | 71,498 | local `data/interim/direct/build_info.json` (`report.rows_read`); matches `docs/data_sources.md` |
| Joined to MultiWOZ exactly / after whitespace strip | 67,474 / 4,024 | local `build_info.json` (`report.join`) |
| Items per split: train / dev / test | 56,755 / 7,371 / 7,372 | local `build_info.json` (`stats.rows_per_split`) |
| Dialogues per split: train / dev / test | 8,438 / 1,000 / 1,000 | local `build_info.json` (`stats.dialogues_per_split`) |
| Dialogues shared between splits | 0 | local `build_info.json` (`report.dialogue_split_overlap`) |
| Test genuine examples (have prior context) | 11,195 | `data/manifests/contexts_test_summary.json` (`genuine`) |
| Test mismatch examples (have a donor) | 11,123 | `data/manifests/contexts_test_summary.json` (`mismatch`) |
| **Primary test set, genuine / mismatch** | **10,465 / 10,393** | `data/manifests/split_audit_test_summary.json` (`primary`); pinned as `membership.primary` in `data/manifests/freeze.json` |
| Dev genuine / mismatch examples | 11,394 / 11,340 | `data/manifests/contexts_dev_summary.json` |

The dev split is MultiWOZ's validation list, carved out of DIRECT's train file
(`valListFile.txt` is pinned in `build_info.json`). The test split is DIRECT's own test file,
which is MultiWOZ's test list.

### Primary test set by rule level and paraphrase

From `data/manifests/split_audit_test_summary.json` (`dup_exact`, scope `primary_genuine`):

| `auto-v1` level | Examples |
|---|---|
| L0 | 3,845 |
| L1 | 1,762 |
| L2 | 2,139 |
| L3 | 324 |
| INF | 178 |
| NR | 2,217 |
| **Total** | **10,465** |

| Paraphrase | Examples |
|---|---|
| direct | 5,362 |
| indirect | 5,103 |

### What is excluded, and why

Stage 1 policy `direct_variants_v1` on the test split (`data/manifests/contexts_test_summary.json`,
`policy_excluded`):

| Reason | Count | Unit |
|---|---|---|
| No prior context (turn 0) | 1,000 | items |
| No user acts (MultiWOZ annotation gap; request status unknown) | 618 | items |
| Direct paraphrase marked unacceptable by DIRECT's raters | 18 | examples |
| Indirect paraphrase marked unacceptable by DIRECT's raters | 295 | examples |
| No compatible mismatch donor (mismatch set only) | 72 | examples (`mismatch_excluded.no_donor`) |

Split audit (spec 006) exclusions, applied after the policy (`data/manifests/split_audit_test_summary.json`,
`excluded`). A dialogue that anyone inspected before the freeze leaves the test set whole:

| Reason | Dialogues | Items | Examples |
|---|---|---|---|
| Used for calibration labels | 13 | 105 | 169 |
| In a sealed label sheet | 10 | 71 | 115 |
| Seen in the fact-drift review | 24 | 170 | 258 |
| Seen in an unverified session output | 17 | 110 | 169 |
| Duplicate of a dev/train dialogue | 2 | 13 | 19 |

The registry behind these rows is `data/annotations/inspected_test_dialogues.csv`. Its
`pre_freeze` rows were pinned by hash (`membership.registry_pre_freeze`). Since then it has also
received 59 `post_scoring` rows from the error audit. Those were inspected after scoring and never
change the frozen set.

### Self-containment, confidentiality, sensitive data

- The data depends on two external corpora (DIRECT and MultiWOZ 2.1). Neither is in git. Both are
  downloaded and checked against pinned SHA-256 hashes (`data/sources.toml`).
- The dialogues are crowd-written role-play about booking hotels, restaurants, trains and taxis.
  They are not real users' conversations. The repo adds no personal data. No item identifies a
  real person to the author's knowledge, and none was checked for that beyond the source papers.

## 3. Collection and derivation

| Source | Pinned version | Role | Source of the pin |
|---|---|---|---|
| DIRECT (Takayama et al., 2021) | git `0326be46` | the paraphrases; weak Stage 1 labels | `data/sources.toml` |
| MultiWOZ 2.1 (Budzianowski et al., 2018; Eric et al., 2020) | git `fe0c8e65`, `MultiWOZ_2.1.zip` | dialogue history, user acts, official splits | `data/sources.toml` |
| IndirectRequests (Mannekote et al., 2025) | HF `9a06e685` | separate transfer test only (section 6) | `data/sources.toml` |

The study derives everything else mechanically:

1. **Join.** `python -m src.data.build_direct_dataset` joins each DIRECT row to its MultiWOZ turn on
   `dialogue_id` and `turn_index`. It writes `data/interim/direct/items.jsonl` and
   `dialogues.jsonl`. Their hashes are frozen as `data.items` and `data.dialogues`.
2. **Mismatch donors.** The same builder pairs each item with a donor dialogue from the same split
   that shares no active domain. The draw is seeded with `random.Random(f"{seed}:{item_id}")`, seed
   20260925 (local `build_info.json`).
3. **Contexts.** `src.data.contexts` (renderer `render-v1`) renders every condition the same way for
   every model (section 5).
4. **Labels.** Weak labels, rule levels and categories come from versioned code, not from new
   annotation (section 4).

No item was generated, rewritten or selected by model performance.

## 4. Labels

The study asks no one to label test data (option A, `specs/memory/decisions.md`, 2026-10-13).
Every label is mechanical and versioned. **None of them is called gold.**

| Label | Version | What it is | Code |
|---|---|---|---|
| Stage 1 type | `direct_variants_v1` | `direct` / `indirect` from DIRECT's paraphrase name; `no_request` when the turn's acts are only thanks, bye or greeting | `src/stage1/data.py` |
| Directness level | `auto-v1` | L0–L3, INF or NR from frozen wording rules, a transcription of rubric v2 | `src/data/auto_levels.py` |
| Intent category | `cat-v1` | `info_seeking`, `booking`, `travel`, `recommendation` or `no_request` from MultiWOZ acts | `src/data/intent_categories.py` |
| Interpretation reference | MultiWOZ acts | the observed Inform values and Request slot names of the target turn | `src/evaluation/interpretation.py` |

- **The Stage 1 labels are weak.** DIRECT's "indirect" is a relative instruction to crowd writers,
  not a controlled level. About 15% of indirect paraphrases still use an L1 request formula
  (`docs/data_sources.md`, DIRECT). The level slice exists to measure this, not to correct it.
- **How good the rules are.** The rules were written from the rubric's text and its invented
  examples only, then frozen and scored once against the adjudicated human rounds 1 and 3: 31/39
  (79%), κ = 0.74 (`specs/memory/decisions.md`, 2026-10-13). On adjudicated round 2, `auto-v1`
  and the provisional `auto-v2` both scored 29/30 (2026-10-18). A spot check of 40 rule-L3 dev
  turns found 12 correct (30%) (decisions, 2026-10-20). **L3 is therefore exploratory and carries
  no confirmatory claim.**
- **Rules version at the freeze.** `auto-v1` (`labels.rules_version` in `data/manifests/freeze.json`).
  `auto-v2` exists in code, but its L3 check did not land before the freeze (decisions, 2026-11-05).
- **Categories cover four of the proposal's categories.** Troubleshooting, advice/support and
  device control do not occur in MultiWOZ, which is a stated limitation (`src/data/intent_categories.py`).
- **Interpretation references are observed acts.** "Required-slot recovery" means the acts the
  turn carries, not everything a system would need to execute the request. Turns whose acts give
  one slot two values have no single reference. They keep detection but leave interpretation
  scoring (decisions, 2026-10-18).
- **Single rater.** The human labels behind the 79% check were adjudicated by the author alone
  (annotator A1), not by independent raters. The sheet reports no inter-annotator agreement, human
  baseline or validated-benchmark claim.

## 5. Splits and context conditions

### Conditions (`render-v1`)

| Condition | Context shown before the target |
|---|---|
| `none` | nothing |
| `one` | the system turn just before the target |
| `full` | every prior turn, oldest dropped first to fit the budget |
| `mismatched` | as many turns from the donor dialogue, budgeted like `full` (control for `full`) |
| `mismatched_one` | the last turn of that donor window (control for `one`) |

Only the target is a paraphrase. The context always comes from the original MultiWOZ dialogue.
No future turn and no label enters the input (`src/data/direct_dataset.py`, `src/data/contexts.py`).

### The D-06 budget

Context plus target is capped at **350 whitespace words** under `full` and `mismatched`
(`budget_words` in `data/manifests/contexts_test_summary.json`; pinned as
`membership.budget_words`). On test (same file):

| Condition | Examples with turns dropped | Turns dropped | Mean words | p95 | Max |
|---|---|---|---|---|---|
| `none` | n/a | n/a | 11.9 | 21 | 45 |
| `one` | n/a | n/a | 29.1 | 44 | 70 |
| `full` | 104 | 229 | 137.0 | 278 | 350 |
| `mismatched` | 54 | 108 | 132.6 | 265 | 350 |
| `mismatched_one` | n/a | n/a | 27.9 | 43 | 77 |

No target is over budget (`target_over_budget: 0`).

### Cue flags (disclosed, never used to exclude)

On test, the donor context mentions a value of the target turn's acts in 574 `mismatched`
examples and 99 `mismatched_one` examples. A turn dropped by the budget mentions one in 2
examples (`cue_flags` in `data/manifests/contexts_test_summary.json`).

### Duplicates

`dup-v1` flags 1,568 of the 10,465 primary genuine examples (0.1498) as exact duplicates of
training text. Most are NR turns, 1,065 of 2,217 (0.4804), because thanks and goodbyes repeat
(`dup_exact` in `data/manifests/split_audit_test_summary.json`). They stay in, and the rate is
reported by level.

## 6. The IndirectRequests transfer set

- **Kept separate.** It is LLM-generated (GPT-3.5/GPT-4) and crowd-filtered (`data/sources.toml`,
  notes). It is scored in its own table, flagged as LLM-generated, and never pooled with,
  trained on, or substituted for the main data (spec 001 FR-15, AC-15).
- **Size.** 194 test items (`n` in `results/analysis/test/transfer.csv`; the source's test file
  has 194 of its 453 items, `docs/data_sources.md`).
- **Not in git.** Its license is ambiguous (apache-2.0 vs. mit, SGD-derived under CC BY-SA 4.0), so
  no item is copied into the repo (`docs/data_sources.md`, licensing table).

## 7. Uses

- **Intended.** The paper's test analysis: Stage 1 detection, Stage 2 interpretation and the
  context × level contrasts, under the frozen analysis config `analysis-v1`
  (`analysis.config` in `data/manifests/freeze.json`).
- **Supported only as exploratory.** Anything resting on L3 or INF, per-category effects in sparse
  cells, and the IndirectRequests transfer numbers.
- **Not supported.**
  - Claims about real users' requests. These are crowd role-plays in seven service domains.
  - Claims about human agreement on directness. There are no independent raters.
  - Training on the test split, or selecting a model or prompt with it. The freeze gates every test
    entry point (`docs/freeze.md`).
  - Treating DIRECT's "indirect" as a calibrated level.

## 8. Distribution and licensing

- **No source text is in git, with one disclosed exception.** `data/raw/`, `data/interim/` and
  `outputs/` are git-ignored. DIRECT states no license, so all rights are reserved by default, and
  any record that combines MultiWOZ context with DIRECT text inherits that restriction
  (`docs/data_sources.md`). The exception is the class presentation
  (`docs/presentation/Pragmatic_Intent_Final.pptx`): slides 4 and 5 and their speaker notes quote
  two DIRECT test turns (dialogues MUL0346 and MUL1712, one user sentence each with the system turn
  before it) as short illustrative excerpts. Both dialogues are registered as inspected
  (`post_scoring`). No other DIRECT text is committed; slide 2's hotel sentences are invented.
- **What is committed** is text-free. It holds IDs, hashes, counts and labels that the study made:
  the manifests in `data/manifests/`, the annotation and registry CSVs in `data/annotations/`, the
  aggregate tables in `results/`, and the error-audit codes in `results/error_audit/codes.csv`.
- **Predictions stay private.** Test prediction files hold test example IDs and model-emitted slot
  values. They live in the local results package, outside git (`docs/reproduction.md`).
- **Code** is MIT (`LICENSE`).

## 9. Maintenance

The test set does not change. `freeze amend` refuses any change to a `data.*` or `membership.*`
pin, so a new test set would need a new, disclosed freeze version (`docs/freeze.md`). The record
has two amendments, neither touching data or membership: a corrected P2 prompt pin (2026-11-11)
and a presentation-only Figure 1 legend fix (2026-12-02) (`amendments` in
`data/manifests/freeze.json`).

## Reconstruction

Anyone can rebuild the frozen data from the pinned public sources and check it against the
freeze. Run from the repository root with Python 3.12. Steps 1–4 use the standard library only.

```bash
# 1. Download DIRECT, MultiWOZ 2.1 and IndirectRequests; every file is checked against its SHA-256
python -m src.data.download_sources --only direct multiwoz indirect_requests
python -m src.data.download_sources --verify-only          # re-hash, no network

# 2. Join DIRECT to MultiWOZ and pair mismatch donors (seed 20260925, the default)
python -m src.data.build_direct_dataset                    # writes data/interim/direct/

# 3. Rebuild the context manifests and compare them with the committed ones
python -m src.data.context_manifest check --split test
python -m src.data.context_manifest manifest --split test --verify
python -m src.data.context_manifest manifest --split dev --verify

# 4. Rebuild the split audit and compare it with the committed one
python -m src.data.split_audit audit --verify

# 5. Recompute every freeze pin (data, membership, labels, code, analysis, recipes)
python -m src.llm.prompt_gen render --out outputs/llm/prompts/p2.txt   # P2 is pinned but git-ignored
python -m src.data.freeze verify                           # must print "verified"
python -m src.data.freeze show                             # pins and amendments
```

- `freeze verify` recomputes `data.items` and `data.dialogues`. If either differs, the rebuild
  is not the frozen data. Stop and investigate. Never amend (`docs/freeze.md`, step 6).
- Step 5 also pins `uv.lock` and the code. Run it on a clean checkout of the commit you are
  reproducing. A dirty tree is recorded.
- The level and category counts can be recomputed with `python -m src.data.auto_levels distribution`
  (writes under the git-ignored `outputs/`) and `python -m src.data.intent_categories` (prints to
  stdout).

Pinned hashes to compare against:

| Pin | SHA-256 (from `data/manifests/freeze.json`) |
|---|---|
| `data.items` | `c7f56b41bde43598f04b867ad6a52189d632c53578cf49734d44b6034550fe83` |
| `data.dialogues` | `574ae000db5562521e3a767f4ee55e4e64abdf89e60d9038c47f4f7d25059949` |
| `data.sources_toml` | `3500130f9147feb8c1c319ff57d279ceaf199b0d1b123591f435601079d30076` |
| `membership.context_manifest` | `3dd59868379a94c83d298e6f7f3d3a765b3bb7f96d1d7b7ab5592d899413a977` |
| `membership.split_audit` | `98347e75f405ea5f309dd71e98bf54857daf4fdb34ddf9130a1655d9d18ae700` |
| `membership.split_audit_content` | `4fe3376ea76838e6c00147d39e69fce3c626156f18093bd31942cce14be1bf86` |
| `membership.registry_pre_freeze` | `74eacdd3cab24c823a3b5a4efa2d1cd1f1dd3d3f3b3a07d6f164a2a224db5ccd` |
