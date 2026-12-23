import math
import unittest

from isophoricbrain import geometry


class SpacingTests(unittest.TestCase):
    def test_number_and_pair(self):
        self.assertEqual(geometry.normalize_spacing(0.5), (0.5, 0.5))
        self.assertEqual(geometry.normalize_spacing((0.5, 0.8)), (0.5, 0.8))
        self.assertEqual(geometry.normalize_spacing([1, 2]), (1.0, 2.0))

    def test_rejects_bad_spacing(self):
        for bad in (0, -1, (1, 0), (1, 2, 3), "a", float("nan"), float("inf"), True, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    geometry.normalize_spacing(bad)


class DistanceTests(unittest.TestCase):
    def test_three_four_five(self):
        self.assertAlmostEqual(geometry.distance_mm((0, 0), (3, 4), 1.0), 5.0)
        self.assertAlmostEqual(geometry.distance_mm((0, 0), (3, 4), 0.5), 2.5)

    def test_anisotropic(self):
        # 3 px across at 2 mm and 4 px down at 0.5 mm: sides 6 and 2.
        self.assertAlmostEqual(geometry.distance_mm((0, 0), (3, 4), (2.0, 0.5)), math.hypot(6, 2))
        self.assertAlmostEqual(geometry.distance_mm((10, 10), (10, 20), (2.0, 0.5)), 5.0)

    def test_symmetric(self):
        a, b = (12.5, -3), (-7, 40)
        self.assertAlmostEqual(
            geometry.distance_mm(a, b, (0.7, 1.3)), geometry.distance_mm(b, a, (0.7, 1.3))
        )


class AngleTests(unittest.TestCase):
    def test_right_angle(self):
        self.assertAlmostEqual(geometry.angle_deg((1, 0), (0, 0), (0, 1)), 90.0)

    def test_three_four_five_triangle(self):
        # Angle at the origin between the leg of length 4 and the hypotenuse.
        expected = math.degrees(math.atan2(3, 4))
        self.assertAlmostEqual(geometry.angle_deg((4, 0), (0, 0), (4, 3)), expected)

    def test_equilateral(self):
        apex = (0.5, math.sqrt(3) / 2)
        self.assertAlmostEqual(geometry.angle_deg((1, 0), (0, 0), apex), 60.0)

    def test_straight_and_zero(self):
        self.assertAlmostEqual(geometry.angle_deg((-1, 0), (0, 0), (5, 0)), 180.0)
        self.assertAlmostEqual(geometry.angle_deg((2, 0), (0, 0), (5, 0)), 0.0)

    def test_anisotropic_angle(self):
        # (1, 1) px is 45 degrees with square pixels, but with pixels twice as
        # tall as wide it is (1, 2) mm.
        self.assertAlmostEqual(geometry.angle_deg((1, 0), (0, 0), (1, 1), 1.0), 45.0)
        self.assertAlmostEqual(
            geometry.angle_deg((1, 0), (0, 0), (1, 1), (1.0, 2.0)), math.degrees(math.atan2(2, 1))
        )

    def test_coincident_points(self):
        with self.assertRaises(ValueError):
            geometry.angle_deg((0, 0), (0, 0), (1, 1))

    def test_between_lines(self):
        self.assertAlmostEqual(
            geometry.angle_between_lines_deg((0, 0), (10, 0), (5, 5), (5, 9)), 90.0
        )
        self.assertAlmostEqual(
            geometry.angle_between_lines_deg((0, 0), (10, 0), (3, 3), (8, 8)), 45.0
        )

    def test_between_lines_direction_matters(self):
        forward = geometry.angle_between_lines_deg((0, 0), (10, 0), (3, 3), (8, 8))
        reverse = geometry.angle_between_lines_deg((0, 0), (10, 0), (8, 8), (3, 3))
        self.assertAlmostEqual(forward + reverse, 180.0)

    def test_between_lines_range(self):
        self.assertAlmostEqual(
            geometry.angle_between_lines_deg((0, 0), (1, 0), (0, 0), (-1, 0)), 180.0
        )
        self.assertAlmostEqual(
            geometry.angle_between_lines_deg((0, 0), (1, 0), (7, 7), (9, 7)), 0.0
        )


class SignedDistanceTests(unittest.TestCase):
    def test_sign_convention_documented_example(self):
        a, b = (0, 0), (10, 0)
        # Above the line on screen (smaller y) is on the left of a -> b.
        self.assertAlmostEqual(geometry.signed_distance_to_line_mm((5, -3), a, b), 3.0)
        self.assertAlmostEqual(geometry.signed_distance_to_line_mm((5, 3), a, b), -3.0)

    def test_sign_flips_with_direction(self):
        self.assertAlmostEqual(geometry.signed_distance_to_line_mm((5, -3), (10, 0), (0, 0)), -3.0)

    def test_vertical_line_pointing_down(self):
        # Walking down the screen, the left hand is towards larger x.
        self.assertAlmostEqual(geometry.signed_distance_to_line_mm((4, 5), (0, 0), (0, 10)), 4.0)
        self.assertAlmostEqual(geometry.signed_distance_to_line_mm((-4, 5), (0, 0), (0, 10)), -4.0)

    def test_point_on_line(self):
        self.assertAlmostEqual(geometry.signed_distance_to_line_mm((7, 7), (0, 0), (10, 10)), 0.0)

    def test_beyond_segment_ends_uses_infinite_line(self):
        self.assertAlmostEqual(geometry.signed_distance_to_line_mm((50, -2), (0, 0), (10, 0)), 2.0)

    def test_oblique_line(self):
        value = geometry.signed_distance_to_line_mm((0, 10), (0, 0), (10, 10))
        self.assertAlmostEqual(abs(value), 10 / math.sqrt(2))
        self.assertLess(value, 0)

    def test_anisotropic(self):
        self.assertAlmostEqual(
            geometry.signed_distance_to_line_mm((5, -3), (0, 0), (10, 0), (0.5, 2.0)), 6.0
        )

    def test_degenerate_line(self):
        with self.assertRaises(ValueError):
            geometry.signed_distance_to_line_mm((1, 1), (2, 2), (2, 2))


class FootTests(unittest.TestCase):
    def test_horizontal_line(self):
        foot = geometry.foot_of_perpendicular((5, -3), (0, 0), (10, 0))
        self.assertAlmostEqual(foot[0], 5.0)
        self.assertAlmostEqual(foot[1], 0.0)

    def test_diagonal_line(self):
        foot = geometry.foot_of_perpendicular((0, 10), (0, 0), (10, 10))
        self.assertAlmostEqual(foot[0], 5.0)
        self.assertAlmostEqual(foot[1], 5.0)

    def test_anisotropic_foot_is_perpendicular_in_mm(self):
        spacing = (1.0, 2.0)
        point, a, b = (0, 10), (0, 0), (10, 10)
        foot = geometry.foot_of_perpendicular(point, a, b, spacing)
        # The foot lies on the line.
        self.assertAlmostEqual(foot[0], foot[1])
        # In mm the offset is at a right angle to the line.
        self.assertAlmostEqual(geometry.angle_deg(point, foot, b, spacing), 90.0)
        # And its length equals the perpendicular distance.
        self.assertAlmostEqual(
            geometry.distance_mm(point, foot, spacing),
            abs(geometry.signed_distance_to_line_mm(point, a, b, spacing)),
        )
        # With these pixels the pixel-space foot (5, 5) would be wrong.
        self.assertNotAlmostEqual(foot[0], 5.0)

    def test_degenerate_line(self):
        with self.assertRaises(ValueError):
            geometry.foot_of_perpendicular((1, 1), (2, 2), (2, 2))


if __name__ == "__main__":
    unittest.main()
