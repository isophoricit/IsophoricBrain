import math
import random
import unittest
from functools import lru_cache
from importlib import resources

from isophoricbrain import document, finder, measure, profile

TEMPLATE = finder.load_template()
MARKS = {name: entry[0] for name, entry in TEMPLATE.landmarks.items() if name not in finder.GUIDES}


def matched(result):
    """The points placed from the template, without those followed on the picture."""
    return [point for point in result.points if not point.traced]


def mirrored(values, width, height):
    out = []
    for y in range(height):
        row = values[y * width : (y + 1) * width]
        out.extend(reversed(row))
    return out


def placed(scale, left, top, width, height):
    """The template enlarged by ``scale`` and set into a dark picture."""
    inner_w = int(round(TEMPLATE.width * scale))
    inner_h = int(round(TEMPLATE.height * scale))
    inner = finder._resample(list(TEMPLATE.values), TEMPLATE.width, TEMPLATE.height, inner_w, inner_h)
    picture = [0.0] * (width * height)
    for y in range(inner_h):
        start = (top + y) * width + left
        picture[start : start + inner_w] = inner[y * inner_w : (y + 1) * inner_w]

    def where(point):
        return (
            (point[0] + 0.5) * inner_w / TEMPLATE.width - 0.5 + left,
            (point[1] + 0.5) * inner_h / TEMPLATE.height - 0.5 + top,
        )

    return picture, where


@lru_cache(maxsize=None)
def on_template():
    return finder.find(list(TEMPLATE.values), TEMPLATE.width, TEMPLATE.height)


@lru_cache(maxsize=None)
def enlarged():
    picture, where = placed(1.6, 40, 30, 460, 380)
    return picture, where, finder.find(picture, 460, 380)


class TemplateTests(unittest.TestCase):
    def test_template_is_packaged_with_its_notice(self):
        folder = resources.files("isophoricbrain").joinpath("data")
        for name in (finder.TEMPLATE_PICTURE, finder.TEMPLATE_POINTS, "midline_template.LICENSE.txt"):
            self.assertTrue(folder.joinpath(name).is_file(), name)
        notice = folder.joinpath("midline_template.LICENSE.txt").read_text(encoding="utf-8")
        self.assertIn("Copyright (C) 1993-2004 Louis Collins", notice)
        self.assertIn("Permission to use, copy, modify, and distribute", notice)
        self.assertIn("Fonov", notice)

    def test_template_size_and_landmarks(self):
        self.assertEqual((TEMPLATE.width, TEMPLATE.height), (229, 193))
        self.assertEqual(len(TEMPLATE.values), 229 * 193)
        self.assertEqual(len(MARKS), 10)
        self.assertEqual(len(TEMPLATE.landmarks), 10 + len(finder.GUIDES))
        for name, (at, inside, way) in TEMPLATE.landmarks.items():
            if name not in finder.GUIDES:
                self.assertIn(name, measure.landmark_names())
            self.assertNotEqual(at, inside, name)
            self.assertNotEqual(way, 0, name)

    def test_guides_bound_gap_lines_and_are_not_landmarks(self):
        for name, moves_with in finder.GUIDES.items():
            self.assertIn(name, TEMPLATE.landmarks)
            self.assertNotIn(name, measure.landmark_names())
            self.assertIn(moves_with, MARKS)
        self.assertNotIn("optic_chiasm_inferior", on_template().landmarks())

    def test_anchors_and_areas_name_template_landmarks(self):
        for name in finder.ANCHORS:
            self.assertIn(name, TEMPLATE.landmarks)
        grouped = [name for area in finder.AREAS for name in area]
        self.assertEqual(sorted(grouped + list(finder.ANCHORS)), sorted(MARKS))


