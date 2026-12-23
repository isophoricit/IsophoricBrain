import dataclasses
import os
import tempfile
import unittest

from isophoricbrain import references

# (mean, sd, cutoff, cutoff_direction, evidence) for every row of the shipped
# table, keyed by row id. A change to the table must be made here too, with
# its source.
EXPECTED = {
    "dobrocky2019_suprasellar_cistern": ("suprasellar_cistern_mm", 6.5, 1.9, 4.0, "le", "full text"),
    "dobrocky2019_prepontine_cistern": ("prepontine_cistern_mm", 6.1, 1.5, 5.0, "le", "full text"),
    "dobrocky2019_mamillopontine_distance": ("mamillopontine_distance_mm", 7.5, 1.1, 6.5, "le", "full text"),
    "dobrocky2019_pituitary_height": ("pituitary_height_mm", 4.9, 1.5, None, "", "full text"),
    "dobrocky2019_pontomesencephalic_angle": ("pontomesencephalic_angle_deg", 60.4, 7.3, None, "", "full text"),
    "shah2013_mamillopontine_distance": ("mamillopontine_distance_mm", 7.0, 1.3, 5.5, "le", "abstract"),
    "shah2013_pontomesencephalic_angle": ("pontomesencephalic_angle_deg", 65.0, 9.9, 50.0, "le", "abstract"),
    "barkovich1986_tonsil_position": ("tonsil_below_foramen_magnum_mm", None, None, 5.0, "gt", "abstract"),
    "pmc5748419_clivo_axial_angle": ("clivo_axial_angle_deg", 158.2, 9.8, 135.0, "lt", "full text"),
    "grabb1999_pb_c2_distance": ("pb_c2_distance_mm", None, None, 9.0, "ge", "abstract"),
    "pmid24313675_pb_c2_distance": ("pb_c2_distance_mm", 6.5, 2.1, None, "", "abstract"),
    "pmid19070699_dens_above_mcrae": ("dens_above_mcrae_mm", -5.0, 1.8, 0.0, "gt", "abstract"),
    "tsunoda1997_pituitary_height_women": ("pituitary_height_mm", 5.35, 1.2, None, "", "abstract"),
    "tsunoda1997_pituitary_height_men": ("pituitary_height_mm", 4.93, 1.0, None, "", "abstract"),
    "pmc6737445_corpus_callosum_length": ("corpus_callosum_length_mm", 68.0, 5.0, None, "", "full text"),
    "pmc6737445_corpus_callosum_genu_thickness": ("corpus_callosum_genu_thickness_mm", 10.7, 1.8, None, "", "full text"),
    "pmc6737445_corpus_callosum_height": ("corpus_callosum_height_mm", 24.7, 3.0, None, "", "full text"),
    "massey2013_midbrain_diameter": ("midbrain_diameter_mm", None, None, 9.35, "lt", "abstract"),
    "massey2013_midbrain_pons_ratio": ("midbrain_pons_ratio", None, None, 0.52, "lt", "abstract"),
    "pmc12665488_retrocerebellar_csf": ("retrocerebellar_csf_ap_mm", None, None, 10.0, "gt", "full text"),
}


