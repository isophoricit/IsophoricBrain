import re
import unittest

from isophoricbrain import leads, references, report

VERDICT_WORDS = re.compile(r"\b(normal|abnormal|diagnosis|diagnosed|pathologic|pathological)\b", re.I)

HYPOTENSION = "Intracranial hypotension (low spinal fluid pressure, for example from a spinal fluid leak)"
TONSILS = "Low-lying cerebellar tonsils (Chiari I malformation)"
COMPRESSION = "Brainstem compression or deformity where the skull meets the spine"
INVAGINATION = "Basilar invagination (the top of the spine sitting high in the skull base)"
PITUITARY = "Tall pituitary gland (the source names no cause)"
PSP = "Progressive supranuclear palsy"
CISTERNA = "Mega cisterna magna (an enlarged fluid space behind the cerebellum)"
HYPERTENSION = "Idiopathic intracranial hypertension (raised spinal fluid pressure with no cause found)"
SHORT_STATURE = "Short stature in children"
SHORT_CALLOSUM = "Short corpus callosum for the child's age (the source names no cause)"
CEREBRAL_PALSY = "Cerebral palsy (children aged 1 to 6)"


def by_name(built):
    return {lead["condition"]: lead for lead in built["leads"]}


class TableTests(unittest.TestCase):
    def test_conditions_in_table_order(self):
        self.assertEqual(
            leads.conditions(),
            [
                HYPOTENSION,
                TONSILS,
                COMPRESSION,
                INVAGINATION,
                PITUITARY,
                PSP,
                CISTERNA,
                HYPERTENSION,
                SHORT_STATURE,
                SHORT_CALLOSUM,
                CEREBRAL_PALSY,
            ],
        )

    def test_bern_rows_point_to_one_condition(self):
        self.assertEqual(leads.bern_condition(), HYPOTENSION)
        self.assertEqual(leads.bern_condition([]), "")


