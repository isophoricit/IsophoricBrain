import dataclasses
import os
import re
import tempfile
import unittest

from isophoricbrain import references

# A condition name is the program's own wording, so it carries no verdict word.
VERDICT_WORDS = re.compile(r"\b(normal|abnormal|diagnosis|diagnosed|pathologic|pathological)\b", re.I)

# (mean, sd, cutoff, cutoff_direction, evidence) for every row of the shipped
# table, keyed by row id. A change to the table must be made here too, with
# its source.
EXPECTED = {
    "dobrocky2019_suprasellar_cistern": ("suprasellar_cistern_mm", 6.5, 1.9, 4.0, "le", "full text"),
    "dobrocky2019_prepontine_cistern": ("prepontine_cistern_mm", 6.1, 1.5, 5.0, "le", "full text"),
    "dobrocky2019_mamillopontine_distance": ("mamillopontine_distance_mm", 7.5, 1.1, 6.5, "le", "full text"),
    "dobrocky2019_pituitary_height": ("pituitary_height_mm", 4.9, 1.5, None, "", "full text"),
    "dobrocky2019_pituitary_height_roc": ("pituitary_height_mm", None, None, 6.5, "ge", "full text"),
    "dobrocky2019_pontomesencephalic_angle": ("pontomesencephalic_angle_deg", 60.4, 7.3, None, "", "full text"),
    "dobrocky2019_pontomesencephalic_angle_roc": ("pontomesencephalic_angle_deg", None, None, 52.0, "le", "full text"),
    "shah2013_mamillopontine_distance": ("mamillopontine_distance_mm", 7.0, 1.3, 5.5, "le", "abstract"),
    "shah2013_pontomesencephalic_angle": ("pontomesencephalic_angle_deg", 65.0, 9.9, 50.0, "le", "abstract"),
    "houk2022_pontomesencephalic_angle": ("pontomesencephalic_angle_deg", None, None, 45.0, "lt", "abstract"),
    "barkovich1986_tonsil_position": ("tonsil_below_foramen_magnum_mm", None, None, 3.0, "gt", "abstract"),
    "aboulezz1985_tonsil_position": ("tonsil_below_foramen_magnum_mm", -2.9, 3.4, 5.0, "gt", "abstract"),
    "mikulis1992_tonsil_position_age_0_9": ("tonsil_below_foramen_magnum_mm", None, None, 6.0, "ge", "abstract"),
    "mikulis1992_tonsil_position_age_10_29": ("tonsil_below_foramen_magnum_mm", None, None, 5.0, "ge", "abstract"),
    "mikulis1992_tonsil_position_age_30_79": ("tonsil_below_foramen_magnum_mm", None, None, 4.0, "ge", "abstract"),
    "mikulis1992_tonsil_position_age_80_89": ("tonsil_below_foramen_magnum_mm", None, None, 3.0, "ge", "abstract"),
    "pmc5748419_clivo_axial_angle": ("clivo_axial_angle_deg", 158.2, 9.8, 135.0, "lt", "full text"),
    "bollo2012_clivo_axial_angle": ("clivo_axial_angle_deg", None, None, 125.0, "lt", "abstract"),
    "ma2019_clivo_axial_angle": ("clivo_axial_angle_deg", None, None, 138.5, "lt", "full text"),
    "grabb1999_pb_c2_distance": ("pb_c2_distance_mm", None, None, 9.0, "ge", "abstract"),
    "eser2026_pb_c2_distance": ("pb_c2_distance_mm", None, None, 7.78, "gt", "full text"),
    "pmid24313675_pb_c2_distance": ("pb_c2_distance_mm", 6.5, 2.1, None, "", "abstract"),
    "pmid19070699_dens_above_mcrae": ("dens_above_mcrae_mm", -5.0, 1.8, 0.0, "gt", "abstract"),
    "tsunoda1997_pituitary_height_women": ("pituitary_height_mm", 5.35, 1.2, None, "", "abstract"),
    "tsunoda1997_pituitary_height_men": ("pituitary_height_mm", 4.93, 1.0, None, "", "abstract"),
    "suzuki1990_pituitary_height_women": ("pituitary_height_mm", None, None, 9.0, "ge", "abstract"),
    "suzuki1990_pituitary_height_men": ("pituitary_height_mm", None, None, 8.0, "ge", "abstract"),
    "pmc6737445_corpus_callosum_length": ("corpus_callosum_length_mm", 68.0, 5.0, None, "", "full text"),
    "pmc6737445_corpus_callosum_genu_thickness": ("corpus_callosum_genu_thickness_mm", 10.7, 1.8, None, "", "full text"),
    "pmc6737445_corpus_callosum_height": ("corpus_callosum_height_mm", 24.7, 3.0, None, "", "full text"),
    "massey2013_midbrain_diameter": ("midbrain_diameter_mm", None, None, 9.35, "lt", "abstract"),
    "constantinides2025_midbrain_diameter": ("midbrain_diameter_mm", None, None, 10.2, "le", "full text"),
    "massey2013_midbrain_pons_ratio": ("midbrain_pons_ratio", None, None, 0.52, "lt", "abstract"),
    "kannenberg2021_midbrain_pons_ratio": ("midbrain_pons_ratio", None, None, 0.54, "le", "full text"),
    "pmc12665488_retrocerebellar_csf": ("retrocerebellar_csf_ap_mm", None, None, 10.0, "gt", "full text"),
    "pishjoo2025_retrocerebellar_csf": ("retrocerebellar_csf_ap_mm", None, None, 10.0, "gt", "full text"),
    "tian2016_mamillopontine_distance": ("mamillopontine_distance_mm", 6.9, 1.1, 6.4, "lt", "abstract"),
    "tian2016_pontomesencephalic_angle": ("pontomesencephalic_angle_deg", 61.0, 6.1, 51.7, "lt", "abstract"),
    "yildiz2026_mamillopontine_distance": ("mamillopontine_distance_mm", None, None, 6.35, "lt", "abstract"),
    "zhu2026_pituitary_height_children": ("pituitary_height_mm", None, None, 4.58, "le", "full text"),
    "elster1990_pituitary_height_under_12": ("pituitary_height_mm", None, None, 6.0, "gt", "abstract"),
    "elster1990_pituitary_height_teenage_boys": ("pituitary_height_mm", None, None, 7.0, "gt", "abstract"),
    "jannatdoust2026_corpus_callosum_length_age_1": ("corpus_callosum_length_mm", 57.04, 6.94, None, "", "full text"),
    "jannatdoust2026_corpus_callosum_length_age_2": ("corpus_callosum_length_mm", 61.75, 4.16, None, "", "full text"),
    "jannatdoust2026_corpus_callosum_length_age_3": ("corpus_callosum_length_mm", 62.86, 4.39, None, "", "full text"),
    "jannatdoust2026_corpus_callosum_length_age_4": ("corpus_callosum_length_mm", 63.45, 3.8, None, "", "full text"),
    "jannatdoust2026_corpus_callosum_length_age_5": ("corpus_callosum_length_mm", 64.69, 4.3, None, "", "full text"),
    "jannatdoust2026_corpus_callosum_length_cutoff": ("corpus_callosum_length_mm", None, None, 56.5, "lt", "full text"),
}