class TableTests(unittest.TestCase):
    def setUp(self):
        self.rows = references.load_references()

    def test_twenty_rows_with_unique_ids(self):
        self.assertEqual(len(self.rows), 20)
        self.assertEqual(len({row.id for row in self.rows}), 20)

    def test_rows_are_frozen(self):
        with self.assertRaises(dataclasses.FrozenInstanceError):
            self.rows[0].mean = 1.0

    def test_every_row_has_source_and_evidence(self):
        for row in self.rows:
            with self.subTest(row=row.id):
                self.assertTrue(row.citation)
                self.assertTrue(
                    row.url.startswith("https://pubmed.ncbi.nlm.nih.gov/")
                    or row.url.startswith("https://pmc.ncbi.nlm.nih.gov/articles/PMC")
                )
                self.assertIn(row.evidence, ("full text", "abstract"))
                self.assertTrue(row.unit)
                self.assertTrue(row.has_cutoff or row.has_distribution)
                if row.has_cutoff:
                    self.assertIn(row.cutoff_direction, ("le", "lt", "ge", "gt"))
                    self.assertTrue(row.meaning)
                else:
                    self.assertEqual(row.cutoff_direction, "")

    def test_values_match_the_expected_table(self):
        self.assertEqual({row.id for row in self.rows}, set(EXPECTED))
        for row in self.rows:
            with self.subTest(row=row.id):
                measurement, mean, sd, cutoff, direction, evidence = EXPECTED[row.id]
                self.assertEqual(row.measurement, measurement)
                self.assertEqual(row.mean, mean)
                self.assertEqual(row.sd, sd)
                self.assertEqual(row.cutoff, cutoff)
                self.assertEqual(row.cutoff_direction, direction)
                self.assertEqual(row.evidence, evidence)

    def test_units(self):
        for row in self.rows:
            with self.subTest(row=row.id):
                if row.measurement.endswith("_mm"):
                    self.assertEqual(row.unit, "mm")
                elif row.measurement.endswith("_deg"):
                    self.assertEqual(row.unit, "deg")
                else:
                    self.assertEqual(row.unit, "ratio")

    def test_find(self):
        self.assertEqual(
            [row.id for row in references.find("pituitary_height_mm")],
            [
                "dobrocky2019_pituitary_height",
                "tsunoda1997_pituitary_height_women",
                "tsunoda1997_pituitary_height_men",
            ],
        )
        self.assertEqual(len(references.find("mamillopontine_distance_mm")), 2)
        self.assertEqual(references.find("no_such_measurement"), [])

    def test_measurement_keys(self):
        keys = references.measurement_keys()
        self.assertEqual(len(keys), 15)
        self.assertEqual(keys[0], "suprasellar_cistern_mm")
        self.assertEqual(len(set(keys)), len(keys))

    def test_unit_for(self):
        self.assertEqual(references.unit_for("pituitary_height_mm"), "mm")
        self.assertEqual(references.unit_for("midbrain_pons_ratio"), "ratio")
        self.assertEqual(references.unit_for("some_new_angle_deg"), "deg")
        self.assertEqual(references.unit_for("something"), "")


class CompareTests(unittest.TestCase):
    def test_every_cutoff_at_and_around(self):
        step = 0.001
        expected = {
            # direction: (below, at, above)
            "le": (True, True, False),
            "lt": (True, False, False),
            "ge": (False, True, True),
            "gt": (False, False, True),
        }
        checked = 0
        for row in references.load_references():
            if not row.has_cutoff:
                continue
            checked += 1
            for offset, want in zip((-step, 0.0, step), expected[row.cutoff_direction]):
                with self.subTest(row=row.id, offset=offset):
                    results = references.compare(row.measurement, row.cutoff + offset)
                    match = [r for r in results if r.reference.id == row.id]
                    self.assertEqual(len(match), 1)
                    self.assertIs(match[0].flagged, want)
        self.assertEqual(checked, 12)

    def test_named_cutoffs(self):
        def flags(key, value):
            return {r.reference.id: r.flagged for r in references.compare(key, value)}

        self.assertTrue(flags("suprasellar_cistern_mm", 4.0)["dobrocky2019_suprasellar_cistern"])
        self.assertFalse(flags("suprasellar_cistern_mm", 4.1)["dobrocky2019_suprasellar_cistern"])
        self.assertTrue(flags("prepontine_cistern_mm", 5.0)["dobrocky2019_prepontine_cistern"])
        self.assertFalse(flags("prepontine_cistern_mm", 5.01)["dobrocky2019_prepontine_cistern"])
        self.assertFalse(flags("tonsil_below_foramen_magnum_mm", 5.0)["barkovich1986_tonsil_position"])
        self.assertTrue(flags("tonsil_below_foramen_magnum_mm", 5.1)["barkovich1986_tonsil_position"])
        self.assertFalse(flags("clivo_axial_angle_deg", 135)["pmc5748419_clivo_axial_angle"])
        self.assertTrue(flags("clivo_axial_angle_deg", 134.9)["pmc5748419_clivo_axial_angle"])
        self.assertTrue(flags("pb_c2_distance_mm", 9.0)["grabb1999_pb_c2_distance"])
        self.assertFalse(flags("pb_c2_distance_mm", 8.9)["grabb1999_pb_c2_distance"])
        self.assertFalse(flags("dens_above_mcrae_mm", 0)["pmid19070699_dens_above_mcrae"])
        self.assertTrue(flags("dens_above_mcrae_mm", 0.5)["pmid19070699_dens_above_mcrae"])
        self.assertFalse(flags("dens_above_mcrae_mm", -5.0)["pmid19070699_dens_above_mcrae"])
        self.assertTrue(flags("midbrain_diameter_mm", 9.3)["massey2013_midbrain_diameter"])
        self.assertFalse(flags("midbrain_diameter_mm", 9.35)["massey2013_midbrain_diameter"])
        self.assertTrue(flags("midbrain_pons_ratio", 0.5)["massey2013_midbrain_pons_ratio"])
        self.assertFalse(flags("midbrain_pons_ratio", 0.52)["massey2013_midbrain_pons_ratio"])
        self.assertFalse(flags("retrocerebellar_csf_ap_mm", 10)["pmc12665488_retrocerebellar_csf"])
        self.assertTrue(flags("retrocerebellar_csf_ap_mm", 10.5)["pmc12665488_retrocerebellar_csf"])

    def test_two_sources_can_disagree(self):
        results = {r.reference.id: r for r in references.compare("mamillopontine_distance_mm", 6.0)}
        self.assertTrue(results["dobrocky2019_mamillopontine_distance"].flagged)
        self.assertFalse(results["shah2013_mamillopontine_distance"].flagged)

    def test_z_scores(self):
        results = {r.reference.id: r for r in references.compare("pituitary_height_mm", 6.4)}
        self.assertAlmostEqual(results["dobrocky2019_pituitary_height"].z_score, 1.0)
        self.assertAlmostEqual(results["tsunoda1997_pituitary_height_women"].z_score, 0.875)
        self.assertAlmostEqual(results["tsunoda1997_pituitary_height_men"].z_score, 1.47)
        for result in results.values():
            self.assertIsNone(result.flagged)

    def test_row_without_distribution_has_no_z_score(self):
        (result,) = references.compare("tonsil_below_foramen_magnum_mm", 2.0)
        self.assertIsNone(result.z_score)
        self.assertFalse(result.flagged)

    def test_negative_mean(self):
        (result,) = references.compare("dens_above_mcrae_mm", -6.8)
        self.assertAlmostEqual(result.z_score, -1.0)

    def test_unknown_measurement_and_bad_value(self):
        self.assertEqual(references.compare("no_such_measurement", 1.0), [])
        with self.assertRaises(ValueError):
            references.compare("pituitary_height_mm", float("nan"))


