"""The finding "this place does not look like the average": who raises it, what it says, and that nothing else changes."""

import json
import unittest
from importlib import resources

from isophoricbrain import document, finder, margins, measure, report, screen, skullbase, titles, unlike

MARKS = {
    "pituitary_top": [90, 140],
    "pituitary_bottom": [90, 147],
    "mamillary_body_inferior": [105, 130],
    "pons_superior": [111, 137],
    "basion": [100, 180],
    "opisthion": [140, 180],
    "tonsil_tip": [120, 186],
}


def points_file(no_border=(), lower=(), placed=None, average="plain", **more):
    placement = {
        "average": average,
        "pixels_per_mm": 0.9,
        "uncertain": list(no_border),
        "no_border": list(no_border),
        "reaches_lower": list(lower),
        **more,
    }
    return {
        "spacing_mm": 1.0,
        "landmarks": {name: list(at) for name, at in MARKS.items()},
        "placed_by_program": list(MARKS) if placed is None else placed,
        "placement": placement,
    }


def names(places):
    return [[point["name"] for point in place["points"]] for place in places]


class FindingTests(unittest.TestCase):
    def test_a_missing_border_is_listed_above_the_measurements(self):
        built = document.measure_document(points_file(["pituitary_top"]))
        found = built["unlike_average"]
        self.assertEqual(names(found["look_first"]), [["pituitary_top"]])
        self.assertEqual(found["look_first"][0]["structure"], "Pituitary gland")
        self.assertEqual([one["key"] for one in found["look_first"][0]["measurements"]], ["pituitary_height_mm"])
        text = report.render_text(built)
        self.assertLess(text.index(unlike.TITLE), text.index("\nMeasurements\n"))
        for said in (
            "does not look like the average of the scans",
            "put the point in the wrong place",
            "the anatomy there is unusual, for example a mass or a deformity",
            "look at these places first and move the points",
            "4 of 73 healthy people",
        ):
            self.assertIn(said, " ".join(text.split()))

    def test_a_measurement_that_rests_on_it_says_so_and_names_the_section(self):
        built = document.measure_document(points_file(["pituitary_top"]))
        lines = {entry["key"]: entry["unlike_average"] for entry in built["measurements"]}
        self.assertIn('"Pituitary gland, top"', lines["pituitary_height_mm"])
        self.assertIn(unlike.TITLE, lines["pituitary_height_mm"])
        self.assertEqual(lines["mamillopontine_distance_mm"], "")
        self.assertIn("look first: " + lines["pituitary_height_mm"], report.render_text(built))

    def test_nothing_else_in_the_report_changes(self):
        """Values, margins, comparisons, leads and the score are the same with the finding and without it."""

        def without(built):
            built = json.loads(json.dumps(built))
            del built["unlike_average"]
            for entry in built["measurements"]:
                del entry["unlike_average"]
            return built

        quiet = points_file()
        loud = points_file(list(MARKS), ["tonsil_tip"])
        loud["placement"]["uncertain"] = quiet["placement"]["uncertain"]
        a, b = document.measure_document(quiet), document.measure_document(loud)
        self.assertNotEqual(a["unlike_average"], b["unlike_average"])
        self.assertEqual(without(a), without(b))
        self.assertTrue(b["leads"])

    def test_a_point_a_person_placed_or_moved_never_raises_it(self):
        everything = list(MARKS)
        moved = document.measure_document(points_file(everything, ["tonsil_tip"], placed=["mamillary_body_inferior"]))
        found = moved["unlike_average"]
        self.assertEqual(names(found["look_first"] + found["often"]), [["mamillary_body_inferior"]])
        by_hand = document.measure_document(points_file(everything, ["tonsil_tip"], placed=[]))
        self.assertIsNone(by_hand["unlike_average"])
        self.assertNotIn(unlike.TITLE, report.render_text(by_hand))
        self.assertTrue(all(entry["unlike_average"] == "" for entry in by_hand["measurements"]))

    def test_what_is_common_on_control_pictures_is_listed_second_with_its_numbers(self):
        found = document.measure_document(points_file(["basion", "tonsil_tip", "pons_superior"]))["unlike_average"]
        self.assertEqual(names(found["look_first"]), [["pons_superior"]])
        self.assertEqual(names(found["often"]), [["tonsil_tip"], ["basion"]])
        self.assertIn("63 of 67 healthy people", found["often"][1]["seen_in"])
        self.assertTrue(found["often_note"])
        # on scans with a contrast agent the front of the corpus callosum often has no border
        marks = points_file(["cc_genu_anterior"], average="contrast")
        marks["landmarks"]["cc_genu_anterior"] = [60, 110]
        marks["placed_by_program"].append("cc_genu_anterior")
        found = document.measure_document(marks)["unlike_average"]
        self.assertEqual((names(found["look_first"]), names(found["often"])), ([], [["cc_genu_anterior"]]))
        self.assertIn("contrast agent", found["often"][0]["seen_in"])

    def test_a_tonsil_that_reaches_lower_is_listed_first(self):
        found = document.measure_document(points_file(["tonsil_tip"], ["tonsil_tip"]))["unlike_average"]
        self.assertEqual(names(found["look_first"]), [["tonsil_tip"]])
        self.assertIn("lower", found["look_first"][0]["why"])
        self.assertEqual(found["often"], [])

    def test_no_finding_is_not_told_as_all_clear(self):
        found = document.measure_document(points_file())["unlike_average"]
        self.assertEqual((found["look_first"], found["often"]), ([], []))
        self.assertIn("does not rule out unusual anatomy", found["note"])

    def test_a_points_file_of_an_earlier_version_uses_the_wider_mark(self):
        data = points_file(["pituitary_top"])
        del data["placement"]["no_border"], data["placement"]["reaches_lower"]
        self.assertEqual(names(document.measure_document(data)["unlike_average"]["look_first"]), [["pituitary_top"]])

    def test_two_given_points_and_an_unknown_average_give_no_numbers(self):
        for more in ({"from_two_points": True}, {"average": ""}):
            found = document.measure_document(points_file(["pituitary_top"], **more))["unlike_average"]
            self.assertEqual(found["look_first"][0]["seen_in"], "")

    def test_no_keys_and_no_verdict_in_the_words(self):
        built = document.measure_document(points_file(list(MARKS), ["tonsil_tip"]))
        text = "\n".join(unlike.lines(built["unlike_average"]) + [entry["unlike_average"] for entry in built["measurements"]])
        for name in list(titles.POINTS) + list(titles.MEASUREMENTS):
            if "_" in name:
                self.assertNotIn(name, text)
        for word in ("abnormal", "normal", "diagnos"):
            self.assertNotIn(word, text.lower())

    def test_a_bad_list_is_explained(self):
        data = points_file()
        data["placement"]["no_border"] = [1]
        with self.assertRaisesRegex(ValueError, "no_border"):
            document.check_document(data)


