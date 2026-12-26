import contextlib
import gzip
import io
import json
import math
import os
import random
import struct
import tempfile
import unittest
from array import array

from isophoricbrain import cli, finder, report, volume

TEMPLATE = finder.load_template()


def run(*argv):
    """Run the command line; return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as stop:
            code = stop.code
    return code, out.getvalue(), err.getvalue()


def head(picture, width, height, slices, centre, reach):
    """A block of slices that mirrors about ``centre``.

    The slice at the centre is the picture. Away from it the picture is cut
    smaller, as a head is, and fades into another pattern, so that slices at
    different distances differ and slices at the same distance on either
    side are the same.

    Returns ``value(x, y, z)`` with x counted from left to right, y from the
    back of the head to the front and z from the bottom up, as in the body.
    The picture has the face to the left and the top of the head up.
    """
    last = width * height - 1

    def value(x, y, z):
        away = abs(x - centre) / reach
        if away >= 1.0:
            return 0.0
        col, row = width - 1 - y, height - 1 - z
        u = (col - (width - 1) / 2.0) / (width / 2.0)
        v = (row - (height - 1) / 2.0) / (height / 2.0)
        if u * u + v * v > 1.0 - away * away:
            return 0.0
        at = row * width + col
        return (1.0 - away) * picture[at] + away * picture[last - at]

    return value


def write_nifti(path, value, counts, order=(0, 1, 2), signs=(1, 1, 1), mm=(2.0, 1.0, 1.0), code=16, endian="<", form="s"):
    """Write ``value(x, y, z)`` as a NIfTI-1 file.

    ``counts`` and ``mm`` are given for the body directions (right, front,
    up). The file's voxel direction k runs along body direction ``order[k]``,
    forwards or backwards by ``signs[k]``.
    """
    shape = [counts[order[k]] for k in range(3)]
    data = array({2: "B", 4: "h", 16: "f"}[code])
    at = [0, 0, 0]
    for k2 in range(shape[2]):
        for k1 in range(shape[1]):
            for k0 in range(shape[0]):
                for k, index in enumerate((k0, k1, k2)):
                    at[order[k]] = index if signs[k] > 0 else shape[k] - 1 - index
                number = value(at[0], at[1], at[2])
                data.append(number if code == 16 else int(round(number)))
    if endian == ">":
        data.byteswap()
    rows = []
    for world in range(3):
        row = [0.0, 0.0, 0.0, -17.0 * (world + 1)]
        for k in range(3):
            if order[k] == world:
                row[k] = signs[k] * mm[world]
        rows.append(row)
    header = bytearray(352)
    struct.pack_into(endian + "i", header, 0, 348)
    struct.pack_into(endian + "8h", header, 40, 3, shape[0], shape[1], shape[2], 1, 1, 1, 1)
    struct.pack_into(endian + "h", header, 70, code)
    struct.pack_into(endian + "h", header, 72, {2: 8, 4: 16, 16: 32}[code])
    struct.pack_into(endian + "8f", header, 76, 1.0, mm[order[0]], mm[order[1]], mm[order[2]], 0, 0, 0, 0)
    struct.pack_into(endian + "f", header, 108, 352.0)
    if form == "s":
        struct.pack_into(endian + "2h", header, 252, 0, 1)
        for world in range(3):
            struct.pack_into(endian + "4f", header, 280 + 16 * world, *rows[world])
    elif form == "q":
        # No turn at all: only right for a file stored in the body's own order.
        struct.pack_into(endian + "2h", header, 252, 1, 0)
        struct.pack_into(endian + "3f", header, 256, 0.0, 0.0, 0.0)
        struct.pack_into(endian + "3f", header, 268, rows[0][3], rows[1][3], rows[2][3])
    header[344:348] = b"n+1\0"
    body = bytes(header) + data.tobytes()
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "wb") as handle:
        handle.write(body)


class Files(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def path(self, name):
        return os.path.join(self.folder.name, name)


def small_picture(width=22, height=30, seed=5):
    rng = random.Random(seed)
    return [float(rng.randrange(20, 255)) for _ in range(width * height)]


class ReadingTests(Files):
    """The same head stored every way round comes out as the same picture."""

    def test_every_storage_order_and_direction_gives_the_same_picture(self):
        width, height, slices = 22, 30, 24
        picture = small_picture(width, height)
        value = head(picture, width, height, slices, 13, 30.0)
        wanted = None
        seen = 0
        for order in ((0, 1, 2), (1, 0, 2), (2, 1, 0), (1, 2, 0)):
            for signs in ((1, 1, 1), (-1, 1, -1), (1, -1, 1), (-1, -1, -1)):
                name = self.path("o%d%d%d_%d.nii" % (order + (seen,)))
                write_nifti(name, value, (slices, width, height), order, signs)
                scan = volume.read_nifti(name)
                position, likeness, slice_mm = volume.find_midline(scan)
                # counted along the file's own left-right direction, which may run right to left
                k = order.index(0)
                self.assertEqual(position, 13 if signs[k] > 0 else slices - 1 - 13, (order, signs))
                self.assertGreater(likeness, 0.99)
                self.assertAlmostEqual(slice_mm, 2.0, places=4)
                (cut,) = volume.midline_picture(scan)
                self.assertEqual((cut.width, cut.height), (width, height))
                self.assertAlmostEqual(cut.spacing_mm, 1.0, places=4)
                if wanted is None:
                    wanted = cut.pixels
                    # ... and that picture is the one that went in: the face (column 0) and the top (row 0) kept
                    inside = [bool(value(13, width - 1 - i % width, height - 1 - i // width)) for i in range(width * height)]
                    self.assertGreater(sum(inside), 300)
                    source = volume._to_bytes([picture[i] if inside[i] else 0.0 for i in range(width * height)])
                    self.assertEqual(cut.pixels, source)
                self.assertEqual(cut.pixels, wanted, (order, signs))
                seen += 1
        self.assertEqual(seen, 16)

    def test_whole_numbers_big_endian_and_packed_files_are_read(self):
        width, height, slices = 22, 30, 24
        value = head(small_picture(width, height), width, height, slices, 11, 30.0)
        write_nifti(self.path("plain.nii"), value, (slices, width, height))
        wanted = volume.midline_picture(volume.read_nifti(self.path("plain.nii")))[0]
        for name, options in (
            ("short.nii", {"code": 4}),
            ("byte.nii.gz", {"code": 2}),
            ("big.nii", {"endian": ">"}),
            ("bigshort.nii.gz", {"code": 4, "endian": ">"}),
            ("quaternion.nii", {"form": "q"}),
        ):
            write_nifti(self.path(name), value, (slices, width, height), **options)
            (cut,) = volume.midline_picture(volume.read_nifti(self.path(name)))
            self.assertEqual(cut.position, 11.0, name)
            self.assertEqual(cut.pixels, wanted.pixels, name)

    def test_pixels_that_are_not_square_are_made_square(self):
        width, height, slices = 22, 30, 24
        value = head(small_picture(width, height), width, height, slices, 12, 30.0)
        write_nifti(self.path("flat.nii"), value, (slices, width, height), mm=(2.0, 1.0, 2.0))
        (cut,) = volume.midline_picture(volume.read_nifti(self.path("flat.nii")))
        self.assertEqual((cut.width, cut.height), (width, 2 * height))
        self.assertAlmostEqual(cut.spacing_mm, 1.0, places=4)

    def test_files_that_are_not_scans_are_refused_in_words(self):
        cases = {
            "short.nii": b"abc",
            "other.nii": bytes(400),
            "second.nii": struct.pack("<i", 540) + bytes(600),
        }
        for name, body in cases.items():
            with open(self.path(name), "wb") as handle:
                handle.write(body)
            with self.assertRaises(ValueError, msg=name):
                volume.read_nifti(self.path(name))
        with self.assertRaises(ValueError):
            volume.read_nifti(self.path("missing.nii"))
        with open(self.path("broken.nii.gz"), "wb") as handle:
            handle.write(b"not packed at all")
        with self.assertRaises(ValueError):
            volume.read_nifti(self.path("broken.nii.gz"))

    def test_a_file_cut_short_or_without_orientation_is_refused(self):
        width, height, slices = 22, 30, 24
        value = head(small_picture(width, height), width, height, slices, 12, 30.0)
        write_nifti(self.path("whole.nii"), value, (slices, width, height))
        with open(self.path("whole.nii"), "rb") as handle:
            body = bytearray(handle.read())
        with open(self.path("cut.nii"), "wb") as handle:
            handle.write(body[: len(body) // 2])
        with self.assertRaisesRegex(ValueError, "shorter"):
            volume.read_nifti(self.path("cut.nii"))
        struct.pack_into("<2h", body, 252, 0, 0)
        with open(self.path("lost.nii"), "wb") as handle:
            handle.write(body)
        with self.assertRaisesRegex(ValueError, "which way the head lies"):
            volume.read_nifti(self.path("lost.nii"))
        struct.pack_into("<2h", body, 252, 0, 1)
        struct.pack_into("<h", body, 70, 1536)
        with open(self.path("kind.nii"), "wb") as handle:
            handle.write(body)
        with self.assertRaisesRegex(ValueError, "data type"):
            volume.read_nifti(self.path("kind.nii"))

    def test_a_negative_scale_in_the_header_turns_dark_and_bright_round(self):
        width, height, slices = 22, 30, 24
        value = head(small_picture(width, height), width, height, slices, 12, 30.0)
        write_nifti(self.path("plain.nii"), value, (slices, width, height))
        write_nifti(self.path("scaled.nii"), lambda x, y, z: -2.0 * value(x, y, z), (slices, width, height))
        with open(self.path("scaled.nii"), "rb") as handle:
            body = bytearray(handle.read())
        struct.pack_into("<2f", body, 112, -0.5, 0.0)  # scl_slope, scl_inter
        with open(self.path("scaled.nii"), "wb") as handle:
            handle.write(body)
        plain = volume.midline_picture(volume.read_nifti(self.path("plain.nii")))[0]
        scaled = volume.midline_picture(volume.read_nifti(self.path("scaled.nii")))[0]
        self.assertEqual(scaled.pixels, plain.pixels)

    def test_values_that_are_not_numbers_count_as_nothing(self):
        width, height, slices = 22, 30, 24
        value = head(small_picture(width, height), width, height, slices, 12, 30.0)

        def holed(x, y, z):
            found = value(x, y, z)
            return found if found else float("nan") if (x + y) % 2 else float("inf")

        write_nifti(self.path("plain.nii"), value, (slices, width, height))
        write_nifti(self.path("holed.nii"), holed, (slices, width, height))
        plain = volume.midline_picture(volume.read_nifti(self.path("plain.nii")))[0]
        cut = volume.midline_picture(volume.read_nifti(self.path("holed.nii")))[0]
        self.assertEqual(cut.position, plain.position)
        self.assertEqual(cut.pixels, plain.pixels)

    def test_scan_names(self):
        self.assertTrue(volume.is_scan_name("a/b/Scan.NII.GZ"))
        self.assertTrue(volume.is_scan_name("scan.nii"))
        self.assertFalse(volume.is_scan_name("scan.png"))
        self.assertFalse(volume.is_scan_name("scan.nii.png"))


class DirectionTests(unittest.TestCase):
    def leaning(self, order, mm, axis, degrees):
        """A block whose voxel direction k runs along body direction order[k], then turned about a body axis."""
        a, b = [k for k in range(3) if k != axis]
        c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
        turn = [[1.0 if r == k else 0.0 for k in range(3)] for r in range(3)]
        turn[a][a], turn[a][b], turn[b][a], turn[b][b] = c, -s, s, c
        affine = tuple(tuple([turn[r][order[k]] * mm[k] for k in range(3)] + [0.0]) for r in range(3))
        return volume.Volume((2, 2, 2), affine, [0.0] * 8)

    def test_thick_slices_that_lean_keep_their_directions(self):
        # stacks from above, from the front and from the side; 0.5 mm pixels, 6 mm slices
        for order in ((0, 1, 2), (0, 2, 1), (1, 2, 0)):
            for axis in range(3):
                for degrees in (-40, -20, -5, 0, 5, 20, 40):
                    with self.subTest(order=order, axis=axis, degrees=degrees):
                        axes = self.leaning(order, (0.5, 0.5, 6.0), axis, degrees).axes()
                        self.assertEqual([order[k] for k, _, _ in axes], [0, 1, 2])
                        self.assertEqual([sign for _, sign, _ in axes], [1, 1, 1])
                        self.assertAlmostEqual(axes[order[2]][2], 6.0)


class SymmetryTests(unittest.TestCase):
    """The midline is where the slices mirror best."""

    def stack(self, count, centre, seed=1, cells=40):
        # As in a head, a slice looks much like its neighbours and less like slices further off.
        rng = random.Random(seed)
        middle = [rng.random() for _ in range(cells)]
        edge = [rng.random() for _ in range(cells)]

        def slice_at(index):
            away = abs(index - centre) / 40.0
            return [(1.0 - away) * a + away * b for a, b in zip(middle, edge)]

        return [slice_at(i) for i in range(count)]

    def test_the_centre_is_found_on_a_slice_and_between_two(self):
        for centre in (14.0, 17.0, 15.5, 20.5):
            position, likeness = volume.symmetry_centre(self.stack(34, centre), 1.0)
            self.assertEqual(position, centre)
            self.assertGreater(likeness, 0.99)

    def test_thick_slices(self):
        for centre in (8.0, 9.5):
            position, likeness = volume.symmetry_centre(self.stack(18, centre), 4.0)
            self.assertEqual(position, centre)
            self.assertGreater(likeness, 0.99)

    def test_a_brighter_half_does_not_move_the_centre(self):
        slices = self.stack(34, 16.0)
        slices = [[value * (3.0 if index > 16 else 1.0) + (40.0 if index > 16 else 0.0) for value in row] for index, row in enumerate(slices)]
        self.assertEqual(volume.symmetry_centre(slices, 1.0)[0], 16.0)

    def test_a_stack_that_mirrors_nowhere_scores_low(self):
        rng = random.Random(3)
        slices = [[rng.random() for _ in range(60)] for _ in range(30)]
        self.assertLess(volume.symmetry_centre(slices, 1.0)[1], 0.4)

    def test_too_few_slices_or_nothing_in_them_is_refused(self):
        with self.assertRaisesRegex(ValueError, "too few slices"):
            volume.symmetry_centre(self.stack(5, 2.0), 1.0)
        with self.assertRaisesRegex(ValueError, "too few slices"):
            volume.symmetry_centre([[0.0] * 10 for _ in range(20)], 1.0)
        with self.assertRaises(ValueError):
            volume.symmetry_centre(self.stack(20, 10.0), 0.0)


class FindInScanTests(Files):
    """From a scan file to proposed points, with the slice chosen by the program."""

    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory()
        width, height = TEMPLATE.width, TEMPLATE.height
        picture = [float(value) for value in TEMPLATE.values]
        # 2 mm slices, the midline on slice 9 of 20, stored back to front and upside down
        cls.thin = os.path.join(cls.shared.name, "thin.nii.gz")
        write_nifti(cls.thin, head(picture, width, height, 20, 9, 28.0), (20, width, height), (1, 2, 0), (-1, -1, 1))
        # 4 mm slices, the midline between slices 5 and 6 of 12
        cls.thick = os.path.join(cls.shared.name, "thick.nii.gz")
        write_nifti(cls.thick, head(picture, width, height, 12, 5.5, 14.0), (12, width, height), mm=(4.0, 1.0, 1.0))

    @classmethod
    def tearDownClass(cls):
        cls.shared.cleanup()

    def test_the_midline_slice_is_cut_and_the_points_are_placed(self):
        result, cut = volume.find_in_scan(self.thin)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(cut.position, 9.0)
        self.assertEqual(cut.midline, 9.0)
        self.assertEqual(cut.off_midline_mm, 0.0)
        self.assertEqual(cut.slices, 1)
        self.assertEqual((cut.width, cut.height), (TEMPLATE.width, TEMPLATE.height))
        self.assertEqual(cut.notes, [])
        self.assertEqual(result.facing, "left")
        # the picture is the template, so every point lies where the template has it
        for name, at in result.landmarks().items():
            if name in TEMPLATE.landmarks:
                wanted = TEMPLATE.landmarks[name][0]
                self.assertLess(abs(at[0] - wanted[0]) + abs(at[1] - wanted[1]), 4.0, name)
        self.assertAlmostEqual(result.scale() * cut.spacing_mm, 1.0, delta=0.03)

    def test_a_slice_to_one_side_is_named_as_such(self):
        result, cut = volume.find_in_scan(self.thin, slice_index=13)
        self.assertEqual(cut.position, 13.0)
        self.assertEqual(cut.midline, 9.0)
        self.assertAlmostEqual(cut.off_midline_mm, 8.0, places=3)
        self.assertTrue(cut.as_dict()["off_midline"])
        sentence = report.scan_slice_sentence(cut.as_dict())
        self.assertIn("8.0 mm to one side of the midline", sentence)
        self.assertIn("may be wrong", sentence)
        with self.assertRaisesRegex(ValueError, "no slice 40"):
            volume.find_in_scan(self.thin, slice_index=40)

    def test_between_two_thick_slices_the_better_matched_one_is_used(self):
        scan = volume.read_nifti(self.thick)
        self.assertEqual([cut.position for cut in volume.midline_picture(scan)], [5.0, 6.0])
        result, cut = volume.find_in_scan(self.thick)
        self.assertTrue(result.ok, result.reason)
        self.assertIn(cut.position, (5.0, 6.0))
        self.assertEqual(cut.midline, 5.5)
        self.assertAlmostEqual(cut.off_midline_mm, 2.0, places=3)
        self.assertFalse(cut.as_dict()["off_midline"])  # the half slice that cannot be avoided
        self.assertIn(volume.BETWEEN_NOTE, cut.notes)
        sentence = report.scan_slice_sentence(cut.as_dict())
        self.assertIn("found the midline at slice 5.5", sentence)
        self.assertNotIn("to one side", sentence)

    def test_the_points_file_of_a_scan_measures_its_gap_lines_on_the_scan(self):
        code, text, err = run("find", self.thin, "--document")
        self.assertEqual(code, 0, err)
        data = json.loads(text)
        self.assertTrue(data["gaps"])
        points = os.path.join(self.shared.name, "points.json")
        self.addCleanup(os.remove, points)
        with open(points, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        code, text, err = run("measure", "--landmarks", points, "--image", self.thin, "--json")
        self.assertEqual(code, 0, err)
        found = {entry["key"]: entry["value"] for entry in json.loads(text)["measurements"]}
        result, cut = volume.find_in_scan(self.thin)
        wanted = result.as_dict()["lines"][0]
        self.assertAlmostEqual(found[wanted["measurement"]], wanted["width_px"] * cut.spacing_mm, delta=0.05)
        # a scan whose picture has another size is not the one the points lie on
        data["slice"]["width"] += 1
        with open(points, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        code, text, err = run("measure", "--landmarks", points, "--image", self.thin, "--json")
        self.assertNotEqual(code, 0)
        self.assertIn("scan", err)

    def test_the_command_line_takes_a_scan_file(self):
        code, text, _ = run("find", self.thin)
        self.assertEqual(code, 0)
        self.assertIn("Slice 9 of the scan file was used", text)
        self.assertIn("Proposed points", text)
        # the scan file is only read: nothing is written beside it
        self.assertEqual(sorted(os.listdir(self.shared.name)), ["thick.nii.gz", "thin.nii.gz"])

        code, text, _ = run("find", self.thin, "--json")
        self.assertEqual(code, 0)
        found = json.loads(text)
        self.assertEqual(found["scan"]["slice"], 9.0)
        self.assertEqual(found["scan"]["off_midline_mm"], 0.0)
        self.assertGreater(found["scan"]["symmetry"], 0.9)

        code, text, _ = run("find", self.thin, "--document")
        self.assertEqual(code, 0)
        data = json.loads(text)
        self.assertAlmostEqual(data["spacing_mm"], 1.0, places=3)
        self.assertIn("Slice 9 of the scan file was used", data["comment"])

    def test_slice_is_for_scan_files_only(self):
        code, _, said = run("find", self.path("picture.png"), "--slice", "3")
        self.assertNotEqual(code, 0)
        self.assertIn("scan file", said)


class LowSymmetryTests(Files):
    def test_a_scan_whose_halves_differ_carries_a_note(self):
        width, height, slices = 22, 30, 24
        rng = random.Random(9)
        noise = {}

        def value(x, y, z):
            return noise.setdefault((x, y, z), float(rng.randrange(0, 255)))

        write_nifti(self.path("noise.nii"), value, (slices, width, height), mm=(2.0, 5.0, 5.0))
        cuts = volume.midline_picture(volume.read_nifti(self.path("noise.nii")))
        self.assertLess(cuts[0].symmetry, volume.SYMMETRY_LOW)
        self.assertTrue(any("not much alike" in note for note in cuts[0].notes))


if __name__ == "__main__":
    unittest.main()
