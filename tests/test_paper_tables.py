"""Paper tables from the committed test tables (spec 001 FR-12, AC-12). Synthetic fixtures only."""

from __future__ import annotations

import contextlib
import io
import itertools
import json
import tempfile
import unittest
from pathlib import Path

from src.analysis import error_audit as ea
from src.analysis.files import AnalysisError
from src.analysis.report import csv_bytes
from src.paper import paper_tables as pt

PROVENANCE = "report.json#provenance (config 0123456789ab)"
STATS = {"point": 0.25, "ci_low": 0.2, "ci_high": 0.3, "p": 0.04, "p_holm": 0.08, "examples": 1200,
         "dialogues": 300, "status": "ok", "provenance": PROVENANCE}
LEVELS_ALL = ("overall", *pt.LEVELS)
HYBRID_RI = {"system": "hybrid", "line": "matched", "endpoint": "request_interpretation"}


def fixture_tables() -> dict[str, list[dict[str, object]]]:
    """The smallest set of rows every builder needs, all with the same statistics."""
    systems = sorted({(system, line, endpoint) for system, line, endpoint in pt.OVERALL_ROWS}
                     | {("hybrid", "matched", "request_interpretation"), ("hybrid", "matched", "stage1_correct")})
    return {
        "h1_rates": [{"system": s, "line": ln, "endpoint": e, "condition": c, "level": lv, **STATS}
                     for (s, ln, e), c, lv in itertools.product(systems, pt.CONDITIONS, LEVELS_ALL)],
        "h2_benefits": [{"system": "hybrid", "line": "matched", "endpoint": "request_interpretation",
                         "contrast": "full_minus_none", "level": lv, **STATS} for lv in LEVELS_ALL]
                       + [{"system": "hybrid", "line": "matched", "endpoint": "request_interpretation",
                           "contrast": c, "level": "overall", **STATS, "point": -0.014}
                          for c in ("one_minus_none", "full_minus_one")],
        "mismatch_controls": [{"system": s, "line": "test_time", "endpoint": e, "contrast": "full_minus_mismatched",
                               "level": "overall", **STATS} for s, _, e in pt.OVERALL_ROWS],
        "primary_test": [{"system": "hybrid", "line": "matched", "endpoint": "request_interpretation",
                          "quadratic_point": 0.01, "quadratic_ci_low": -0.02, "quadratic_ci_high": 0.04, **STATS,
                          "point": -0.0048}],
        "holm": [{"name": name, "endpoint": endpoint, **STATS} for name, endpoint in (
            ("h1-trend", "request_interpretation"), ("h2-detection-trend", "stage1_correct"),
            ("h4-detection-vs-oracle", ""), ("full-minus-mismatched", "request_interpretation"),
            ("h3-deberta-v3-large", "stage1_correct"), ("h3-qwen2.5-7b-instruct", "request_interpretation"))],
        "h4_rates": [{"system": "hybrid", "line": "matched", "condition": c, "level": "overall", "measure": m, **STATS}
                     for c, (m, _) in itertools.product(pt.CONDITIONS, pt.H4_MEASURES)],
        "sensitivity": [{"system": "hybrid", "line": "matched", "endpoint": "request_interpretation",
                         "contrast": "full_minus_none", "statistic": "primary_linear_trend",
                         "sensitivity": "primary_minus_dup", **STATS},
                        {"system": "hybrid", "line": "test_time", "endpoint": "request_interpretation",
                         "contrast": "full_minus_mismatched", "statistic": "overall_benefit",
                         "sensitivity": "without_cue_donors", **STATS}],
        "transfer": [{"system": "qwen2.5-7b-instruct", "gpt_family": "false", "n": 194, "request_recall": 0.031,
                      "value_accuracy": 0.608, "end_to_end": 0.021, "invalid_outputs": 0,
                      "data_kind": "llm_generated_transfer"}],
        "h5_rates": [{**HYBRID_RI, "category": k, "condition": c, **STATS}
                     for (k, _), c in itertools.product(pt.INTENTS, ("none", "one", "full"))],
        "h5_benefits": [{**HYBRID_RI, "category": k, "contrast": "full_minus_none", **STATS, "point": -0.059}
                        for k, _ in pt.INTENTS],
        "h5_standardized": [{**HYBRID_RI, "level": "trend", "kind": "standardized_linear_trend", **STATS,
                             "point": -0.0018}],
    }


