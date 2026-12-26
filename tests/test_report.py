import json
import re
import unittest

import isophoricbrain
from isophoricbrain import bern, measure, references, report

VERDICT_WORDS = re.compile(r"\b(normal|abnormal|diagnosis|diagnosed|pathologic|pathological)\b", re.I)


def example_result():
    return measure.measure(
        landmarks={
            "mamillary_body_inferior": [250, 214],
            "pons_superior": [259, 222],
            "pituitary_top": [200, 228],
            "pituitary_bottom": [200, 239],
            "basion": [240, 330],
            "opisthion": [310, 340],
            "tonsil_tip": [285, 360],
            "cc_genu_anterior": [180, 150],
        },
        spacing_mm=0.5,
        gaps=[{"measurement": "suprasellar_cistern_mm", "from": [215, 205], "to": [215, 225]}],
        values={"unlisted_thing_mm": 3.0},
    )


class StatementTests(unittest.TestCase):
    def test_wording_for_each_outcome(self):
        outside, within = references.compare("mamillopontine_distance_mm", 6.0)[:2]
        self.assertEqual(
            report.statement(outside),
            "outside the published cut-off (<= 6.5 mm; "
            "Dobrocky T, et al. JAMA Neurol 2019;76(5):580-587)",
        )
        self.assertEqual(
            report.statement(within),
            "within the published range (cut-off <= 5.5 mm; "
            "Shah LM, et al. AJR Am J Roentgenol 2013)",
        )
        no_cutoff = references.compare("corpus_callosum_length_mm", 70)[0]
        self.assertEqual(
            report.statement(no_cutoff),
            "no cut-off in the reference table for this row "
            "(Corpus callosum thickness in adults, PMC6737445)",
        )
        by_row = {c.reference.id: c for c in references.compare("corpus_callosum_length_mm", 60)}
        child_row = by_row["garel2011_corpus_callosum_length_age_15"]
        self.assertIs(child_row.flagged, True)
        self.assertEqual(
            report.statement(child_row, applies=None),
            "not used: this row is for ages 15 up to 16, and the age or sex was not given "
            "(Garel C, et al. AJNR Am J Neuroradiol 2011;32(8):1436-43, PMC7964359)",
        )
        self.assertEqual(
            report.statement(child_row, applies=False),
            "not applied: this row is for ages 15 up to 16 "
            "(Garel C, et al. AJNR Am J Neuroradiol 2011;32(8):1436-43, PMC7964359)",
        )

    def test_statements_never_use_verdict_words(self):
        for row in references.load_references():
            for value in (-1000.0, 1000.0):
                for comparison in references.compare(row.measurement, value):
                    with self.subTest(row=comparison.reference.id, value=value):
                        text = report.statement(comparison)
                        self.assertIsNone(VERDICT_WORDS.search(text), text)
                        self.assertIn(comparison.reference.citation, text)

    def test_cutoff_text_keeps_the_table_number(self):
        rows = {row.id: row for row in references.load_references()}
        self.assertEqual(report.cutoff_text(rows["dobrocky2019_suprasellar_cistern"]), "<= 4.0 mm")
        self.assertEqual(report.cutoff_text(rows["pmc5748419_clivo_axial_angle"]), "< 135 deg")
        self.assertEqual(report.cutoff_text(rows["massey2013_midbrain_pons_ratio"]), "< 0.52")
        self.assertEqual(report.cutoff_text(rows["grabb1999_pb_c2_distance"]), ">= 9.0 mm")
        self.assertEqual(report.cutoff_text(rows["dobrocky2019_pituitary_height"]), "")

    def test_format_value(self):
        self.assertEqual(report.format_value(6.0208, "mm"), "6.02 mm")
        self.assertEqual(report.format_value(64.84, "deg"), "64.84 deg")
        self.assertEqual(report.format_value(0.5, "ratio"), "0.50")