# Garel 2011, Table 3, the straight front-to-back length of the corpus
# callosum: age in years -> 3rd percentile in mm. Each age has its own row,
# used from that age up to the next age of the table (the last one up to 16).
GAREL_THIRD_PERCENTILE = {
    0: 36.8, 0.5: 43.7, 1: 47.9, 1.5: 50.6, 2: 52.4, 2.5: 53.6, 3: 54.4, 4: 55.5, 5: 56.2, 6: 56.8,
    7: 57.4, 8: 57.9, 9: 58.5, 10: 59.1, 11: 59.7, 12: 60.4, 13: 61.0, 14: 61.7, 15: 62.5,
}
_GAREL_AGES = sorted(GAREL_THIRD_PERCENTILE)
GAREL_ROWS = {
    "garel2011_corpus_callosum_length_age_" + format(age, "g").replace(".", "_"): (
        float(age),
        float(_GAREL_AGES[index + 1]) if index + 1 < len(_GAREL_AGES) else 16.0,
        GAREL_THIRD_PERCENTILE[age],
    )
    for index, age in enumerate(_GAREL_AGES)
}
for _row_id, (_low, _high, _cutoff) in GAREL_ROWS.items():
    EXPECTED[_row_id] = ("corpus_callosum_length_mm", None, None, _cutoff, "lt", "full text")

# Whom the rows that are not for everyone are for: (age_min, age_max, sex).
EXPECTED_FOR_WHOM = {
    "mikulis1992_tonsil_position_age_0_9": (0.0, 10.0, ""),
    "mikulis1992_tonsil_position_age_10_29": (10.0, 30.0, ""),
    "mikulis1992_tonsil_position_age_30_79": (30.0, 80.0, ""),
    "mikulis1992_tonsil_position_age_80_89": (80.0, 90.0, ""),
    "bollo2012_clivo_axial_angle": (None, 18.0, ""),
    "tsunoda1997_pituitary_height_women": (None, None, "female"),
    "tsunoda1997_pituitary_height_men": (None, None, "male"),
    "suzuki1990_pituitary_height_women": (None, None, "female"),
    "suzuki1990_pituitary_height_men": (None, None, "male"),
    "zhu2026_pituitary_height_children": (None, 18.0, ""),
    "elster1990_pituitary_height_under_12": (None, 12.0, ""),
    "elster1990_pituitary_height_teenage_boys": (13.0, 20.0, "male"),
    "jannatdoust2026_corpus_callosum_length_age_1": (1.0, 2.0, ""),
    "jannatdoust2026_corpus_callosum_length_age_2": (2.0, 3.0, ""),
    "jannatdoust2026_corpus_callosum_length_age_3": (3.0, 4.0, ""),
    "jannatdoust2026_corpus_callosum_length_age_4": (4.0, 5.0, ""),
    "jannatdoust2026_corpus_callosum_length_age_5": (5.0, 6.0, ""),
    "jannatdoust2026_corpus_callosum_length_cutoff": (1.0, 6.0, ""),
}
for _row_id, (_low, _high, _cutoff) in GAREL_ROWS.items():
    EXPECTED_FOR_WHOM[_row_id] = (_low, _high, "")