class FindTests(unittest.TestCase):
    def test_the_template_itself_gives_back_its_marks(self):
        result = on_template()
        self.assertTrue(result.ok)
        self.assertGreater(result.match, 0.95)
        self.assertEqual(result.facing, "left")
        self.assertEqual(sorted(point.name for point in matched(result)), sorted(MARKS))
        for point in matched(result):
            at = MARKS[point.name]
            self.assertLess(math.hypot(point.x - at[0], point.y - at[1]), 0.6, point.name)
            self.assertTrue(point.certain, point.name)

    def test_what_is_not_proposed_is_said(self):
        data = on_template().as_dict()
        # The template picture ends at the foramen magnum: nothing of C2 is on it.
        for name in ("dens_tip", "c2_posterior_top", "c2_posterior_bottom"):
            self.assertIn(name, data["not_covered"])
        # The basion is put at its typical place, and said to be uncertain.
        self.assertIn("basion", data["uncertain"])
        self.assertEqual(sorted(data["not_covered"] + list(data["landmarks"])), sorted(measure.landmark_names()))
        self.assertIn("by hand", data["not_covered_reason"])
        self.assertTrue(set(data["uncertain"]) <= set(data["traced"]))
        self.assertEqual(data["anchored"], [])
        self.assertIn("Check each one", data["notes"][0])
        self.assertIn("ruler lines are not drawn", data["rulers_not_proposed_reason"])

    def test_points_followed_on_the_picture_are_told_apart(self):
        result = on_template()
        data = result.as_dict()
        self.assertIn("tonsil_tip", data["traced"])
        self.assertIn("opisthion", data["traced"])
        self.assertTrue(set(data["traced"]).isdisjoint(MARKS))
        self.assertTrue(any("following the brainstem" in note for note in data["notes"]))
        self.assertTrue(any(note.startswith("Skull base:") for note in data["notes"]))
        # They lie below and behind the pons, inside the picture.
        pons = result.landmarks()["pons_anterior_far"]
        for name in ("tonsil_tip", "opisthion"):
            x, y = result.landmarks()[name]
            self.assertGreater(x, pons[0], name)
            self.assertGreater(y, pons[1] + 20, name)
            self.assertLess(y, TEMPLATE.height, name)

    def test_a_gap_line_is_proposed_only_when_its_gap_can_be_measured(self):
        result = on_template()
        data = result.as_dict()
        proposed = [line["measurement"] for line in data["lines"]]
        self.assertEqual(proposed, ["suprasellar_cistern_mm"])
        self.assertEqual(sorted(proposed + data["lines_not_proposed"]), sorted(finder.GAP_LINES))
        self.assertIn("Prepontine cistern: ", data["lines_not_proposed_reason"])
        line = result.lines[0]
        values = list(TEMPLATE.values)
        measured = profile.gap_between_points(values, TEMPLATE.width, TEMPLATE.height, line.a, line.b)
        self.assertTrue(measured.ok)
        self.assertAlmostEqual(measured.width_px, line.width_px)
        self.assertEqual(data["lines"][0]["width_px"], round(line.width_px, 2))
        # It runs from the pituitary gland up to the optic chiasm.
        self.assertGreater(line.a[1], line.b[1])
        self.assertLess(abs(line.a[1] - MARKS["pituitary_top"][1]), 8)

    def test_rows_are_taken_as_well_as_a_flat_list(self):
        width, height = TEMPLATE.width, TEMPLATE.height
        rows = [list(TEMPLATE.values[y * width : (y + 1) * width]) for y in range(height)]
        result = finder.find(rows, width, height)
        self.assertEqual(result.landmarks(), on_template().landmarks())

    def test_a_face_to_the_right_is_found_mirrored(self):
        width, height = TEMPLATE.width, TEMPLATE.height
        result = finder.find(mirrored(list(TEMPLATE.values), width, height), width, height)
        self.assertTrue(result.ok)
        self.assertEqual(result.facing, "right")
        for point in matched(result):
            at = MARKS[point.name]
            self.assertLess(math.hypot(point.x - (width - 1 - at[0]), point.y - at[1]), 1.0, point.name)
        # What was followed on the picture comes out mirrored too.
        straight = on_template().landmarks()
        turned = result.landmarks()
        for name in ("tonsil_tip", "opisthion"):
            self.assertLess(
                math.hypot(turned[name][0] - (width - 1 - straight[name][0]), turned[name][1] - straight[name][1]),
                2.0,
                name,
            )
        self.assertEqual([line.measurement for line in result.lines], ["suprasellar_cistern_mm"])

    def test_a_larger_head_set_off_centre_is_found(self):
        _, where, result = enlarged()
        self.assertTrue(result.ok)
        self.assertEqual(len(matched(result)), 10)
        straight = on_template().landmarks()
        for name in ("tonsil_tip", "opisthion"):
            x, y = where(straight[name])
            found = result.landmarks()[name]
            self.assertLess(math.hypot(found[0] - x, found[1] - y), 4.0, name)
        for point in matched(result):
            x, y = where(MARKS[point.name])
            self.assertLess(math.hypot(point.x - x, point.y - y), 1.6, point.name)

    def test_a_box_keeps_other_things_out(self):
        picture, where = placed(1.0, 30, 150, 520, 380)
        for y in range(10, 120):  # bright writing-like bars beside the head
            for x in range(300, 510):
                if (y // 6) % 2 == 0:
                    picture[y * 520 + x] = 255.0
        result = finder.find(picture, 520, 380, region=(20, 140, 270, 355))
        self.assertTrue(result.ok)
        for point in matched(result):
            x, y = where(MARKS[point.name])
            self.assertLess(math.hypot(point.x - x, point.y - y), 1.0, point.name)

    def test_bad_regions_and_sizes_are_explained(self):
        values = list(TEMPLATE.values)
        with self.assertRaises(ValueError):
            finder.find(values, TEMPLATE.width, TEMPLATE.height, region=(0, 0, 5, 5))
        with self.assertRaises(ValueError):
            finder.find(values, TEMPLATE.width, TEMPLATE.height, region=(0, 0, "x", 5))
        with self.assertRaises(ValueError):
            finder.find([0] * 100, 10, 10)


class RefusalTests(unittest.TestCase):
    def refused(self, picture, width, height):
        result = finder.find(picture, width, height)
        self.assertFalse(result.ok)
        self.assertEqual(result.points, ())
        self.assertLess(result.match, finder.MIN_MATCH)
        self.assertIn("corpus callosum", result.reason)
        self.assertIn("by hand", result.reason)
        return result

    def test_a_blank_picture(self):
        self.refused([0.0] * (200 * 180), 200, 180)

    def test_noise(self):
        chooser = random.Random(3)
        self.refused([chooser.random() * 255 for _ in range(200 * 180)], 200, 180)

    def test_a_picture_with_no_head_in_it(self):
        # Bright bars: a large bright area that is no head, tried at every slant.
        bars = [255.0 if (x // 20) % 2 == 0 and 30 < y < 150 else 0.0 for y in range(180) for x in range(200)]
        self.refused(bars, 200, 180)


class TurnedTests(unittest.TestCase):
    """The head is found whichever way round the picture lies."""

    def found(self, picture, width, height, where, within=1.0):
        result = finder.find(picture, width, height)
        self.assertTrue(result.ok, result.reason)
        self.assertGreater(result.match, 0.8)
        for point in matched(result):
            x, y = where(MARKS[point.name])
            self.assertLess(math.hypot(point.x - x, point.y - y), within, point.name)
        return result

    def test_a_head_lying_on_its_side(self):
        width, height = TEMPLATE.width, TEMPLATE.height
        turned = [TEMPLATE.values[x * width + y] for y in range(width) for x in range(height)]
        result = self.found(turned, height, width, lambda at: (at[1], at[0]))
        self.assertAlmostEqual(abs(result.turned_deg), 90.0, delta=3.0)

    def test_a_head_upside_down(self):
        width, height = TEMPLATE.width, TEMPLATE.height
        result = self.found(
            list(reversed(TEMPLATE.values)), width, height, lambda at: (width - 1 - at[0], height - 1 - at[1])
        )
        self.assertAlmostEqual(abs(result.turned_deg), 180.0, delta=3.0)

    def test_what_is_followed_on_the_picture_turns_with_it(self):
        # The points traced on the picture itself (not carried from the
        # template) land in the same places on an upside-down picture.
        width, height = TEMPLATE.width, TEMPLATE.height
        straight = on_template().landmarks()
        turned = finder.find(list(reversed(TEMPLATE.values)), width, height).landmarks()
        for name in ("tonsil_tip", "opisthion", "basion"):
            self.assertIn(name, turned)
            self.assertLess(
                math.hypot(turned[name][0] - (width - 1 - straight[name][0]), turned[name][1] - (height - 1 - straight[name][1])),
                2.0,
                name,
            )

    def test_an_upright_head_is_taken_as_it_stands(self):
        # A good upright match is not turned: no note about turning, no turn reported.
        result = on_template()
        self.assertTrue(result.ok)
        self.assertLess(abs(result.turned_deg), 2.0)
        self.assertNotIn(finder.TURNED_NOTE, result.notes)

    def slanted(self, degrees):
        """The template picture with the head lying at a slant, and where a template place lands on it."""
        width, height = TEMPLATE.width, TEMPLATE.height
        angle = math.radians(degrees)
        picture, new_w, new_h, back = finder._turned(list(TEMPLATE.values), width, height, angle, None)
        cos, sin = math.cos(angle), math.sin(angle)
        bx, by = back(0, 0)
        u0, v0 = cos * bx + sin * by, cos * by - sin * bx

        def where(at):
            return (cos * at[0] + sin * at[1] - u0, cos * at[1] - sin * at[0] - v0)

        return picture, new_w, new_h, where

    def test_a_head_at_a_slant(self):
        for degrees in (40, -65, 155):
            with self.subTest(degrees=degrees):
                picture, width, height, where = self.slanted(degrees)
                result = self.found(picture, width, height, where, within=2.5)
                if abs(degrees) > 90:
                    # Too far round for the upright search to reach by itself.
                    self.assertIn(finder.TURNED_NOTE, result.notes)
                # The turn reported is the turn of the head on the picture, either way round.
                self.assertAlmostEqual(abs(result.turned_deg), abs(degrees), delta=6.0)
                for line in result.lines:
                    for end in (line.a, line.b):
                        self.assertTrue(-1 <= end[0] <= width and -1 <= end[1] <= height)
                box = result.head_box
                self.assertTrue(0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height)

    def test_which_way_is_down_follows_the_head(self):
        # "Below the line" means toward the feet. On an upright head that is
        # the bottom of the picture and nothing is said; on a head lying
        # another way the result says which way its feet are.
        self.assertIsNone(on_template().inferior_direction())
        self.assertNotIn("inferior_direction", finder.as_document(on_template()))
        for degrees in (40, -65, 155, 90, -120):
            with self.subTest(degrees=degrees):
                picture, width, height, where = self.slanted(degrees)
                result = finder.find(picture, width, height)
                self.assertTrue(result.ok, result.reason)
                down = result.inferior_direction()
                if abs(degrees) <= 45:
                    self.assertIsNone(down)
                    continue
                top, bottom = where((100.0, 0.0)), where((100.0, 100.0))
                true_down = ((bottom[0] - top[0]) / 100.0, (bottom[1] - top[1]) / 100.0)
                off = math.degrees(math.acos(max(-1.0, min(1.0, down[0] * true_down[0] + down[1] * true_down[1]))))
                self.assertLess(off, 6.0)
                self.assertEqual(finder.as_document(result)["inferior_direction"], down)
                self.assertEqual(result.as_dict()["inferior_direction"], down)

    def test_a_mirrored_head_lying_down(self):
        # Face to the right and lying on its side: down still follows the head.
        width, height = TEMPLATE.width, TEMPLATE.height
        mirrored = [TEMPLATE.values[y * width + (width - 1 - x)] for y in range(height) for x in range(width)]
        angle = math.radians(100)
        picture, new_w, new_h, back = finder._turned(mirrored, width, height, angle, None)
        result = finder.find(picture, new_w, new_h)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.facing, "right")
        down = result.inferior_direction()
        # On the turned picture (x', y') a place of the mirrored one lies at
        # (cos*x + sin*y, cos*y - sin*x) less a fixed shift, so its "down"
        # (0, 1) points along (sin, cos).
        off = math.degrees(math.acos(max(-1.0, min(1.0, down[0] * math.sin(angle) + down[1] * math.cos(angle)))))
        self.assertLess(off, 6.0)

    def test_turning_a_picture_back(self):
        # A quarter turn moves the pixels as they are, and the way back is exact.
        values = [float(v) for v in range(12)]  # 4 wide, 3 high
        turned, width, height, back = finder._turned(values, 4, 3, math.pi / 2.0, None)
        self.assertEqual((width, height), (3, 4))
        self.assertEqual(sorted(turned), values)
        for y in range(height):
            for x in range(width):
                bx, by = back(x, y)
                self.assertEqual(turned[y * width + x], values[int(by) * 4 + int(bx)])
        # Any other turn reads between the pixels and fills what the picture does not show.
        turned, width, height, back = finder._turned(values, 4, 3, math.radians(30), None, fill=-1.0)
        self.assertEqual(len(turned), width * height)
        self.assertIn(-1.0, turned)
        self.assertTrue(all(value == -1.0 or 0.0 <= value <= 11.0 for value in turned))

    def test_a_turned_picture_with_a_drawn_box(self):
        # The head upside down in the corner of a larger dark picture, with a box drawn round it.
        width, height = TEMPLATE.width, TEMPLATE.height
        big_w, big_h = width + 120, height + 90
        picture = [0.0] * (big_w * big_h)
        upside = list(reversed(TEMPLATE.values))
        for y in range(height):
            picture[(y + 60) * big_w + 80 : (y + 60) * big_w + 80 + width] = upside[y * width : (y + 1) * width]
        result = finder.find(picture, big_w, big_h, region=(80, 60, 80 + width, 60 + height))
        self.assertTrue(result.ok, result.reason)
        for point in matched(result):
            at = MARKS[point.name]
            self.assertLess(
                math.hypot(point.x - (80 + width - 1 - at[0]), point.y - (60 + height - 1 - at[1])), 1.5, point.name
            )


class HardPictureTests(unittest.TestCase):
    """Pictures as hospitals make them: very bright fat, a dim brain, the face cut away, the top of the head missing."""

    WIDTH, HEIGHT = TEMPLATE.width, TEMPLATE.height

    def near(self, result, within, shift=0):
        self.assertTrue(result.ok, result.reason)
        for point in matched(result):
            x, y = MARKS[point.name]
            self.assertLess(math.hypot(point.x - x, point.y - (y - shift)), within, point.name)

    def fat_ring(self):
        """The scalp left as it is and everything inside the skull cut to a third of its brightness."""
        out = []
        for y in range(self.HEIGHT):
            for x in range(self.WIDTH):
                value = TEMPLATE.values[y * self.WIDTH + x]
                inside = ((x - 118) / 88.0) ** 2 + ((y - 92) / 74.0) ** 2 < 1.0
                out.append(value * 0.3 if inside else value)
        return out

    def face_cut(self, values):
        out = list(values)
        for y in range(self.HEIGHT):
            for x in range(70):
                if y > 108 + (70 - x) * 0.4:
                    out[y * self.WIDTH + x] = 0.0
        return out

    def test_the_air_level_lies_under_a_dim_brain(self):
        # Air 5, brain 60, fat 250: Otsu's level parts the fat from the rest,
        # the level used for the head's outline parts the air from the rest.
        values = [5.0] * 6000 + [60.0] * 3000 + [250.0] * 1000
        self.assertGreaterEqual(finder._otsu(values), 60.0)  # the brain counts as dark
        self.assertLess(finder._air_level(values), 60.0)
        self.assertGreater(finder._air_level(values), 5.0)

    def test_the_head_is_outlined_whole_when_the_fat_outshines_the_brain(self):
        # A bright ring (scalp) round a dim disc (brain) on dark air.
        size = 120
        picture = []
        for y in range(size):
            for x in range(size):
                r = math.hypot(x - 60, y - 60)
                picture.append(250.0 if 44 <= r < 50 else 55.0 if r < 44 else 4.0)
        outline = []
        box = finder.head_box(picture, size, size, outline)
        self.assertLessEqual(box[0], 12)
        self.assertGreaterEqual(box[2], 108)
        # The dim inside belongs to the area: the rim has no points on the inner edge of the ring.
        self.assertTrue(all(math.hypot(x - 60, y - 60) > 40 for x, y in outline))

    def test_spreading_the_brightness(self):
        values = [2.0] * 50 + [40.0] * 25 + [50.0] * 25 + [240.0] * 2
        spread = finder._respread(values)
        self.assertEqual(spread[:50], [0.0] * 50)  # the air stays dark
        self.assertAlmostEqual(spread[50], 255.0 * 25 / 52, delta=1.0)
        self.assertAlmostEqual(spread[75], 255.0 * 50 / 52, delta=1.0)
        self.assertEqual(spread[-1], 255.0)
        # The order of the brightnesses is kept.
        self.assertEqual(sorted(range(len(values)), key=lambda k: (spread[k], k)), list(range(len(values))))

    def test_a_dim_brain(self):
        dimmed = [255.0 * (value / 255.0) ** 3 for value in TEMPLATE.values]
        self.near(finder.find(dimmed, self.WIDTH, self.HEIGHT), 2.0)

    def test_bright_fat_face_cut_away_and_the_top_missing(self):
        rows = 22
        values = self.face_cut(self.fat_ring())[rows * self.WIDTH :]
        self.near(finder.find(values, self.WIDTH, self.HEIGHT - rows), 4.5, shift=rows)

    def test_the_centre_search_by_itself(self):
        result = finder._find_centre(list(TEMPLATE.values), self.WIDTH, self.HEIGHT, None, TEMPLATE, ())
        self.near(result, 1.5)
        self.assertGreater(result.match, 0.85)
        self.assertIn(finder.CENTRE_NOTE, result.notes)
        self.assertEqual(result.facing, "left")
        # ... and mirrored, leaning, with the brain dim and the face cut away.
        hard = mirrored(self.face_cut(self.fat_ring()), self.WIDTH, self.HEIGHT)
        result = finder._find_centre(hard, self.WIDTH, self.HEIGHT, None, TEMPLATE, ())
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.facing, "right")
        for point in matched(result):
            x, y = MARKS[point.name]
            self.assertLess(math.hypot(point.x - (self.WIDTH - 1 - x), point.y - y), 4.5, point.name)

    def test_the_centre_search_takes_over_when_the_whole_head_does_not_match(self):
        # With the whole-head match switched off (its bar and its second
        # check), the same picture is still found, and the result says how.
        kept = finder.MIN_MATCH, finder.EDGES_ACCEPT
        finder.MIN_MATCH = finder.EDGES_ACCEPT = 5.0
        try:
            result = finder.find(list(TEMPLATE.values), self.WIDTH, self.HEIGHT)
        finally:
            finder.MIN_MATCH, finder.EDGES_ACCEPT = kept
        self.near(result, 1.5)
        self.assertIn(finder.CENTRE_NOTE, result.notes)
        self.assertNotIn(finder.CENTRE_NOTE, on_template().notes)

    def test_the_centre_search_refuses_what_is_no_midline(self):
        random.seed(3)
        noise = [float(random.randrange(256)) for _ in range(160 * 160)]
        self.assertFalse(finder._find_centre(noise, 160, 160, None, TEMPLATE, ()).ok)
        bars = [255.0 if (x // 20) % 2 == 0 and 30 < y < 150 else 0.0 for y in range(180) for x in range(200)]
        self.assertFalse(finder._find_centre(bars, 200, 180, None, TEMPLATE, ()).ok)


class EdgeCheckTests(unittest.TestCase):
    """The second check of a placement: do the edges of the centre of the head step the same way?"""

    WIDTH, HEIGHT = TEMPLATE.width, TEMPLATE.height
    SAME_PLACE = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)

    def check(self, values, matrix=None):
        return finder._edge_agreement(TEMPLATE, values, self.WIDTH, self.HEIGHT, matrix or self.SAME_PLACE)

    def test_the_average_agrees_with_itself(self):
        self.assertGreater(len(TEMPLATE.edges), 1000)
        left, top, right, bottom = finder.EDGE_PART
        for x, y, _, _, _ in TEMPLATE.edges:
            self.assertTrue(left <= x < right and top <= y < bottom)
        self.assertGreater(self.check(list(TEMPLATE.values)), 0.95)

    def test_a_change_of_brightness_that_keeps_the_edges_leaves_it_high(self):
        # Brightness bent (dark made darker) and falling off to a third
        # across the picture, as a coil does at a high field strength.
        changed = []
        for y in range(self.HEIGHT):
            for x in range(self.WIDTH):
                value = TEMPLATE.values[y * self.WIDTH + x] / 255.0
                changed.append(255.0 * value**2.5 * (1.0 - 0.67 * x / self.WIDTH))
        self.assertGreater(self.check(changed), 0.8)

    def test_a_wrong_placement_scores_low(self):
        values = list(TEMPLATE.values)
        moved = (1.0, 0.0, 25.0, 0.0, 1.0, 12.0)
        self.assertLess(self.check(values, moved), 0.3)
        upside_down = (-1.0, 0.0, self.WIDTH - 1.0, 0.0, -1.0, self.HEIGHT - 1.0)
        self.assertLess(self.check(values, upside_down), 0.3)
        random.seed(11)
        noise = [float(random.randrange(256)) for _ in range(self.WIDTH * self.HEIGHT)]
        self.assertLess(abs(self.check(noise)), 0.2)

    def test_too_little_of_the_centre_on_the_picture_gives_no_answer(self):
        far = (1.0, 0.0, 160.0, 0.0, 1.0, 0.0)
        self.assertIsNone(self.check(list(TEMPLATE.values), far))

    def test_it_accepts_a_placement_the_agreement_number_would_refuse(self):
        # Both bars out of reach: the picture is accepted on the second
        # check alone, and the result says so and gives both numbers.
        kept = finder.MIN_MATCH, finder.MIN_CENTRE
        finder.MIN_MATCH = finder.MIN_CENTRE = 5.0
        try:
            result = finder.find(list(TEMPLATE.values), self.WIDTH, self.HEIGHT)
            random.seed(5)
            noise = [float(random.randrange(256)) for _ in range(120 * 120)]
            refused = finder._find_upright(noise, 120, 120, None, TEMPLATE, ())
        finally:
            finder.MIN_MATCH, finder.MIN_CENTRE = kept
        self.assertTrue(result.ok)
        self.assertIn(finder.EDGES_NOTE, result.notes)
        self.assertNotIn(finder.WEAK_NOTE, result.notes)
        self.assertGreaterEqual(result.edges, finder.EDGES_ACCEPT)
        self.assertEqual(result.as_dict()["edge_agreement"], round(result.edges, 3))
        for name, (at, _, _) in TEMPLATE.landmarks.items():
            if name in result.landmarks():
                x, y = result.landmarks()[name]
                self.assertLess(math.hypot(x - at[0], y - at[1]), 1.5, name)
        self.assertFalse(refused.ok)
        self.assertLess(refused.edges, finder.EDGES_ACCEPT)

    def test_an_ordinary_match_carries_the_number_and_no_note(self):
        result = on_template()
        self.assertGreater(result.edges, 0.95)
        self.assertNotIn(finder.EDGES_NOTE, result.notes)

    def test_the_check_decides_only_for_the_first_average(self):
        contrast = finder.load_templates()[1]
        self.assertGreater(len(contrast.edges), 500)
        self.assertTrue(finder._edges_pass(TEMPLATE, finder.EDGES_ACCEPT))
        self.assertFalse(finder._edges_pass(TEMPLATE, finder.EDGES_ACCEPT - 0.01))
        self.assertFalse(finder._edges_pass(TEMPLATE, None))
        self.assertFalse(finder._edges_pass(contrast, 0.99))

    def test_with_a_further_average_the_check_can_only_refuse(self):
        contrast = finder.load_templates()[1]
        self.assertTrue(finder._edges_fail(contrast, finder.EDGES_LEAST_MORE - 0.01))
        self.assertTrue(finder._edges_fail(contrast, None))
        self.assertFalse(finder._edges_fail(contrast, finder.EDGES_LEAST_MORE))
        self.assertFalse(finder._edges_fail(TEMPLATE, 0.0))
        # The contrast average on its own picture passes; with the least
        # the check asks for out of reach, the same placement is refused.
        values = list(contrast.values)
        self.assertTrue(finder._find_upright(values, contrast.width, contrast.height, None, contrast, ()).ok)
        kept = finder.EDGES_LEAST_MORE
        finder.EDGES_LEAST_MORE = 5.0
        try:
            refused = finder._find_upright(values, contrast.width, contrast.height, None, contrast, ())
        finally:
            finder.EDGES_LEAST_MORE = kept
        self.assertFalse(refused.ok)
        self.assertGreater(refused.match, finder.MIN_MATCH)


class HeadSizeTests(unittest.TestCase):
    """With the pixel size known, a placement whose head is not the size of a head is refused."""

    def test_a_head_of_a_likely_size_is_kept(self):
        # The average picture at 1 mm a pixel is 1.00 of itself: inside the range.
        result = finder.find(list(TEMPLATE.values), TEMPLATE.width, TEMPLATE.height, spacing_mm=0.9)
        self.assertTrue(result.ok, result.reason)
        self.assertAlmostEqual(result.scale() * 0.9, 0.9, delta=0.02)

    def test_a_head_far_too_small_or_too_large_is_refused_with_the_size_named(self):
        values = list(TEMPLATE.values)
        for spacing, said in ((0.4, "0.40"), (1.3, "1.30")):
            result = finder.find(values, TEMPLATE.width, TEMPLATE.height, spacing_mm=spacing)
            self.assertFalse(result.ok, spacing)
            self.assertIn(said, result.reason)
            self.assertIn("pixel size", result.reason)
            self.assertEqual(result.landmarks(), {})
            self.assertIsNone(result.frame)

    def test_without_a_pixel_size_nothing_is_checked(self):
        refused = finder.FindResult(False, "no")
        self.assertIs(finder._sized(refused, 0.5), refused)
        found = on_template()
        self.assertIs(finder._sized(found, None), found)
        self.assertTrue(finder._sized(found, 0.9).ok)
        self.assertFalse(finder._sized(found, 2.0).ok)
        low, high = finder.HEAD_SIZE_RANGE
        self.assertTrue(finder._sized(found, low).ok)
        self.assertTrue(finder._sized(found, high - 0.01).ok)
        self.assertFalse(finder._sized(found, low - 0.02).ok)


class TemplatesTests(unittest.TestCase):
    """The program carries more than one average head; each is tried."""

    def test_the_averages_share_one_frame(self):
        templates = finder.load_templates()
        self.assertEqual([one.kind for one in templates], ["plain", "contrast"])
        self.assertIs(templates[0], TEMPLATE)
        for one in templates[1:]:
            self.assertEqual((one.width, one.height), (TEMPLATE.width, TEMPLATE.height))
            self.assertEqual(sorted(one.landmarks), sorted(TEMPLATE.landmarks))
            for name, entry in one.landmarks.items():
                self.assertEqual(entry[0], TEMPLATE.landmarks[name][0], name)

    def test_a_plain_picture_matches_the_first_average(self):
        result = on_template()
        self.assertEqual(result.template, "plain")
        self.assertEqual(result.as_dict()["template"], "plain")
        self.assertFalse(any(note in result.notes for note in finder.KIND_NOTES.values()))

    def test_a_picture_made_with_contrast_agent_matches_its_own_average(self):
        # With the second check out of reach, the agreement number alone
        # decides: the first average refuses the picture, its own takes it.
        contrast = finder.load_templates()[1]
        kept = finder.EDGES_ACCEPT
        finder.EDGES_ACCEPT = 5.0
        try:
            result = finder.find(list(contrast.values), contrast.width, contrast.height)
            alone = finder.find(list(contrast.values), contrast.width, contrast.height, template=TEMPLATE)
        finally:
            finder.EDGES_ACCEPT = kept
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.template, "contrast")
        self.assertGreater(result.match, 0.9)
        self.assertIn(finder.KIND_NOTES["contrast"], result.notes)
        # Not found by the first average alone ...
        self.assertFalse(alone.ok)
        self.assertLess(alone.match, result.match - 0.3)
        # ... and the frame is the template's own.
        for value, expected in zip(result.frame, (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)):
            self.assertAlmostEqual(value, expected, delta=0.6)

    def test_the_second_check_lets_the_first_average_place_a_contrast_picture(self):
        # The same picture with the second check at work: the first average
        # lies right on it although its agreement number is low, the second
        # check accepts that, and the search ends there.
        contrast = finder.load_templates()[1]
        result = finder.find(list(contrast.values), contrast.width, contrast.height)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.template, "plain")
        self.assertLess(result.match, finder.MIN_MATCH)
        self.assertGreaterEqual(result.edges, finder.EDGES_ACCEPT)
        self.assertIn(finder.EDGES_NOTE, result.notes)
        self.assertNotIn(finder.KIND_NOTES["contrast"], result.notes)
        for value, expected, most in zip(result.frame, (1.0, 0.0, 0.0, 0.0, 1.0, 0.0), (0.08, 0.05, 7.0, 0.05, 0.08, 7.0)):
            self.assertAlmostEqual(value, expected, delta=most)

    def test_the_centre_search_on_turned_pictures_is_kept_to_the_first_average(self):
        # With a further average the centre of the brain alone is not looked
        # for on turned pictures (it once took a view from the front, turned,
        # for a midline picture).
        random.seed(7)
        noise = [float(random.randrange(256)) for _ in range(96 * 96)]
        nothing = finder.FindResult(False, "no")
        kept = finder._find_centre

        def never(*args, **kwargs):
            raise AssertionError("the centre search was run on a turned picture")

        finder._find_centre = never
        try:
            contrast = finder.load_templates()[1]
            result = finder._find_turned(noise, 96, 96, None, contrast, (), nothing, 2, False, False)
            self.assertFalse(result.ok)
            with self.assertRaises(AssertionError):
                finder._find_turned(noise, 96, 96, None, TEMPLATE, (), nothing, 2, False, True)
        finally:
            finder._find_centre = kept

    def test_a_refusal_says_which_average_came_nearest(self):
        random.seed(5)
        noise = [float(random.randrange(256)) for _ in range(120 * 120)]
        result = finder.find(noise, 120, 120)
        self.assertFalse(result.ok)
        self.assertIn(result.template, ("plain", "contrast"))
        self.assertIsNone(result.frame)
        self.assertIsNone(result.scale())