class BuildReportTests(unittest.TestCase):
    def setUp(self):
        self.report = report.build_report(example_result(), spacing_mm=(0.5, 0.5))

    def test_top_level_entries(self):
        self.assertEqual(self.report["software"], "isophoricbrain")
        self.assertEqual(self.report["version"], isophoricbrain.__version__)
        self.assertIn("not a medical device", self.report["notice"])
        self.assertIn("does not diagnose", self.report["notice"])
        self.assertEqual(self.report["spacing_mm"], [0.5, 0.5])
        self.assertTrue(self.report["caveats"])
        self.assertTrue(any("only does the arithmetic" in c for c in self.report["caveats"]))
        self.assertTrue(any("screen-captured" in c for c in self.report["caveats"]))

    def test_measurements_and_skipped(self):
        keys = [m["key"] for m in self.report["measurements"]]
        self.assertEqual(
            keys,
            [
                "mamillopontine_distance_mm",
                "pituitary_height_mm",
                "tonsil_below_foramen_magnum_mm",
                "unlisted_thing_mm",
            ],
        )
        skipped = {s["key"]: s["reason"] for s in self.report["skipped"]}
        self.assertIn("corpus_callosum_length_mm", skipped)
        self.assertIn("suprasellar_cistern_mm", skipped)

    def test_comparisons(self):
        by_row = {c["reference"]["id"]: c for c in self.report["comparisons"]}
        self.assertEqual(len(by_row), 19)
        self.assertIs(by_row["aboulezz1985_tonsil_position"]["outside_cutoff"], True)
        self.assertIs(by_row["dobrocky2019_pituitary_height_roc"]["outside_cutoff"], False)
        self.assertIs(by_row["barkovich1986_tonsil_position"]["applies"], True)
        self.assertIsNone(by_row["suzuki1990_pituitary_height_men"]["applies"])
        self.assertIn(
            "not used: this row is for males, and the age or sex was not given",
            by_row["suzuki1990_pituitary_height_men"]["statement"],
        )
        self.assertIsNone(by_row["zhu2026_pituitary_height_children"]["applies"])
        self.assertIs(by_row["tian2016_mamillopontine_distance"]["outside_cutoff"], True)
        self.assertIs(by_row["yildiz2026_mamillopontine_distance"]["outside_cutoff"], True)
        self.assertIs(by_row["dobrocky2019_mamillopontine_distance"]["outside_cutoff"], True)
        self.assertIs(by_row["shah2013_mamillopontine_distance"]["outside_cutoff"], False)
        self.assertIsNone(by_row["dobrocky2019_pituitary_height"]["outside_cutoff"])
        self.assertAlmostEqual(by_row["dobrocky2019_pituitary_height"]["z_score"], 0.4)
        self.assertIs(by_row["barkovich1986_tonsil_position"]["outside_cutoff"], True)
        for entry in self.report["comparisons"]:
            self.assertTrue(entry["reference"]["citation"])
            self.assertTrue(entry["reference"]["url"].startswith("https://"))
            self.assertIn(entry["reference"]["evidence"], ("full text", "abstract"))
        self.assertEqual(
            self.report["outside_published_cutoff"],
            ["mamillopontine_distance_mm", "tonsil_below_foramen_magnum_mm"],
        )
        self.assertEqual(self.report["without_reference"], ["unlisted_thing_mm"])

    def test_bern_is_included_when_a_bern_distance_is_measured(self):
        result = self.report["bern"]
        self.assertEqual(result["points"], 1)
        self.assertEqual((result["min_total"], result["max_total"]), (1, 9))
        self.assertEqual((result["class_min"], result["class_max"]), ("low", "high"))
        self.assertFalse(result["complete"])
        self.assertTrue(any("22%" in c for c in result["caveats"]))

    def test_bern_is_absent_without_bern_inputs(self):
        built = report.build_report({"pituitary_height_mm": 5.0})
        self.assertIsNone(built["bern"])
        self.assertEqual(built["measurements"][0]["method"], "supplied")

    def test_findings_alone_bring_in_bern(self):
        built = report.build_report(
            {"pituitary_height_mm": 5.0}, findings={"pachymeningeal_enhancement": True}
        )
        self.assertEqual(built["bern"]["points"], 2)
        built = report.build_report(
            {"pituitary_height_mm": 5.0}, findings={"pachymeningeal_enhancement": None}
        )
        self.assertIsNone(built["bern"])

    def test_explicit_bern_result_is_used(self):
        given = bern.bern_score(True, True, True, True, True, True)
        built = report.build_report({"pituitary_height_mm": 5.0}, bern=given)
        self.assertEqual(built["bern"]["points"], 9)
        self.assertTrue(built["bern"]["complete"])

    def test_json_round_trip(self):
        text = report.render_json(self.report)
        self.assertEqual(json.loads(text), self.report)