class BuildLeadsTests(unittest.TestCase):
    def test_nothing_measured(self):
        built = report.build_report({})
        self.assertEqual(len(built["leads"]), 11)
        for lead in built["leads"]:
            self.assertEqual(lead["status"], "not_checked")
            self.assertEqual(lead["why_not_checked"], "not_measured")
            self.assertEqual(lead["age_or_sex_not_given"], [])
            self.assertEqual(lead["weight"], 0)
            self.assertEqual(lead["past_cutoff"], [])
            self.assertEqual(
                [item["measurement"] for item in lead["not_measured"]], lead["measurements_in_table"]
            )
        # With nothing found, the table order is kept.
        self.assertEqual([lead["condition"] for lead in built["leads"]], leads.conditions())

    def test_a_score_condition_needs_the_score_to_make_a_lead(self):
        # One Bern item of 1 point, and a pituitary taller than a single cut-off.
        built = report.build_report({"mamillopontine_distance_mm": 6.0, "pituitary_height_mm": 7.0})
        lead = by_name(built)[HYPOTENSION]
        self.assertEqual(lead["status"], "below_score")
        self.assertEqual(lead["score"]["points_counted"], 1)
        self.assertFalse(lead["score"]["reached"])
        self.assertIn("mamillopontine_distance_mm", lead["measurements_past"])
        self.assertIn("pituitary_height_mm", lead["measurements_past"])
        self.assertIn("not counted as a lead", lead["summary"])
        text = report.render_text(built)
        self.assertIn("Findings below the threshold of a published score, not counted as a lead:", text)
        self.assertIn(leads.SCORE_NOTE, text)
        self.assertIn("Dobrocky", text)

        # Three points from the measured items reach the score's next class.
        built = report.build_report({"suprasellar_cistern_mm": 3.5, "prepontine_cistern_mm": 4.5})
        lead = by_name(built)[HYPOTENSION]
        self.assertEqual(lead["status"], "lead")
        self.assertEqual(lead["score"]["points_counted"], 3)
        self.assertTrue(lead["score"]["reached"])
        self.assertEqual(built["leads"][0]["condition"], HYPOTENSION)

    def test_a_value_past_a_row_outside_the_score_is_listed_without_a_lead(self):
        # No Bern item was measured at all: nothing can be counted.
        built = report.build_report({"pontomesencephalic_angle_deg": 40.0})
        lead = by_name(built)[HYPOTENSION]
        self.assertEqual(lead["status"], "below_score")
        self.assertEqual(lead["score"]["points_counted"], 0)
        self.assertEqual(lead["measurements_past"], ["pontomesencephalic_angle_deg"])

    def test_conditions_without_a_score_keep_the_single_finding_rule(self):
        built = report.build_report({"tonsil_below_foramen_magnum_mm": 7.0})
        lead = by_name(built)[TONSILS]
        self.assertEqual(lead["status"], "lead")
        self.assertIsNone(lead["score"])

    def test_one_finding_is_listed_with_its_source(self):
        built = report.build_report({"suprasellar_cistern_mm": 3.5, "prepontine_cistern_mm": 6.0})
        first = built["leads"][0]
        self.assertEqual(first["condition"], HYPOTENSION)
        self.assertEqual(first["status"], "below_score")
        self.assertEqual(first["measurements_past"], ["suprasellar_cistern_mm"])
        self.assertEqual(first["measurements_checked"], ["suprasellar_cistern_mm", "prepontine_cistern_mm"])
        (finding,) = first["past_cutoff"]
        self.assertEqual(finding["value"], 3.5)
        self.assertEqual(finding["cutoff"], 4.0)
        self.assertEqual(finding["cutoff_direction"], "le")
        self.assertEqual(finding["source_wording"], "Bern score item (2 points)")
        self.assertEqual(finding["evidence"], "full text")
        self.assertEqual(finding["weight"], 1.0)
        self.assertTrue(finding["url"].startswith("https://pubmed.ncbi.nlm.nih.gov/"))
        self.assertIn("Dobrocky", finding["citation"])
        (within,) = first["within_cutoff"]
        self.assertEqual(within["measurement"], "prepontine_cistern_mm")
        self.assertEqual(
            [item["measurement"] for item in first["not_measured"]],
            ["mamillopontine_distance_mm", "pituitary_height_mm", "pontomesencephalic_angle_deg"],
        )
        self.assertEqual(first["bern"]["min_total"], 2)
        self.assertFalse(first["bern"]["complete"])
        self.assertEqual([lead["status"] for lead in built["leads"][1:]], ["not_checked"] * 10)

    def test_not_measured_gives_the_reason(self):
        built = report.build_report(
            {"suprasellar_cistern_mm": 3.5},
        )
        lead = by_name(built)[HYPOTENSION]
        self.assertEqual(
            {item["measurement"]: item["reason"] for item in lead["not_measured"]}["pituitary_height_mm"],
            "not placed",
        )
        skipped = [{"key": "pituitary_height_mm", "reason": "no pixel size given"}]
        again = leads.build_leads(built["comparisons"], skipped, built["bern"])
        reasons = {item["measurement"]: item["reason"] for item in again[0]["not_measured"]}
        self.assertEqual(reasons["pituitary_height_mm"], "no pixel size given")

    def test_full_text_goes_before_abstract_only(self):
        # One measurement past a cut-off each: the tonsil rows are abstracts,
        # the retrocerebellar rows were read in full.
        built = report.build_report(
            {"tonsil_below_foramen_magnum_mm": 5.5, "retrocerebellar_csf_ap_mm": 12.0}, age_years=40
        )
        found = [lead for lead in built["leads"] if lead["status"] == "lead"]
        self.assertEqual([lead["condition"] for lead in found], [CISTERNA, TONSILS])
        self.assertEqual([lead["weight"] for lead in found], [1.0, 0.7])

    def test_a_measurement_counts_once_however_many_rows_it_is_past(self):
        built = report.build_report({"tonsil_below_foramen_magnum_mm": 7.0})
        lead = by_name(built)[TONSILS]
        # The two rows for any age; the four rows for an age range wait on the age.
        self.assertEqual(len(lead["past_cutoff"]), 2)
        self.assertEqual(len(lead["age_or_sex_not_given"]), 4)
        self.assertEqual(lead["measurements_past"], ["tonsil_below_foramen_magnum_mm"])
        self.assertEqual(lead["weight"], 0.7)

    def test_a_row_for_an_age_that_was_not_given_makes_no_lead(self):
        value = {"corpus_callosum_length_mm": 60.0}
        # No age: 60 mm is under the 3rd percentile of the rows for ages 12
        # to 15, but nobody said the person is a child.
        unknown = report.build_report(value)
        lead = by_name(unknown)[SHORT_CALLOSUM]
        self.assertEqual(lead["status"], "not_checked")
        self.assertEqual(lead["why_not_checked"], "age_or_sex_not_given")
        self.assertEqual(lead["past_cutoff"], [])
        self.assertEqual(lead["within_cutoff"], [])
        self.assertEqual(lead["not_measured"], [])
        self.assertEqual(len(lead["age_or_sex_not_given"]), 19)
        self.assertEqual(
            [entry["row"] for entry in lead["age_or_sex_not_given"] if entry["past"]],
            ["garel2011_corpus_callosum_length_age_" + str(age) for age in (12, 13, 14, 15)],
        )
        self.assertEqual(unknown["outside_published_cutoff"], [])
        self.assertEqual(
            lead["summary"],
            "The table has 1 measurement for this; its rows for what was taken are for a set age "
            "or sex, which was not given.",
        )
        text = report.render_text(unknown)
        self.assertIn("  Not checked, because the rows are for a set age or sex that was not given:", text)
        self.assertIn("    " + leads.NOT_GIVEN_NOTE, text)
        self.assertIn("(4 of 19 are past the cut-off of the row)", text)
        self.assertIn("- not used, rows for a set age or sex that was not given: garel2011_", text)

        # An adult: the child rows are for another age.
        adult = report.build_report(value, age_years=45)
        lead = by_name(adult)[SHORT_CALLOSUM]
        self.assertEqual(lead["status"], "not_checked")
        self.assertEqual(lead["why_not_checked"], "other_age_or_sex")
        self.assertEqual(len(lead["not_for_this_person"]), 19)
        self.assertEqual(
            lead["summary"],
            "The table has 1 measurement for this; its rows for what was taken are for another age or sex.",
        )
        self.assertIn("  Not checked, because the rows are for another age or sex:", report.render_text(adult))

        # A child of 13: the row for that age is used, and only that one.
        child = report.build_report(value, age_years=13)
        lead = by_name(child)[SHORT_CALLOSUM]
        self.assertEqual(lead["status"], "lead")
        self.assertEqual(
            [entry["row"] for entry in lead["past_cutoff"]], ["garel2011_corpus_callosum_length_age_13"]
        )
        self.assertEqual(child["outside_published_cutoff"], ["corpus_callosum_length_mm"])
        # At 4 the same length is within both child cut-offs, and is compared
        # with the mean of the children of that age.
        small = report.build_report({"corpus_callosum_length_mm": 60.0}, age_years=4.5)
        self.assertEqual(by_name(small)[SHORT_CALLOSUM]["status"], "within")
        self.assertEqual(by_name(small)[CEREBRAL_PALSY]["status"], "within")
        used = [c["reference"]["id"] for c in small["comparisons"] if c["applies"] is True]
        self.assertEqual(
            used,
            [
                "pmc6737445_corpus_callosum_length",
                "garel2011_corpus_callosum_length_age_4",
                "jannatdoust2026_corpus_callosum_length_age_4",
                "jannatdoust2026_corpus_callosum_length_cutoff",
            ],
        )

    def test_more_measurements_past_a_cutoff_outweigh_fewer(self):
        built = report.build_report(
            {
                "midbrain_diameter_mm": 9.0,
                "midbrain_pons_ratio": 0.5,
                "retrocerebellar_csf_ap_mm": 12.0,
            }
        )
        found = [lead for lead in built["leads"] if lead["status"] == "lead"]
        self.assertEqual([lead["condition"] for lead in found], [PSP, CISTERNA])
        self.assertEqual(found[0]["weight"], 2.0)

    def test_rows_for_another_age_or_sex_are_not_applied(self):
        built = report.build_report({"tonsil_below_foramen_magnum_mm": 4.5}, age_years=45, sex="female")
        lead = by_name(built)[TONSILS]
        self.assertEqual(
            [entry["row"] for entry in lead["past_cutoff"]],
            ["barkovich1986_tonsil_position", "mikulis1992_tonsil_position_age_30_79"],
        )
        self.assertEqual([entry["row"] for entry in lead["within_cutoff"]], ["aboulezz1985_tonsil_position"])
        self.assertEqual(
            [entry["row"] for entry in lead["not_for_this_person"]],
            [
                "mikulis1992_tonsil_position_age_0_9",
                "mikulis1992_tonsil_position_age_10_29",
                "mikulis1992_tonsil_position_age_80_89",
            ],
        )
        # A child of 5 at 4.5 mm is under the 6 mm criterion for that age, but
        # still past the cut-off of the row that is for any age.
        child = by_name(report.build_report({"tonsil_below_foramen_magnum_mm": 4.5}, age_years=5))[TONSILS]
        self.assertEqual([entry["row"] for entry in child["past_cutoff"]], ["barkovich1986_tonsil_position"])

    def test_a_row_for_the_other_sex_does_not_make_a_lead(self):
        value = {"pituitary_height_mm": 8.5}
        self.assertEqual(by_name(report.build_report(value, sex="male"))[PITUITARY]["status"], "lead")
        female = by_name(report.build_report(value, sex="female"))[PITUITARY]
        self.assertEqual(female["status"], "within")
        self.assertEqual(
            [e["row"] for e in female["not_for_this_person"]],
            ["suzuki1990_pituitary_height_men", "elster1990_pituitary_height_teenage_boys"],
        )
        # Sex and age not given: the rows are listed, marked as waiting on
        # them, and make no lead.
        unknown = by_name(report.build_report(value))[PITUITARY]
        self.assertEqual(unknown["status"], "not_checked")
        self.assertEqual(unknown["why_not_checked"], "age_or_sex_not_given")
        self.assertEqual(unknown["past_cutoff"], [])
        waiting = {entry["row"]: entry for entry in unknown["age_or_sex_not_given"]}
        self.assertEqual(len(waiting), 4)
        entry = waiting["suzuki1990_pituitary_height_men"]
        self.assertIsNone(entry["applies"])
        self.assertIs(entry["past"], True)
        self.assertEqual(entry["for_whom"], "males")
        self.assertIs(waiting["suzuki1990_pituitary_height_women"]["past"], False)
        built = report.build_report(value, sex="female")
        self.assertNotIn("pituitary_height_mm", [])
        outside = built["outside_published_cutoff"]
        self.assertEqual(outside, ["pituitary_height_mm"])  # the Dobrocky row, which is for anyone

    def test_only_a_row_for_someone_else_leaves_the_condition_unchecked(self):
        custom = _custom_rows(
            "a,x_mm,mm,,,,3,gt,m,Some source,https://example.org/,abstract,,Thing,,,female\n"
        )
        comparisons = [
            report.comparison_to_dict(c, sex="male") for c in references.compare("x_mm", 5.0, custom)
        ]
        (lead,) = leads.build_leads(comparisons, references=custom)
        self.assertEqual(lead["status"], "not_checked")
        self.assertEqual(lead["not_measured"], [])
        self.assertEqual(len(lead["not_for_this_person"]), 1)

    def test_findings_judged_by_eye(self):
        built = report.build_report(
            {"suprasellar_cistern_mm": 6.0, "prepontine_cistern_mm": 6.0, "mamillopontine_distance_mm": 7.5},
            findings={"venous_sinus_engorgement": True, "subdural_fluid_collection": False},
        )
        first = built["leads"][0]
        self.assertEqual(first["condition"], HYPOTENSION)
        # Two points: the source reads that as a low likelihood, so no lead.
        self.assertEqual(first["status"], "below_score")
        self.assertEqual(first["past_cutoff"], [])
        self.assertEqual([item["label"] for item in first["judged_by_eye"]], ["Venous sinus engorgement"])
        self.assertEqual(first["weight"], 1.0)
        self.assertEqual(first["bern"]["min_total"], 2)

    def test_bern_class_when_complete(self):
        built = report.build_report(
            {"suprasellar_cistern_mm": 3.0, "prepontine_cistern_mm": 4.0, "mamillopontine_distance_mm": 6.0},
            findings={
                "pachymeningeal_enhancement": True,
                "venous_sinus_engorgement": True,
                "subdural_fluid_collection": False,
            },
        )
        first = built["leads"][0]
        self.assertTrue(first["bern"]["complete"])
        self.assertEqual(first["bern"]["min_total"], 8)
        self.assertEqual(first["bern"]["class_min"], "high")
        self.assertEqual(first["weight"], 5.0)

    def test_bad_age_and_sex(self):
        for bad in (-1, 131, float("nan")):
            with self.assertRaises(ValueError):
                report.build_report({}, age_years=bad)
        with self.assertRaises(ValueError):
            report.build_report({}, sex="woman")


