"""How far a value can be off: the data file, the propagation, the readings, the document and the screen."""

import json
import math
import unittest

from isophoricbrain import document, finder, margins, measure, report, screen, titles

ALL_CHECKED = {
    # basion and opisthion level, 40 pixels apart; the tonsil 6 below the line, half-way along it
    "basion": [100, 100],
    "opisthion": [140, 100],
    "tonsil_tip": [120, 106],
}


def placed_document(landmarks, placed=None, spacing=1.0, **placement):
    record = {"average": "plain", "pixels_per_mm": 0.9 / spacing if spacing else None, "uncertain": []}
    record.update(placement)
    data = {
        "landmarks": landmarks,
        "placed_by_program": list(landmarks) if placed is None else placed,
        "placement": record,
    }
    if spacing:
        data["spacing_mm"] = spacing
    return data


def measured(data, key, **options):
    built = document.measure_document(data, **options)
    return built, next(entry for entry in built["measurements"] if entry["key"] == key)


def readings(built, key):
    return {
        entry["reference"]["id"]: entry["reading"] for entry in built["comparisons"] if entry["measurement"] == key
    }


class PointAccuracyTests(unittest.TestCase):
    def setUp(self):
        self.table = margins.load_point_accuracy()

    def test_every_landmark_has_a_figure_or_is_named_as_not_checked(self):
        checked, unchecked = set(self.table["points"]), set(self.table["not_checked"])
        self.assertFalse(checked & unchecked)
        self.assertEqual(checked | unchecked, set(measure.landmark_names()))

    def test_every_figure_carries_its_number_of_scans_and_its_source(self):
        for name, kinds in self.table["points"].items():
            self.assertTrue(set(kinds) <= set(margins.KINDS), name)
            for entry in kinds.values():
                self.assertGreater(entry["nine_in_ten_mm"], entry["median_mm"])
                self.assertGreater(entry["n"], 0)
                self.assertTrue(entry["against"])
                self.assertTrue(entry["scans"])

    def test_the_kinds_are_the_averages_the_finder_carries(self):
        self.assertEqual({one.kind for one in finder.load_templates()}, set(margins.KINDS))

    def test_figure_by_kind_and_the_worse_one_when_the_kind_is_not_known(self):
        self.assertEqual(margins.accuracy_mm("cc_genu_anterior", "plain"), (2.9, ""))
        self.assertEqual(margins.accuracy_mm("cc_genu_anterior", "contrast"), (5.2, ""))
        self.assertEqual(margins.accuracy_mm("cc_genu_anterior"), (5.2, ""))

    def test_no_figure_is_made_up(self):
        for name, kind in (("pons_superior", "plain"), ("basion", "contrast"), ("basion", "")):
            figure, reason = margins.accuracy_mm(name, kind)
            self.assertIsNone(figure)
            self.assertIn("has not been checked against reference marks", reason)
            self.assertIn(titles.POINTS[name], reason)
            self.assertNotIn(name, reason)

    def test_no_sentence_shows_a_key(self):
        """Every sentence about a margin or a check uses the title of a point or measurement, never its key."""
        marks = {name: [100 + 9 * at, 100 + 17 * (at % 5)] for at, name in enumerate(titles.POINTS)}
        rulers = [{"measurement": "midbrain_diameter_mm", "from": "pons_superior", "to": [90, 10]},
                  {"measurement": "pons_diameter_mm", "from": "basion", "to": "dens_tip"}]
        for extra in ({}, {"from_two_points": True}):
            data = {**placed_document(marks, uncertain=list(marks), **extra), "rulers": rulers}
            built = document.measure_document(data)
            said = [entry["margin"]["basis"] + entry["check"]["text"] for entry in built["measurements"]]
            said += [entry["reading"]["text"] for entry in built["comparisons"] if entry["reading"]]
            said += [entry["reason"] for entry in built["skipped"]] + built["caveats"]
            said += [line for line in report.render_text(built).splitlines() if "from landmarks" in line or "margin:" in line]
            self.assertGreater(len(said), 20)
            for text in said:
                for name in titles.POINTS:
                    self.assertNotIn(name, text)


