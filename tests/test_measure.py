import math
import os
import sys
import unittest

from isophoricbrain import measure, references

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic import band_image  # noqa: E402


def values(landmarks, spacing=1.0, **options):
    return measure.measure_landmarks(landmarks, spacing, **options).values


class TableTests(unittest.TestCase):
    def test_every_derived_measurement_has_a_reference_row(self):
        keys = references.measurement_keys()
        for definition in measure.MEASUREMENTS:
            with self.subTest(key=definition.key):
                self.assertIn(definition.key, keys)
                self.assertIn(definition.kind, ("distance", "angle", "below_line", "above_line"))
                self.assertTrue(definition.description)

    def test_keys_are_unique(self):
        keys = [definition.key for definition in measure.MEASUREMENTS]
        self.assertEqual(len(keys), len(set(keys)))

    def test_landmark_names(self):
        names = measure.landmark_names()
        for name in ("basion", "opisthion", "tonsil_tip", "dens_tip", "pituitary_top", "clivus_bottom"):
            self.assertIn(name, names)
        self.assertEqual(len(names), len(set(names)))


class DistanceTests(unittest.TestCase):
    def test_mamillopontine(self):
        result = values({"mamillary_body_inferior": [100, 100], "pons_superior": [106, 108]}, 0.5)
        self.assertEqual(list(result), ["mamillopontine_distance_mm"])
        self.assertAlmostEqual(result["mamillopontine_distance_mm"], 5.0)

    def test_pituitary_height_anisotropic(self):
        result = values({"pituitary_top": [50, 60], "pituitary_bottom": [50, 70]}, (0.4, 0.6))
        self.assertAlmostEqual(result["pituitary_height_mm"], 6.0)

    def test_corpus_callosum_length(self):
        result = values({"cc_genu_anterior": [10, 20], "cc_splenium_posterior": [150, 20]}, 0.5)
        self.assertAlmostEqual(result["corpus_callosum_length_mm"], 70.0)

    def test_units_and_method(self):
        result = measure.measure_landmarks(
            {"pituitary_top": [50, 60], "pituitary_bottom": [50, 70]}, 1.0
        )
        (m,) = result.measurements
        self.assertEqual(m.unit, "mm")
        self.assertEqual(m.method, "landmarks")
        self.assertEqual(m.landmarks, ("pituitary_top", "pituitary_bottom"))