def write_tables(directory: Path, tables: dict[str, list[dict[str, object]]]) -> None:
    for name, rows in tables.items():
        columns = list(dict.fromkeys(key for row in rows for key in row))
        (directory / f"{name}.csv").write_bytes(csv_bytes(columns, rows))


class FormattingTest(unittest.TestCase):
    def test_negative_numbers_use_a_true_minus_sign(self) -> None:
        self.assertEqual(pt.num("-0.0048"), "$-$0.005")

    def test_rounding_to_zero_never_prints_negative_zero(self) -> None:
        self.assertEqual(pt.num("-0.0001"), "0.000")
        self.assertEqual(pt.num("-0.0001", signed=True), "0.000")

    def test_signed_numbers_show_a_plus(self) -> None:
        self.assertEqual(pt.num("0.033", signed=True), "+0.033")

    def test_an_empty_cell_is_a_dash(self) -> None:
        self.assertEqual(pt.num(""), "--")
        self.assertEqual(pt.p_value(""), "--")

    def test_non_numbers_and_non_finite_values_fail(self) -> None:
        for bad in ("abc", "nan", "inf", "-inf"):
            with self.subTest(bad=bad), self.assertRaises(AnalysisError) as caught:
                pt.num(bad)
            self.assertEqual(caught.exception.code, "not_a_number")

    def test_small_p_values_are_bounded_not_printed_as_zero(self) -> None:
        self.assertEqual(pt.p_value("0.0001"), "$<$0.001")
        self.assertEqual(pt.p_value("0.0078"), "0.008")

    def test_a_flagged_statistic_gets_a_dagger(self) -> None:
        self.assertEqual(pt.flagged({"status": "sparse"}, "0.1"), "0.1" + pt.FLAG)
        self.assertEqual(pt.flagged({"status": "ok"}, "0.1"), "0.1")

    def test_unknown_systems_fail_rather_than_leak_csv_text(self) -> None:
        with self.assertRaises(AnalysisError) as caught:
            pt.system_label("\\input{/etc/passwd}")
        self.assertEqual(caught.exception.code, "unknown_system")

    def test_counts_must_be_whole_numbers(self) -> None:
        self.assertEqual(pt._count("2137"), "2{,}137")
        with self.assertRaises(AnalysisError):
            pt._count("12.5")


class LoadSourceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_a_missing_column_is_named(self) -> None:
        (self.dir / "t.csv").write_bytes(csv_bytes(["system"], [{"system": "hybrid"}]))
        with self.assertRaises(AnalysisError) as caught:
            pt.load_source(self.dir, "t", ("system", "point"))
        self.assertEqual(caught.exception.code, "missing_column")

    def test_two_configs_in_one_table_fail(self) -> None:
        rows = [{"point": 1, "provenance": PROVENANCE},
                {"point": 2, "provenance": "report.json#provenance (config ffffffffffff)"}]
        (self.dir / "t.csv").write_bytes(csv_bytes(["point", "provenance"], rows))
        with self.assertRaises(AnalysisError) as caught:
            pt.load_source(self.dir, "t", ("point",))
        self.assertEqual(caught.exception.code, "mixed_config")

    def test_non_utf8_fails_with_a_named_error(self) -> None:
        (self.dir / "t.csv").write_bytes(b"point\n\xff\xfe\n")
        with self.assertRaises(AnalysisError) as caught:
            pt.load_source(self.dir, "t", ("point",))
        self.assertEqual(caught.exception.code, "invalid_csv")

    def test_find_needs_exactly_one_row(self) -> None:
        rows = [{"system": "a", "point": 1}, {"system": "a", "point": 2}]
        (self.dir / "t.csv").write_bytes(csv_bytes(["system", "point"], rows))
        source = pt.load_source(self.dir, "t", ("system",))
        with self.assertRaises(AnalysisError) as caught:
            source.find(system="a")
        self.assertEqual(caught.exception.code, "ambiguous_row")
        with self.assertRaises(AnalysisError) as caught:
            source.find(system="b")
        self.assertEqual(caught.exception.code, "missing_row")

    def test_the_source_records_its_hash_and_config(self) -> None:
        (self.dir / "t.csv").write_bytes(csv_bytes(["point", "provenance"], [{"point": 1, "provenance": PROVENANCE}]))
        source = pt.load_source(self.dir, "t", ("point",))
        self.assertEqual(source.config, "0123456789ab")
        self.assertEqual(len(source.sha256), 64)


class BuildTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tables = Path(self.tmp.name) / "tables"
        self.out = Path(self.tmp.name) / "out"
        self.tables.mkdir()
        self.data = fixture_tables()
        write_tables(self.tables, self.data)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def fragments(self) -> dict[str, pt.Fragment]:
        return {f.name: f for f in pt.build(self.tables)}

    def test_every_fragment_is_built(self) -> None:
        self.assertEqual(set(self.fragments()), {"overall", "confirmatory", "levels", "stages", "intents", "transfer",
                                                 "numbers", "audit", "auditnumbers"})

    def test_the_intent_table_has_one_labelled_row_per_category_in_fixed_order(self) -> None:
        body = self.fragments()["intents"].body
        labels = [label for _, label in pt.INTENTS]
        positions = [body.index(f"{label} & 1200 &") for label in labels]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("$-$0.059 [0.200, 0.300]", body)
        self.assertNotIn("info_seeking", body)  # CSV text never reaches the output

    def test_a_missing_intent_category_fails_by_name(self) -> None:
        self.data["h5_rates"] = [r for r in self.data["h5_rates"]
                                 if not (r["category"] == "travel" and r["condition"] == "one")]
        write_tables(self.tables, self.data)
        with self.assertRaises(AnalysisError) as caught:
            pt.build(self.tables)
        self.assertEqual(caught.exception.code, "missing_row")

    def test_intent_numbers_and_the_standardized_trend_have_macros(self) -> None:
        body = self.fragments()["numbers"].body
        self.assertIn("\\newcommand{\\StdTrendEst}{$-$0.002}", body)
        self.assertIn("\\newcommand{\\StdTrendCI}{[0.200, 0.300]}", body)
        self.assertIn("\\newcommand{\\IntentBookingEst}{$-$0.059}", body)
        self.assertIn("\\newcommand{\\IntentInfoSeekingFull}{0.250}", body)
        self.assertIn("\\newcommand{\\IntentRecommendationCI}{[0.200, 0.300]}", body)

    def test_the_confirmatory_table_leads_with_the_primary_contrast(self) -> None:
        body = self.fragments()["confirmatory"].body
        self.assertLess(body.index("Linear contrast & $-$0.005 & [0.200, 0.300] & 0.040"), body.index("H1:"))
        self.assertIn("H3: DeBERTa-v3-large $-$ hybrid (detection)", body)
        self.assertIn("0.080", body)  # the Holm-adjusted p, not the raw one

    def test_an_unknown_holm_member_fails(self) -> None:
        self.data["holm"].append({"name": "surprise", "endpoint": "stage1_correct", **STATS})
        write_tables(self.tables, self.data)
        with self.assertRaises(AnalysisError) as caught:
            pt.build(self.tables)
        self.assertEqual(caught.exception.code, "unknown_family_member")

    def test_a_missing_level_fails_instead_of_printing_a_gap(self) -> None:
        self.data["h2_benefits"] = [r for r in self.data["h2_benefits"] if r["level"] != "L3"]
        write_tables(self.tables, self.data)
        with self.assertRaises(AnalysisError) as caught:
            pt.build(self.tables)
        self.assertEqual(caught.exception.code, "missing_row")

    def test_a_sparse_statistic_is_flagged_in_the_table(self) -> None:
        for row in self.data["h2_benefits"]:
            if row["level"] == "L3":
                row["status"] = "sparse"
        write_tables(self.tables, self.data)
        line = next(ln for ln in self.fragments()["levels"].body.splitlines() if ln.startswith("L3 &"))
        self.assertIn(pt.FLAG, line)

    def test_transfer_rows_must_be_labelled_llm_generated(self) -> None:
        self.data["transfer"][0]["data_kind"] = "human_authored"
        write_tables(self.tables, self.data)
        with self.assertRaises(AnalysisError) as caught:
            pt.build(self.tables)
        self.assertEqual(caught.exception.code, "transfer_label")

    def test_numbers_are_macros_with_the_config_hash(self) -> None:
        body = self.fragments()["numbers"].body
        self.assertIn("\\newcommand{\\AnalysisConfig}{0123456789ab}", body)
        self.assertIn("\\newcommand{\\PrimaryExamples}{1{,}200}", body)
        self.assertIn("\\newcommand{\\HybridInterpMismatchedOne}{0.250}", body)

    def test_overall_contrasts_h4_and_the_cue_free_control_have_macros(self) -> None:
        body = self.fragments()["numbers"].body
        self.assertIn("\\newcommand{\\OneNoneEst}{$-$0.014}", body)
        self.assertIn("\\newcommand{\\FullOneCI}{[0.200, 0.300]}", body)
        self.assertIn("\\newcommand{\\FullNoneEst}{+0.250}", body)
        self.assertIn("\\newcommand{\\HfourP}{0.080}", body)
        self.assertIn("\\newcommand{\\CueFreeEst}{+0.250}", body)

    def test_a_missing_overall_contrast_fails_by_name(self) -> None:
        self.data["h2_benefits"] = [r for r in self.data["h2_benefits"] if r["contrast"] != "full_minus_one"]
        write_tables(self.tables, self.data)
        with self.assertRaises(AnalysisError) as caught:
            self.fragments()
        self.assertEqual(caught.exception.code, "missing_row")

    def test_tables_with_different_configs_fail(self) -> None:
        self.data["transfer"][0]["provenance"] = "report.json#provenance (config ffffffffffff)"
        write_tables(self.tables, self.data)
        with self.assertRaises(AnalysisError) as caught:
            pt.build(self.tables)
        self.assertEqual(caught.exception.code, "mixed_config")


class WriteTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tables = Path(self.tmp.name) / "tables"
        self.out = Path(self.tmp.name) / "out"
        self.tables.mkdir()
        write_tables(self.tables, fixture_tables())

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_main(self, *argv: str) -> tuple[int, str, str]:
        if "--audit" not in argv:  # hermetic: never read the repository's own results/error_audit
            argv = ("--audit", str(Path(self.tmp.name) / "no-audit"), *argv)
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = pt.main(list(argv))
        return code, stdout.getvalue(), stderr.getvalue()

    def test_each_fragment_names_its_sources_and_their_hashes(self) -> None:
        code, _, _ = self.run_main("--tables", str(self.tables), "--out", str(self.out))
        self.assertEqual(code, 0)
        text = (self.out / "levels.tex").read_text(encoding="utf-8")
        self.assertIn("h1_rates.csv sha256=", text)
        self.assertIn("h2_benefits.csv sha256=", text)
        self.assertIn("% Analysis config: 0123456789ab", text)
        self.assertIn(pt.COMMAND, text)
        self.assertTrue((self.out / "provenance.tex").is_file())

    def test_output_is_byte_identical_across_runs(self) -> None:
        self.run_main("--tables", str(self.tables), "--out", str(self.out))
        first = {p.name: p.read_bytes() for p in self.out.iterdir()}
        self.run_main("--tables", str(self.tables), "--out", str(self.out))
        self.assertEqual(first, {p.name: p.read_bytes() for p in self.out.iterdir()})

    def test_nothing_is_written_if_any_fragment_carries_a_dialogue_id(self) -> None:
        fragments = pt.build(self.tables)
        leaked = [*fragments, pt.Fragment("leak", (), "PMUL1234\n")]
        with self.assertRaises(AnalysisError) as caught:
            pt.write(leaked, self.out, "tables")
        self.assertEqual(caught.exception.code, "id_in_table")
        self.assertFalse(self.out.exists())

    def test_an_error_exits_1_with_a_named_message(self) -> None:
        (self.tables / "holm.csv").unlink()
        code, _, err = self.run_main("--tables", str(self.tables), "--out", str(self.out))
        self.assertEqual(code, 1)
        self.assertIn("not_a_file", err)

    def test_the_output_directory_cannot_be_the_tables_directory(self) -> None:
        code, _, _ = self.run_main("--tables", str(self.tables), "--out", str(self.tables))
        self.assertEqual(code, 2)


def audit_summary(per_level: int = 15, l3_drawn: int | None = None) -> dict[str, object]:
    """A summary.json as ``error-audit report`` writes it: counts only, no IDs."""
    codes = [code for code, _ in pt.AUDIT_CODES]
    drawn = {"L0": per_level, "L1": per_level, "L2": per_level, "L3": per_level if l3_drawn is None else l3_drawn}
    counts = {}
    for level, total in drawn.items():
        row = dict.fromkeys(codes, 0)
        row["wrong_intent_or_slot"] = total - min(total, 3)
        row["unsupported_addition"] = min(total, 3)
        counts[level] = row
    return {"design": {"seed": 20261020, "per_level": per_level, "levels": list(pt.AUDIT_LEVELS), "system": "hybrid",
                       "line": "matched", "condition": "full", "endpoint": "request_interpretation",
                       "error_definition": "seed-averaged request_interpretation below 0.5"},
            "strata": [{"level": lv, "errors": 400, "quota": per_level, "drawn": d, "shortfall": per_level - d}
                       for lv, d in drawn.items()],
            "counts": counts, "totals": {}, "gold_questionable": 2, "n": sum(drawn.values()),
            "over_inference": "not audited"}