class FrameTests(unittest.TestCase):
    """The result says where the average head lies on the picture."""

    def carried(self, result, where, within):
        a, b, c, d, e, f = result.frame
        for name, entry in TEMPLATE.landmarks.items():
            tx, ty = entry[0]
            x, y = where(tx, ty)
            self.assertLess(math.hypot(a * tx + b * ty + c - x, d * tx + e * ty + f - y), within, name)

    def test_on_the_template_itself(self):
        result = on_template()
        self.carried(result, lambda x, y: (x, y), 0.3)
        self.assertAlmostEqual(result.scale(), 1.0, delta=0.01)
        self.assertEqual(len(result.as_dict()["frame"]), 6)

    def test_enlarged_and_moved(self):
        picture, where = placed(1.5, 40, 25, 440, 360)
        result = finder.find(picture, 440, 360)
        self.assertTrue(result.ok, result.reason)
        self.carried(result, lambda x, y: where((x, y)), 1.5)
        self.assertAlmostEqual(result.scale(), 1.5, delta=0.03)

    def test_upside_down(self):
        width, height = TEMPLATE.width, TEMPLATE.height
        result = finder.find(list(reversed(TEMPLATE.values)), width, height)
        self.assertTrue(result.ok, result.reason)
        self.carried(result, lambda x, y: (width - 1 - x, height - 1 - y), 1.0)
        self.assertAlmostEqual(abs(result.turned_deg), 180.0, delta=0.5)

    def test_a_head_known_to_stand_upright_is_not_turned_far(self):
        # The same upside-down picture, with the caller saying the head is
        # upright: no turn of half a circle is tried, so nothing is found.
        width, height = TEMPLATE.width, TEMPLATE.height
        result = finder.find(list(reversed(TEMPLATE.values)), width, height, upright=True)
        self.assertFalse(result.ok)


class AnchorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.picture, where, _ = enlarged()
        cls.where = staticmethod(where)
        cls.anchors = {name: list(where(MARKS[name])) for name in finder.ANCHORS}
        cls.result = finder.find(cls.picture, 460, 380, anchors=cls.anchors)

    def test_the_size_of_the_head_is_checked_and_the_points_stay(self):
        # The head is enlarged 1.6 times: at 0.6 mm a pixel it is a likely size, at 1 mm it is not.
        likely = finder.find(self.picture, 460, 380, anchors=self.anchors, spacing_mm=0.6)
        self.assertFalse(any("Laid on the two points" in note for note in likely.notes))
        unlikely = finder.find(self.picture, 460, 380, anchors=self.anchors, spacing_mm=1.0)
        self.assertTrue(unlikely.ok)
        self.assertEqual(unlikely.landmarks(), self.result.landmarks())
        self.assertIn("would be 1.6", unlikely.notes[1])
        self.assertIn("Check the two points and the pixel size", unlikely.notes[1])
        built = document.measure_document(finder.as_document(unlikely, 1.0))
        failed = [item["text"] for item in built["placement_checks"]["failed"]]
        self.assertTrue(any("the two points given" in text for text in failed), failed)

    def test_the_other_points_are_placed_from_the_two_given(self):
        result = self.result
        self.assertTrue(result.ok)
        self.assertEqual(result.anchored, finder.ANCHORS)
        self.assertEqual(result.facing, "left")
        self.assertEqual(
            sorted(point.name for point in matched(result)), sorted(set(MARKS) - set(finder.ANCHORS))
        )
        for point in matched(result):
            x, y = self.where(MARKS[point.name])
            self.assertLess(math.hypot(point.x - x, point.y - y), 1.6, point.name)
        self.assertIn("as you placed them", result.notes[0])
        # The two points given by hand are not listed as missing.
        self.assertTrue(set(result.not_covered).isdisjoint(finder.ANCHORS))
        self.assertIn("tonsil_tip", result.landmarks())

    def test_careless_clicks_cost_little(self):
        anchors = {
            finder.ANCHORS[0]: [self.anchors[finder.ANCHORS[0]][0] + 4, self.anchors[finder.ANCHORS[0]][1] - 3],
            finder.ANCHORS[1]: [self.anchors[finder.ANCHORS[1]][0] - 4, self.anchors[finder.ANCHORS[1]][1] + 3],
        }
        result = finder.find(self.picture, 460, 380, anchors=anchors)
        for point in matched(result):
            x, y = self.where(MARKS[point.name])
            self.assertLess(math.hypot(point.x - x, point.y - y), 2.5, point.name)

    def test_a_face_to_the_right_follows_from_the_two_points(self):
        width, height = TEMPLATE.width, TEMPLATE.height
        picture = mirrored(list(TEMPLATE.values), width, height)
        anchors = {name: [width - 1 - MARKS[name][0], MARKS[name][1]] for name in finder.ANCHORS}
        result = finder.find(picture, width, height, anchors=anchors)
        self.assertEqual(result.facing, "right")
        for point in matched(result):
            at = MARKS[point.name]
            self.assertLess(math.hypot(point.x - (width - 1 - at[0]), point.y - at[1]), 1.0, point.name)

    def test_a_picture_the_match_refuses_is_still_worked_on(self):
        # The two-point way does not check the picture as a whole.
        result = finder.find([0.0] * (200 * 180), 200, 180, anchors={
            finder.ANCHORS[0]: [60, 90],
            finder.ANCHORS[1]: [140, 85],
        })
        self.assertTrue(result.ok)
        self.assertTrue(all(not point.certain for point in result.points))
        # Nothing can be followed and no gap measured on an empty picture.
        self.assertEqual([point for point in result.points if point.traced], [])
        self.assertEqual(result.lines, ())
        self.assertEqual(sorted(key for key, _ in result.lines_missing), sorted(finder.GAP_LINES))

    def test_bad_anchors_are_explained(self):
        values, width, height = list(TEMPLATE.values), TEMPLATE.width, TEMPLATE.height
        with self.assertRaises(ValueError):
            finder.find(values, width, height, anchors={finder.ANCHORS[0]: [60, 110]})
        with self.assertRaises(ValueError):
            finder.find(values, width, height, anchors={finder.ANCHORS[0]: [60, 110], finder.ANCHORS[1]: "there"})
        with self.assertRaises(ValueError):
            finder.find(values, width, height, anchors={finder.ANCHORS[0]: [60, 110], finder.ANCHORS[1]: [63, 111]})