class SpreadTests(unittest.TestCase):
    @staticmethod
    def length(p):
        return math.dist(p[0], p[1])

    def test_a_length_joins_its_two_ends_in_quadrature(self):
        self.assertAlmostEqual(margins.spread(self.length, [(0, 0), (50, 0)], [3, 4], 1.0), 5.0, places=6)

    def test_the_margin_does_not_depend_on_how_the_line_leans(self):
        for degrees in range(0, 180, 5):
            end = (50 * math.cos(math.radians(degrees)), 50 * math.sin(math.radians(degrees)))
            size = margins.spread(self.length, [(0, 0), end], [3, 4], 1.0)
            self.assertLessEqual(abs(size - 5.0), 0.15, degrees)

    def test_an_angle_comes_out_in_degrees(self):
        def angle(p):
            return measure.geometry.angle_between_lines_deg(p[0], p[1], (0, 0), (0, 1))

        size = margins.spread(angle, [(0, 0), (50, 0)], [0, 5], 1.0)
        self.assertAlmostEqual(size, math.degrees(math.atan(0.1)), delta=0.05)


class ValueMarginTests(unittest.TestCase):
    def test_program_points_count_with_their_figures(self):
        _, entry = measured(placed_document(ALL_CHECKED), "tonsil_below_foramen_magnum_mm")
        # half-way along the line each end counts half: 4.2 / 2, 1.6 / 2 and 2.9, and the pixel
        self.assertAlmostEqual(entry["margin"]["value"], math.sqrt(2.1**2 + 0.8**2 + 2.9**2), delta=0.25)
        self.assertIn('"Basion (front edge of the foramen magnum)" 4.3 mm', entry["margin"]["basis"])
        self.assertEqual(entry["check"]["status"], margins.CHECK_PASSED)

    def test_hand_points_count_with_the_pixel_alone(self):
        data = {"spacing_mm": 0.5, "landmarks": {"pituitary_top": [10, 10], "pituitary_bottom": [10, 30]}}
        _, entry = measured(data, "pituitary_height_mm")
        self.assertAlmostEqual(entry["margin"]["value"], 0.5, places=6)  # two half diagonals of 0.354 mm
        self.assertIn("pixel alone", entry["margin"]["basis"])
        self.assertIn("comes on top", entry["margin"]["basis"])
        self.assertEqual(entry["check"]["status"], margins.CHECK_BY_HAND)

    def test_moving_a_point_by_hand_takes_its_figure_away(self):
        key = "tonsil_below_foramen_magnum_mm"
        sizes = [
            measured(placed_document(ALL_CHECKED, placed=placed), key)[1]["margin"]["value"]
            for placed in (["basion", "opisthion", "tonsil_tip"], ["basion", "opisthion"], ["basion"], [])
        ]
        self.assertEqual(sizes, sorted(sizes, reverse=True))
        self.assertLess(sizes[-1], 1.0)

    def test_a_hand_margin_scales_with_the_pixel_and_a_program_margin_stays_in_millimetres(self):
        key = "tonsil_below_foramen_magnum_mm"

        def size(spacing, placed):
            marks = {name: [v / spacing for v in at] for name, at in ALL_CHECKED.items()}
            return measured(placed_document(marks, placed=placed, spacing=spacing), key)[1]["margin"]["value"]

        self.assertAlmostEqual(size(2.0, []), 4 * size(0.5, []), delta=0.02)
        self.assertAlmostEqual(size(0.25, None), size(0.5, None), delta=0.1)
        self.assertGreater(size(3.0, None), size(0.5, None))

    def test_pixels_that_are_not_square(self):
        data = {"spacing_mm": [1.0, 3.0], "landmarks": {"pituitary_top": [10, 10], "pituitary_bottom": [10, 30]}}
        _, entry = measured(data, "pituitary_height_mm")
        self.assertAlmostEqual(entry["margin"]["value"], math.sqrt(2) * math.hypot(1, 3) / 2, places=5)

    def test_a_point_with_no_figure_makes_the_margin_not_known(self):
        marks = {"mamillary_body_inferior": [100, 100], "pons_superior": [100, 120]}
        _, entry = measured(placed_document(marks), "mamillopontine_distance_mm")
        self.assertIsNone(entry["margin"]["value"])
        self.assertGreater(entry["margin"]["at_least"], 2.3)
        self.assertIn("margin not known", entry["margin"]["text"])
        self.assertIn('"Pons, upper border" has not been checked', entry["margin"]["basis"])
        # moved by a person, the pons no longer stands in the way
        _, entry = measured(placed_document(marks, placed=["mamillary_body_inferior"]), "mamillopontine_distance_mm")
        self.assertIsNotNone(entry["margin"]["value"])

    def test_an_angle_has_its_margin_in_degrees(self):
        marks = {
            "clivus_top": [100, 50],
            "basion": [120, 90],
            "c2_posterior_top": [125, 100],
            "c2_posterior_bottom": [130, 130],
        }
        built, entry = measured(placed_document(marks, placed=["basion"]), "clivo_axial_angle_deg")
        self.assertTrue(entry["margin"]["text"].endswith(" deg"))
        # 4.2 mm at the end of a clivus line of 44.7 mm
        self.assertAlmostEqual(entry["margin"]["value"], math.degrees(math.atan(4.26 / 44.7)), delta=1.0)

    def test_a_line_shorter_than_its_own_error_has_no_margin(self):
        marks = {
            "clivus_top": [118, 88],
            "basion": [120, 90],
            "c2_posterior_top": [125, 100],
            "c2_posterior_bottom": [130, 130],
        }
        _, entry = measured(placed_document(marks, placed=["basion"]), "clivo_axial_angle_deg")
        self.assertIsNone(entry["margin"]["value"])
        self.assertIn("as close together as they can be off", entry["margin"]["basis"])

    def test_average_not_recorded_counts_as_the_worse(self):
        data = placed_document(ALL_CHECKED)
        del data["placement"]
        _, entry = measured(data, "tonsil_below_foramen_magnum_mm")
        self.assertIsNone(entry["margin"]["value"])
        self.assertIn("is not recorded", entry["margin"]["basis"])
        self.assertEqual(entry["check"]["status"], margins.CHECK_NOT_MADE)

    def test_a_placement_from_two_points_has_no_figure(self):
        _, entry = measured(placed_document(ALL_CHECKED, from_two_points=True), "tonsil_below_foramen_magnum_mm")
        self.assertIsNone(entry["margin"]["value"])
        self.assertIn("from two points given by a person", entry["margin"]["basis"])

    def test_without_pixel_size(self):
        marks = {
            "clivus_top": [100, 50],
            "basion": [120, 90],
            "c2_posterior_top": [125, 100],
            "c2_posterior_bottom": [130, 130],
        }
        key = "clivo_axial_angle_deg"
        _, by_hand = measured(placed_document(marks, placed=[], spacing=None), key, require_spacing=False)
        self.assertGreater(by_hand["margin"]["value"], 0)
        _, by_program = measured(placed_document(marks, placed=["basion"], spacing=None), key, require_spacing=False)
        self.assertIsNone(by_program["margin"]["value"])
        self.assertIn("no pixel size", by_program["margin"]["basis"])

    def test_rulers_and_their_ratio(self):
        data = {
            "spacing_mm": 1.0,
            "rulers": [
                {"measurement": "midbrain_diameter_mm", "from": [0, 0], "to": [10, 0]},
                {"measurement": "pons_diameter_mm", "from": [0, 20], "to": [20, 20]},
            ],
        }
        built, ratio = measured(data, "midbrain_pons_ratio")
        self.assertAlmostEqual(ratio["value"], 0.5)
        # each length is off by 1 mm: 1/20 from the midbrain, 10/19 - 10/20 from the pons
        self.assertAlmostEqual(ratio["margin"]["value"], math.hypot(1 / 20, 10 / 19 - 0.5), places=4)
        self.assertEqual(ratio["margin"]["text"], "+/- 0.057")

    def test_a_supplied_value_has_no_margin(self):
        built, entry = measured({"spacing_mm": 1, "values": {"suprasellar_cistern_mm": 3.0}}, "suprasellar_cistern_mm")
        self.assertIsNone(entry["margin"]["value"])
        self.assertIn("supplied", entry["margin"]["basis"])
        self.assertEqual(
            readings(built, "suprasellar_cistern_mm")["dobrocky2019_suprasellar_cistern"]["code"], margins.NOT_KNOWN
        )


