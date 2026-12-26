import math
import unittest
from unittest import mock

from isophoricbrain import skullbase

FLUID = 20.0
BRAIN = 230.0
DARK_BONE = 90.0  # bone as on a scan where it is little brighter than the fluid
BRIGHT_BONE = 180.0  # bone as on a scan that shows the marrow bright
LINING = 150.0

PONS_FRONT = (112.0, 137.0)
PONS_TOP = 125.0
TURN_Y = 186.0  # the clivus ends here; the dens begins 5 mm lower
CLIVUS_SLOPE = 0.45  # millimetres backward per millimetre down
NECK_SLOPE = 0.25
LINING_TOP = 178.0
CEREBELLUM = (165.0, 150.0, 22.0)  # centre x, centre y, radius
GREY_FLUID = 70.0
BONE_TIP = (167.0, 177.0)  # front end of the black occipital bone, where it is drawn
BONE_BACK = (191.0, 165.0)
BONE_HALF = 2.0


def cord_front(y):
    return 122.0 + NECK_SLOPE * (y - 150.0)


def from_occipital_bone(x, y):
    """Distance from the middle line of the drawn occipital bone."""
    (ax, ay), (bx, by) = BONE_TIP, BONE_BACK
    along = ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)
    along = min(1.0, max(0.0, along))
    return math.hypot(x - (ax + along * (bx - ax)), y - (ay + along * (by - ay)))


def clivus_surface(y):
    return 100.0 + CLIVUS_SLOPE * (y - 130.0)


def dens_surface(y):
    return clivus_surface(TURN_Y) + NECK_SLOPE * (y - TURN_Y)


def drawn_head(last_row=260.0, cerebellum=CEREBELLUM, fluid=FLUID, occipital_bone=False, bone=DARK_BONE):
    """A drawing of the midline from the pons down, in template millimetres.

    A pons with the cord below it, the clivus in front leaning 0.45 back per
    millimetre down and ending at ``TURN_Y``, where a typical head has its
    basion, with the dens and C2 below it running parallel to the cord; a
    round cerebellum behind; and the lining of the canal close behind the cord
    from ``LINING_TOP`` down, with the skull far behind above that. With
    ``occipital_bone`` a black bone is drawn behind the cord, ending at
    ``BONE_TIP``. ``bone`` is the brightness of the clivus, dens and C2.
    """

    def read(x, y):
        if y < 100.0 or y > last_row or x < 60.0 or x > 215.0:
            return -1.0
        if PONS_TOP <= y < 150.0 and 112.0 <= x <= 140.0:
            return BRAIN
        if y >= 150.0 and cord_front(y) <= x <= cord_front(y) + 12.0:
            return BRAIN
        if cerebellum is not None:
            cx, cy, radius = cerebellum
            if math.hypot(x - cx, y - cy) <= radius:
                return BRAIN
        if occipital_bone and from_occipital_bone(x, y) <= BONE_HALF:
            return 0.0
        if 128.0 <= y <= TURN_Y and clivus_surface(y) - 12.0 <= x <= clivus_surface(y):
            return bone
        if y >= TURN_Y + 5.0 and dens_surface(y) - 12.0 <= x <= dens_surface(y):
            return bone
        if y >= LINING_TOP and cord_front(y) + 18.0 <= x <= cord_front(y) + 28.0:
            return LINING
        if y < LINING_TOP and 200.0 <= x <= 210.0:
            return LINING
        return fluid

    return read


def lean(a, b):
    """How far a line through two points leans back, in degrees from upright."""
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1]))


class DrawnHeadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.traced = skullbase.trace(drawn_head(), PONS_FRONT, PONS_TOP, use_learnt=False)

    def at(self, name):
        self.assertIn(name, self.traced.points, self.traced.notes)
        return self.traced.points[name]

    def test_the_cord_is_followed_to_the_bottom(self):
        rows = self.traced.rows
        self.assertGreater(rows[-1].y, 240.0)
        low = [row for row in rows if row.y > 200.0]
        for row in low:
            self.assertAlmostEqual(row.front, cord_front(row.y), delta=1.0)
            self.assertAlmostEqual(row.back, cord_front(row.y) + 12.0, delta=1.0)

    def test_the_upper_clivus_point_lies_on_its_rear_surface(self):
        x, y, certain = self.at("clivus_top")
        self.assertAlmostEqual(x, clivus_surface(y), delta=1.5)
        self.assertLess(y, PONS_FRONT[1] + 10.0)
        self.assertTrue(certain)

    def test_the_clivus_line_is_left_to_run_to_the_basion(self):
        # With a basion placed there is no lower clivus point: the angle
        # measurement then draws the clivus line from the upper point to the basion.
        self.assertNotIn("clivus_bottom", self.traced.points)
        self.assertTrue(any("lower clivus point" in note for note in self.traced.notes))
        self.assertIsNotNone(self.traced.clivus)

    def test_the_basion_is_put_at_its_typical_place_and_marked_unsure(self):
        x, y, certain = self.at("basion")
        self.assertFalse(certain)
        self.assertAlmostEqual(x, PONS_FRONT[0] + skullbase.BASION_FROM_PONS[0], delta=0.01)
        self.assertAlmostEqual(y, PONS_FRONT[1] + skullbase.BASION_FROM_PONS[1], delta=0.01)
        self.assertLess(math.hypot(x - clivus_surface(TURN_Y), y - TURN_Y), 1.0)
        self.assertGreater(y, self.at("clivus_top")[1] + 20.0)
        self.assertTrue(any("basion" in note for note in self.traced.notes))

    def test_the_c2_points_lie_on_the_rear_surface_of_c2(self):
        top = self.at("c2_posterior_top")
        bottom = self.at("c2_posterior_bottom")
        for name, (x, y, certain) in (("top", top), ("bottom", bottom)):
            self.assertAlmostEqual(x, dens_surface(y), delta=1.5, msg=name)
            self.assertFalse(certain, name)
        self.assertGreater(top[1], TURN_Y + 8.0)
        self.assertGreater(bottom[1], top[1] + 6.0)

    def test_the_angle_between_clivus_and_c2_is_that_of_the_drawing(self):
        clivus = lean(self.at("clivus_top")[:2], self.at("basion")[:2])
        neck = lean(self.at("c2_posterior_top")[:2], self.at("c2_posterior_bottom")[:2])
        drawn = math.degrees(math.atan(CLIVUS_SLOPE)) - math.degrees(math.atan(NECK_SLOPE))
        self.assertAlmostEqual(clivus - neck, drawn, delta=3.0)

    def test_the_lowest_point_of_the_cerebellum(self):
        x, y, certain = self.at("tonsil_tip")
        cx, cy, radius = CEREBELLUM
        self.assertAlmostEqual(y, cy + radius, delta=1.5)
        self.assertAlmostEqual(x, cx, delta=6.0)
        self.assertTrue(certain)

    def test_the_opisthion_is_the_top_of_the_lining_behind_the_cord(self):
        x, y, _ = self.at("opisthion")
        self.assertAlmostEqual(y, LINING_TOP, delta=2.0)
        self.assertAlmostEqual(x, cord_front(LINING_TOP) + 18.0, delta=2.0)

    def test_the_opisthion_is_the_tip_of_the_black_bone_where_one_is_seen(self):
        traced = skullbase.trace(
            drawn_head(fluid=GREY_FLUID, occipital_bone=True, bone=BRIGHT_BONE),
            PONS_FRONT,
            PONS_TOP,
            use_learnt=False,
        )
        self.assertIn("opisthion", traced.points, traced.notes)
        x, y, certain = traced.points["opisthion"]
        self.assertAlmostEqual(x, BONE_TIP[0] - BONE_HALF, delta=1.5)
        self.assertAlmostEqual(y, BONE_TIP[1], delta=1.5)
        self.assertTrue(certain)
        # the other points do not depend on how dark the fluid is
        for name in ("basion", "tonsil_tip", "c2_posterior_top", "clivus_top"):
            self.assertIn(name, traced.points, traced.notes)

    def test_black_fluid_is_not_taken_for_bone(self):
        self.assertIsNone(
            skullbase._bone_tip(
                skullbase._Grid(drawn_head(), PONS_FRONT[1] - skullbase.Y_ABOVE),
                self.traced.rows,
                BONE_TIP,
                BRAIN,
            )
        )

    def test_the_rules_alone_place_no_dens_tip(self):
        self.assertNotIn("dens_tip", self.traced.points)

    def test_the_pons_and_the_clivus_in_front_of_it(self):
        mid, clivus = self.traced.pons_mid, self.traced.clivus_at_pons
        self.assertIsNotNone(mid)
        self.assertIsNotNone(clivus)
        self.assertAlmostEqual(mid[0], 112.0, delta=1.5)
        self.assertTrue(PONS_TOP < mid[1] < 150.0)
        self.assertAlmostEqual(clivus[0], clivus_surface(clivus[1]), delta=1.5)
        self.assertLess(clivus[0], mid[0])