class UnsquarePixelTests(unittest.TestCase):
    """The same head stored with pixels that are shorter one way than the other."""

    def test_points_and_lengths_are_those_of_the_square_picture(self):
        tall = 270
        picture = finder._resample(list(TEMPLATE.values), TEMPLATE.width, TEMPLATE.height, TEMPLATE.width, tall)
        spacing = (1.0, TEMPLATE.height / tall)
        found = finder.find(picture, TEMPLATE.width, tall, spacing_mm=spacing)
        self.assertTrue(found.ok, found.reason)
        square = on_template()
        wanted = square.landmarks()
        for point in matched(found):
            x, y = wanted[point.name]
            self.assertLess(math.dist((point.x, (point.y + 0.5) * spacing[1] - 0.5), (x, y)), 1.0, point.name)
        self.assertLessEqual(found.head_box[3], tall)
        data = finder.as_document(found, list(spacing))
        built = document.measure_document(data, image=(picture, TEMPLATE.width, tall))
        same = document.measure_document(
            finder.as_document(square, 1.0), image=(list(TEMPLATE.values), TEMPLATE.width, TEMPLATE.height)
        )
        values = {entry["key"]: entry["value"] for entry in built["measurements"]}
        for entry in same["measurements"]:
            if entry["key"] in ("pituitary_height_mm", "corpus_callosum_length_mm", "mamillopontine_distance_mm",
                                "suprasellar_cistern_mm"):
                self.assertAlmostEqual(values[entry["key"]], entry["value"], delta=1.0, msg=entry["key"])