class TableTests(unittest.TestCase):
    def setUp(self):
        self.rows = references.load_references()

    def test_rows_have_unique_ids(self):
        self.assertEqual(len(self.rows), 67)
        self.assertEqual(len({row.id for row in self.rows}), 67)

    def test_conditions_only_on_rows_with_a_cutoff(self):
        named = [row for row in self.rows if row.condition]
        self.assertEqual(len(named), 54)
        for row in self.rows:
            with self.subTest(row=row.id):
                self.assertEqual(bool(row.condition), row.has_cutoff)
                self.assertIsNone(VERDICT_WORDS.search(row.condition), row.condition)
        self.assertEqual(len({row.condition for row in named}), 11)

    def test_for_whom(self):
        for row in self.rows:
            with self.subTest(row=row.id):
                want = EXPECTED_FOR_WHOM.get(row.id, (None, None, ""))
                self.assertEqual((row.age_min, row.age_max, row.sex), want)
                self.assertEqual(row.restricted, row.id in EXPECTED_FOR_WHOM)

    def test_applies_to(self):
        rows = {row.id: row for row in self.rows}
        decade = rows["mikulis1992_tonsil_position_age_30_79"]
        self.assertIsNone(decade.applies_to())
        self.assertIs(decade.applies_to(age_years=30), True)
        self.assertIs(decade.applies_to(age_years=79.9), True)
        self.assertIs(decade.applies_to(age_years=80), False)
        self.assertIs(decade.applies_to(age_years=29), False)
        self.assertEqual(decade.restriction_text, "ages 30 up to 80")
        women = rows["suzuki1990_pituitary_height_women"]
        self.assertIsNone(women.applies_to(age_years=40))
        self.assertIs(women.applies_to(sex="female"), True)
        self.assertIs(women.applies_to(sex="male"), False)
        self.assertEqual(women.restriction_text, "females")
        children = rows["bollo2012_clivo_axial_angle"]
        self.assertIs(children.applies_to(age_years=9), True)
        self.assertIs(children.applies_to(age_years=18), False)
        self.assertEqual(children.restriction_text, "ages under 18")
        anyone = rows["dobrocky2019_suprasellar_cistern"]
        self.assertIs(anyone.applies_to(), True)
        self.assertEqual(anyone.restriction_text, "")

    def test_weights_put_full_text_first(self):
        rows = {row.id: row for row in self.rows}
        self.assertEqual(rows["dobrocky2019_suprasellar_cistern"].weight, 1.0)
        self.assertEqual(rows["shah2013_mamillopontine_distance"].weight, 0.7)
        self.assertEqual(set(references.EVIDENCE_WEIGHTS), set(references.EVIDENCE_LEVELS))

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
                "dobrocky2019_pituitary_height_roc",
                "tsunoda1997_pituitary_height_women",
                "tsunoda1997_pituitary_height_men",
                "suzuki1990_pituitary_height_women",
                "suzuki1990_pituitary_height_men",
                "zhu2026_pituitary_height_children",
                "elster1990_pituitary_height_under_12",
                "elster1990_pituitary_height_teenage_boys",
            ],
        )
        self.assertEqual(len(references.find("mamillopontine_distance_mm")), 4)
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
        self.assertEqual(checked, 54)

    def test_named_cutoffs(self):
        def flags(key, value):
            return {r.reference.id: r.flagged for r in references.compare(key, value)}

        self.assertTrue(flags("suprasellar_cistern_mm", 4.0)["dobrocky2019_suprasellar_cistern"])
        self.assertFalse(flags("suprasellar_cistern_mm", 4.1)["dobrocky2019_suprasellar_cistern"])
        self.assertTrue(flags("prepontine_cistern_mm", 5.0)["dobrocky2019_prepontine_cistern"])
        self.assertFalse(flags("prepontine_cistern_mm", 5.01)["dobrocky2019_prepontine_cistern"])
        self.assertFalse(flags("tonsil_below_foramen_magnum_mm", 3.0)["barkovich1986_tonsil_position"])
        self.assertTrue(flags("tonsil_below_foramen_magnum_mm", 3.1)["barkovich1986_tonsil_position"])
        self.assertFalse(flags("tonsil_below_foramen_magnum_mm", 5.0)["aboulezz1985_tonsil_position"])
        self.assertTrue(flags("tonsil_below_foramen_magnum_mm", 5.1)["aboulezz1985_tonsil_position"])
        self.assertTrue(flags("tonsil_below_foramen_magnum_mm", 4.0)["mikulis1992_tonsil_position_age_30_79"])
        self.assertFalse(flags("tonsil_below_foramen_magnum_mm", 3.9)["mikulis1992_tonsil_position_age_30_79"])
        self.assertTrue(flags("pontomesencephalic_angle_deg", 52)["dobrocky2019_pontomesencephalic_angle_roc"])
        self.assertFalse(flags("pontomesencephalic_angle_deg", 45)["houk2022_pontomesencephalic_angle"])
        self.assertTrue(flags("pontomesencephalic_angle_deg", 44.9)["houk2022_pontomesencephalic_angle"])
        self.assertTrue(flags("pituitary_height_mm", 6.5)["dobrocky2019_pituitary_height_roc"])
        self.assertTrue(flags("pituitary_height_mm", 8.0)["suzuki1990_pituitary_height_men"])
        self.assertFalse(flags("pituitary_height_mm", 8.0)["suzuki1990_pituitary_height_women"])
        self.assertTrue(flags("clivo_axial_angle_deg", 138)["ma2019_clivo_axial_angle"])
        self.assertFalse(flags("clivo_axial_angle_deg", 125)["bollo2012_clivo_axial_angle"])
        self.assertFalse(flags("pb_c2_distance_mm", 7.78)["eser2026_pb_c2_distance"])
        self.assertTrue(flags("pb_c2_distance_mm", 7.8)["eser2026_pb_c2_distance"])
        self.assertTrue(flags("midbrain_diameter_mm", 10.2)["constantinides2025_midbrain_diameter"])
        self.assertTrue(flags("midbrain_pons_ratio", 0.54)["kannenberg2021_midbrain_pons_ratio"])
        self.assertFalse(flags("midbrain_pons_ratio", 0.55)["kannenberg2021_midbrain_pons_ratio"])
        self.assertTrue(flags("retrocerebellar_csf_ap_mm", 10.5)["pishjoo2025_retrocerebellar_csf"])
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
        for row_id, result in results.items():
            if not result.reference.has_cutoff:
                self.assertIsNone(result.flagged, row_id)
        self.assertFalse(results["dobrocky2019_pituitary_height_roc"].flagged)

    def test_row_without_distribution_has_no_z_score(self):
        results = {r.reference.id: r for r in references.compare("tonsil_below_foramen_magnum_mm", 2.0)}
        self.assertEqual(len(results), 6)
        self.assertIsNone(results["barkovich1986_tonsil_position"].z_score)
        self.assertFalse(results["barkovich1986_tonsil_position"].flagged)
        self.assertAlmostEqual(results["aboulezz1985_tonsil_position"].z_score, 4.9 / 3.4)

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

    def test_optional_columns(self):
        header = self.HEADER.rstrip("\n") + ",condition,age_min,age_max,sex\n"
        rows = self.load(
            "a,x_mm,mm,,,,3,lt,m,Some source,https://example.org/,abstract,,Thing,10,20,female\n",
            header=header,
        )
        self.assertEqual(rows[0].condition, "Thing")
        self.assertEqual((rows[0].age_min, rows[0].age_max, rows[0].sex), (10.0, 20.0, "female"))
        # Without the optional columns a row is for anyone and names no condition.
        (plain,) = self.load("a,x_mm,mm,,1,2,3,lt,m,Some source,https://example.org/,abstract,\n")
        self.assertEqual((plain.condition, plain.age_min, plain.age_max, plain.sex), ("", None, None, ""))
        bad = (
            "a,x_mm,mm,,1,2,,,,Some source,https://example.org/,abstract,,Thing,,,\n",  # no cut-off
            "a,x_mm,mm,,,,3,lt,m,Some source,https://example.org/,abstract,,Thing,20,10,\n",
            "a,x_mm,mm,,,,3,lt,m,Some source,https://example.org/,abstract,,Thing,,,woman\n",
            "a,x_mm,mm,,,,3,lt,m,Some source,https://example.org/,abstract,,Thing,ten,,\n",
        )
        for body in bad:
            with self.subTest(body=body):
                with self.assertRaises(ValueError):
                    self.load(body, header=header)

    def test_rejects_missing_column(self):
        with self.assertRaises(ValueError):
            self.load("a,x_mm\n", header="id,measurement\n")


if __name__ == "__main__":
    unittest.main()
