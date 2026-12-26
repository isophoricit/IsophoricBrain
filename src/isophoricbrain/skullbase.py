"""Points at the skull base and upper neck, found on the picture itself.

The landmark finder lays an average brain on the picture, which settles the
points inside the brain. The bone around the foramen magnum is blurred on
that average and the neck is not on it at all, so the points there are found
on the picture itself, in two ways that check each other.

**By likeness.** ``data/skullbase_model.json`` holds, for six places (the
basion, the tip of the dens, the opisthion, the lower rear corner of the body
of C2, a place on the rear surface of C2 below the dens, and the lowest point
of the cerebellum), what the picture looks like round that place on average
over marked scans, and where the place usually lies, measured from the
front of the pons or from a place found just before it. Each is looked for
round its usual position: first with a wide patch (40 mm square) that takes
in the bones round it, then, within 4 mm of where that fits best, with a
small patch (12 mm square) of the place itself. How well the picture agrees
with the learnt patches (1 is a perfect likeness) decides whether the point
is returned as certain. Nothing but averages of brightness and of positions
is stored; no scan is.

**By rule**, as described below. Where both give a place for the opisthion
or for the lowest point of the cerebellum and the two lie within 4 mm, their
mean is returned; where they lie further apart the point is returned as not
certain. The basion and the tip of the dens come from likeness. The line
along the back of C2 runs through the learnt corner of C2, parallel to the
front edge of the cord below the dens (which is found by rule), averaged with
the direction to the learnt place on the rear surface where there is one.
A point that cannot be found by likeness (the picture ends too soon, or
nothing there looks enough like it) falls back on the rule alone.

The rules work in three steps:

1. the picture is read on a half-millimetre grid in the template's frame
   (face to the left, head upright), starting in the pons;
2. the brainstem and cord are followed downwards row by row as the bright
   band that carries on from the pons, and on every row the far side of the
   dark space in front of it and behind it is noted. In front that far side
   is the rear surface of the clivus, then of the dens and the body of C2;
   behind it is the cerebellum, then the lining of the foramen magnum and of
   the canal;
3. the points are read off:

   * a straight line is fitted to the surface in front of the pons and
     medulla (the clivus) and its two ends are returned;
   * the basion is put where a typical head has it, measured from the front
     of the pons. On most scans the tip of the clivus cannot be told from
     the ligaments round it by brightness alone, so it is not searched for
     and the point is never returned as certain;
   * the back of C2 is the front edge of the fluid in front of the cord, on
     the rows where C2 lies in a typical neck; a line is fitted to that edge
     and two points on it are returned, never as certain;
   * the lowest point of the cerebellum is the bottom of the bright tissue
     behind the medulla;
   * the opisthion is the front tip of the black occipital bone near its
     typical place, where the bone is clearly darker than the fluid; on a
     picture whose fluid is as dark as bone it is the top of the lining
     close behind the cord.

   One kind of picture is treated differently. Where the marrow of the
   clivus shows bright (many clinical T1 scans), the surface in front of the
   brainstem is the bone itself. Two straight lines are then fitted to it,
   above and below the place where it turns from the clivus into the dens;
   both ends of the clivus line are returned, the basion is put on that line
   a typical gap above the turn, and the C2 points on the line below it.

The typical places of the rules were measured on seven marked scans
that reach below C2; the learnt places come from 49 (see the README for where
the scans came from, who marked them and how well this works).

Everything here is in template millimetres. A point is marked ``certain``
only when the picture showed the feature it stands on, or looked enough like
the learnt place; a point put where a typical head has it is returned with
``certain`` False.

Only the Python standard library is used.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from importlib import resources
from typing import Callable, Dict, List, Optional, Sequence, Tuple

STEP = 0.5  # millimetres between grid samples
X_MIN, X_MAX = 70.0, 212.0  # template millimetres covered, front to back
Y_ABOVE = 4.0  # the grid starts this far above the starting point
Y_MAX = 300.0

CORE = 16.0  # the front part of the band that the next row must overlap, mm
GROW = 1.0  # how far either edge may move outwards from one row to the next, mm
MAX_LOST = 3.0  # the band may vanish for this long before the trace stops, mm
WALL_REACH = 22.0  # how far across a dark space its far side is looked for, mm
WALL_RISE = 0.25  # of the band's brightness above the darkest value met
WALL_MIN_RISE = 8.0  # and at least this much (of 255)

BACK_STAY = 3.0  # behind the cord the far side must be this thick, mm: muscle, not a lining

# Used only on a picture that shows the bone of the clivus bright.
BRIGHT_BONE_ROWS = 0.7  # share of rows on which the bone in front of the brainstem is bright
ELBOW_UPPER = 28.0  # wall above a trial turn that is fitted as the clivus, mm
ELBOW_LOWER = 26.0  # wall below it that is fitted as the dens and C2, mm
ELBOW_SKIP = 3.0  # left out just below the turn, mm
ELBOW_MIN_TURN = 5.0  # degrees
TURN_BELOW_PONS_TOP = 30.0  # the clivus does not end closer than this below the top of the pons, mm
BASION_ABOVE_TURN = 5.0  # typical gap between the tip of the clivus and the dens, mm
C2_TOP_BELOW_TURN = 14.0  # where on the C2 line its two points are put, mm below the turn
C2_BOTTOM_BELOW_TURN = 30.0

LINE_FIT = 1.2  # a wall point this close to a fitted line belongs to it, mm
LINE_KEEP = 1.6  # while extending the line along the wall, mm
CLIVUS_MIN = 7.0  # shortest stretch of wall that counts as the clivus, mm
C2_MIN = 12.0

MERGED_WIDER = 12.0  # the band is this much wider than the cord where the cerebellum lies on it, mm
MERGED_START = 30.0  # such a stretch begins no lower than this below the pons, mm
MERGED_GAP = 2.0  # and is one stretch: narrower rows for longer than this end it, mm

# Typical places in the template's frame, measured from the front of the upper
# pons on marked scans. They say where to look; the basion is put at its
# typical place and is never returned as certain.
BASION_FROM_PONS = (13.2, 49.0)
OPISTHION_FROM_PONS = (55.1, 39.7)
SEE_BELOW = 6.0  # the picture must reach this far below a typical place for it to be used, mm
C2_LEAN = 0.26  # the back of C2 runs this many mm backwards for each mm downwards
C2_LEAN_RANGE = 0.27  # a fitted line may differ from that by this much
C2_ROWS_BELOW_BASION = (22.0, 46.0)  # where the back of C2 is looked for, mm below the basion
C2_POINTS_BELOW_BASION = (24.0, 38.0)
BONE_WINDOW = (10.0, 12.0, 10.0, 8.0)  # forwards, backwards, up and down from the typical opisthion, mm
BONE_MIN_AREA = 3.0  # square millimetres of black that count as bone

# The learnt places (see _learnt_points). The likeness a found place must
# reach to be returned as certain was read off the scans left out in turn
# while learning: above it about nine places in ten lay within 4 mm.
MODEL_FILE = "skullbase_model.json"
LEARNT_SURE = {"basion": 0.62, "dens_tip": 0.68, "opisthion": 0.62, "c2": 0.68}
LEARNT_USE = 0.35  # a place that looks less like the learnt one than this is not used at all
# The basion carries the dens tip and the C2 line with it, so it has to look
# more like one: on the scans learnt from, none that was found lay below 0.47.
LEARNT_USE_AT = {"basion": 0.45}
CLIVUS_TOP_FROM_BASION = 20.0  # an upper clivus point closer to the basion than this is left out, mm
C2_LEARNT_USE = 0.6  # below this likeness the two learnt C2 places are not used
C2_SPAN = (12.0, 40.0)  # the corner lies this far below the upper place, mm
C2_SLOPES = (-0.15, 0.55)  # the back of C2 runs this many mm backwards per mm downwards
DENS_BELOW_BASION = (1.0, 13.0)  # the tip of the dens lies this far below the basion, mm
LEARNT_NEAR = 4.0  # two ways of finding a point agree when they are this close, mm
# A tonsil that hangs lower than on the healthy scans is believed when it lies
# within these distances of their usual place. Further off, the bright tissue
# that was followed has run on into the muscles of the neck. Set on 35
# marked scans whose tonsils were pushed 0, 5 and 10 mm down on the picture.
TONSIL_LOWER_MOST = 21.0
TONSIL_ASIDE_MOST = 10.0
C2_POINTS_BELOW_DENS = (12.0, 28.0)  # where the two C2 points go when the corner of C2 is not found, mm
C2_CORNER_BELOW_DENS = (20.0, 48.0)  # the lower rear corner of C2 lies this far below the tip of the dens, mm
CORD_BELOW_DENS = (5.0, 34.0)  # the stretch of cord whose front edge gives the direction of the C2 line, mm
C2_DIRECTIONS_AGREE = 0.1  # two directions for the C2 line agree when their slopes differ by no more


@dataclass(frozen=True)
class Row:
    y: float
    front: float  # front edge of the brainstem or cord
    back: Optional[float]  # rear edge; None where it runs into the cerebellum
    front_wall: Optional[float]  # far side of the dark space in front
    back_wall: Optional[float]  # far side of the dark space behind
    level: float  # brightness of the band on this row
    fluid_front: Optional[float] = None  # front edge of the fluid in front of the band


@dataclass(frozen=True)
class Traced:
    """What :func:`trace` found. ``points`` maps a landmark name to ``(x, y, certain)``."""

    points: Dict[str, Tuple[float, float, bool]] = field(default_factory=dict)
    rows: Tuple[Row, ...] = ()
    pons_mid: Optional[Tuple[float, float]] = None  # front surface of the pons, half-way down
    clivus_at_pons: Optional[Tuple[float, float]] = None  # the clivus straight across from there
    clivus: Optional[Tuple[float, float]] = None  # the wall line x = a + b * y
    c2: Optional[Tuple[float, float]] = None
    dark: float = 0.0
    notes: Tuple[str, ...] = ()
    # points put more than LEARNT_NEAR mm lower than the place that looks like one (the tonsil)
    lower: Tuple[str, ...] = ()


class _Grid:
    def __init__(self, read: Callable[[float, float], float], y_min: float):
        self.y_min = y_min
        self.nx = int((X_MAX - X_MIN) / STEP)
        raw: List[List[float]] = []
        y = y_min
        while y < Y_MAX:
            row = [read(X_MIN + i * STEP, y) for i in range(self.nx)]
            if all(value < 0 for value in row):
                break
            raw.append(row)
            y += STEP
        self.ny = len(raw)
        # Light smoothing; samples outside the picture (-1) are left as they are.
        across = []
        for row in raw:
            line = list(row)
            for i in range(1, self.nx - 1):
                a, b, c = row[i - 1], row[i], row[i + 1]
                if a >= 0 and b >= 0 and c >= 0:
                    line[i] = (a + 2.0 * b + c) * 0.25
            across.append(line)
        self.rows = [list(line) for line in across]
        for j in range(1, self.ny - 1):
            above, here, below = across[j - 1], across[j], across[j + 1]
            target = self.rows[j]
            for i in range(self.nx):
                a, b, c = above[i], here[i], below[i]
                if a >= 0 and b >= 0 and c >= 0:
                    target[i] = (a + 2.0 * b + c) * 0.25

    def index(self, x: float) -> int:
        return int(round((x - X_MIN) / STEP))

    def row_index(self, y: float) -> int:
        return int(round((y - self.y_min) / STEP))

    def x(self, index: float) -> float:
        return X_MIN + index * STEP

    def y(self, index: float) -> float:
        return self.y_min + index * STEP

    def at(self, x: float, y: float) -> float:
        i, j = self.index(x), self.row_index(y)
        if 0 <= i < self.nx and 0 <= j < self.ny:
            return self.rows[j][i]
        return -1.0


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def _far_side(row: Sequence[float], start: int, way: int, level: float, stay: float = 1.0) -> Optional[float]:
    """Index (with fraction) of the far side of the dark space that begins at ``start``.

    Walking ``way`` (-1 forwards, +1 backwards) from the edge of the band, the
    darkest value met is remembered; the far side is where the brightness has
    come back up from it by :data:`WALL_RISE` of the band's own brightness and
    stays up for ``stay`` millimetres, taken at half-way between the darkest
    value and the level just beyond. A longer ``stay`` passes over a thin
    bright line, such as the lining in front of a bone.
    """
    count = len(row)
    reach = int(WALL_REACH / STEP)
    low = row[start] if 0 <= start < count else -1.0
    if low < 0:
        return None
    low_at = start
    i = start
    for _ in range(reach):
        i += way
        if not (0 <= i < count) or row[i] < 0:
            return None
        value = row[i]
        if value < low:
            low, low_at = value, i
            continue
        need = max(WALL_MIN_RISE, WALL_RISE * (level - low))
        held = value >= low + need
        if held:
            for k in range(1, max(1, int(round(stay / STEP)))):
                j = i + way * k
                if not (0 <= j < count) or row[j] < low + need:
                    held = False
                    break
        if held:
            top = value
            for k in range(1, 5):
                j = i + way * k
                if 0 <= j < count and row[j] > top:
                    top = row[j]
            half = low + 0.5 * (top - low)
            k = i
            while k != low_at and row[k - way] > half:
                k -= way
            inner, outer = row[k - way], row[k]
            if outer == inner:
                return float(k)
            fraction = min(1.0, max(0.0, (half - inner) / (outer - inner)))
            return (k - way) + way * fraction
    return None


def _fluid_front(row: Sequence[float], start: int, level: float) -> Optional[float]:
    """Index of the front edge of the fluid in front of the cord on one row.

    Walking forwards from the front edge of the cord, the darkest value in the
    first 3 mm is taken as the fluid; the edge is where the brightness leaves
    that value, upwards or downwards, and stays away for a millimetre. In
    front of the fluid lies either a bright lining or the dark surface of the
    bone, so either change ends it.
    """
    count = len(row)
    if not (0 <= start < count) or row[start] < 0:
        return None
    low, low_at = row[start], start
    i = start
    for _ in range(int(3.0 / STEP)):
        i -= 1
        if i < 0 or row[i] < 0:
            return None
        if row[i] < low:
            low, low_at = row[i], i
    allowed = max(6.0, 0.12 * (level - low))
    i = low_at
    for _ in range(int(WALL_REACH / STEP)):
        i -= 1
        if i < 1 or row[i] < 0 or row[i - 1] < 0:
            return None
        if abs(row[i] - low) > allowed and abs(row[i - 1] - low) > allowed:
            return i + 0.5
    return None


def _bone_tip(grid: "_Grid", rows: Sequence["Row"], near: Tuple[float, float], level: float):
    """The front tip of the occipital bone at the back of the foramen magnum.

    Round the typical place of the opisthion, everything clearly darker than
    the fluid behind the cord is taken as bone; the largest such patch is the
    edge of the occipital bone and its foremost point is returned. Returns
    None on a picture whose fluid is as dark as its bone.
    """
    x0, y0 = near
    forwards, backwards, up, down = BONE_WINDOW
    i0, i1 = max(0, grid.index(x0 - forwards)), min(grid.nx - 1, grid.index(x0 + backwards))
    j0, j1 = max(0, grid.row_index(y0 - up)), min(grid.ny - 1, grid.row_index(y0 + down))
    if i1 - i0 < 8 or j1 - j0 < 8:
        return None
    fluid = []
    for row in rows:
        if y0 - up <= row.y <= y0 + down and row.back is not None:
            for k in range(2, 8):
                value = grid.at(row.back + k * STEP, row.y)
                if value >= 0:
                    fluid.append(value)
    inside = sorted(v for j in range(j0, j1 + 1) for v in grid.rows[j][i0 : i1 + 1] if v >= 0)
    if len(fluid) < 12 or not inside:
        return None
    black = inside[len(inside) // 50]
    csf = _median(fluid)
    if csf - black < 0.2 * (level - black):
        return None
    limit = black + 0.45 * (csf - black)
    seen = set()
    best: List[Tuple[int, int]] = []
    for j in range(j0, j1 + 1):
        for i in range(i0, i1 + 1):
            if (i, j) in seen or not (0 <= grid.rows[j][i] <= limit):
                continue
            patch = [(i, j)]
            seen.add((i, j))
            stack = [(i, j)]
            while stack:
                ci, cj = stack.pop()
                for ni, nj in ((ci + 1, cj), (ci - 1, cj), (ci, cj + 1), (ci, cj - 1)):
                    if (ni, nj) in seen or not (i0 <= ni <= i1 and j0 <= nj <= j1):
                        continue
                    if not (0 <= grid.rows[nj][ni] <= limit):
                        continue
                    seen.add((ni, nj))
                    patch.append((ni, nj))
                    stack.append((ni, nj))
            if len(patch) > len(best):
                best = patch
    if len(best) * STEP * STEP < BONE_MIN_AREA:
        return None
    foremost = min(i for i, _ in best)
    tip = [j for i, j in best if i <= foremost + 1]
    tj = sum(tip) / len(tip)
    # A tip on the front or lower edge of the window is where the window cut
    # the bone, not where the bone ends.
    cut = foremost <= i0 + 1 or tj >= j1 - 1
    return grid.x(foremost), grid.y(tj), not cut


def _follow(grid: _Grid, seed: Tuple[float, float], level: float, dark: float) -> List[Row]:
    """Follow the bright band downwards from ``seed`` (a point inside the pons)."""
    grow = int(round(GROW / STEP))
    core = int(round(CORE / STEP))
    j = grid.row_index(seed[1])
    if not (0 <= j < grid.ny):
        return []
    row = grid.rows[j]
    lo = hi = min(max(grid.index(seed[0]), 0), grid.nx - 1)
    mid = dark + 0.5 * (level - dark)
    if row[lo] < mid:
        return []
    while lo - 1 >= 0 and row[lo - 1] >= mid:
        lo -= 1
    while hi + 1 < grid.nx and row[hi + 1] >= mid and hi - lo < int(32 / STEP):
        hi += 1
    rows: List[Row] = []
    lost = 0
    while j < grid.ny:
        row = grid.rows[j]
        mid = dark + 0.5 * (level - dark)
        first = max(0, lo - grow)
        last = min(grid.nx - 1, hi + grow)
        best = None
        outside = False
        i = first
        while i <= last:
            if row[i] < 0:
                outside = True
            if row[i] >= mid:
                k = i
                while k + 1 <= last and row[k + 1] >= mid:
                    k += 1
                # The run that shares most with the front part of the band
                # above. Counting only the front part keeps the trace out of
                # the cerebellum, which lies behind the brainstem.
                overlap = min(k, hi, lo + core) - max(i, lo) + 1
                if overlap > 0 and (best is None or overlap > best[0]):
                    best = (overlap, i, k)
                i = k + 1
            else:
                i += 1
        if best is None:
            lost += 1
            if outside or lost * STEP > MAX_LOST:
                break
            j += 1
            continue
        lost = 0
        _, new_lo, new_hi = best
        front_open = not (new_lo == first and new_lo > 0 and row[new_lo - 1] >= mid)
        back_open = not (new_hi == last and new_hi + 1 < grid.nx and row[new_hi + 1] >= mid)
        lo, hi = new_lo, new_hi
        inner = row[lo + 2 : max(lo + 3, min(hi - 1, lo + core // 2))]
        if inner:
            level = 0.85 * level + 0.15 * _median(inner)
        front_wall = _far_side(row, lo - 1, -1, level) if front_open and lo >= 1 else None
        back_wall = (
            _far_side(row, hi + 1, +1, level, BACK_STAY) if back_open and hi + 1 < grid.nx else None
        )
        rows.append(
            Row(
                y=grid.y(j),
                front=grid.x(lo - 0.5),
                back=grid.x(hi + 0.5) if back_open else None,
                front_wall=grid.x(front_wall) if front_wall is not None else None,
                back_wall=grid.x(back_wall) if back_wall is not None else None,
                level=level,
                fluid_front=(
                    grid.x(edge)
                    if front_open and lo >= 1 and (edge := _fluid_front(row, lo - 1, level)) is not None
                    else None
                ),
            )
        )
        j += 1
    return rows


def _fit_line(points: Sequence[Tuple[float, float]]) -> Optional[Tuple[float, float]]:
    """A line x = a + b * y through most of ``points`` (each ``(y, x)``): median of slopes."""
    if len(points) < 4:
        return None
    stride = max(1, len(points) // 30)
    sample = points[::stride]
    slopes = []
    for index, (y1, x1) in enumerate(sample):
        for y2, x2 in sample[index + 1 :]:
            if abs(y2 - y1) >= 2.0:
                slopes.append((x2 - x1) / (y2 - y1))
    if not slopes:
        return None
    b = _median(slopes)
    a = _median([x - b * y for y, x in points])
    return a, b


def _off_line(line: Tuple[float, float], y: float, x: float) -> float:
    """Distance of a point from the line x = a + b * y, in millimetres."""
    a, b = line
    return abs(x - (a + b * y)) / math.hypot(1.0, b)


def _spread(line: Tuple[float, float], points: Sequence[Tuple[float, float]]) -> float:
    """Mean distance of the points from the line, each counted as 3 mm at most."""
    return sum(min(3.0, _off_line(line, y, x)) for y, x in points) / len(points)


def _elbow(walls: Sequence[Tuple[float, float]], lowest_start: float = 0.0):
    """The place where the front wall turns from the clivus into the dens and C2.

    Two straight lines are fitted, one to the wall above a trial height and
    one to the wall below it, for every trial height; the height at which the
    two fit best is the turn. Returns ``(clivus line, C2 line, height, sharp)``
    or None. ``sharp`` is True when the two lines differ clearly in direction
    and the fit gets clearly worse a few millimetres either side.
    """
    if not walls:
        return None
    first_y, last_y = walls[0][0], walls[-1][0]
    trials = []
    y = max(first_y + CLIVUS_MIN, lowest_start)
    # The wall has to have been followed the whole fitted length below a turn:
    # a picture that ends just under the foramen magnum shows no C2 to fit.
    while y <= min(last_y - ELBOW_LOWER, first_y + 70.0):
        upper = [(py, px) for py, px in walls if y - ELBOW_UPPER <= py <= y - 1.0]
        lower = [(py, px) for py, px in walls if y + ELBOW_SKIP <= py <= y + ELBOW_LOWER]
        if len(upper) * STEP >= CLIVUS_MIN - 1.0 and len(lower) * STEP >= C2_MIN:
            line_up, line_down = _fit_line(upper), _fit_line(lower)
            if line_up is not None and line_down is not None:
                cost = _spread(line_up, upper) + _spread(line_down, lower)
                turn = math.degrees(math.atan(line_up[1]) - math.atan(line_down[1]))
                trials.append((cost, y, line_up, line_down, turn))
        y += 1.0
    turning = [trial for trial in trials if trial[4] >= ELBOW_MIN_TURN]
    if not turning:
        return None
    cost, y, line_up, line_down, turn = min(turning)
    beside = [trial[0] for trial in trials if 4.0 <= abs(trial[1] - y) <= 7.0]
    sharp = turn >= 12.0 and cost <= 0.9 and bool(beside) and min(beside) >= 1.25 * cost
    return line_up, line_down, y, sharp


def _bone_is_bright(grid: "_Grid", rows: Sequence[Row], dark: float, from_y: float, to_y: float) -> bool:
    """Whether the bone in front of the brainstem shows bright on this picture.

    On many clinical T1 scans the marrow of the clivus is bright, and the
    surface found in front of the brainstem is then the bone itself. On scans
    where bone is dark the surface found is the lining and the ligaments
    behind it. The brightness 2 to 7 mm in front of the surface is read on
    every row between the two heights; the bone counts as bright when on
    :data:`BRIGHT_BONE_ROWS` of the rows it is more than half-way from the
    fluid to the brainstem.
    """
    level = rows[0].level
    bright = total = 0
    for row in rows:
        if row.front_wall is None or not (from_y <= row.y <= to_y):
            continue
        samples = sorted(
            value for value in (grid.at(row.front_wall - STEP * k, row.y) for k in range(4, 15)) if value >= 0
        )
        if len(samples) < 6:
            continue
        total += 1
        if samples[len(samples) // 2] - dark >= 0.5 * (level - dark):
            bright += 1
    return total * STEP >= 15.0 and bright >= BRIGHT_BONE_ROWS * total


def _cerebellum_tip(grid: _Grid, rows: Sequence[Row], dark: float) -> Optional[Tuple[float, float]]:
    """Lowest point of the cerebellum behind the brainstem.

    The cerebellum is the bright tissue behind the fourth ventricle. It is
    filled from a point in it, never crossing into the band that was followed
    (the brainstem and cord), and its lowest point is returned.
    """
    by_row = {grid.row_index(row.y): row for row in rows}
    seed = None
    for row in rows[: int(14 / STEP)]:
        if row.back is None or row.back_wall is None:
            continue
        if row.back_wall - row.back < 1.0:
            continue
        x = row.back_wall + 3.0
        mid = dark + 0.5 * (row.level - dark)
        if grid.at(x, row.y) >= mid and grid.at(x + 2.0, row.y) >= mid:
            seed = (grid.index(x), grid.row_index(row.y))
    if seed is None:
        return None
    si, sj = seed
    first_row = grid.row_index(rows[0].y)
    last_row = grid.row_index(rows[-1].y)
    start_level = by_row[sj].level if sj in by_row else rows[0].level

    def limit(j: int) -> int:
        # The first column behind the followed band on row j.
        row = by_row.get(j)
        if row is None:
            return 0 if j < first_row else grid.nx
        edge = row.back if row.back is not None else row.front + 12.0
        return grid.index(edge) + 1

    def bright(i: int, j: int) -> bool:
        row = by_row.get(j)
        level = row.level if row is not None else start_level
        return grid.rows[j][i] >= dark + 0.4 * (level - dark)

    seen = {(si, sj)}
    stack = [(si, sj)]
    reach = min(grid.nx, grid.index(grid.x(si) + 45.0))
    while stack:
        i, j = stack.pop()
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ni, nj = i + di, j + dj
            if (ni, nj) in seen or not (0 <= ni < reach) or not (sj - 4 <= nj <= last_row):
                continue
            if ni < limit(nj) or not bright(ni, nj):
                continue
            seen.add((ni, nj))
            stack.append((ni, nj))
    lowest = max(j for _, j in seen)
    if lowest >= last_row:
        return None  # ran off the end of what was followed: not a closed lower border
    bottom = [i for i, j in seen if j == lowest]
    return grid.x(sum(bottom) / len(bottom)), grid.y(lowest) + STEP * 0.5


def _opisthion(rows: Sequence[Row], from_y: float) -> Optional[Tuple[float, float, bool]]:
    """The top of the rear lining of the canal, behind the cord.

    Behind the cord and below the cerebellum, the far side of the fluid is
    looked for as something at least :data:`BACK_STAY` thick. Where the
    occipital bone is in the way the far side is behind the bone, well back;
    below the tip of the bone it is the soft tissue that lines the canal,
    close behind the cord. The opisthion is put at the top of that close
    lining. It is returned as certain only when the far side was seen to be
    well back just above it; straight below the cerebellum the bone's tip may
    be higher than the place returned.
    """
    below = [row for row in rows if row.y >= from_y]
    count = len(below)
    run = int(4.0 / STEP)
    for index in range(count - run):
        here = below[index].back_wall
        if here is None:
            continue
        ahead = [row.back_wall for row in below[index : index + run]]
        if any(x is None or abs(x - here) > 2.5 for x in ahead):
            continue
        above = below[max(0, index - int(3.0 / STEP)) : index]
        far = [row for row in above if row.back is not None and (row.back_wall is None or row.back_wall >= here + 3.0)]
        if index > 0 and not far and above and all(
            row.back_wall is not None and abs(row.back_wall - here) <= 2.5 for row in above
        ):
            continue  # still inside the lining: its top is higher up
        return here, below[index].y, False if index == 0 else len(far) >= 2
    return None


def _c2_below_dens(
    rows: Sequence[Row],
    dens: Tuple[float, float, float],
    corner: Optional[Tuple[float, float, float]],
    back: Optional[Tuple[float, float, float]],
):
    """The line along the back of C2, once the tip of the dens is known.

    Its direction: the front of the cord below the dens runs parallel to the
    back of C2, and where the lower rear corner of C2 and a place on its rear
    surface were both found by their likeness, the direction through those two
    is averaged with it. Its position: through the corner where that was
    found, else through the learnt place on the surface, else through the
    front edge of the fluid in front of the cord.

    Returns ``(line, upper point, lower point, certain, from the corner, note)``
    or None.
    """
    low, high = dens[1] + CORD_BELOW_DENS[0], dens[1] + CORD_BELOW_DENS[1]
    front = [(row.y, row.front) for row in rows if low <= row.y <= high]
    cord = _fit_line(front) if len(front) * STEP >= C2_MIN else None
    if cord is not None and not C2_SLOPES[0] <= cord[1] <= C2_SLOPES[1]:
        cord = None
    pair = None
    likeness = 0.0
    if corner is not None and corner[2] < C2_LEARNT_USE:
        corner = None
    if back is not None and back[2] < C2_LEARNT_USE:
        back = None
    if corner is not None and not C2_CORNER_BELOW_DENS[0] <= corner[1] - dens[1] <= C2_CORNER_BELOW_DENS[1]:
        corner = None
    if corner is not None and back is not None:
        span = corner[1] - back[1]
        if C2_SPAN[0] <= span <= C2_SPAN[1]:
            slope = (corner[0] - back[0]) / span
            if C2_SLOPES[0] <= slope <= C2_SLOPES[1]:
                pair = slope
                likeness = min(corner[2], back[2])
    if cord is None and pair is None:
        return None
    if cord is not None and pair is not None:
        slope = (cord[1] + pair) / 2.0
    else:
        slope = cord[1] if cord is not None else pair
    top_y = dens[1] + C2_POINTS_BELOW_DENS[0]
    last_y = rows[-1].y
    if corner is not None:
        lower = (corner[0], corner[1])
        upper_y = min(top_y, corner[1] - 8.0)
        upper = (corner[0] - slope * (corner[1] - upper_y), upper_y)
        how = (
            "the lower C2 point is the lower rear corner of the body of C2, found by its likeness to the "
            "marked scans; the line from it runs "
            + (
                "half-way between the direction of the front of the cord and the direction to a learnt place on "
                "the rear surface below the dens"
                if cord is not None and pair is not None
                else "parallel to the front of the cord below the dens"
                if cord is not None
                else "to a learnt place on the rear surface below the dens"
            )
        )
    else:
        if back is not None:
            upper = (back[0], back[1])
            where = "a place on the rear surface of C2 found by its likeness to the marked scans"
        else:
            edge = [
                (row.y, row.fluid_front)
                for row in rows
                if top_y - 2.0 <= row.y <= top_y + 6.0 and row.fluid_front is not None
            ]
            if len(edge) < 4:
                return None
            upper_y = _median([y for y, _ in edge])
            upper = (_median([x - slope * (y - upper_y) for y, x in edge]), upper_y)
            where = "the front edge of the fluid in front of the cord"
        lower_y = min(upper[1] + C2_POINTS_BELOW_DENS[1] - C2_POINTS_BELOW_DENS[0], last_y)
        if lower_y - upper[1] < 6.0:
            return None
        lower = (upper[0] + slope * (lower_y - upper[1]), lower_y)
        how = (
            "the lower rear corner of C2 was not found (the picture may end above it); the C2 line runs "
            "parallel to the front of the cord below the dens, through " + where
        )
    certain = (
        pair is not None
        and cord is not None
        and likeness >= LEARNT_SURE["c2"]
        and abs(pair - cord[1]) <= C2_DIRECTIONS_AGREE
    )
    if not certain:
        how += "; the points are not certain"
    return (upper[0] - slope * upper[1], slope), upper, lower, certain, corner is not None, how


_MODEL: Dict[str, object] = {}


def _model() -> Optional[dict]:
    """The learnt look and usual place of each point (``data/skullbase_model.json``), read once."""
    if "model" not in _MODEL:
        try:
            text = (resources.files("isophoricbrain") / "data" / MODEL_FILE).read_text(encoding="utf-8")
            model = json.loads(text)
            for stage in ("wide", "fine"):
                reach = int(round(model[stage]["half_mm"] / model[stage]["step_mm"]))
                cells = int(round(model[stage]["step_mm"] / STEP))
                model[stage]["offsets"] = [
                    (a * cells, b * cells) for b in range(-reach, reach + 1) for a in range(-reach, reach + 1)
                ]
            _MODEL["model"] = model
        except (OSError, ValueError, KeyError):
            _MODEL["model"] = None
    return _MODEL["model"]  # type: ignore[return-value]


def _look(grid: _Grid, i: int, j: int, offsets: Sequence[Tuple[int, int]]) -> Optional[List[float]]:
    """The picture at the offsets round a grid cell, brought to zero mean and unit length.

    None where any of it lies off the picture or the patch is flat.
    """
    rows, nx, ny = grid.rows, grid.nx, grid.ny
    values: List[float] = []
    for di, dj in offsets:
        a, b = i + di, j + dj
        if a < 0 or b < 0 or a >= nx or b >= ny:
            return None
        value = rows[b][a]
        if value < 0:
            return None
        values.append(value)
    mean = sum(values) / len(values)
    values = [value - mean for value in values]
    norm = math.sqrt(sum(value * value for value in values))
    if norm < 1e-6:
        return None
    return [value / norm for value in values]


def _best_match(
    grid: _Grid,
    learnt: Sequence[float],
    offsets: Sequence[Tuple[int, int]],
    centre: Tuple[float, float],
    reach_mm: float,
    pull: float,
    spread: Sequence[float],
) -> Optional[Tuple[float, float, float]]:
    """The place within reach of ``centre`` that looks most like the learnt patch.

    Agreement (1 is a perfect likeness) less a pull back towards the centre,
    which is where the point usually lies. Searched every millimetre, then to
    half a millimetre. Returns ``(x, y, agreement)``.
    """
    ci, cj = grid.index(centre[0]), grid.row_index(centre[1])
    reach = int(round(reach_mm / STEP))
    best = None
    for dj in range(-reach, reach + 1, 2):
        for di in range(-reach, reach + 1, 2):
            patch = _look(grid, ci + di, cj + dj, offsets)
            if patch is None:
                continue
            agree = sum(a * b for a, b in zip(patch, learnt))
            away = ((di * STEP) / spread[0]) ** 2 + ((dj * STEP) / spread[1]) ** 2
            score = agree - pull * away
            if best is None or score > best[0]:
                best = (score, agree, ci + di, cj + dj)
    if best is None:
        return None
    bi, bj = best[2], best[3]
    fine = best
    for dj in (-1, 0, 1):
        for di in (-1, 0, 1):
            patch = _look(grid, bi + di, bj + dj, offsets)
            if patch is None:
                continue
            agree = sum(a * b for a, b in zip(patch, learnt))
            oi, oj = bi + di - ci, bj + dj - cj
            away = ((oi * STEP) / spread[0]) ** 2 + ((oj * STEP) / spread[1]) ** 2
            score = agree - pull * away
            if score > fine[0]:
                fine = (score, agree, bi + di, bj + dj)
    return grid.x(fine[2]), grid.y(fine[3]), fine[1]


def _learnt_points(grid: _Grid, pons_front: Tuple[float, float]) -> Dict[str, Tuple[float, float, float]]:
    """Each learnt point as ``(x, y, agreement)``, where the picture looks enough like it to be searched.

    A point is looked for round its usual place, measured from the front of
    the pons or from a point found just before it: first with a wide patch
    that takes in the bones round it, then, close to that place, with a small
    patch of the point itself. The agreement returned is the lower of the two.
    """
    model = _model()
    found: Dict[str, Tuple[float, float, float]] = {}
    if model is None:
        return found
    for part in model["points"]:
        base = pons_front if part["from"] == "pons" else found.get(part["from"])
        if base is None:
            continue
        centre = (base[0] + part["mean"][0], base[1] + part["mean"][1])
        reach = model["wide_reach_mm"] if part["from"] == "pons" else model["chained_reach_mm"]
        first = _best_match(grid, part["wide"], model["wide"]["offsets"], centre, reach, model["pull"], part["spread"])
        if first is None:
            continue
        hit = _best_match(
            grid, part["fine"], model["fine"]["offsets"], first[:2], model["fine_reach_mm"], 0.0, (1.0, 1.0)
        )
        if hit is not None and min(hit[2], first[2]) >= LEARNT_USE_AT.get(part["name"], LEARNT_USE):
            found[part["name"]] = (hit[0], hit[1], min(hit[2], first[2]))
    return found


def trace(
    read: Callable[[float, float], float],
    pons_front: Tuple[float, float],
    pons_top_y: Optional[float] = None,
    use_learnt: bool = True,
) -> Traced:
    """Follow the brainstem down from the pons and read off the skull-base points.

    ``read(x, y)`` gives the picture's brightness (0 to 255) at a place in
    template millimetres, or a negative number outside the picture.
    ``pons_front`` is a point on the front surface of the upper pons and
    ``pons_top_y`` the height of the upper border of the pons, both as the
    landmark finder placed them. With ``use_learnt`` False only the rules
    that follow the brainstem are used and no point is looked for by its
    likeness to the marked scans.
    """
    grid = _Grid(read, pons_front[1] - Y_ABOVE)
    if grid.ny < int(10 / STEP):
        return Traced(notes=("the picture ends just below the pons",))
    seed = (pons_front[0] + 5.0, pons_front[1] + 2.0)
    tissue = [
        grid.at(seed[0] + dx * STEP, seed[1] + dy * STEP) for dx in range(-4, 9) for dy in range(-2, 9)
    ]
    tissue = [value for value in tissue if value >= 0]
    dark_values = sorted(
        value
        for value in (
            grid.at(pons_front[0] - 1.0 - dx * STEP, pons_front[1] + dy * STEP)
            for dx in range(0, 16)
            for dy in range(-4, 30)
        )
        if value >= 0
    )
    if not tissue or not dark_values:
        return Traced(notes=("the pons is at the edge of the picture",))
    level = _median(tissue)
    dark = dark_values[len(dark_values) // 10]
    if level - dark < 20.0:
        return Traced(dark=dark, notes=("too little contrast between the pons and the fluid in front of it",))
    rows = _follow(grid, seed, level, dark)
    if len(rows) * STEP < 10.0:
        return Traced(rows=tuple(rows), dark=dark, notes=("the brainstem could not be followed below the pons",))

    points: Dict[str, Tuple[float, float, bool]] = {}
    notes: List[str] = []

    # The pons: its belly is the foremost stretch; it ends where the front
    # edge steps back to the medulla.
    upper = rows[: int(34 / STEP)]
    belly = min(range(len(upper)), key=lambda index: upper[index].front)
    span = int(3.0 / STEP)
    junction = None
    best_step = 2.0
    for index in range(belly, min(len(rows) - span, belly + int(34 / STEP))):
        step = rows[index + span].front - rows[index].front
        if step > best_step:
            best_step, junction = step, index + span // 2
    top_y = pons_top_y if pons_top_y is not None else rows[0].y
    bottom_y = rows[junction].y if junction is not None else top_y + 24.0
    mid_y = (top_y + bottom_y) / 2.0
    mid_row = min(rows, key=lambda row: abs(row.y - mid_y))
    pons_mid = (mid_row.front, mid_row.y)

    walls = [(row.y, row.front_wall) for row in rows if row.front_wall is not None]
    clivus = c2 = None
    last_y = rows[-1].y
    basion = (pons_front[0] + BASION_FROM_PONS[0], pons_front[1] + BASION_FROM_PONS[1])
    turn = None
    if _bone_is_bright(grid, rows, dark, pons_front[1] + 4.0, basion[1] - 4.0):
        turn = _elbow(walls, top_y + TURN_BELOW_PONS_TOP)
    if turn is not None:
        # The marrow of the clivus shows bright, so the surface that was
        # followed is the bone itself and the place where it turns into the
        # dens can be read off the picture.
        clivus, c2, turn_y, sharp = turn
        a1, b1 = clivus
        a2, b2 = c2
        meet_y = (a2 - a1) / (b1 - b2) if b1 != b2 else turn_y
        if abs(meet_y - turn_y) > 6.0:
            meet_y = turn_y
        on_clivus = [y for y, x in walls if y < meet_y and _off_line(clivus, y, x) <= LINE_KEEP]
        if on_clivus:
            basion_y = meet_y - BASION_ABOVE_TURN / math.hypot(1.0, b1)
            top = min(on_clivus)
            bottom = max(min(max(on_clivus), basion_y - 1.0), top + 1.0)
            points["clivus_top"] = (a1 + b1 * top, top, True)
            points["clivus_bottom"] = (a1 + b1 * bottom, bottom, True)
            points["basion"] = (a1 + b1 * basion_y, basion_y, False)
            notes.append(
                "the bone of the clivus shows bright on this picture, so its rear surface was followed; "
                "the basion is put on that surface %g mm above the place where it turns into the back "
                "of the dens, the usual gap between the two bones; the tip of the clivus itself was "
                "not picked out" % BASION_ABOVE_TURN
                + ("" if sharp else ", and the turn is a gentle one on this picture")
            )
        on_c2 = [y for y, x in walls if y > meet_y + ELBOW_SKIP and _off_line(c2, y, x) <= LINE_KEEP]
        if on_c2:
            low_y = min(max(on_c2), meet_y + C2_BOTTOM_BELOW_TURN)
            top = min(meet_y + C2_TOP_BELOW_TURN, low_y - 6.0)
            if top >= meet_y + 6.0:
                points["c2_posterior_top"] = (a2 + b2 * top, top, False)
                points["c2_posterior_bottom"] = (a2 + b2 * low_y, low_y, False)
                notes.append(
                    "the two C2 points lie on the rear surface of the dens and C2 as it was followed "
                    "on the picture, which settles the direction of that surface; how far down it "
                    "they sit is taken from a typical neck"
                )
            else:
                c2 = None
        else:
            c2 = None
    elif last_y >= basion[1] + SEE_BELOW:
        # The clivus: the bone surface in front of the pons and medulla, down
        # to the typical place of its tip.
        # Where that whole stretch is not straight, the part beside the pons
        # alone is tried.
        for stretch in (
            [(y, x) for y, x in walls if top_y + 6.0 <= y <= basion[1] - 2.0],
            [(y, x) for y, x in walls if y <= bottom_y + 12.0],
        ):
            line = _fit_line(stretch)
            if line is None:
                continue
            near = [(y, x) for y, x in stretch if _off_line(line, y, x) <= LINE_FIT]
            if len(near) * STEP >= CLIVUS_MIN:
                clivus = _fit_line(near) or line
                a1, b1 = clivus
                top = min(y for y, _ in near)
                # Only the upper end is returned. Lower down the surface that
                # was followed is the lining and the ligaments behind the
                # bone, up to a centimetre behind its tip, so the clivus line
                # is left to run from this point to the basion.
                points["clivus_top"] = (a1 + b1 * top, top, True)
                break
        if clivus is None:
            notes.append("no straight bone surface was found in front of the pons")
        points["basion"] = (basion[0], basion[1], False)
        notes.append(
            "the basion is put where a typical head has it, measured from the pons; the tip of the "
            "clivus itself was not picked out on the picture. The clivus line runs from the upper "
            "clivus point to it, so no lower clivus point is placed"
        )
        # The back of C2: the front edge of the fluid in front of the cord, on
        # the rows where C2 lies in a typical neck.
        low, high = basion[1] + C2_ROWS_BELOW_BASION[0], basion[1] + C2_ROWS_BELOW_BASION[1]
        edges = [(row.y, row.fluid_front) for row in rows if low <= row.y <= high and row.fluid_front is not None]
        if len(edges) * STEP >= C2_MIN:
            line = _fit_line(edges)
            leaning = line is not None and abs(line[1] - C2_LEAN) <= C2_LEAN_RANGE
            if not leaning:
                line = (_median([x - C2_LEAN * y for y, x in edges]), C2_LEAN)
            near = [(y, x) for y, x in edges if _off_line(line, y, x) <= LINE_KEEP]
            if len(near) * STEP >= C2_MIN / 2.0:
                c2 = line
                a2, b2 = c2
                top = basion[1] + C2_POINTS_BELOW_BASION[0]
                bottom = min(basion[1] + C2_POINTS_BELOW_BASION[1], max(y for y, _ in near))
                if bottom - top >= 6.0:
                    points["c2_posterior_top"] = (a2 + b2 * top, top, False)
                    points["c2_posterior_bottom"] = (a2 + b2 * bottom, bottom, False)
                    notes.append(
                        "the two C2 points lie on the front edge of the fluid in front of the cord, "
                        "on the rows where C2 lies in a typical neck"
                        + ("" if leaning else "; the edge was too ragged to give a direction, so a typical one is used")
                    )
                else:
                    c2 = None
        if c2 is None:
            notes.append("the back of C2 was not found below the basion (the picture may end above it)")
    else:
        beside = [(y, x) for y, x in walls if y <= bottom_y + 12.0]
        line = _fit_line(beside)
        if line is not None:
            near = [(y, x) for y, x in beside if _off_line(line, y, x) <= LINE_FIT]
            if len(near) * STEP >= CLIVUS_MIN:
                clivus = _fit_line(near) or line
                a1, b1 = clivus
                top = min(y for y, _ in near)
                bottom = max(y for y, _ in near)
                points["clivus_top"] = (a1 + b1 * top, top, True)
                points["clivus_bottom"] = (a1 + b1 * bottom, bottom, False)
        if clivus is None:
            notes.append("no straight bone surface was found in front of the pons")
        else:
            notes.append(
                "the picture ends above or just below the foramen magnum, "
                "so the basion and the C2 points are not placed"
            )

    # The cerebellum and the rear edge of the foramen magnum.
    tip = _cerebellum_tip(grid, rows, dark)
    # Where the cerebellum lies against the medulla with no fluid between, the
    # band that was followed takes it in and is wider than the cord below. The
    # lowest such row is then the lowest point of the cerebellum.
    lying_on = False
    cord = sorted(row.back - row.front for row in rows if row.y > bottom_y + 25.0 and row.back is not None)
    if cord and len(rows) * STEP >= 60.0:
        # The cord is the narrowest stretch of the band; lower down the band
        # may run into other bright tissue, so the lower quarter is taken.
        cord_width = cord[len(cord) // 4]
        wide: List[Row] = []
        for row in rows:
            if row.y <= bottom_y + 6.0:
                continue
            if row.back is None or row.back - row.front > cord_width + MERGED_WIDER:
                if not wide and row.y > bottom_y + MERGED_START:
                    break
                wide.append(row)
            elif wide and row.y - wide[-1].y > MERGED_GAP:
                break
        if wide and (tip is None or wide[-1].y > tip[1]):
            last = wide[-1]
            under = next(
                (
                    row
                    for row in rows
                    if row.y > last.y and row.back is not None and row.back - row.front <= cord_width + 4.0
                ),
                None,
            )
            if under is not None and under.y - last.y <= 8.0:
                tip = (under.back + 0.5, under.y)
                lying_on = True
                notes.append(
                    "the cerebellum lies against the back of the medulla with no fluid seen between; "
                    "its lowest point is put where the two part"
                )
    if tip is not None:
        points["tonsil_tip"] = (tip[0], tip[1], not lying_on)
    else:
        notes.append("the lower border of the cerebellum was not found closed off by fluid")
    bone = _bone_tip(
        grid, rows, (pons_front[0] + OPISTHION_FROM_PONS[0], pons_front[1] + OPISTHION_FROM_PONS[1]), rows[0].level
    )
    rear = _opisthion(rows, tip[1] - 2.0 if tip is not None else bottom_y)
    if bone is not None:
        points["opisthion"] = bone
        if not bone[2]:
            notes.append(
                "the black edge of the occipital bone runs out of the area that was searched for its tip, "
                "so the opisthion may lie further along it"
            )
    elif rear is not None:
        if lying_on:
            rear = (rear[0], rear[1], False)
        points["opisthion"] = rear
        if not rear[2]:
            notes.append(
                "the opisthion is put at the top of the lining behind the cord; the cerebellum "
                "reaches down to it, so the tip of the bone may be higher"
            )
    else:
        notes.append("the rear edge of the foramen magnum was not found behind the cord")

    # The places found by their likeness to the marked scans, joined with
    # what the rules above found.
    learnt = _learnt_points(grid, pons_front) if use_learnt else {}
    seen = learnt.get("basion")
    basion_learnt = False
    if seen is not None:
        old = points.get("basion")
        sure = seen[2] >= LEARNT_SURE["basion"]
        if old is None or turn is None or sure or math.hypot(seen[0] - old[0], seen[1] - old[1]) <= LEARNT_NEAR:
            points["basion"] = (seen[0], seen[1], sure)
            basion_learnt = True
            notes = [
                note
                for note in notes
                if not note.startswith(("the basion is put", "the bone of the clivus shows bright", "the picture ends above"))
            ]
            notes.append(
                "the basion is the place near its usual position that looks most like the tip of the "
                "clivus does on the marked scans the program learnt from"
                + ("" if sure else "; the likeness is weak on this picture, so the point is not certain")
                + ("" if turn is None else "; the upper clivus points lie on the bright bone surface that was followed")
            )
    if basion_learnt and "clivus_top" in points and "clivus_bottom" not in points:
        # The clivus line runs from the upper clivus point to the basion. An
        # upper point close to the basion gives that line no direction.
        top = points["clivus_top"]
        if math.hypot(top[0] - points["basion"][0], top[1] - points["basion"][1]) < CLIVUS_TOP_FROM_BASION:
            del points["clivus_top"]
            notes.append(
                "the bone surface found in front of the pons lies within %g mm of the basion, too close to "
                "give the clivus line a direction, so no upper clivus point is placed" % CLIVUS_TOP_FROM_BASION
            )
    dens = learnt.get("dens_tip")
    if dens is not None and basion_learnt:
        gap = dens[1] - points["basion"][1]
        if DENS_BELOW_BASION[0] <= gap <= DENS_BELOW_BASION[1]:
            sure = dens[2] >= LEARNT_SURE["dens_tip"] and points["basion"][2]
            points["dens_tip"] = (dens[0], dens[1], sure)
            notes.append(
                "the tip of the dens is found the same way, just below the basion"
                + ("" if sure else "; it is not certain on this picture")
            )
            drawn = _c2_below_dens(rows, dens, learnt.get("c2_corner"), learnt.get("c2_back"))
            if drawn is not None and (turn is None or drawn[4]):
                c2, upper, lower, sure, _, how = drawn
                points["c2_posterior_top"] = (upper[0], upper[1], sure)
                points["c2_posterior_bottom"] = (lower[0], lower[1], sure)
                notes = [
                    note for note in notes if not note.startswith(("the two C2 points", "the back of C2 was not found"))
                ]
                notes.append(how)
    seen = learnt.get("opisthion")
    if seen is not None:
        old = points.get("opisthion")
        good = seen[2] >= LEARNT_SURE["opisthion"]
        if old is None:
            points["opisthion"] = (seen[0], seen[1], good)
            notes = [note for note in notes if not note.startswith("the rear edge of the foramen magnum was not found")]
            notes.append("the opisthion is the place that looks most like the tip of the occipital bone does on the marked scans")
        elif math.hypot(seen[0] - old[0], seen[1] - old[1]) <= LEARNT_NEAR:
            points["opisthion"] = ((seen[0] + old[0]) / 2.0, (seen[1] + old[1]) / 2.0, old[2] or good)
        else:
            if good or not old[2]:
                points["opisthion"] = (seen[0], seen[1], False)
                used = "the second"
            else:
                points["opisthion"] = (old[0], old[1], False)
                used = "the first"
            notes.append(
                "the tip of the black occipital bone and the place that looks most like an opisthion "
                "lie more than %g mm apart on this picture; %s is used and the point is not certain"
                % (LEARNT_NEAR, used)
            )
    lower: Tuple[str, ...] = ()
    seen = learnt.get("tonsil_tip")
    if seen is not None:
        old = points.get("tonsil_tip")
        if old is not None and math.hypot(seen[0] - old[0], seen[1] - old[1]) <= LEARNT_NEAR:
            points["tonsil_tip"] = ((seen[0] + old[0]) / 2.0, (seen[1] + old[1]) / 2.0, old[2])
        elif old is not None and 0.0 < old[1] - seen[1] <= TONSIL_LOWER_MOST and abs(old[0] - seen[0]) <= TONSIL_ASIDE_MOST:
            # The scans learnt from are healthy: a tonsil that hangs low lies
            # away from their usual place, and is what is being looked for.
            points["tonsil_tip"] = (old[0], old[1], False)
            if old[1] - seen[1] > LEARNT_NEAR:
                lower = ("tonsil_tip",)
            notes.append(
                "the bright tissue behind the medulla reaches lower than the tonsils of the healthy scans the "
                "program learnt from, and ends more than %g mm from the place that looks like one; its lowest "
                "point is used, and the point is not certain: check whether it is a tonsil" % LEARNT_NEAR
            )
        else:
            points["tonsil_tip"] = (seen[0], seen[1], False)
            notes = [note for note in notes if not note.startswith("the lower border of the cerebellum was not found")]
            notes.append(
                "the lowest point of the cerebellum is the place that looks most like one on the marked "
                "scans"
                + (
                    ""
                    if old is None
                    else "; the bottom of the bright tissue behind the medulla lies more than %g mm from it" % LEARNT_NEAR
                )
                + "; the point is not certain"
            )

    front_wall_mid = None
    if clivus is not None:
        a1, b1 = clivus
        norm = math.hypot(1.0, b1)
        away = (pons_mid[0] - (a1 + b1 * pons_mid[1])) / norm
        if away > 0:
            front_wall_mid = (pons_mid[0] - away / norm, pons_mid[1] + away * b1 / norm)

    return Traced(
        points=points,
        rows=tuple(rows),
        pons_mid=pons_mid,
        clivus_at_pons=front_wall_mid,
        clivus=clivus,
        c2=c2,
        dark=dark,
        notes=tuple(notes),
        lower=lower,
    )