class RenderTextTests(unittest.TestCase):
    def setUp(self):
        self.text = report.render_text(report.build_report(example_result(), spacing_mm=(0.5, 0.5)))
        self.lines = self.text.splitlines()

    def test_header_and_notice(self):
        self.assertEqual(self.lines[0], f"isophoricbrain {isophoricbrain.__version__}")
        self.assertIn("This is not a medical device and does not diagnose.", self.lines[1])
        self.assertIn("Pixel spacing: 0.5 x 0.5 mm", self.lines)

    def test_sections(self):
        for heading in (
            "Measurements",
            "Not measured",
            "Comparison with published values",
            "Outside a published cut-off (worth a specialist's look)",
            "Caveats",
        ):
            self.assertIn(heading, self.lines)
        self.assertTrue(any(line.startswith("Bern score (") for line in self.lines))
        self.assertIn("  unlisted_thing_mm: no row in the reference table", self.lines)

    def test_values_and_sources_are_shown(self):
        self.assertIn("6.02 mm", self.text)
        self.assertIn("outside the published cut-off (<= 6.5 mm; Dobrocky T", self.text)
        self.assertIn("within the published range (cut-off <= 5.5 mm; Shah LM", self.text)
        self.assertIn("https://pubmed.ncbi.nlm.nih.gov/30776059/", self.text)
        self.assertIn("evidence: abstract", self.text)
        self.assertIn("z-score +0.40 against mean 4.9, SD 1.5 mm", self.text)

    def test_source_words_only_appear_as_source_wording(self):
        allowed = ("source wording", "note:")
        for line in self.lines[2:]:
            if VERDICT_WORDS.search(line):
                with self.subTest(line=line):
                    self.assertTrue(line.strip().startswith(allowed), line)

    def test_ascii_only(self):
        self.text.encode("ascii")

    def test_nothing_outside_a_cutoff(self):
        text = report.render_text(report.build_report({"pituitary_height_mm": 5.0}))
        self.assertIn("No measurement is outside a published cut-off in the reference table.", text)
        self.assertNotIn("worth a specialist's look", text)
        self.assertNotIn("Bern score", text)

    def test_empty_report(self):
        text = report.render_text(report.build_report({}))
        self.assertIn("Measurements\n  none", text)
        self.assertIn("does not diagnose", text)


class OtherRenderersTests(unittest.TestCase):
    def test_references_text(self):
        text = report.render_references_text(references.load_references())
        self.assertIn("67 reference row(s).", text)
        self.assertIn("  lead for the clinician: Progressive supranuclear palsy", text)
        self.assertIn("  row is for: ages 30 up to 80", text)
        self.assertIn("suprasellar_cistern_mm  [dobrocky2019_suprasellar_cistern]", text)
        self.assertIn("  cut-off: <= 4.0 mm", text)
        self.assertIn("  mean 6.5, SD 1.9 mm", text)
        self.assertIn("  mean -5.0, SD 1.8 mm", text)
        self.assertIn("  evidence: abstract", text)
        for row in references.load_references():
            self.assertIn(row.url, text)
            self.assertIn(row.citation, text)
        text.encode("ascii")

    def test_comparisons_text(self):
        text = report.render_comparisons_text(
            "suprasellar_cistern_mm", 3.5, references.compare("suprasellar_cistern_mm", 3.5)
        )
        self.assertTrue(text.startswith("suprasellar_cistern_mm = 3.50 mm\n"))
        self.assertIn("outside the published cut-off (<= 4.0 mm;", text)
        self.assertIn("source wording: Bern score item (2 points)", text)
        self.assertIn("z-score -1.58", text)
        self.assertTrue(text.endswith(report.NOTICE))

    def test_bern_text_incomplete(self):
        text = report.render_bern_text(
            bern.bern_score(suprasellar_cistern=3.2, prepontine_cistern=4.6, mamillopontine_distance=7.2)
        )
        self.assertIn("Suprasellar cistern <= 4.0 mm: criterion met (3.20 mm), 2 of 2", text)
        self.assertIn("Mamillopontine distance <= 6.5 mm: criterion not met (7.20 mm), 0 of 1", text)
        self.assertIn("Pachymeningeal enhancement: not assessed (would add 2)", text)
        self.assertIn("Points from assessed items: 3", text)
        self.assertIn("Total: between 3 and 8", text)
        self.assertIn("Class if all unassessed items are absent: intermediate probability", text)
        self.assertIn("Class if all unassessed items are present: high probability", text)
        self.assertIn("Reported, not independently checked from full text", text)
        self.assertTrue(text.endswith(report.NOTICE))

    def test_bern_text_complete(self):
        text = report.render_bern_text(bern.bern_score(True, False, False, True, False, False))
        self.assertIn("Pachymeningeal enhancement: present, 2 of 2", text)
        self.assertIn("Venous sinus engorgement: absent, 0 of 2", text)
        self.assertIn("Total: 3", text)
        self.assertIn("Class: intermediate probability of a spinal CSF leak (total 3 to 4)", text)
        self.assertNotIn("between", text.split("Caveats:")[0])

    def test_bern_text_same_class_either_way(self):
        text = report.render_bern_text(bern.bern_score(True, True, True, None, False, False))
        self.assertIn("Total: between 6 and 7", text)
        self.assertIn("Class: high probability of a spinal CSF leak (total 5 or more), whatever", text)


if __name__ == "__main__":
    unittest.main()
