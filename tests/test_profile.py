import importlib.util
import os
import random
import sys
import tempfile
import unittest
from unittest import mock

from isophoricbrain import profile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic import across_band, band_image  # noqa: E402

HAVE_PILLOW = importlib.util.find_spec("PIL") is not None


class SampleLineTests(unittest.TestCase):
    def setUp(self):
        # value = 10 * x + y, a plane, so bilinear interpolation is exact.
        self.width, self.height = 8, 6
        self.rows = [[10 * x + y for x in range(self.width)] for y in range(self.height)]
        self.flat = [v for row in self.rows for v in row]

    def test_horizontal_line_values(self):
        samples = profile.sample_line(
            self.rows, self.width, self.height, (1, 2), (4, 2), step=0.5, half_width=0
        )
        self.assertEqual(len(samples), 7)
        for i, value in enumerate(samples):
            self.assertAlmostEqual(value, 10 * (1 + 0.5 * i) + 2)

    def test_flat_and_rows_agree(self):
        a, b = (1.3, 0.7), (6.1, 4.2)
        from_rows = profile.sample_line(self.rows, self.width, self.height, a, b)
        from_flat = profile.sample_line(self.flat, self.width, self.height, a, b)
        self.assertEqual(len(from_rows), len(from_flat))
        for r, f in zip(from_rows, from_flat):
            self.assertAlmostEqual(r, f)

    def test_strip_average_on_a_plane_equals_centre_line(self):
        a, b = (2, 2), (5, 3)
        thin = profile.sample_line(self.rows, self.width, self.height, a, b, half_width=0)
        wide = profile.sample_line(self.rows, self.width, self.height, a, b, half_width=1)
        for t, w in zip(thin, wide):
            self.assertAlmostEqual(t, w)

    def test_clamps_outside_the_image(self):
        samples = profile.sample_line(
            self.rows, self.width, self.height, (-3, 0), (0, 0), step=1.0, half_width=0
        )
        self.assertEqual(samples, [0.0, 0.0, 0.0, 0.0])

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            profile.sample_line(self.rows, self.width, self.height, (1, 1), (1, 1))
        with self.assertRaises(ValueError):
            profile.sample_line(self.rows, self.width, self.height, (1, 1), (2, 2), step=0)
        with self.assertRaises(ValueError):
            profile.sample_line(self.flat[:-1], self.width, self.height, (1, 1), (2, 2))
        with self.assertRaises(ValueError):
            profile.sample_line(self.rows, self.width + 1, self.height, (1, 1), (2, 2))


class GapWidthOnImageTests(unittest.TestCase):
    def measure(self, band_width, angle, inside, outside, polarity, centre=(40.0, 40.0)):
        rows = band_image(80, 80, centre, angle, band_width, inside, outside)
        a, b = across_band(centre, angle, 15.0)
        samples = profile.sample_line(rows, 80, 80, a, b, step=0.5, half_width=1)
        return profile.gap_width(samples, 0.5, polarity=polarity)

    def test_dark_band_at_an_angle(self):
        result = self.measure(7.0, 30.0, inside=40.0, outside=200.0, polarity="dark")
        self.assertTrue(result.ok, result.reason)
        self.assertAlmostEqual(result.width_px, 7.0, delta=0.3)
        self.assertAlmostEqual(result.trough_value, 40.0, delta=1.0)
        self.assertAlmostEqual(result.shoulder_left, 200.0, delta=1.0)
        self.assertAlmostEqual(result.shoulder_right, 200.0, delta=1.0)
        self.assertAlmostEqual(result.contrast, 160.0, delta=2.0)
        self.assertAlmostEqual(result.right_edge - result.left_edge, result.width_px)
        # The band is centred on the 30 px line.
        self.assertAlmostEqual((result.left_edge + result.right_edge) / 2.0, 15.0, delta=0.3)

    def test_dark_band_several_widths_and_angles(self):
        for band_width in (3.0, 5.5, 8.0, 12.0):
            for angle in (0.0, 17.0, 45.0, 90.0, 133.0):
                with self.subTest(band_width=band_width, angle=angle):
                    result = self.measure(band_width, angle, 30.0, 180.0, "dark")
                    self.assertTrue(result.ok, result.reason)
                    self.assertAlmostEqual(result.width_px, band_width, delta=0.3)

    def test_off_grid_centre(self):
        result = self.measure(6.0, 62.0, 30.0, 180.0, "dark", centre=(39.37, 41.81))
        self.assertTrue(result.ok, result.reason)
        self.assertAlmostEqual(result.width_px, 6.0, delta=0.3)

    def test_dark_band_with_noise(self):
        rng = random.Random(20260101)
        centre = (40.0, 40.0)
        for trial in range(25):
            band_width = rng.uniform(3.0, 12.0)
            angle = rng.uniform(0.0, 180.0)
            rows = band_image(80, 80, centre, angle, band_width, 40.0, 200.0)
            rows = [[v + rng.gauss(0.0, 8.0) for v in row] for row in rows]
            a, b = across_band(centre, angle, 15.0)
            with self.subTest(trial=trial):
                result = profile.gap_between_points(rows, 80, 80, a, b)
                self.assertTrue(result.ok, result.reason)
                self.assertAlmostEqual(result.width_px, band_width, delta=0.5)

    def test_bright_band(self):
        result = self.measure(6.0, 120.0, inside=220.0, outside=50.0, polarity="bright")
        self.assertTrue(result.ok, result.reason)
        self.assertAlmostEqual(result.width_px, 6.0, delta=0.3)
        self.assertAlmostEqual(result.trough_value, 220.0, delta=1.0)
        self.assertAlmostEqual(result.shoulder_left, 50.0, delta=1.0)
        self.assertGreater(result.contrast, 0)

    def test_wrong_polarity_is_not_measured_as_the_band(self):
        # Looking for a dark gap on a bright band finds no trough with two shoulders.
        result = self.measure(6.0, 0.0, inside=220.0, outside=50.0, polarity="dark")
        self.assertFalse(result.ok)
        self.assertTrue(result.reason)

    def test_uniform_image_has_no_gap(self):
        rows = [[120.0] * 40 for _ in range(40)]
        samples = profile.sample_line(rows, 40, 40, (5, 20), (35, 20))
        result = profile.gap_width(samples, 0.5)
        self.assertFalse(result.ok)
        self.assertIn("flat", result.reason)
        self.assertIsNone(result.width_px)

    def test_gap_between_points(self):
        centre = (40.0, 40.0)
        rows = band_image(80, 80, centre, 30.0, 7.0, 40.0, 200.0)
        a, b = across_band(centre, 30.0, 15.0)
        result = profile.gap_between_points(rows, 80, 80, a, b)
        self.assertTrue(result.ok, result.reason)
        self.assertAlmostEqual(result.width_px, 7.0, delta=0.3)