class BrightBoneTests(unittest.TestCase):
    """A picture that shows the marrow of the clivus bright: the bone itself is followed."""

    @classmethod
    def setUpClass(cls):
        cls.traced = skullbase.trace(drawn_head(bone=BRIGHT_BONE), PONS_FRONT, PONS_TOP, use_learnt=False)

    def at(self, name):
        self.assertIn(name, self.traced.points, self.traced.notes)
        return self.traced.points[name]

    def test_the_bone_is_seen_to_be_bright_only_where_it_is(self):
        def bright(read):
            traced = skullbase.trace(read, PONS_FRONT, PONS_TOP, use_learnt=False)
            grid = skullbase._Grid(read, PONS_FRONT[1] - skullbase.Y_ABOVE)
            return skullbase._bone_is_bright(grid, traced.rows, traced.dark, PONS_FRONT[1] + 4.0, TURN_Y - 4.0)

        self.assertTrue(bright(drawn_head(bone=BRIGHT_BONE)))
        self.assertFalse(bright(drawn_head()))

    def test_both_clivus_points_lie_on_its_rear_surface(self):
        for name in ("clivus_top", "clivus_bottom"):
            x, y, certain = self.at(name)
            self.assertAlmostEqual(x, clivus_surface(y), delta=1.5, msg=name)
            self.assertLess(y, TURN_Y, name)
            self.assertTrue(certain, name)
        self.assertLess(self.at("clivus_top")[1], self.at("clivus_bottom")[1])

    def test_the_basion_is_read_off_the_turn_of_the_bone_and_marked_unsure(self):
        x, y, certain = self.at("basion")
        self.assertFalse(certain)
        self.assertLess(math.hypot(x - clivus_surface(TURN_Y), y - TURN_Y), 6.0)
        self.assertLessEqual(y, TURN_Y + 1.0)
        self.assertAlmostEqual(x, clivus_surface(y), delta=1.5)
        self.assertTrue(any("shows bright" in note for note in self.traced.notes), self.traced.notes)

    def test_a_basion_away_from_its_typical_place_is_still_found(self):
        # The same head with the whole skull base 9 mm lower than typical.
        base = drawn_head(bone=BRIGHT_BONE, last_row=280.0)

        def read(x, y):
            return base(x, y - 9.0) if y >= 150.0 else base(x, y)

        traced = skullbase.trace(read, PONS_FRONT, PONS_TOP, use_learnt=False)
        self.assertIn("basion", traced.points, traced.notes)
        self.assertAlmostEqual(traced.points["basion"][1], TURN_Y + 9.0 - 5.0, delta=4.0)

    def test_the_c2_points_lie_on_the_rear_surface_below_the_turn(self):
        top = self.at("c2_posterior_top")
        bottom = self.at("c2_posterior_bottom")
        for name, (x, y, certain) in (("top", top), ("bottom", bottom)):
            self.assertAlmostEqual(x, dens_surface(y), delta=1.5, msg=name)
            self.assertFalse(certain, name)
        self.assertGreater(top[1], TURN_Y + 8.0)
        self.assertGreater(bottom[1], top[1] + 6.0)

    def test_the_angle_between_clivus_and_c2_is_that_of_the_drawing(self):
        clivus = lean(self.at("clivus_top")[:2], self.at("clivus_bottom")[:2])
        neck = lean(self.at("c2_posterior_top")[:2], self.at("c2_posterior_bottom")[:2])
        drawn = math.degrees(math.atan(CLIVUS_SLOPE)) - math.degrees(math.atan(NECK_SLOPE))
        self.assertAlmostEqual(clivus - neck, drawn, delta=3.0)