class GapMarginTests(unittest.TestCase):
    def setUp(self):
        width, height = 40, 40
        self.picture = (bytes(20 if 15 <= x < 23 else 200 for _ in range(height) for x in range(width)), width, height)
        self.data = {
            "spacing_mm": 0.5,
            "gaps": [{"measurement": "suprasellar_cistern_mm", "from": [6, 20], "to": [32, 20]}],
        }

    def test_a_line_drawn_by_a_person(self):
        _, entry = measured(self.data, "suprasellar_cistern_mm", image=self.picture)
        self.assertAlmostEqual(entry["value"], 4.0, places=1)
        self.assertGreaterEqual(entry["margin"]["value"], 0.5)
        self.assertLess(entry["margin"]["value"], 0.8)

    def test_a_line_drawn_by_the_program_was_never_checked(self):
        self.data["placed_by_program"] = ["suprasellar_cistern_mm"]
        _, entry = measured(self.data, "suprasellar_cistern_mm", image=self.picture)
        self.assertIsNone(entry["margin"]["value"])
        self.assertIn("gap lines have not been checked", entry["margin"]["basis"])


class ReadingTests(unittest.TestCase):
    KEY = "tonsil_below_foramen_magnum_mm"
    ROW = "barkovich1986_tonsil_position"  # cut-off > 3.0 mm

    def at(self, below, **placement):
        marks = dict(ALL_CHECKED, tonsil_tip=[120, 100 + below])
        built = document.measure_document(placed_document(marks, **placement))
        return built, readings(built, self.KEY)[self.ROW]

    def test_past_by_more_than_the_margin(self):
        built, reading = self.at(12)
        self.assertEqual(reading["code"], margins.BEYOND_MARGIN)
        self.assertEqual(reading["text"], "past the cut-off by more than this measurement's margin")
        self.assertEqual(built["outside_readings"][self.KEY]["code"], margins.BEYOND_MARGIN)

    def test_within_the_margin_on_either_side(self):
        for below in (5, 1):
            built, reading = self.at(below)
            self.assertEqual(reading["code"], margins.WITHIN_MARGIN)
            self.assertIn("a placement error of the size seen in checks could account for it", reading["text"])
            self.assertIn("check the points", reading["text"])

    def test_inside_by_more_than_the_margin(self):
        _, reading = self.at(-6)
        self.assertEqual(reading["code"], margins.BEYOND_MARGIN)
        self.assertTrue(reading["text"].startswith("inside the cut-off by more than"))

    def test_not_known_is_said_and_the_known_part_still_counts(self):
        key = "mamillopontine_distance_mm"
        row = "dobrocky2019_mamillopontine_distance"  # cut-off <= 6.5 mm
        for apart, code in ((1.0, margins.NOT_KNOWN), (5.5, margins.WITHIN_MARGIN)):
            marks = {"mamillary_body_inferior": [100, 100], "pons_superior": [100, 100 + apart]}
            built = document.measure_document(placed_document(marks))
            self.assertEqual(readings(built, key)[row]["code"], code, apart)

    def test_a_failed_check_comes_first(self):
        built, reading = self.at(12, pixels_per_mm=0.4)
        self.assertEqual(reading["code"], margins.SYSTEM_ERROR)
        self.assertIn("0.40 times the size of the average head", reading["text"])
        self.assertTrue(built["placement_checks"]["failed"])

    def test_a_slice_off_the_midline_counts_for_hand_points_too(self):
        data = {
            "spacing_mm": 1.0,
            "landmarks": ALL_CHECKED,
            "slice": {"off_midline_mm": 6.0, "off_midline_from_mm": 2.5},
        }
        built, entry = measured(data, self.KEY)
        self.assertEqual(entry["check"]["status"], margins.CHECK_FAILED)
        self.assertEqual(readings(built, self.KEY)[self.ROW]["code"], margins.SYSTEM_ERROR)
        data["slice"]["off_midline_mm"] = 1.0
        _, entry = measured(data, self.KEY)
        self.assertEqual(entry["check"]["status"], margins.CHECK_BY_HAND)

    def test_an_uncertain_point_is_named(self):
        built, reading = self.at(12, uncertain=["basion"])
        self.assertEqual(reading["code"], margins.BEYOND_MARGIN)
        self.assertIn('not certain of "Basion (front edge of the foramen magnum)"', reading["text"])

    def test_rows_that_are_not_used_have_no_reading(self):
        built, _ = self.at(12)
        self.assertIsNone(readings(built, self.KEY)["mikulis1992_tonsil_position_age_0_9"])

    def test_leads_and_bern_items_carry_the_reading(self):
        built, _ = self.at(5)
        lead = next(one for one in built["leads"] if one["past_cutoff"])
        self.assertEqual(lead["past_cutoff"][0]["reading"]["code"], margins.WITHIN_MARGIN)
        data = {
            "spacing_mm": 1.0,
            "landmarks": {"mamillary_body_inferior": [100, 100], "pons_superior": [100, 106]},
        }
        built = document.measure_document(data)
        item = next(one for one in built["bern"]["items"] if one["key"] == "mamillopontine_distance")
        self.assertEqual(item["reading"]["code"], margins.WITHIN_MARGIN)
        self.assertIn("within the margin", "\n".join(report.bern_lines(built["bern"])))

    def test_the_wording_gives_no_verdict(self):
        words = [margins.MARGINS_NOTE, margins.TAKE_OVER_NOTE]
        for below in (12, 5, -6):
            words.append(self.at(below)[1]["text"])
        text = " ".join(words).lower()
        for word in ("abnormal", "normal", "disease", "patholog", "healthy", "diagnos"):
            self.assertNotIn(word, text)

    def test_the_text_report_shows_margin_check_and_reading(self):
        built, _ = self.at(5)
        text = report.render_text(built)
        self.assertRegex(text, r"tonsil_below_foramen_magnum_mm +5\.00 mm  \+/- 3\.\d mm  \(from landmarks")
        self.assertIn("System errors: checks of the placement and the slice", text)
        self.assertIn("not made: whether the slice is the midline is not recorded", text)
        self.assertIn("within the margin of the cut-off", text)
        self.assertIn("How to read a value past a cut-off", text)
        self.assertTrue(text.isascii())
        json.loads(report.render_json(built))