class GapWidthOnProfileTests(unittest.TestCase):
    def test_exact_half_height_interpolation(self):
        # Edges ramp linearly 100 -> 0 over 4 samples; half height (50) falls
        # exactly on a sample on each side.
        samples = [100] * 8 + [75, 50, 25] + [0] * 6 + [25, 50, 75] + [100] * 8
        result = profile.gap_width(samples, 1.0)
        self.assertTrue(result.ok, result.reason)
        self.assertAlmostEqual(result.left_edge, 9.0)
        self.assertAlmostEqual(result.right_edge, 18.0)
        self.assertAlmostEqual(result.width_px, 9.0)
        self.assertEqual(result.trough_value, 0.0)
        self.assertEqual(result.contrast, 100.0)

    def test_sub_sample_interpolation(self):
        # Hard step: the half height lies midway between two samples.
        samples = [100] * 8 + [0] * 5 + [100] * 8
        result = profile.gap_width(samples, 1.0)
        self.assertTrue(result.ok, result.reason)
        self.assertAlmostEqual(result.left_edge, 7.5)
        self.assertAlmostEqual(result.right_edge, 12.5)
        self.assertAlmostEqual(result.width_px, 5.0)

    def test_step_scales_the_width(self):
        samples = [100] * 8 + [0] * 5 + [100] * 8
        self.assertAlmostEqual(profile.gap_width(samples, 0.5).width_px, 2.5)

    def test_unequal_shoulders_use_their_own_half_height(self):
        samples = [200] * 8 + [150, 100, 50] + [0] * 6 + [25, 50, 75] + [100] * 8
        result = profile.gap_width(samples, 1.0)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.shoulder_left, 200.0)
        self.assertEqual(result.shoulder_right, 100.0)
        self.assertEqual(result.contrast, 100.0)
        self.assertAlmostEqual(result.left_edge, 9.0)
        self.assertAlmostEqual(result.right_edge, 18.0)

    def test_shoulder_is_the_adjacent_plateau_not_a_far_peak(self):
        samples = [100] * 8 + [0] * 5 + [100] * 8 + [250] * 6
        result = profile.gap_width(samples, 1.0)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.shoulder_right, 100.0)
        self.assertAlmostEqual(result.width_px, 5.0)

    def test_ripple_inside_the_gap_is_not_taken_for_an_edge(self):
        samples = [100] * 8 + [0, 0, 8, 0, 0, 0] + [100] * 8
        result = profile.gap_width(samples, 1.0)
        self.assertTrue(result.ok, result.reason)
        self.assertAlmostEqual(result.left_edge, 7.5)
        self.assertAlmostEqual(result.right_edge, 13.5)
        self.assertEqual(result.shoulder_right, 100.0)

    def test_thin_bright_wall_between_two_gaps(self):
        # The right shoulder is a wall only two samples wide before a second gap.
        samples = [100] * 8 + [0] * 5 + [100, 100] + [10] * 5 + [100] * 8
        result = profile.gap_width(samples, 1.0)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.shoulder_right, 100.0)
        self.assertAlmostEqual(result.width_px, 5.0)

    def test_contrast_below_minimum(self):
        samples = [100] * 10 + [90] * 6 + [100] * 10 + [200] * 10
        result = profile.gap_width(samples, 0.5)
        self.assertFalse(result.ok)
        self.assertIn("no clear gap", result.reason)
        self.assertAlmostEqual(result.contrast, 10.0)
        # The same dip passes when the requirement is lowered.
        relaxed = profile.gap_width(samples, 0.5, min_contrast=0.05)
        self.assertTrue(relaxed.ok, relaxed.reason)
        self.assertAlmostEqual(relaxed.width_px, 3.0)

    def test_absolute_minimum_contrast(self):
        samples = [100] * 8 + [97] * 5 + [100] * 8
        self.assertTrue(profile.gap_width(samples, 1.0).ok)
        result = profile.gap_width(samples, 1.0, min_contrast_abs=10.0)
        self.assertFalse(result.ok)
        self.assertIn("no clear gap", result.reason)

    def test_gap_running_off_either_end(self):
        left = profile.gap_width([0] * 6 + [100] * 10, 1.0)
        self.assertFalse(left.ok)
        self.assertIn("left end", left.reason)
        right = profile.gap_width([100] * 10 + [0] * 6, 1.0)
        self.assertFalse(right.ok)
        self.assertIn("right end", right.reason)

    def test_profile_ends_while_still_rising(self):
        result = profile.gap_width([100] * 8 + [0] * 5 + [40, 80], 1.0)
        self.assertFalse(result.ok)
        self.assertIn("right shoulder", result.reason)

    def test_too_short(self):
        result = profile.gap_width([1, 0, 1], 1.0)
        self.assertFalse(result.ok)
        self.assertIn("short", result.reason)

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            profile.gap_width([1, 2, 3, 4, 5], 1.0, polarity="grey")
        with self.assertRaises(ValueError):
            profile.gap_width([1, 2, 3, 4, 5], 0)