class PartialPictureTests(unittest.TestCase):
    def test_a_picture_that_ends_at_the_foramen_magnum_gets_no_basion_and_no_c2_points(self):
        traced = skullbase.trace(drawn_head(last_row=TURN_Y + 3.0), PONS_FRONT, PONS_TOP, use_learnt=False)
        for name in ("basion", "c2_posterior_top", "c2_posterior_bottom", "dens_tip"):
            self.assertNotIn(name, traced.points)
        self.assertIn("clivus_top", traced.points)
        self.assertIn("clivus_bottom", traced.points)
        self.assertTrue(any("C2" in note for note in traced.notes), traced.notes)

    def test_a_picture_that_ends_just_below_the_foramen_magnum_gets_no_c2_points(self):
        traced = skullbase.trace(drawn_head(last_row=TURN_Y + 12.0), PONS_FRONT, PONS_TOP, use_learnt=False)
        self.assertIn("basion", traced.points)
        for name in ("c2_posterior_top", "c2_posterior_bottom", "dens_tip"):
            self.assertNotIn(name, traced.points)
        self.assertTrue(any("C2" in note for note in traced.notes), traced.notes)

    def test_a_long_neck_does_not_pull_the_cerebellum_down(self):
        # Bright tissue lying against the cord far down the neck is not cerebellum.
        base = drawn_head(last_row=300.0)

        def read(x, y):
            value = base(x, y)
            if value >= 0 and 255.0 <= y <= 290.0 and cord_front(y) + 12.0 < x <= cord_front(y) + 40.0:
                return BRAIN
            return value

        traced = skullbase.trace(read, PONS_FRONT, PONS_TOP, use_learnt=False)
        self.assertIn("tonsil_tip", traced.points, traced.notes)
        self.assertAlmostEqual(traced.points["tonsil_tip"][1], CEREBELLUM[1] + CEREBELLUM[2], delta=1.5)
        self.assertTrue(traced.points["tonsil_tip"][2])

    def test_a_cerebellum_that_runs_off_the_picture_has_no_lowest_point(self):
        traced = skullbase.trace(drawn_head(last_row=160.0), PONS_FRONT, PONS_TOP, use_learnt=False)
        self.assertNotIn("tonsil_tip", traced.points)

    def test_an_empty_picture_gives_nothing_and_does_not_fail(self):
        traced = skullbase.trace(lambda x, y: 0.0, PONS_FRONT, PONS_TOP, use_learnt=False)
        self.assertEqual(traced.points, {})
        self.assertIsNone(traced.clivus_at_pons)
        self.assertTrue(traced.notes)

    def test_a_point_outside_the_picture_gives_nothing(self):
        traced = skullbase.trace(lambda x, y: -1.0, PONS_FRONT, PONS_TOP, use_learnt=False)
        self.assertEqual(traced.points, {})