class LineOffsetTests(unittest.TestCase):
    # Face to the left: basion (anterior) has the smaller x.
    FACE_LEFT = {"basion": [100, 200], "opisthion": [140, 200]}
    # Face to the right: the same anatomy mirrored.
    FACE_RIGHT = {"basion": [140, 200], "opisthion": [100, 200]}

    def test_tonsil_below_is_positive_face_left_and_right(self):
        for name, line in (("left", self.FACE_LEFT), ("right", self.FACE_RIGHT)):
            with self.subTest(face=name):
                low = values(dict(line, tonsil_tip=[125, 212]), 0.5)
                self.assertAlmostEqual(low["tonsil_below_foramen_magnum_mm"], 6.0)
                high = values(dict(line, tonsil_tip=[125, 194]), 0.5)
                self.assertAlmostEqual(high["tonsil_below_foramen_magnum_mm"], -3.0)

    def test_dens_above_is_positive_face_left_and_right(self):
        for name, line in (("left", self.FACE_LEFT), ("right", self.FACE_RIGHT)):
            with self.subTest(face=name):
                below = values(dict(line, dens_tip=[104, 210]), 0.5)
                self.assertAlmostEqual(below["dens_above_mcrae_mm"], -5.0)
                above = values(dict(line, dens_tip=[104, 196]), 0.5)
                self.assertAlmostEqual(above["dens_above_mcrae_mm"], 2.0)

    def test_tilted_line(self):
        # Line from (0, 0) to (40, 30); the point (0, 25) is 20 px from it, on the lower side.
        landmarks = {"basion": [0, 0], "opisthion": [40, 30], "tonsil_tip": [0, 25]}
        self.assertAlmostEqual(values(landmarks)["tonsil_below_foramen_magnum_mm"], 20.0)
        landmarks["tonsil_tip"] = [25, 0]
        self.assertAlmostEqual(values(landmarks)["tonsil_below_foramen_magnum_mm"], -15.0)

    def test_point_on_the_line_is_zero(self):
        result = values(dict(self.FACE_LEFT, tonsil_tip=[120, 200], dens_tip=[110, 200]))
        self.assertEqual(result["tonsil_below_foramen_magnum_mm"], 0.0)
        self.assertEqual(result["dens_above_mcrae_mm"], 0.0)
        self.assertEqual(math.copysign(1.0, result["dens_above_mcrae_mm"]), 1.0)

    def test_inferior_direction_up_reverses_the_sign(self):
        landmarks = dict(self.FACE_LEFT, tonsil_tip=[125, 212])
        flipped = values(landmarks, 0.5, inferior_direction="up")
        self.assertAlmostEqual(flipped["tonsil_below_foramen_magnum_mm"], -6.0)

    def test_inferior_direction_sideways_and_vector(self):
        # Image rotated so that the feet are towards the right of the screen.
        landmarks = {"basion": [200, 100], "opisthion": [200, 140], "tonsil_tip": [212, 125]}
        for direction in ("right", [1, 0], (3, 0.5)):
            with self.subTest(direction=direction):
                result = values(landmarks, 0.5, inferior_direction=direction)
                self.assertAlmostEqual(result["tonsil_below_foramen_magnum_mm"], 6.0)
        result = values(landmarks, 0.5, inferior_direction="left")
        self.assertAlmostEqual(result["tonsil_below_foramen_magnum_mm"], -6.0)

    def test_line_along_the_inferior_direction_is_skipped(self):
        landmarks = {"basion": [200, 100], "opisthion": [200, 140], "tonsil_tip": [212, 125]}
        result = measure.measure_landmarks(landmarks, 1.0)
        self.assertEqual(result.values, {})
        self.assertEqual([s.key for s in result.skipped], ["tonsil_below_foramen_magnum_mm"])
        self.assertIn("inferior", result.skipped[0].reason)

    def test_bad_inferior_direction(self):
        for bad in ("sideways", [0, 0], [1, 2, 3]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    measure.parse_inferior_direction(bad)

    def test_anisotropic(self):
        landmarks = dict(self.FACE_LEFT, tonsil_tip=[125, 212])
        result = values(landmarks, (0.5, 0.25))
        self.assertAlmostEqual(result["tonsil_below_foramen_magnum_mm"], 3.0)


class AngleTests(unittest.TestCase):
    def test_clivo_axial_straight_line_is_180(self):
        landmarks = {
            "clivus_top": [100, 100],
            "clivus_bottom": [100, 150],
            "c2_posterior_top": [100, 160],
            "c2_posterior_bottom": [100, 200],
        }
        self.assertAlmostEqual(values(landmarks)["clivo_axial_angle_deg"], 180.0)

    def test_clivo_axial_known_angles(self):
        # Clivus runs down and back at 45 degrees; the C2 line is vertical.
        for face, sign in (("left", 1), ("right", -1)):
            with self.subTest(face=face):
                landmarks = {
                    "clivus_top": [100 - sign * 50, 100],
                    "clivus_bottom": [100, 150],
                    "c2_posterior_top": [100 + sign * 5, 160],
                    "c2_posterior_bottom": [100 + sign * 5, 200],
                }
                self.assertAlmostEqual(values(landmarks)["clivo_axial_angle_deg"], 135.0)

    def test_clivo_axial_uses_basion_when_clivus_bottom_is_absent(self):
        landmarks = {
            "clivus_top": [50, 100],
            "basion": [100, 150],
            "c2_posterior_top": [105, 160],
            "c2_posterior_bottom": [105, 200],
        }
        result = measure.measure_landmarks(landmarks, 1.0)
        self.assertAlmostEqual(result.values["clivo_axial_angle_deg"], 135.0)
        self.assertEqual(result.measurements[0].landmarks[0], "basion")
        # clivus_bottom wins when both are given.
        landmarks["clivus_bottom"] = [50, 150]
        result = measure.measure_landmarks(landmarks, 1.0)
        self.assertAlmostEqual(result.values["clivo_axial_angle_deg"], 180.0)

    def test_pontomesencephalic(self):
        landmarks = {
            "midbrain_anterior_near_junction": [100, 100],
            "midbrain_anterior_far": [100, 80],
            "pons_anterior_near_junction": [100, 102],
            "pons_anterior_far": [80, 102 - 20 / math.sqrt(3)],
        }
        # The midbrain ray points straight up; the pons ray points forward and
        # up at 30 degrees above horizontal, so the angle between them is 60.
        self.assertAlmostEqual(values(landmarks)["pontomesencephalic_angle_deg"], 60.0)

    def test_pontomesencephalic_mirrored_image_gives_the_same_angle(self):
        landmarks = {
            "midbrain_anterior_near_junction": [100, 100],
            "midbrain_anterior_far": [90, 80],
            "pons_anterior_near_junction": [99, 103],
            "pons_anterior_far": [75, 100],
        }
        mirrored = {name: [300 - x, y] for name, (x, y) in landmarks.items()}
        self.assertAlmostEqual(
            values(landmarks)["pontomesencephalic_angle_deg"],
            values(mirrored)["pontomesencephalic_angle_deg"],
        )

    def test_coincident_points_are_skipped(self):
        landmarks = {
            "midbrain_anterior_near_junction": [100, 100],
            "midbrain_anterior_far": [100, 100],
            "pons_anterior_near_junction": [100, 102],
            "pons_anterior_far": [80, 100],
        }
        result = measure.measure_landmarks(landmarks, 1.0)
        self.assertEqual(result.values, {})
        self.assertEqual(result.skipped[0].key, "pontomesencephalic_angle_deg")


class SkippingTests(unittest.TestCase):
    def test_empty(self):
        result = measure.measure_landmarks({}, 1.0)
        self.assertEqual(result.measurements, ())
        self.assertEqual(result.skipped, ())

    def test_partial_landmarks_are_reported(self):
        result = measure.measure_landmarks({"pituitary_top": [1, 2]}, 1.0)
        self.assertEqual(result.values, {})
        self.assertEqual(len(result.skipped), 1)
        self.assertEqual(result.skipped[0].key, "pituitary_height_mm")
        self.assertIn("Pituitary gland, bottom", result.skipped[0].reason)

    def test_shared_landmarks_alone_do_not_report_a_skip(self):
        result = measure.measure_landmarks(
            {"basion": [100, 200], "opisthion": [140, 200], "tonsil_tip": [120, 205]}, 1.0
        )
        self.assertEqual(list(result.values), ["tonsil_below_foramen_magnum_mm"])
        self.assertEqual(result.skipped, ())

    def test_unknown_landmarks_are_ignored(self):
        result = measure.measure_landmarks({"something_else": [1, 2]}, 1.0)
        self.assertEqual(result.measurements, ())
        self.assertEqual(result.skipped, ())

    def test_bad_landmark_values(self):
        for bad in ([1], [1, 2, 3], ["a", 2], [True, 2], "1,2", [float("nan"), 1], None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    measure.measure_landmarks({"pituitary_top": bad}, 1.0)
        with self.assertRaises(ValueError):
            measure.measure_landmarks([[1, 2]], 1.0)

    def test_bad_spacing(self):
        with self.assertRaises(ValueError):
            measure.measure_landmarks({}, 0)


class GapTests(unittest.TestCase):
    def setUp(self):
        # A horizontal dark band 8 px thick centred on y = 40.
        self.rows = band_image(80, 80, (40.0, 40.0), 0.0, 8.0, 30.0, 190.0)
        self.image = (self.rows, 80, 80)

    def test_gap_in_mm(self):
        gaps = [{"measurement": "suprasellar_cistern_mm", "from": [40, 25], "to": [40, 55]}]
        result = measure.measure_gaps(gaps, {}, 0.5, self.image)
        self.assertEqual(result.skipped, ())
        (m,) = result.measurements
        self.assertEqual(m.key, "suprasellar_cistern_mm")
        self.assertEqual(m.method, "gap")
        self.assertEqual(m.unit, "mm")
        self.assertAlmostEqual(m.value, 4.0, delta=0.15)

    def test_gap_uses_spacing_along_the_line(self):
        gaps = [{"measurement": "suprasellar_cistern_mm", "from": [40, 25], "to": [40, 55]}]
        result = measure.measure_gaps(gaps, {}, (0.5, 1.0), self.image)
        self.assertAlmostEqual(result.values["suprasellar_cistern_mm"], 8.0, delta=0.3)

    def test_gap_between_named_landmarks(self):
        landmarks = {"gap_top": [40, 25], "gap_bottom": [40, 55]}
        gaps = [{"measurement": "prepontine_cistern_mm", "from": "gap_top", "to": "gap_bottom"}]
        result = measure.measure_gaps(gaps, landmarks, 0.5, self.image)
        self.assertAlmostEqual(result.values["prepontine_cistern_mm"], 4.0, delta=0.15)
        self.assertEqual(result.measurements[0].landmarks, ("gap_top", "gap_bottom"))

    def test_bright_polarity(self):
        rows = band_image(80, 80, (40.0, 40.0), 0.0, 6.0, 220.0, 40.0)
        gaps = [{"measurement": "band_mm", "from": [40, 25], "to": [40, 55], "polarity": "bright"}]
        result = measure.measure_gaps(gaps, {}, 1.0, (rows, 80, 80))
        self.assertAlmostEqual(result.values["band_mm"], 6.0, delta=0.3)

    def test_half_width_option(self):
        for half_width in (0, 3):
            with self.subTest(half_width=half_width):
                gaps = [
                    {
                        "measurement": "suprasellar_cistern_mm",
                        "from": [40, 25],
                        "to": [40, 55],
                        "half_width": half_width,
                    }
                ]
                result = measure.measure_gaps(gaps, {}, 0.5, self.image)
                self.assertAlmostEqual(result.values["suprasellar_cistern_mm"], 4.0, delta=0.15)

    def test_no_image(self):
        gaps = [{"measurement": "suprasellar_cistern_mm", "from": [40, 25], "to": [40, 55]}]
        result = measure.measure_gaps(gaps, {}, 0.5, None)
        self.assertEqual(result.measurements, ())
        self.assertIn("no image", result.skipped[0].reason)

    def test_no_gap_on_the_line(self):
        gaps = [{"measurement": "suprasellar_cistern_mm", "from": [10, 5], "to": [70, 5]}]
        result = measure.measure_gaps(gaps, {}, 0.5, self.image)
        self.assertEqual(result.measurements, ())
        self.assertIn("gap not measured", result.skipped[0].reason)

    def test_missing_named_landmark_is_skipped(self):
        gaps = [{"measurement": "suprasellar_cistern_mm", "from": "nowhere", "to": [40, 55]}]
        result = measure.measure_gaps(gaps, {}, 0.5, self.image)
        self.assertIn("nowhere", result.skipped[0].reason)

    def test_malformed_gaps(self):
        bad_lists = (
            [{"from": [1, 2], "to": [3, 4]}],
            [{"measurement": "x_mm", "from": [1, 2]}],
            [{"measurement": "x_mm", "from": [1, 2], "to": [3]}],
            [{"measurement": "x_mm", "from": [1, 2], "to": [3, 4], "polarity": "grey"}],
            [{"measurement": "x_mm", "from": [1, 2], "to": [3, 4], "half_width": -1}],
            [{"measurement": "x_mm", "from": [1, 2], "to": [3, 4], "half_width": 1.5}],
            [{"measurement": "x_mm", "from": [1, 2], "to": [3, 4], "width": 3}],
            ["x_mm"],
            {"measurement": "x_mm"},
        )
        for bad in bad_lists:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    measure.measure_gaps(bad, {}, 1.0, self.image)


class CombinedTests(unittest.TestCase):
    def test_landmarks_gaps_and_supplied_values(self):
        rows = band_image(80, 80, (40.0, 40.0), 0.0, 8.0, 30.0, 190.0)
        result = measure.measure(
            landmarks={"pituitary_top": [10, 10], "pituitary_bottom": [10, 20]},
            spacing_mm=0.5,
            gaps=[{"measurement": "suprasellar_cistern_mm", "from": [40, 25], "to": [40, 55]}],
            image=(rows, 80, 80),
            values={"midbrain_diameter_mm": 10.2, "midbrain_pons_ratio": 0.6},
        )
        self.assertEqual(
            [(m.key, m.method) for m in result.measurements],
            [
                ("pituitary_height_mm", "landmarks"),
                ("suprasellar_cistern_mm", "gap"),
                ("midbrain_diameter_mm", "supplied"),
                ("midbrain_pons_ratio", "supplied"),
            ],
        )
        self.assertAlmostEqual(result.values["pituitary_height_mm"], 5.0)
        self.assertEqual(result.values["midbrain_diameter_mm"], 10.2)
        self.assertEqual(result.measurements[3].unit, "ratio")

    def test_duplicate_key_is_an_error(self):
        with self.assertRaises(ValueError):
            measure.measure(
                landmarks={"pituitary_top": [10, 10], "pituitary_bottom": [10, 20]},
                spacing_mm=0.5,
                values={"pituitary_height_mm": 5.0},
            )

    def test_bad_supplied_value(self):
        for bad in ("5", None, True, float("inf")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    measure.measure(values={"pituitary_height_mm": bad})


class RulerTests(unittest.TestCase):
    def test_distance_between_two_points(self):
        result = measure.measure(
            spacing_mm=0.5,
            rulers=[{"measurement": "midbrain_diameter_mm", "from": [10, 10], "to": [13, 14]}],
        )
        self.assertEqual([(m.key, m.method, m.unit) for m in result.measurements],
                         [("midbrain_diameter_mm", "ruler", "mm")])
        self.assertAlmostEqual(result.values["midbrain_diameter_mm"], 2.5)
        self.assertEqual(result.measurements[0].landmarks, ("[10, 10]", "[13, 14]"))

    def test_anisotropic_pixels(self):
        result = measure.measure(
            spacing_mm=(0.5, 2.0),
            rulers=[{"measurement": "some_length_mm", "from": [0, 0], "to": [6, 4]}],
        )
        self.assertAlmostEqual(result.values["some_length_mm"], math.hypot(3.0, 8.0))

    def test_ends_may_be_landmark_names(self):
        result = measure.measure(
            landmarks={"basion": [0, 0], "opisthion": [30, 40]},
            spacing_mm=1.0,
            rulers=[{"measurement": "foramen_magnum_mm", "from": "basion", "to": "opisthion"}],
        )
        self.assertAlmostEqual(result.values["foramen_magnum_mm"], 50.0)
        self.assertEqual(result.measurements[0].landmarks, ("basion", "opisthion"))

    def test_missing_landmark_and_coinciding_ends_are_skipped(self):
        result = measure.measure(
            rulers=[
                {"measurement": "a_mm", "from": "basion", "to": [1, 1]},
                {"measurement": "b_mm", "from": [2, 2], "to": [2, 2]},
            ],
        )
        self.assertEqual(result.measurements, ())
        self.assertEqual([s.key for s in result.skipped], ["a_mm", "b_mm"])
        self.assertIn("Basion (front edge of the foramen magnum)", result.skipped[0].reason)
        self.assertIn("coincide", result.skipped[1].reason)

    def test_malformed_rulers_are_errors(self):
        for bad in (
            {"from": [0, 0], "to": [1, 1]},
            {"measurement": "a_mm", "from": [0, 0]},
            {"measurement": "a_mm", "from": [0, 0], "to": [1, 1], "polarity": "dark"},
            {"measurement": "a_mm", "from": [0], "to": [1, 1]},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    measure.measure(rulers=[bad])
        with self.assertRaises(ValueError):
            measure.measure(rulers={"measurement": "a_mm"})

    def test_ruler_and_supplied_value_for_one_key_is_an_error(self):
        with self.assertRaises(ValueError):
            measure.measure(
                rulers=[{"measurement": "midbrain_diameter_mm", "from": [0, 0], "to": [9, 0]}],
                values={"midbrain_diameter_mm": 9.0},
            )


class RatioTests(unittest.TestCase):
    RULERS = [
        {"measurement": "midbrain_diameter_mm", "from": [10, 10], "to": [10, 19]},
        {"measurement": "pons_diameter_mm", "from": [10, 30], "to": [28, 30]},
    ]

    def test_ratio_of_two_rulers(self):
        result = measure.measure(spacing_mm=0.7, rulers=self.RULERS)
        ratio = result.measurements[-1]
        self.assertEqual((ratio.key, ratio.method, ratio.unit), ("midbrain_pons_ratio", "ratio", "ratio"))
        self.assertEqual(ratio.landmarks, ("midbrain_diameter_mm", "pons_diameter_mm"))
        self.assertAlmostEqual(ratio.value, 0.5)

    def test_ratio_does_not_depend_on_square_pixel_size(self):
        small = measure.measure(spacing_mm=0.2, rulers=self.RULERS).values["midbrain_pons_ratio"]
        large = measure.measure(spacing_mm=3.0, rulers=self.RULERS).values["midbrain_pons_ratio"]
        self.assertAlmostEqual(small, large)

    def test_ratio_from_supplied_lengths(self):
        result = measure.measure(values={"midbrain_diameter_mm": 9.0, "pons_diameter_mm": 18.0})
        self.assertAlmostEqual(result.values["midbrain_pons_ratio"], 0.5)

    def test_supplied_ratio_is_left_alone(self):
        result = measure.measure(
            spacing_mm=1.0, rulers=self.RULERS, values={"midbrain_pons_ratio": 0.61}
        )
        self.assertEqual(result.values["midbrain_pons_ratio"], 0.61)
        self.assertEqual([m.key for m in result.measurements].count("midbrain_pons_ratio"), 1)

    def test_no_ratio_with_one_length_only(self):
        result = measure.measure(spacing_mm=1.0, rulers=self.RULERS[:1])
        self.assertNotIn("midbrain_pons_ratio", result.values)


if __name__ == "__main__":
    unittest.main()