class DocumentTests(unittest.TestCase):
    def test_result_becomes_a_landmarks_document(self):
        data = finder.as_document(on_template(), spacing_mm=1.0)
        document.check_document(data)
        self.assertEqual(data["placed_by_program"], list(data["landmarks"]) + ["suprasellar_cistern_mm"])
        self.assertEqual([gap["measurement"] for gap in data["gaps"]], ["suprasellar_cistern_mm"])
        self.assertIn("landmark finder", data["comment"])
        self.assertIn("Uncertain: Basion (front edge of the foramen magnum)", data["comment"])
        self.assertIn("Not placed: Dens, tip", data["comment"])
        picture = (list(TEMPLATE.values), TEMPLATE.width, TEMPLATE.height)
        with_picture = document.measure_document(data, image=picture)
        gap = [entry for entry in with_picture["measurements"] if entry["key"] == "suprasellar_cistern_mm"]
        self.assertEqual(len(gap), 1)
        self.assertAlmostEqual(gap[0]["value"], on_template().lines[0].width_px, places=2)
        built = document.measure_document(data)
        self.assertEqual(built["placed_by_program"], data["placed_by_program"])
        self.assertIn("Placed by the program's landmark finder", built["caveats"][0])
        keys = {entry["key"] for entry in built["measurements"]}
        self.assertEqual(
            keys,
            {
                "mamillopontine_distance_mm",
                "pituitary_height_mm",
                "corpus_callosum_length_mm",
                "pontomesencephalic_angle_deg",
                # from the basion at its typical place, which the comment calls uncertain
                "tonsil_below_foramen_magnum_mm",
            },
        )

    def test_only_points_still_in_the_document_are_named(self):
        data = {
            "spacing_mm": 1.0,
            "landmarks": {"pituitary_top": [10, 10], "pituitary_bottom": [10, 16]},
            "placed_by_program": ["pituitary_top", "basion"],
        }
        self.assertEqual(document.placed_by_program(data), ["pituitary_top"])
        built = document.measure_document(data)
        self.assertIn("since: Pituitary gland, top.", built["caveats"][0])
        self.assertNotIn("Basion", built["caveats"][0])

    def test_hand_placed_documents_carry_no_such_caveat(self):
        data = {"spacing_mm": 1.0, "landmarks": {"pituitary_top": [10, 10], "pituitary_bottom": [10, 16]}}
        built = document.measure_document(data)
        self.assertEqual(built["placed_by_program"], [])
        self.assertFalse(any("landmark finder" in caveat for caveat in built["caveats"]))

    def test_a_bad_list_is_explained(self):
        with self.assertRaises(ValueError):
            document.check_document({"landmarks": {}, "placed_by_program": "pituitary_top"})


if __name__ == "__main__":
    unittest.main()