class LoadGrayscaleTests(unittest.TestCase):
    def test_clear_message_without_pillow(self):
        with mock.patch.dict(sys.modules, {"PIL": None}):
            with self.assertRaises(ImportError) as caught:
                profile.load_grayscale("does-not-matter.png")
        self.assertIn("Pillow", str(caught.exception))
        self.assertIn("isophoricbrain[image]", str(caught.exception))

    @unittest.skipUnless(HAVE_PILLOW, "Pillow is not installed")
    def test_round_trip_8_bit(self):
        from PIL import Image

        rows = band_image(48, 32, (24.0, 16.0), 90.0, 6.0, 40.0, 200.0)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "synthetic.png")
            image = Image.new("L", (48, 32))
            image.putdata([int(round(v)) for row in rows for v in row])
            image.save(path)
            loaded, width, height = profile.load_grayscale(path)
        self.assertEqual((width, height), (48, 32))
        self.assertEqual(len(loaded), 32)
        self.assertEqual(len(loaded[0]), 48)
        self.assertEqual(loaded[5][3], 200)
        self.assertEqual(loaded[16][24], 40)
        result = profile.gap_between_points(loaded, width, height, (10, 16), (38, 16))
        self.assertTrue(result.ok, result.reason)
        self.assertAlmostEqual(result.width_px, 6.0, delta=0.3)

    @unittest.skipUnless(HAVE_PILLOW, "Pillow is not installed")
    def test_colour_image_is_converted(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "synthetic-rgb.png")
            Image.new("RGB", (4, 3), (90, 90, 90)).save(path)
            loaded, width, height = profile.load_grayscale(path)
        self.assertEqual((width, height), (4, 3))
        self.assertEqual(loaded, [[90] * 4 for _ in range(3)])

    @unittest.skipUnless(HAVE_PILLOW, "Pillow is not installed")
    def test_16_bit_values_are_kept(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "synthetic-16.png")
            image = Image.new("I;16", (3, 2))
            for x in range(3):
                for y in range(2):
                    image.putpixel((x, y), 1000 * (x + 1) + y)
            image.save(path)
            loaded, width, height = profile.load_grayscale(path)
        self.assertEqual((width, height), (3, 2))
        self.assertEqual(loaded, [[1000.0, 2000.0, 3000.0], [1001.0, 2001.0, 3001.0]])


if __name__ == "__main__":
    unittest.main()