class DocumentEntryTests(unittest.TestCase):
    def test_the_finder_records_how_it_placed_the_points(self):
        found = finder.FindResult(
            ok=True,
            match=0.71,
            points=(finder.FoundPoint("basion", 10, 10, 0.5, True, False),),
            notes=(finder.CHECK_NOTE, finder.WEAK_NOTE),
            template="contrast",
            frame=(0.9, 0, 0, 0, 0.9, 0),
            edges=0.5,
        )
        data = finder.as_document(found, spacing_mm=1.0)
        self.assertEqual(
            data["placement"],
            {
                "average": "contrast",
                "match": 0.71,
                "edge_agreement": 0.5,
                "weak": True,
                "on_edges_alone": False,
                "from_two_points": False,
                "pixels_per_mm": 0.9,
                "uncertain": ["basion"],
                "no_border": [],
                "reaches_lower": [],
            },
        )
        document.check_document(json.loads(json.dumps(data)))
        self.assertEqual(found.as_dict()["placement"], data["placement"])
        self.assertIsNone(finder.FindResult(False).as_dict()["placement"])

    def test_bad_entries_are_explained(self):
        for bad in (
            {"placement": []},
            {"placement": {"average": "other"}},
            {"placement": {"nonsense": 1}},
            {"placement": {"pixels_per_mm": "1"}},
            {"placement": {"weak": 1}},
            {"placement": {"uncertain": [1]}},
            {"slice": 3},
            {"slice": {"off_midline_mm": True}},
            {"slice": {"off_midline_mm": -1}},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                document.check_document({"landmarks": {}, **bad})


class ScreenTests(unittest.TestCase):
    def test_the_page_is_sent_the_margin_the_check_and_the_reading(self):
        payload = json.loads(json.dumps(screen.measure_payload(placed_document(ALL_CHECKED))))
        entry = payload["report"]["measurements"][0]
        self.assertTrue(entry["margin"]["text"].startswith("+/- "))
        self.assertIn("status", entry["check"])
        self.assertIn("margins_note", payload["report"])
        self.assertIn("not_made", payload["report"]["placement_checks"])
        self.assertTrue(any(row["reading"] for row in payload["report"]["comparisons"]))
        self.assertIn("+/- ", payload["text"])


if __name__ == "__main__":
    unittest.main()
