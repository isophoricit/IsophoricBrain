"""The midline plane of a head that is turned and rolled in the scanner."""

import math
import os
import tempfile
import unittest

from isophoricbrain import finder, midplane, volume
from test_volume import TEMPLATE, write_nifti

SLICES = 45  # of 2 mm
MIDDLE = 22.0


def leaning_head(yaw, roll):
    """``value(x, y, z)`` of a head whose midline is the template, turned and rolled by these angles (degrees).

    Away from its midline plane the head is drawn smaller and fades, alike on
    both sides.
    """
    width, height = TEMPLATE.width, TEMPLATE.height
    values = [float(value) for value in TEMPLATE.values]
    across, up = math.tan(math.radians(yaw)), math.tan(math.radians(roll))
    length = math.sqrt(1.0 + across * across + up * up)
    normal = (1.0 / length, across / length, up / length)
    centre = (2.0 * MIDDLE, (width - 1) / 2.0, (height - 1) / 2.0)

    def value(x, y, z):
        place = (2.0 * x - centre[0], y - centre[1], z - centre[2])
        away = sum(a * b for a, b in zip(place, normal))
        # the foot of the place on the midline plane; for small angles y and z serve as its directions
        y, z = place[1] - away * normal[1], place[2] - away * normal[2]
        far = abs(away) / 60.0
        if far >= 1.0 or (y / centre[1]) ** 2 + (z / centre[2]) ** 2 > 1.0 - far * far:
            return 0.0
        size = 1.0 - 0.3 * far
        col, row = centre[1] - y / size, centre[2] - z / size
        if not (0 <= col <= width - 1 and 0 <= row <= height - 1):
            return 0.0
        return (1.0 - 0.5 * far) * finder._bilinear(values, width, height, col, row)

    return value


class MidplaneTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "head.nii.gz")

    def scan(self, yaw, roll, slices=SLICES, **options):
        write_nifti(self.path, leaning_head(yaw, roll), (slices, TEMPLATE.width, TEMPLATE.height), **options)
        return volume.read_nifti(self.path)

    def test_the_lean_is_measured_and_the_picture_follows_the_plane(self):
        for options in ({}, {"order": (1, 2, 0), "signs": (-1, -1, 1)}):
            scan = self.scan(7.0, -5.0, **options)
            (picture,) = volume.midline_picture(scan)
            self.assertIsNotNone(picture.plane, options)
            self.assertAlmostEqual(picture.plane.yaw_deg, 7.0, delta=0.7)
            self.assertAlmostEqual(picture.plane.roll_deg, -5.0, delta=0.7)
            self.assertIn("turned 7 and rolled 5 degrees", picture.notes[0])
            self.assertAlmostEqual(picture.as_dict()["turned_deg"], 7.0, delta=0.7)

            # On the plane the finder sees the template itself; on the best single slice it sees less of it.
            on_plane = finder.find(picture.pixels, picture.width, picture.height, upright=True, spacing_mm=picture.spacing_mm)
            single = volume.sagittal_picture(scan, volume.find_midline(scan)[0])
            on_slice = finder.find(single.pixels, single.width, single.height, upright=True, spacing_mm=single.spacing_mm)
            self.assertTrue(on_plane.ok, on_plane.reason)
            self.assertGreater(on_plane.match, on_slice.match + 0.05)

    def test_a_place_in_the_scan_and_its_place_on_the_picture_agree(self):
        scan = self.scan(6.0, 4.0)
        plane = midplane.fit(scan, MIDDLE)
        first, right, down, width, height, spacing = midplane.view(scan, plane)
        self.assertAlmostEqual(spacing, 1.0, places=4)
        for step in (right, down):
            self.assertAlmostEqual(math.hypot(*step), spacing, places=6)
            self.assertAlmostEqual(sum(a * b for a, b in zip(step, plane.normal)), 0.0, places=6)
        self.assertAlmostEqual(sum(a * b for a, b in zip(right, down)), 0.0, places=6)
        self.assertLess(right[1], 0.0)  # the face is to the left
        self.assertLess(down[2], 0.0)  # the top of the head is up
        corner = [first[r] + (width - 1) * right[r] + (height - 1) * down[r] for r in range(3)]
        self.assertAlmostEqual(plane.distance_mm(first), 0.0, places=6)
        self.assertAlmostEqual(plane.distance_mm(corner), 0.0, places=6)

    def test_a_straight_head_is_cut_along_its_slice(self):
        (picture,) = volume.midline_picture(self.scan(0.0, 0.0))
        self.assertIsNone(picture.plane)
        self.assertEqual(picture.position, MIDDLE)
        self.assertEqual(picture.as_dict()["turned_deg"], 0.0)

    def test_thick_slices_are_not_cut_across(self):
        scan = self.scan(7.0, 0.0, slices=22, mm=(4.0, 1.0, 1.0))
        for picture in volume.midline_picture(scan):
            self.assertIsNone(picture.plane)

    def test_a_block_with_nothing_in_it_has_no_plane(self):
        shape = (20, 40, 40)
        affine = ((2.0, 0.0, 0.0, 0.0), (0.0, 2.0, 0.0, 0.0), (0.0, 0.0, 2.0, 0.0))
        self.assertIsNone(midplane.fit(volume.Volume(shape, affine, [0.0] * (20 * 40 * 40)), 10.0))


if __name__ == "__main__":
    unittest.main()
