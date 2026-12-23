import unittest

from isophoricbrain import bern, references


class ClassifyTests(unittest.TestCase):
    def test_class_boundaries(self):
        expected = {0: "low", 1: "low", 2: "low", 3: "intermediate", 4: "intermediate",
                    5: "high", 6: "high", 7: "high", 8: "high", 9: "high"}
        for total, name in expected.items():
            with self.subTest(total=total):
                self.assertEqual(bern.classify(total), name)

    def test_maximum_total(self):
        self.assertEqual(bern.MAX_TOTAL, 9)
        self.assertEqual(len(bern.ITEMS), 6)


class ScoreTests(unittest.TestCase):
    def test_all_absent(self):
        result = bern.bern_score(False, False, False, False, False, False)
        self.assertEqual(result.points, 0)
        self.assertEqual((result.min_total, result.max_total), (0, 0))
        self.assertEqual((result.class_min, result.class_max), ("low", "low"))
        self.assertTrue(result.complete)
        self.assertEqual(result.unassessed, ())

    def test_all_present(self):
        result = bern.bern_score(True, True, True, True, True, True)
        self.assertEqual(result.points, 9)
        self.assertEqual((result.class_min, result.class_max), ("high", "high"))

    def test_item_points(self):
        weights = {
            "pachymeningeal_enhancement": 2,
            "venous_sinus_engorgement": 2,
            "suprasellar_cistern": 2,
            "subdural_fluid_collection": 1,
            "prepontine_cistern": 1,
            "mamillopontine_distance": 1,
        }
        for key, points in weights.items():
            with self.subTest(item=key):
                findings = {name: False for name in weights}
                findings[key] = True
                result = bern.bern_score(**findings)
                self.assertEqual(result.points, points)
                item = {i.key: i for i in result.items}[key]
                self.assertEqual(item.points, points)
                self.assertEqual(item.max_points, points)

    def test_distances_with_contrast_items_unassessed(self):
        result = bern.bern_score(
            suprasellar_cistern=3.2, prepontine_cistern=4.6, mamillopontine_distance=7.2
        )
        self.assertEqual(result.points, 3)
        self.assertEqual(result.min_total, 3)
        self.assertEqual(result.max_total, 8)
        self.assertEqual(result.class_min, "intermediate")
        self.assertEqual(result.class_max, "high")
        self.assertFalse(result.complete)
        self.assertEqual(
            result.unassessed,
            ("pachymeningeal_enhancement", "venous_sinus_engorgement", "subdural_fluid_collection"),
        )
        items = {item.key: item for item in result.items}
        self.assertEqual(items["suprasellar_cistern"].points, 2)
        self.assertEqual(items["suprasellar_cistern"].value_mm, 3.2)
        self.assertEqual(items["prepontine_cistern"].points, 1)
        self.assertEqual(items["mamillopontine_distance"].points, 0)
        self.assertIs(items["mamillopontine_distance"].present, False)
        self.assertIsNone(items["pachymeningeal_enhancement"].points)
        self.assertIsNone(items["pachymeningeal_enhancement"].present)

    def test_values_exactly_at_the_cutoffs_count(self):
        result = bern.bern_score(False, False, 4.0, False, 5.0, 6.5)
        self.assertEqual(result.points, 4)
        self.assertEqual(result.class_min, "intermediate")

    def test_values_just_above_the_cutoffs_do_not_count(self):
        result = bern.bern_score(False, False, 4.01, False, 5.01, 6.51)
        self.assertEqual(result.points, 0)

    def test_all_unassessed(self):
        result = bern.bern_score()
        self.assertEqual(result.points, 0)
        self.assertEqual((result.min_total, result.max_total), (0, 9))
        self.assertEqual((result.class_min, result.class_max), ("low", "high"))
        self.assertEqual(len(result.unassessed), 6)

    def test_booleans_accepted_for_distance_items(self):
        result = bern.bern_score(True, False, True, False, False, True)
        self.assertEqual(result.points, 5)
        self.assertEqual(result.class_min, "high")
        self.assertIsNone({i.key: i for i in result.items}["suprasellar_cistern"].value_mm)

    def test_integer_distance(self):
        self.assertEqual(bern.bern_score(suprasellar_cistern=4).points, 2)
        self.assertEqual(bern.bern_score(suprasellar_cistern=5).points, 0)

    def test_bad_inputs(self):
        with self.assertRaises(TypeError):
            bern.bern_score(pachymeningeal_enhancement=3.0)
        with self.assertRaises(TypeError):
            bern.bern_score(suprasellar_cistern="3.2")
        with self.assertRaises(ValueError):
            bern.bern_score(suprasellar_cistern=-1.0)
        with self.assertRaises(ValueError):
            bern.bern_score(prepontine_cistern=float("nan"))

    def test_cutoffs_agree_with_the_reference_table(self):
        rows = {row.id: row for row in references.load_references()}
        pairs = {
            "suprasellar_cistern": "dobrocky2019_suprasellar_cistern",
            "prepontine_cistern": "dobrocky2019_prepontine_cistern",
            "mamillopontine_distance": "dobrocky2019_mamillopontine_distance",
        }
        cutoffs = {item[0]: item[3] for item in bern.ITEMS}
        for key, row_id in pairs.items():
            with self.subTest(item=key):
                self.assertEqual(cutoffs[key], rows[row_id].cutoff)
                self.assertEqual(rows[row_id].cutoff_direction, "le")
                self.assertEqual(rows[row_id].url, bern.SOURCE_URL)