class LoaderValidationTests(unittest.TestCase):
    HEADER = "id,measurement,unit,population,mean,sd,cutoff,cutoff_direction,meaning,citation,url,evidence,notes\n"

    def load(self, body, header=None):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "table.csv")
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write((self.HEADER if header is None else header) + body)
            return references.load_references(path)

    def test_valid_custom_table(self):
        rows = self.load("a,x_mm,mm,,1,2,3,lt,m,Some source,https://example.org/,abstract,\n")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].cutoff, 3.0)
        (result,) = references.compare("x_mm", 2.0, rows)
        self.assertTrue(result.flagged)
        self.assertAlmostEqual(result.z_score, 0.5)

    def test_rejects_missing_source(self):
        with self.assertRaises(ValueError):
            self.load("a,x_mm,mm,,1,2,,,,,https://example.org/,abstract,\n")
        with self.assertRaises(ValueError):
            self.load("a,x_mm,mm,,1,2,,,,Some source,,abstract,\n")

    def test_rejects_bad_evidence_direction_number_and_duplicates(self):
        with self.assertRaises(ValueError):
            self.load("a,x_mm,mm,,1,2,,,,Some source,https://example.org/,memory,\n")
        with self.assertRaises(ValueError):
            self.load("a,x_mm,mm,,1,2,3,below,m,Some source,https://example.org/,abstract,\n")
        with self.assertRaises(ValueError):
            self.load("a,x_mm,mm,,1,2,,lt,m,Some source,https://example.org/,abstract,\n")
        with self.assertRaises(ValueError):
            self.load("a,x_mm,mm,,one,2,,,,Some source,https://example.org/,abstract,\n")
        row = "a,x_mm,mm,,1,2,,,,Some source,https://example.org/,abstract,\n"
        with self.assertRaises(ValueError):
            self.load(row + row)

    def test_rejects_missing_column(self):
        with self.assertRaises(ValueError):
            self.load("a,x_mm\n", header="id,measurement\n")


if __name__ == "__main__":
    unittest.main()