class LearntFileTests(unittest.TestCase):
    """The file of learnt places and the search that uses it."""

    def test_the_file_holds_the_six_places_in_the_order_they_are_looked_for(self):
        model = skullbase._model()
        self.assertIsNotNone(model)
        names = [part["name"] for part in model["points"]]
        self.assertEqual(names, ["basion", "dens_tip", "opisthion", "c2_corner", "c2_back", "tonsil_tip"])
        seen = {"pons"}
        for part in model["points"]:
            self.assertIn(part["from"], seen, part["name"])
            seen.add(part["name"])
            self.assertEqual(len(part["wide"]), len(model["wide"]["offsets"]))
            self.assertEqual(len(part["fine"]), len(model["fine"]["offsets"]))
            # each learnt patch has zero mean and unit length
            for patch in (part["wide"], part["fine"]):
                self.assertAlmostEqual(sum(patch), 0.0, delta=0.02)
                self.assertAlmostEqual(sum(value * value for value in patch), 1.0, delta=0.02)

    def test_a_patch_painted_on_a_picture_is_found_where_it_was_painted(self):
        model = skullbase._model()
        part = model["points"][0]
        half, step = model["fine"]["half_mm"], model["fine"]["step_mm"]
        side = int(round(2 * half / step)) + 1
        centre = (150.0, 190.0)

        def read(x, y):
            if not (60.0 <= x <= 215.0 and 100.0 <= y <= 260.0):
                return -1.0
            i = int(round((x - centre[0] + half) / step))
            j = int(round((y - centre[1] + half) / step))
            if 0 <= i < side and 0 <= j < side:
                return 128.0 + 600.0 * part["fine"][j * side + i]
            return 128.0

        grid = skullbase._Grid(read, 133.0)
        hit = skullbase._best_match(
            grid, part["fine"], model["fine"]["offsets"], (153.0, 187.0), 8.0, 0.0, (1.0, 1.0)
        )
        self.assertIsNotNone(hit)
        self.assertAlmostEqual(hit[0], centre[0], delta=0.75)
        self.assertAlmostEqual(hit[1], centre[1], delta=0.75)
        self.assertGreater(hit[2], 0.85)

    def test_the_pull_keeps_a_weak_likeness_near_the_usual_place(self):
        # On a picture with nothing to find, a strong pull returns the centre itself.
        def read(x, y):
            return 100.0 + 0.3 * x + 0.2 * y if 60.0 <= x <= 215.0 and 100.0 <= y <= 260.0 else -1.0

        model = skullbase._model()
        part = model["points"][0]
        grid = skullbase._Grid(read, 133.0)
        hit = skullbase._best_match(
            grid, part["fine"], model["fine"]["offsets"], (150.0, 190.0), 8.0, 5.0, (1.0, 1.0)
        )
        self.assertIsNotNone(hit)
        self.assertAlmostEqual(hit[0], 150.0, delta=0.6)
        self.assertAlmostEqual(hit[1], 190.0, delta=0.6)

    def test_nothing_is_looked_for_off_the_picture(self):
        grid = skullbase._Grid(drawn_head(last_row=170.0), PONS_FRONT[1] - skullbase.Y_ABOVE)
        self.assertEqual(skullbase._learnt_points(grid, PONS_FRONT), {})