class CaveatTests(unittest.TestCase):
    def test_reported_caveat_is_labelled_and_sourced(self):
        for result in (bern.bern_score(), bern.bern_score(False, False, False, False, False, False)):
            matching = [c for c in result.caveats if "22%" in c]
            self.assertEqual(len(matching), 1)
            caveat = matching[0]
            self.assertTrue(
                caveat.startswith("Reported, not independently checked from full text")
            )
            self.assertIn("https://www.ajnr.org/content/46/9/1925", caveat)
            self.assertIn("90 people", caveat)
            self.assertIn("intermediate", caveat)
            # The figure appears nowhere else.
            others = [c for c in result.caveats if c is not caveat]
            self.assertFalse(any("22" in c or "ajnr.org" in c for c in others))

    def test_unassessed_caveat(self):
        result = bern.bern_score(suprasellar_cistern=3.2)
        text = " ".join(result.caveats)
        self.assertIn("5 of 6 items were not assessed", text)
        self.assertIn("between 2 and 9", text)
        complete = bern.bern_score(False, False, False, False, False, False)
        self.assertNotIn("not assessed", " ".join(complete.caveats))

    def test_source_is_named(self):
        result = bern.bern_score()
        self.assertEqual(result.url, "https://pubmed.ncbi.nlm.nih.gov/30776059/")
        self.assertIn("Dobrocky", result.citation)
        self.assertTrue(any("does not diagnose" in c for c in result.caveats))


class FromMeasurementsTests(unittest.TestCase):
    def test_measurements_and_findings(self):
        result = bern.bern_from_measurements(
            {"suprasellar_cistern_mm": 3.0, "mamillopontine_distance_mm": 8.0, "other_mm": 1.0},
            {"pachymeningeal_enhancement": True, "subdural_fluid_collection": False},
        )
        self.assertEqual(result.points, 4)
        self.assertEqual(result.unassessed, ("venous_sinus_engorgement", "prepontine_cistern"))
        self.assertEqual((result.min_total, result.max_total), (4, 7))

    def test_finding_takes_precedence_over_value(self):
        result = bern.bern_from_measurements(
            {"suprasellar_cistern_mm": 3.0}, {"suprasellar_cistern": False}
        )
        self.assertEqual(result.points, 0)

    def test_unknown_finding(self):
        with self.assertRaises(ValueError):
            bern.bern_from_measurements({}, {"enhancement": True})


if __name__ == "__main__":
    unittest.main()