def nonrequest_rows() -> list[dict[str, object]]:
    rows = []
    for system, line in (("qwen2.5-7b-instruct", "test_time"), ("hybrid", "matched"), ("hybrid", "test_time")):
        for condition in pt.CONDITIONS:
            rows.append({"system": system, "line": line, "condition": condition, "runs": 5, "n_nonrequests": 2217,
                         "false_positive_rate": 0.0412 if system == "hybrid" else 0.091, "fp_rate_min": 0.031,
                         "fp_rate_max": 0.05, "unsupported_rate": 0.04})
    return rows


class AuditSectionTest(unittest.TestCase):
    """Section 7: placeholders until the audit and the FP rates exist, then checked numbers."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tables = Path(self.tmp.name) / "tables"
        self.audit = Path(self.tmp.name) / "error_audit"
        self.tables.mkdir()
        self.audit.mkdir()
        write_tables(self.tables, fixture_tables())

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def built(self) -> dict[str, pt.Fragment]:
        return {f.name: f for f in pt.build(self.tables, self.audit)}

    def write_summary(self, summary: dict[str, object]) -> None:
        # Same serialisation as ``error-audit report``: sorted keys, so code order is alphabetical.
        (self.audit / pt.AUDIT_SUMMARY).write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n",
                                                  encoding="utf-8")

    def test_the_audit_codes_match_the_audit_tool(self) -> None:
        self.assertEqual(tuple(code for code, _ in pt.AUDIT_CODES), ea.ERROR_CODES)
        self.assertEqual(pt.AUDIT_DIRECTORY + "/" + pt.AUDIT_SUMMARY, ea.REPORT_STEM.as_posix() + ".json")

    def test_without_sources_every_section_7_number_is_a_red_placeholder(self) -> None:
        fragments = self.built()
        self.assertEqual(fragments["audit"].body.strip(), pt.PENDING_AUDIT)
        numbers = fragments["auditnumbers"].body
        self.assertIn(r"\newcommand{\AuditN}{" + pt.PENDING_AUDIT + "}", numbers)
        self.assertIn(r"\newcommand{\FpHybridFull}{" + pt.PENDING_RATES + "}", numbers)
        self.assertEqual(fragments["auditnumbers"].sources, ())

    def test_a_coded_audit_fills_the_table_and_the_macros(self) -> None:
        self.write_summary(audit_summary())
        fragments = self.built()
        table = fragments["audit"].body
        self.assertIn("Wrong intent or slot & 12 & 12 & 12 & 12 & 48 \\\\", table)
        self.assertIn("Coded (of quota) & 15/15 & 15/15 & 15/15 & 15/15 & 60 \\\\", table)
        self.assertIn("Errors in the level & 400 & 400 & 400 & 400 & 1{,}600 \\\\", table)
        numbers = fragments["auditnumbers"].body
        for macro in (r"\AuditN}{60}", r"\AuditShortfall}{0}", r"\AuditFlagged}{2}",
                      r"\AuditTopCode}{wrong intent or slot}", r"\AuditTopCount}{48}", r"\AuditCodeMissedCue}{0}"):
            self.assertIn(macro, numbers)

    def test_a_short_stratum_is_shown_as_a_shortfall(self) -> None:
        self.write_summary(audit_summary(l3_drawn=9))
        fragments = self.built()
        self.assertIn("& 9/15 &", fragments["audit"].body)
        self.assertIn(r"\AuditShortfall}{6}", fragments["auditnumbers"].body)

    def test_tied_leading_codes_are_both_named(self) -> None:
        self.write_summary(audit_summary(per_level=6))
        self.assertIn(r"\AuditTopCode}{wrong intent or slot and unsupported addition}",
                      self.built()["auditnumbers"].body)

    def test_an_audit_drawn_under_another_design_fails(self) -> None:
        for key, value in (("system", "qwen2.5-7b-instruct"), ("condition", "none"), ("levels", ["L0", "L1"])):
            summary = audit_summary()
            summary["design"][key] = value
            self.write_summary(summary)
            with self.subTest(key=key), self.assertRaises(AnalysisError) as caught:
                self.built()
            self.assertEqual(caught.exception.code, "audit_design")

    def test_counts_that_do_not_add_up_fail(self) -> None:
        summary = audit_summary()
        summary["counts"]["L2"]["missed_cue"] = 1
        self.write_summary(summary)
        with self.assertRaises(AnalysisError) as caught:
            self.built()
        self.assertEqual(caught.exception.code, "audit_counts")

    def test_codes_in_any_key_order_are_read_in_table_order(self) -> None:
        summary = audit_summary()
        for level, row in summary["counts"].items():
            summary["counts"][level] = dict(reversed(list(row.items())))
        (self.audit / pt.AUDIT_SUMMARY).write_text(json.dumps(summary), encoding="utf-8")
        table = self.built()["audit"].body
        self.assertIn("Wrong intent or slot & 12 & 12 & 12 & 12 & 48 \\\\", table)

    def test_a_missing_code_fails(self) -> None:
        summary = audit_summary()
        del summary["counts"]["L1"]["malformed_response"]
        self.write_summary(summary)
        with self.assertRaises(AnalysisError) as caught:
            self.built()
        self.assertEqual(caught.exception.code, "audit_codes")

    def test_an_unknown_or_missing_code_fails(self) -> None:
        summary = audit_summary()
        summary["counts"]["L0"]["sarcasm"] = summary["counts"]["L0"].pop("missed_cue")
        self.write_summary(summary)
        with self.assertRaises(AnalysisError) as caught:
            self.built()
        self.assertEqual(caught.exception.code, "audit_codes")

    def test_negative_or_fractional_counts_fail(self) -> None:
        for bad in (-1, 1.5, True):
            summary = audit_summary()
            summary["gold_questionable"] = bad
            self.write_summary(summary)
            with self.subTest(bad=bad), self.assertRaises(AnalysisError) as caught:
                self.built()
            self.assertEqual(caught.exception.code, "not_a_number")

    def test_a_stratum_whose_shortfall_disagrees_with_its_quota_fails(self) -> None:
        summary = audit_summary()
        summary["strata"][1]["shortfall"] = 2
        self.write_summary(summary)
        with self.assertRaises(AnalysisError) as caught:
            self.built()
        self.assertEqual(caught.exception.code, "audit_counts")

    def test_malformed_json_fails_by_name(self) -> None:
        (self.audit / pt.AUDIT_SUMMARY).write_bytes(b"\xff{")
        with self.assertRaises(AnalysisError) as caught:
            self.built()
        self.assertEqual(caught.exception.code, "invalid_json")

    def test_nonrequest_rates_fill_the_fp_macros(self) -> None:
        rows = nonrequest_rows()
        (self.tables / f"{pt.NONREQUEST}.csv").write_bytes(csv_bytes(list(rows[0]), rows))
        fragments = self.built()
        numbers = fragments["auditnumbers"].body
        for macro in (r"\FpHybridFull}{0.041}", r"\FpQwenFull}{0.091}", r"\FpNonrequests}{2{,}217}",
                      r"\FpHybridFullRange}{0.031--0.050}"):
            self.assertIn(macro, numbers)
        self.assertIn(pt.PENDING_AUDIT, numbers)  # the audit itself is still missing
        self.assertEqual([s.name for s in fragments["auditnumbers"].sources], [f"{pt.NONREQUEST}.csv"])

    def test_a_missing_fp_row_fails_instead_of_printing_a_gap(self) -> None:
        rows = [r for r in nonrequest_rows() if not (r["system"] == "hybrid" and r["condition"] == "full")]
        (self.tables / f"{pt.NONREQUEST}.csv").write_bytes(csv_bytes(list(rows[0]), rows))
        with self.assertRaises(AnalysisError) as caught:
            self.built()
        self.assertEqual(caught.exception.code, "missing_row")

    def test_the_audit_source_is_named_by_its_own_path(self) -> None:
        self.write_summary(audit_summary())
        out = Path(self.tmp.name) / "out"
        pt.write(pt.build(self.tables, self.audit), out, "results/analysis/test")
        self.assertIn("% Source: results/error_audit/summary.json sha256=", (out / "audit.tex").read_text("utf-8"))
        self.assertIn(r"\texttt{results/error\_audit/summary.json}", (out / "provenance.tex").read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