class LearntPlacesTests(unittest.TestCase):
    """How places found by their likeness are joined with what the rules found."""

    BASION = (clivus_surface(TURN_Y) + 1.0, TURN_Y + 2.0)
    DENS = (BASION[0] + 3.0, BASION[1] + 6.0)

    def traced(self, learnt, read=None):
        with mock.patch.object(skullbase, "_learnt_points", return_value=learnt):
            return skullbase.trace(read or drawn_head(), PONS_FRONT, PONS_TOP)

    def test_without_learnt_places_the_rules_stand(self):
        plain = skullbase.trace(drawn_head(), PONS_FRONT, PONS_TOP, use_learnt=False)
        self.assertEqual(self.traced({}).points, plain.points)

    def test_a_learnt_basion_replaces_the_typical_place(self):
        traced = self.traced({"basion": self.BASION + (0.8,)})
        self.assertEqual(traced.points["basion"], self.BASION + (True,))
        self.assertFalse(any("typical head" in note for note in traced.notes), traced.notes)
        self.assertTrue(any("looks most like the tip of the clivus" in note for note in traced.notes))

    def test_a_weak_likeness_leaves_the_basion_uncertain(self):
        traced = self.traced({"basion": self.BASION + (0.5,)})
        self.assertEqual(traced.points["basion"], self.BASION + (False,))

    def test_on_bright_bone_a_weak_and_distant_learnt_basion_is_not_used(self):
        read = drawn_head(bone=BRIGHT_BONE)
        rule = skullbase.trace(read, PONS_FRONT, PONS_TOP, use_learnt=False).points["basion"]
        far = (rule[0] + 8.0, rule[1] + 8.0)
        self.assertEqual(self.traced({"basion": far + (0.5,)}, read).points["basion"], rule)
        self.assertEqual(self.traced({"basion": far + (0.8,)}, read).points["basion"], far + (True,))

    def test_an_upper_clivus_point_next_to_the_basion_is_left_out(self):
        top = skullbase.trace(drawn_head(), PONS_FRONT, PONS_TOP, use_learnt=False).points["clivus_top"]
        close = (top[0] + 5.0, top[1] + 8.0, 0.8)
        traced = self.traced({"basion": close})
        self.assertNotIn("clivus_top", traced.points)
        self.assertTrue(any("no upper clivus point" in note for note in traced.notes), traced.notes)
        self.assertIn("clivus_top", self.traced({"basion": self.BASION + (0.8,)}).points)

    def test_the_dens_tip_is_placed_below_a_learnt_basion(self):
        traced = self.traced({"basion": self.BASION + (0.8,), "dens_tip": self.DENS + (0.8,)})
        self.assertEqual(traced.points["dens_tip"], self.DENS + (True,))
        unsure = self.traced({"basion": self.BASION + (0.8,), "dens_tip": self.DENS + (0.6,)})
        self.assertEqual(unsure.points["dens_tip"], self.DENS + (False,))
        under_weak_basion = self.traced({"basion": self.BASION + (0.5,), "dens_tip": self.DENS + (0.8,)})
        self.assertFalse(under_weak_basion.points["dens_tip"][2])

    def test_a_dens_tip_at_an_impossible_height_is_left_out(self):
        for dy in (-3.0, 20.0):
            dens = (self.BASION[0] + 3.0, self.BASION[1] + dy, 0.9)
            traced = self.traced({"basion": self.BASION + (0.8,), "dens_tip": dens})
            self.assertNotIn("dens_tip", traced.points)

    def test_the_opisthion_is_the_mean_where_rule_and_likeness_agree(self):
        rule = skullbase.trace(drawn_head(), PONS_FRONT, PONS_TOP, use_learnt=False).points["opisthion"]
        traced = self.traced({"opisthion": (rule[0] + 2.0, rule[1] - 2.0, 0.8)})
        x, y, _ = traced.points["opisthion"]
        self.assertAlmostEqual(x, rule[0] + 1.0)
        self.assertAlmostEqual(y, rule[1] - 1.0)

    def test_an_opisthion_found_two_ways_far_apart_is_uncertain(self):
        rule = skullbase.trace(drawn_head(), PONS_FRONT, PONS_TOP, use_learnt=False).points["opisthion"]
        far = (rule[0] + 9.0, rule[1] - 6.0)
        strong = self.traced({"opisthion": far + (0.8,)})
        self.assertEqual(strong.points["opisthion"], far + (False,))
        self.assertTrue(any("apart" in note for note in strong.notes), strong.notes)
        weak = self.traced({"opisthion": far + (0.4,)})
        self.assertFalse(weak.points["opisthion"][2])

    def test_the_tonsil_tip_is_the_mean_where_rule_and_likeness_agree(self):
        rule = skullbase.trace(drawn_head(), PONS_FRONT, PONS_TOP, use_learnt=False).points["tonsil_tip"]
        traced = self.traced({"tonsil_tip": (rule[0] + 2.0, rule[1] + 2.0, 0.8)})
        x, y, certain = traced.points["tonsil_tip"]
        self.assertAlmostEqual(x, rule[0] + 1.0)
        self.assertAlmostEqual(y, rule[1] + 1.0)
        self.assertTrue(certain)

    def test_a_tonsil_tip_found_two_ways_far_apart_takes_the_learnt_place_uncertain(self):
        rule = skullbase.trace(drawn_head(), PONS_FRONT, PONS_TOP, use_learnt=False).points["tonsil_tip"]
        # The learnt place is the lower one, or the followed tissue has run far down or back into the neck.
        for far in ((rule[0] - 3.0, rule[1] + 9.0), (rule[0] - 3.0, rule[1] - 25.0), (rule[0] - 14.0, rule[1] - 9.0)):
            traced = self.traced({"tonsil_tip": far + (0.9,)})
            self.assertEqual(traced.points["tonsil_tip"], far + (False,))

    def test_a_low_tonsil_is_not_moved_up_to_where_healthy_ones_lie(self):
        rule = skullbase.trace(drawn_head(), PONS_FRONT, PONS_TOP, use_learnt=False).points["tonsil_tip"]
        healthy = (rule[0] + 1.0, rule[1] - 10.0, 0.9)
        traced = self.traced({"tonsil_tip": healthy})
        self.assertEqual(traced.points["tonsil_tip"], rule[:2] + (False,))
        self.assertTrue(any("lower than the tonsils of the healthy scans" in note for note in traced.notes), traced.notes)
        self.assertEqual(traced.lower, ("tonsil_tip",))
        self.assertEqual(self.traced({"tonsil_tip": (rule[0] + 1.0, rule[1] - 1.0, 0.9)}).lower, ())

    def test_a_learnt_tonsil_tip_stands_in_where_the_rule_finds_none(self):
        read = drawn_head(last_row=160.0)
        traced = self.traced({"tonsil_tip": (160.0, 155.0, 0.9)}, read)
        self.assertEqual(traced.points["tonsil_tip"], (160.0, 155.0, False))

    def c2(self, **learnt):
        places = {"basion": self.BASION + (0.8,), "dens_tip": self.DENS + (0.8,)}
        places.update(learnt)
        return self.traced(places)

    def test_the_c2_line_runs_parallel_to_the_cord_through_the_learnt_corner(self):
        corner_y = self.DENS[1] + 36.0
        corner = (dens_surface(corner_y), corner_y, 0.9)
        traced = self.c2(c2_corner=corner)
        top, bottom = traced.points["c2_posterior_top"], traced.points["c2_posterior_bottom"]
        self.assertEqual(bottom[:2], corner[:2])
        self.assertAlmostEqual(lean(top[:2], bottom[:2]), math.degrees(math.atan(NECK_SLOPE)), delta=1.5)
        self.assertAlmostEqual(top[0], dens_surface(top[1]), delta=1.0)
        self.assertFalse(top[2])  # one direction only: not certain

    def test_two_learnt_c2_places_that_agree_with_the_cord_make_the_line_certain(self):
        corner_y, back_y = self.DENS[1] + 36.0, self.DENS[1] + 12.0
        traced = self.c2(
            c2_corner=(dens_surface(corner_y), corner_y, 0.9), c2_back=(dens_surface(back_y), back_y, 0.9)
        )
        top, bottom = traced.points["c2_posterior_top"], traced.points["c2_posterior_bottom"]
        self.assertTrue(top[2] and bottom[2])
        self.assertAlmostEqual(lean(top[:2], bottom[:2]), math.degrees(math.atan(NECK_SLOPE)), delta=1.0)

    def test_two_learnt_c2_places_that_disagree_with_the_cord_are_averaged_and_uncertain(self):
        corner_y, back_y = self.DENS[1] + 36.0, self.DENS[1] + 12.0
        # the upper place 5 mm too far back: the line through the two is nearly upright
        traced = self.c2(
            c2_corner=(dens_surface(corner_y), corner_y, 0.9), c2_back=(dens_surface(back_y) + 5.0, back_y, 0.9)
        )
        top, bottom = traced.points["c2_posterior_top"], traced.points["c2_posterior_bottom"]
        self.assertFalse(top[2] or bottom[2])
        through = (dens_surface(corner_y) - dens_surface(back_y) - 5.0) / (corner_y - back_y)
        expected = math.degrees(math.atan((through + NECK_SLOPE) / 2.0))
        self.assertAlmostEqual(lean(top[:2], bottom[:2]), expected, delta=1.0)

    def test_a_corner_that_looks_little_like_one_is_not_used(self):
        corner_y = self.DENS[1] + 36.0
        traced = self.c2(c2_corner=(dens_surface(corner_y) + 6.0, corner_y, 0.4))
        top, bottom = traced.points["c2_posterior_top"], traced.points["c2_posterior_bottom"]
        self.assertNotAlmostEqual(bottom[0], dens_surface(corner_y) + 6.0, delta=2.0)
        self.assertAlmostEqual(lean(top[:2], bottom[:2]), math.degrees(math.atan(NECK_SLOPE)), delta=1.5)
        self.assertTrue(any("corner of C2 was not found" in note for note in traced.notes), traced.notes)


class LineTests(unittest.TestCase):
    def test_a_line_is_fitted_through_points_with_a_stray_one(self):
        points = [(float(y), 10.0 + 0.5 * y) for y in range(20)]
        points[7] = (7.0, 40.0)
        a, b = skullbase._fit_line(points)
        self.assertAlmostEqual(b, 0.5, delta=0.05)
        self.assertAlmostEqual(a, 10.0, delta=0.6)


if __name__ == "__main__":
    unittest.main()