def _custom_rows(body):
    import os
    import tempfile

    header = (
        "id,measurement,unit,population,mean,sd,cutoff,cutoff_direction,meaning,citation,url,"
        "evidence,notes,condition,age_min,age_max,sex\n"
    )
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "table.csv")
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(header + body)
        return references.load_references(path)


class TextTests(unittest.TestCase):
    def setUp(self):
        self.built = report.build_report(
            {
                "suprasellar_cistern_mm": 3.5,
                "prepontine_cistern_mm": 6.0,
                "pontomesencephalic_angle_deg": 48,
                "tonsil_below_foramen_magnum_mm": 4.5,
                "pituitary_height_mm": 8.5,
            },
            findings={"venous_sinus_engorgement": True},
            age_years=45,
            sex="female",
        )
        self.text = report.render_text(self.built)
        self.lines = self.text.splitlines()
        start = self.lines.index("Leads for the clinician")
        self.section = self.lines[start : self.lines.index("Caveats")]

    def test_section_and_note(self):
        self.assertIn("  " + leads.LEADS_NOTE, self.section)
        self.assertIn("  " + leads.ORDER_NOTE, self.section)
        self.assertIn("not diagnoses", leads.LEADS_NOTE)
        self.assertIn("does not rule the condition out", leads.LEADS_NOTE)
        self.assertIn("not a probability", leads.ORDER_NOTE)

    def test_leads_are_numbered_in_order(self):
        self.assertIn(f"  1. {HYPOTENSION}", self.section)
        self.assertIn(f"  2. {TONSILS}", self.section)
        self.assertLess(
            self.section.index(f"  1. {HYPOTENSION}"), self.section.index(f"  2. {TONSILS}")
        )

    def test_each_finding_shows_value_cutoff_and_source(self):
        text = "\n".join(self.section)
        self.assertIn("- suprasellar_cistern_mm = 3.50 mm (margin not known) (cut-off <= 4.0 mm)", text)
        self.assertIn("source wording: Bern score item (2 points)", text)
        self.assertIn("(evidence: full text); https://pubmed.ncbi.nlm.nih.gov/30776059/", text)
        self.assertIn("(evidence: abstract); https://pubmed.ncbi.nlm.nih.gov/3096099/", text)
        self.assertIn("Judged by eye and marked present:", text)
        self.assertIn("- Venous sinus engorgement", text)
        self.assertIn("Not measured, so not ruled in or out: mamillopontine_distance_mm", text)
        self.assertIn("Rows for another age or sex, not applied: mikulis1992_tonsil_position_age_0_9", text)
        self.assertIn("Bern score: between 4 and 8; see the Bern score section", text)

    def test_checked_and_not_checked_lists(self):
        text = "\n".join(self.section)
        self.assertIn("  Checked, with nothing past a published cut-off:", self.section)
        self.assertIn(f"    - {PITUITARY} (taken: pituitary_height_mm)", self.section)
        self.assertIn("  Not checked, because none of their measurements was taken:", self.section)
        self.assertIn(f"    - {PSP} (needs: midbrain_diameter_mm, midbrain_pons_ratio)", self.section)
        self.assertIn(f"    - {CISTERNA} (needs: retrocerebellar_csf_ap_mm)", text)

    def test_person_line(self):
        self.assertIn("Person scanned: age 45, female", self.lines)
        self.assertNotIn("Person scanned", report.render_text(report.build_report({})))

    def test_no_lead(self):
        text = report.render_text(report.build_report({"suprasellar_cistern_mm": 6.0}))
        self.assertIn("  No measurement taken is past a cut-off that a source links to a condition.", text)
        self.assertNotIn(leads.ORDER_NOTE, text)
        self.assertIn(f"    - {HYPOTENSION} (taken: suprasellar_cistern_mm; not measured: ", text)

    def test_program_wording_has_no_verdict_words(self):
        allowed = ("source wording", "note:")
        for line in self.section:
            if VERDICT_WORDS.search(line):
                with self.subTest(line=line):
                    self.assertTrue(line.strip().startswith(allowed), line)
        for text in (leads.LEADS_NOTE.replace("not diagnoses", ""), leads.ORDER_NOTE):
            self.assertIsNone(VERDICT_WORDS.search(text), text)
        self.assertNotIn("risk factor", self.text.lower())

    def test_ascii_only(self):
        self.text.encode("ascii")

    def test_summary_line(self):
        lead = by_name(self.built)[HYPOTENSION]
        self.assertEqual(
            leads.summary_line(lead),
            "The table has 5 measurements for this; 3 of the 4 taken are past a published cut-off. "
            "1 finding judged by eye marked present.",
        )
        self.assertEqual(
            leads.summary_line(by_name(self.built)[TONSILS]),
            "The table has 1 measurement for this; the 1 taken is past a published cut-off.",
        )
        self.assertEqual(
            leads.summary_line(by_name(self.built)[PSP]),
            "The table has 2 measurements for this; none of them was taken.",
        )


if __name__ == "__main__":
    unittest.main()