class TableTests(unittest.TestCase):
    def test_every_point_has_a_structure_and_a_row(self):
        points = [name for group in unlike.STRUCTURES.values() for name in group]
        self.assertEqual(sorted(points), sorted(measure.landmark_names()))
        rates = unlike.load_rates()
        self.assertEqual(set(rates), set(margins.KINDS))
        for table in rates.values():
            self.assertEqual(set(table), set(points) | {unlike.LOWER})
            for n, of in table.values():
                self.assertLessEqual(n, of)

    def test_the_words_name_the_distance_the_program_uses(self):
        self.assertIn(f"more than {skullbase.LEARNT_NEAR:g} mm lower", unlike.WHY_LOWER)


class FinderAndScreenTests(unittest.TestCase):
    def test_the_finder_records_what_raises_it(self):
        points = (
            finder.FoundPoint("pituitary_top", 10, 10, 0.9, False, False),
            finder.FoundPoint("pituitary_bottom", 10, 16, 0.4, True, False),
            finder.FoundPoint("tonsil_tip", 40, 60, 0.0, False, False, traced=True, lower=True),
        )
        record = finder.FindResult(True, points=points, template="plain").placement()
        self.assertEqual(record["no_border"], ["pituitary_top", "tonsil_tip"])
        self.assertEqual(record["reaches_lower"], ["tonsil_tip"])

    def test_the_screen_shows_the_section_above_the_measurements_and_carries_the_record(self):
        folder = resources.files("isophoricbrain") / "screen"
        page = (folder / "index.html").read_text(encoding="utf-8")
        self.assertLess(page.index('id="unlike"'), page.index('id="results"'))
        script = (folder / "screen.js").read_text(encoding="utf-8")
        for part in ("renderUnlike();", "no_border: noBorder", "reaches_lower: lower", "entry.unlike_average"):
            self.assertIn(part, script)
        answer = screen.measure_payload(points_file(["pituitary_top"]))
        self.assertEqual(names(answer["report"]["unlike_average"]["look_first"]), [["pituitary_top"]])
        self.assertIn(unlike.TITLE, answer["text"])


if __name__ == "__main__":
    unittest.main()
