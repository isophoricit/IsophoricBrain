"""Find the midline landmarks on a picture by matching it to a template.

The program carries one picture of the midline sagittal view of an average
adult brain (``data/midline_template.pgm``) on which the landmarks are
marked (``data/midline_template.json``). :func:`find` lays that
picture over the given one:

1. the head is found as the largest bright area of the picture;
2. the template is moved, turned, sized and, where needed, mirrored until it
   agrees best with the picture, first coarsely over the whole head and then
   finely over the centre of the brain;
3. each landmark is then moved a few millimetres to where the picture around
   it looks most like the template around the marked point;
4. the border of the structure is looked for on the picture at full size,
   along the line from inside the structure through the landmark.

The head may lie any way round on the picture. Steps 1 and 2 are first done
on the picture as it stands, which works for a head within about 25 degrees
of upright. If that gives no good match, the picture is made small and
turned back in steps of 30 degrees, then 15 degrees round the best of them;
each turn is rated by the blurred first part of step 2. The likeliest turns
are then worked through in full: the picture itself is turned back, all four
steps are done on it exactly as on an upright picture, and every place found
is put back on the picture as it was given.

When the whole head does not match (very bright fat, a face cut away, the
top of the head outside the picture), the centre of the brain is looked for
by itself, everywhere on the picture (:func:`_find_centre`). A second
average, of scans made with a contrast agent, is tried when the first does
not match (:func:`load_templates`).

Where the template ends up is checked up to three ways, each independent of
the others: the agreement number (a correlation of brightness and of edge
strength, ``match``); the share of the template's strong central edges that
step from dark to bright the same way on the picture (``edges``, see
:data:`EDGES_ACCEPT`), which does not depend on how bright anything is; and,
when the pixel size is given, the size of the head that was laid down
(:data:`HEAD_SIZE_RANGE`).

A picture is refused when step 2 ends in too little agreement every way
round. For such a picture a person can place the two ends of the corpus
callosum and pass them as ``anchors``: the template is then laid on those
two points, steps 1 and 2 are left out, and the pituitary gland and the
brainstem are each first moved as a block before step 3.

Only T1-weighted pictures are handled (fluid dark, as in the template).

What comes back are proposed points. They are a first placement for a person
to check and correct, not a measurement that can be taken on trust: the
template is an average of healthy adults, so a brain that is shaped
differently, a picture that is not the midline, or a kind of scan on which
the tissues look different will be matched less well. Every point carries
the agreement that was found around it, and the whole match carries one.

Landmarks on bone at the junction of skull and spine lie at or beyond the
lower edge of the template. They are found a second way, on the picture
itself, by following the brainstem and cord downward from the pons (see
:mod:`isophoricbrain.skullbase`); the points found that way are marked
``traced``. Whatever could not be found is listed in
``FindResult.not_covered``.

The line across the suprasellar cistern (pituitary gland to optic chiasm)
and the line across the prepontine cistern (pons to clivus) are proposed too,
each only when the program's own gap measurement works on the proposed line
and agrees with the two borders that were found; otherwise the key is listed
in ``FindResult.lines_missing`` with the reason.

Only the Python standard library is used.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from functools import lru_cache
from importlib import resources
from typing import Dict, List, Mapping, Optional, Sequence, Tuple, Union

from . import geometry, profile, skullbase, titles

TEMPLATE_PICTURE = "midline_template.pgm"
TEMPLATE_POINTS = "midline_template.json"
# Further averages, each a picture and a points file of this name in the data folder.
MORE_TEMPLATES = ("midline_template_contrast",)

# The whole match is given up below this agreement (0 = none, 1 = identical).
# On the trial scans the midline slice gave 0.53 to 0.66, a slice 4 mm to the
# side 0.50, slices 8 mm or more to the side 0.31 or less, and views across the
# head, T2-weighted pictures and noise 0.25 or less. A head lying on its side
# or upside down also gives 0.25 or less as the picture stands, which is why
# such a picture is turned back before it is given up (see find).
MIN_MATCH = 0.38
# Below this the points are still given, with a warning.
WEAK_MATCH = 0.50
# A landmark whose surroundings agree less than this is marked as uncertain.
MIN_POINT_MATCH = 0.55

# Template pixels on each side of a landmark that are compared, and how far
# (in template pixels, which are millimetres) a landmark may be moved.
PATCH_HALF = 7
SEARCH_HALF = 7

# Looking for the border of a structure on the picture: how far either side
# of the expected place (template pixels), the sampling step, how strong a
# step must be next to the strongest one on the line, and the smallest step
# in brightness (of 255) that counts as a border.
BORDER_REACH = 3.5
BORDER_STEP = 0.25
BORDER_SHARE = 0.5  # of the strongest step on the line
BORDER_MIN_STEP = 18.0

# The centre of the brain in template pixels: corpus callosum, third
# ventricle, brainstem and sella. The fine match is made over this box.
CENTRE_BOX = (56, 84, 162, 172)

NOT_COVERED_REASON = (
    "not found on this picture by following the brainstem down from the pons "
    "(see the notes); place it by hand"
)

# The two gap lines the finder proposes when it can.
GAP_LINES = ("suprasellar_cistern_mm", "prepontine_cistern_mm")
# A gap line is tried with its start these distances inside the tissue on the
# near side and its far end these distances inside the tissue on the far side
# (mm); the first line on which the gap can be measured is the one proposed.
GAP_START_INSIDE = (3.0, 4.5, 6.0)
GAP_END_INSIDE = {
    "suprasellar_cistern_mm": (1.5, 2.0, 2.5, 3.0),  # the optic chiasm is thin
    "prepontine_cistern_mm": (2.0, 3.0, 4.0, 5.0, 6.0, 8.0),
}

RULERS_NOT_PROPOSED_REASON = (
    "the ruler lines are not drawn by the program: where their ends belong follows each "
    "source's own way of measuring, and the finder does not yet find those places"
)

TRACE_NOTE = (
    "The points round the foramen magnum and on C2 were found on the picture itself: by "
    "following the brainstem and cord down it, and by looking for the places that look most "
    "like those points do on 49 marked scans of healthy adults. They are often off, also where "
    "the program calls them certain: on clinical scans with thick slices only about one in four of "
    "the tonsil and dens values came within 1 mm of the reference marks, which no radiologist made "
    "or checked. Unusual anatomy may do worse, and children have not been tested. Check every point "
    "before using the numbers."
)

NO_MATCH_REASON = (
    "The picture could not be matched to a midline side view of the head. The finder "
    "needs a T1-weighted picture (fluid dark) of the slice through the middle of the "
    "head, with the head filling most of the picture or of the box drawn round it; "
    "the head may lie any way round. Draw a box round the head and try again; or place the two ends of the "
    "corpus callosum by hand and run the finder again, which then works from those "
    "two points; or place the points by hand."
)

# The two points a person can place for the finder to work from.
ANCHORS = ("cc_genu_anterior", "cc_splenium_posterior")

# Template points that are not landmarks of a measurement but bound a gap
# line, each with the landmark whose area it moves with.
GUIDES = {"optic_chiasm_inferior": "pituitary_top"}

# Neighbouring landmarks that are moved as one block when the template was
# laid on the two anchors only (see _place).
AREAS = (
    ("pituitary_top", "pituitary_bottom"),
    (
        "mamillary_body_inferior",
        "pons_superior",
        "midbrain_anterior_near_junction",
        "midbrain_anterior_far",
        "pons_anterior_near_junction",
        "pons_anterior_far",
    ),
)
AREA_PATCH_HALF = 14  # the block compared is 29 template pixels square
AREA_SEARCH_HALF = 12
AREA_PULL = 0.001
AREA_POINT_SEARCH_HALF = 4

ANCHOR_NOTE = (
    "The template was laid on the two ends of the corpus callosum as you placed them, "
    "and the other points were placed from there. The picture was not checked against "
    "the template as a whole, so this also runs on a picture the finder would otherwise refuse."
)

CHECK_NOTE = (
    "These points were placed by the program by matching the picture to an average "
    "adult brain. Check each one and move it where it is off before using the numbers."
)

WEAK_NOTE = (
    "The picture agrees only weakly with the template. It may be a slice to one side "
    "of the midline, or blurred; the points are less likely to be right."
)

CENTRE_NOTE = (
    "The head as a whole did not match the average head the program carries (the scalp, "
    "the face, the neck or the brightness differ), so the program looked for the centre of "
    "the brain by itself (corpus callosum, midbrain, pons) and placed the points from there."
)

# What a result says when the picture matched one of the further averages
# (Template.kind) and not the first.
KIND_NOTES = {
    "contrast": (
        "The picture matched the program's average of scans made after a contrast agent was "
        "given, not its average of scans made without. Bright veins and a bright pituitary "
        "gland make the borders harder to tell on such pictures, and the program's points on "
        "them are less exact: check each one."
    ),
}


# ------------------------------------------------------------- small images


def _flat(pixels, width: int, height: int) -> List[float]:
    if width < 1 or height < 1:
        raise ValueError("width and height must be at least 1")
    if len(pixels) == 0:
        raise ValueError("pixels is empty")
    first = pixels[0]
    if isinstance(first, (int, float)):
        if len(pixels) != width * height:
            raise ValueError("flat pixel sequence does not have width * height items")
        return [float(value) for value in pixels]
    if len(pixels) != height or len(first) != width:
        raise ValueError("pixel rows do not match the given width and height")
    flat: List[float] = []
    for row in pixels:
        flat.extend(float(value) for value in row)
    return flat


def _crop(values, width: int, box) -> Tuple[List[float], int, int]:
    x0, y0, x1, y1 = box
    out: List[float] = []
    for y in range(y0, y1):
        out.extend(values[y * width + x0 : y * width + x1])
    return out, x1 - x0, y1 - y0


def _reduce(values, width: int, height: int, factor: int) -> Tuple[List[float], int, int]:
    """Mean over ``factor`` x ``factor`` blocks; edge pixels that do not fill a block are left out."""
    if factor <= 1:
        return list(values), width, height
    new_w, new_h = width // factor, height // factor
    if new_w < 1 or new_h < 1:
        raise ValueError("the picture is too small")
    scale = 1.0 / (factor * factor)
    out: List[float] = []
    span = new_w * factor
    for row in range(new_h):
        sums = [0.0] * new_w
        for inner in range(factor):
            start = (row * factor + inner) * width
            line = values[start : start + span]
            for offset in range(factor):
                sums = [a + b for a, b in zip(sums, line[offset::factor])]
        out.extend(value * scale for value in sums)
    return out, new_w, new_h


def _resample(values, width: int, height: int, new_w: int, new_h: int) -> List[float]:
    """Bilinear resampling to ``new_w`` x ``new_h``."""
    xs = []
    for i in range(new_w):
        x = (i + 0.5) * width / new_w - 0.5
        x = min(max(x, 0.0), width - 1.0)
        x0 = min(int(x), width - 2) if width > 1 else 0
        xs.append((x0, x - x0))
    out: List[float] = []
    for j in range(new_h):
        y = (j + 0.5) * height / new_h - 0.5
        y = min(max(y, 0.0), height - 1.0)
        y0 = min(int(y), height - 2) if height > 1 else 0
        fy = y - y0
        top = values[y0 * width : (y0 + 1) * width]
        bottom = values[(y0 + 1) * width : (y0 + 2) * width] if height > 1 else top
        if width > 1:
            line = [
                (top[x0] * (1.0 - fx) + top[x0 + 1] * fx) * (1.0 - fy)
                + (bottom[x0] * (1.0 - fx) + bottom[x0 + 1] * fx) * fy
                for x0, fx in xs
            ]
        else:
            line = [top[0] * (1.0 - fy) + bottom[0] * fy for _ in xs]
        out.extend(line)
    return out


def _smooth(values, width: int, height: int) -> List[float]:
    """3 x 3 binomial smoothing (1-2-1 each way), edges repeated."""
    rows = []
    for y in range(height):
        line = values[y * width : (y + 1) * width]
        left = [line[0]] + line[:-1]
        right = line[1:] + [line[-1]]
        rows.append([(a + 2.0 * b + c) * 0.25 for a, b, c in zip(left, line, right)])
    out: List[float] = []
    for y in range(height):
        above = rows[y - 1] if y > 0 else rows[0]
        below = rows[y + 1] if y < height - 1 else rows[-1]
        out.extend((a + 2.0 * b + c) * 0.25 for a, b, c in zip(above, rows[y], below))
    return out


def _gradient(values, width: int, height: int) -> List[float]:
    """Size of the brightness slope at each pixel (central differences)."""
    out: List[float] = []
    for y in range(height):
        line = values[y * width : (y + 1) * width]
        above = values[(y - 1) * width : y * width] if y > 0 else line
        below = values[(y + 1) * width : (y + 2) * width] if y < height - 1 else line
        left = [line[0]] + line[:-1]
        right = line[1:] + [line[-1]]
        out.extend(
            math.sqrt((r - l) * (r - l) + (b - a) * (b - a))
            for l, r, a, b in zip(left, right, above, below)
        )
    return out


def _stretch(values) -> List[float]:
    """Scale to 0..255 between the 1st and 99th percentile."""
    # The percentiles of a large picture are taken from every n-th pixel.
    ordered = sorted(values[:: max(1, len(values) // 200_000)])
    low = ordered[int(0.01 * (len(ordered) - 1))]
    high = ordered[int(0.99 * (len(ordered) - 1))]
    span = high - low
    if span <= 0:
        return [0.0] * len(values)
    scale = 255.0 / span
    return [min(255.0, max(0.0, (value - low) * scale)) for value in values]


class _Pyramid:
    """A picture at full, half and quarter size, with the slope picture of each."""

    def __init__(self, values, width: int, height: int):
        self.levels = []
        current, w, h = values, width, height
        for _ in range(3):
            smooth = _smooth(current, w, h)
            self.levels.append((current, _gradient(smooth, w, h), w, h))
            if w < 4 or h < 4:
                break
            current, w, h = _reduce(smooth, w, h, 2)
        while len(self.levels) < 3:
            self.levels.append(self.levels[-1])


def _bilinear(values, width: int, height: int, x: float, y: float) -> float:
    if x < 0.0:
        x = 0.0
    elif x > width - 1.0:
        x = width - 1.0
    if y < 0.0:
        y = 0.0
    elif y > height - 1.0:
        y = height - 1.0
    x0 = int(x)
    y0 = int(y)
    if x0 > width - 2:
        x0 = max(width - 2, 0)
    if y0 > height - 2:
        y0 = max(height - 2, 0)
    fx = x - x0
    fy = y - y0
    k = y0 * width + x0
    right = 1 if width > 1 else 0
    down = width if height > 1 else 0
    top = values[k] * (1.0 - fx) + values[k + right] * fx
    bottom = values[k + down] * (1.0 - fx) + values[k + down + right] * fx
    return top * (1.0 - fy) + bottom * fy


# ------------------------------------------------------------ finding the head


def _otsu(values) -> float:
    """Otsu's threshold for values in 0..255."""
    histogram = [0] * 256
    for value in values:
        histogram[int(value) if value < 255 else 255] += 1
    total = len(values)
    weighted = sum(index * count for index, count in enumerate(histogram))
    best, best_level = -1.0, 0
    below = 0
    below_sum = 0.0
    for level in range(256):
        below += histogram[level]
        if below == 0:
            continue
        above = total - below
        if above == 0:
            break
        below_sum += level * histogram[level]
        mean_below = below_sum / below
        mean_above = (weighted - below_sum) / above
        between = below * above * (mean_below - mean_above) ** 2
        if between > best:
            best, best_level = between, level
    return float(best_level)


def _air_level(values) -> float:
    """The brightness that parts the air from the head, for values in 0..255.

    Otsu's threshold of the square roots of the values. On a picture whose
    fat is far brighter than its brain (many hospital scans), Otsu's
    threshold of the values themselves falls between fat and brain, and what
    is left as "the head" is only the scalp. The square roots draw the bright
    end together, so that the split falls between air and tissue.
    """
    # Otsu's level is a whole number: roots up to one below the next whole
    # number count as dark, so the level in brightness lies just under that.
    return (_otsu([math.sqrt(value * 255.0) for value in values]) + 1.0) ** 2 / 255.0 - 1e-9


def _respread(values) -> List[float]:
    """Spread the brightness of the tissue evenly over 0..255 (values in 0..255); the air stays dark.

    Each pixel brighter than the air gets its rank among such pixels. On a
    picture with very bright fat the brain lies crowded at the dark end; this
    gives the brain's own differences as much room as the template gives them.
    """
    air = _air_level(values[:: max(1, len(values) // 100_000)])
    counts = [0] * 256
    for value in values:
        if value > air:
            counts[int(value) if value < 255 else 255] += 1
    total = sum(counts) or 1
    table = []
    run = 0
    for count in counts:
        run += count
        table.append(255.0 * run / total)
    return [table[int(value) if value < 255 else 255] if value > air else 0.0 for value in values]


def head_box(values, width: int, height: int, outline: Optional[list] = None) -> Optional[Tuple[int, int, int, int]]:
    """Bounding box ``(x0, y0, x1, y1)`` of the largest bright area, or None.

    ``values`` are 0..255. The box is in pixels of the given picture, with
    ``x1`` and ``y1`` one past the last pixel. A list given as ``outline``
    is filled with the points on the rim of that area.
    """
    factor = max(1, int(math.ceil(max(width, height) / 160.0)))
    small, w, h = _reduce(values, width, height, factor)
    small = _smooth(small, w, h)
    level = _air_level(small)
    mask = [value > level for value in small]
    labels = [0] * (w * h)
    best = None
    best_size = 0
    current = 0
    for start in range(w * h):
        if not mask[start] or labels[start]:
            continue
        current += 1
        labels[start] = current
        stack = [start]
        size = 0
        x0 = x1 = start % w
        y0 = y1 = start // w
        while stack:
            at = stack.pop()
            size += 1
            x, y = at % w, at // w
            if x < x0:
                x0 = x
            elif x > x1:
                x1 = x
            if y > y1:
                y1 = y
            elif y < y0:
                y0 = y
            if x > 0 and mask[at - 1] and not labels[at - 1]:
                labels[at - 1] = current
                stack.append(at - 1)
            if x < w - 1 and mask[at + 1] and not labels[at + 1]:
                labels[at + 1] = current
                stack.append(at + 1)
            if y > 0 and mask[at - w] and not labels[at - w]:
                labels[at - w] = current
                stack.append(at - w)
            if y < h - 1 and mask[at + w] and not labels[at + w]:
                labels[at + w] = current
                stack.append(at + w)
        if size > best_size:
            best_size = size
            best = (x0, y0, x1 + 1, y1 + 1)
            best_label = current
    if best is None or best_size < 12:
        return None
    x0, y0, x1, y1 = best
    if x1 - x0 < 6 or y1 - y0 < 6:
        return None
    if outline is not None:
        # The pixels on the rim of the area, for boxes laid round it at a slant.
        for at in range(w * h):
            if labels[at] != best_label:
                continue
            x, y = at % w, at // w
            if (
                x == 0
                or x == w - 1
                or y == 0
                or y == h - 1
                or labels[at - 1] != best_label
                or labels[at + 1] != best_label
                or labels[at - w] != best_label
                or labels[at + w] != best_label
            ):
                outline.append(((x + 0.5) * factor, (y + 0.5) * factor))
    return (x0 * factor, y0 * factor, min(width, x1 * factor), min(height, y1 * factor))


def _slanted_box(outline, angle: float) -> Tuple[float, float, float, float]:
    """The box round the bright area as seen with the picture turned back by ``angle``: ``(u0, v0, u1, v1)``."""
    cos, sin = math.cos(angle), math.sin(angle)
    us = [cos * x + sin * y for x, y in outline]
    vs = [cos * y - sin * x for x, y in outline]
    return min(us), min(vs), max(us), max(vs)


SETTLE_BEST = 3  # climbed starts that are settled one level sharper
TURN_STEP_DEG = 30  # the other ways round are tried in steps of this many degrees
TURN_CLOSER = 3  # the turns half a step either side of this many of the likeliest are ranked as well
TURN_TRIES = 3  # of those, this many of the likeliest are worked through in full
TURN_TRIES_MOST = 8  # ... and up to this many while none of them has given a match
TURN_ACCEPT = 0.45  # an upright match at least this good is taken without trying the other ways round
TURN_GOOD = 0.50  # a turned match at least this good ends the tries
TURN_BETTER = 0.03  # a turned match must beat the upright one by this much to replace it
# A head found on a turned picture but still leaning there by more than
# STRAIGHTEN_OVER_DEG is worked through once more on the picture turned by
# the whole of what was found, so that the same head gives the same points
# whichever of the ways round happened to be tried first. A turn within
# STRAIGHTEN_SNAP_DEG of a quarter or half turn is taken as exactly that
# (the pixels are then moved as they are). The second pass is kept unless it
# matches worse than the first by more than STRAIGHTEN_LOSS.
STRAIGHTEN_OVER_DEG = 4.0
STRAIGHTEN_SNAP_DEG = 1.5
STRAIGHTEN_LOSS = 0.02
TURN_MARGIN = 0.15  # margin round the bright area on a picture turned upright, as a share of its longer side
TURN_SMALL = 128  # the ways round are ranked on a picture reduced to about this many pixels across
# The search for the centre of the brain by itself (see _find_centre).
CENTRE_SCALES = (0.75, 0.87, 1.0, 1.15, 1.32)  # sizes tried, against the size the bright area suggests
CENTRE_LEANS = (-0.5, -0.25, 0.0, 0.25, 0.5)  # leans tried, in radians
CENTRE_STEP = 8.0  # the places tried lie this many working pixels apart
# ... and inside this part of the box round the bright area, as shares of its
# width and height: (from the left, from the top, to the left, to the top).
CENTRE_WITHIN = (0.22, 0.18, 0.78, 0.86)
CENTRE_BEST = 6  # this many of the best places are climbed from
# The centre alone must agree at least this well. On the trial pictures every
# slice 12 mm or more to one side of the midline, every view across the head
# and every view from the front stayed at 0.35 or less; midline pictures the
# whole-head match had refused gave 0.18 to 0.68.
MIN_CENTRE = 0.38
# The further averages are more blurred than the first, and their centre
# agrees with more things that are not a midline picture. With the average of
# scans made with a contrast agent, the centre alone took 3 of 54 pictures
# that must be refused (two views from the front and a slice 8 mm to one
# side) at 0.38 to 0.41; the two scans with expert points it was right on
# gave 0.49 and 0.54.
MIN_CENTRE_MORE = 0.45
# A second check of where the average head was laid, independent of the
# agreement number: of the strong edges in the centre of the average head
# (EDGE_PART, in its own pixels; the strongest EDGE_SHARE of all its edges),
# the share that step from dark to bright the same way on the picture, less
# the share that step the other way. 1 is every edge the same way, 0 is
# chance. Only the direction of each step enters, not its size, so the check
# holds on pictures whose brightness differs from the average's (a contrast
# agent, a 7 T scanner, very bright fat), where the agreement number, a
# correlation, falls although the head was laid right.
#
# Checked on 72 scans with points placed by experts (32 healthy at 7 T, 40
# with a contrast agent) and 70 pictures that must be refused, each laid both
# ways with no bar: of 65 placements within 6 mm of the experts' points the
# agreement number passed 37 and this check 51; of 62 placements more than
# 12 mm off and 140 on must-refuse pictures, neither passed one (the most
# this check gave any of them was 0.41).
EDGE_PART = (50, 70, 165, 172)
EDGE_SHARE = 0.25
EDGE_STEP = 2  # a step is taken between places this many average-head pixels either side
EDGE_FLAT = 0.02  # a step smaller than this share of the picture's brightness range counts as none
EDGES_ACCEPT = 0.45
# With the further averages the second check does not accept, but it can
# refuse. Of 29 placements made with the average of contrast scans on scans
# with expert points, the one that was wrong (genu 25 mm off, agreement
# number 0.45) gave 0.30, one right placement gave 0.27, and the other 27
# gave 0.48 or more. A placement under this is refused, the right one with it.
EDGES_LEAST_MORE = 0.40
# A third check, possible only when the pixel size is known: how large the
# head that was laid down is, against the average head (which is larger than
# most real heads). On 715 matched pictures of adults from eight open
# collections the middle value was 0.89 and 98 in 100 lay between 0.78 and
# 0.99. Three placements known to be wrong lay at 0.38, 0.43 and 1.07. A
# head outside this range is a fault of the placement (or of the pixel size
# given), not anatomy: no adult head is a fifth larger or smaller than
# another. A small child's head can fall under the range.
HEAD_SIZE_RANGE = (0.75, 1.03)
SIZE_REASON = (
    "The head the program laid on the picture would be {size:.2f} times the size of its average head; "
    "an adult head lies between {low:.2f} and {high:.2f}. Either the placement is wrong or the pixel "
    "size given is not this picture's. No points are proposed."
)
ANCHOR_SIZE_NOTE = (
    "Laid on the two points you gave, the average head would be {size:.2f} times its own size; an adult head lies "
    "between {low:.2f} and {high:.2f}. Check the two points and the pixel size. If both are right, the corpus "
    "callosum itself is unusually short or long, and the other points may lie well off."
)
# Pixels whose two sizes differ by less than this share count as square.
SQUARE_WITHIN = 0.02
UNSQUARE_DEEPER = (0.0, 0.5, 1.0, 1.5, 2.0)  # how much deeper a gap line may end on such a picture, mm
EDGES_NOTE = (
    "The brightness of this picture differs from the average picture's, so the usual agreement number "
    "is low. The placement was accepted on a second check: the edges of the centre of the brain step "
    "from dark to bright the same way on the picture as on the average. Check each point."
)
# When the caller says the head stands upright (a picture cut from a scan
# file, whose header says which way is up), the picture is turned back by no
# more than this: a head bent forward or back in the scanner, not one lying
# on its side.
UPRIGHT_TURN_MOST_DEG = 50.0
# The program carries more than one average head (see load_templates). The
# first is tried first, and a later one replaces it only when it matches
# better by this much.
TEMPLATE_BETTER = 0.03
CENTRE_OVER_WHOLE = 0.05  # the centre search replaces a whole-head match only when it agrees this much better
TURN_CENTRE_TRIES = 2  # the centre search is also run on this many of the likeliest ways round
UPRIGHT_WITHIN_DEG = 45.0  # a head turned less than this has the bottom of the picture as its "down"
TURNED_NOTE = (
    "The head does not stand upright on this picture. The program turned the picture to find it and put "
    "the points back on the picture as it was given."
)
TIGHT_MARGIN = 0.08  # margin kept round the bright area when a large picture is cut down to it
WORK_LIMIT = 400 * 400  # most pixels in the working picture
RESIZE_WHEN = 1.15  # the working picture is rebuilt when the head's size on it is off by more than this


# ------------------------------------------------------------------ template


@dataclass(frozen=True)
class Template:
    width: int
    height: int
    mm_per_pixel: float
    values: Tuple[float, ...]
    # name -> (the landmark, a point inside the structure it borders, way), in
    # template pixels; way is +1 when the template gets brighter on leaving
    # the structure through the landmark and -1 when it gets darker.
    landmarks: Dict[str, Tuple[Tuple[float, float], Tuple[float, float], float]]
    source: str
    box: Tuple[int, int, int, int]
    # Points to compare at each stage: (x, y, brightness, slope) in template pixels.
    coarse: Tuple[Tuple[float, float, float, float], ...]
    middle: Tuple[Tuple[float, float, float, float], ...]
    centre: Tuple[Tuple[float, float, float, float], ...]
    # The coarse and middle points that lie in the centre of the brain
    # (CENTRE_BOX), for the search that looks for the centre by itself.
    centre_coarse: Tuple[Tuple[float, float, float, float], ...] = ()
    centre_middle: Tuple[Tuple[float, float, float, float], ...] = ()
    # What kind of picture this is the average of: "plain" (T1-weighted, no
    # contrast agent) or "contrast" (T1-weighted after a contrast agent).
    kind: str = "plain"
    # The strong edges in the centre of the head (EDGE_PART): (x, y, slope
    # across, slope down, strength), in template pixels. See _edge_agreement.
    edges: Tuple[Tuple[int, int, float, float, float], ...] = ()


def _read_pgm(data: bytes) -> Tuple[List[float], int, int]:
    """Read a binary 8-bit PGM (``P5``) picture."""
    fields: List[bytes] = []
    position = 0
    while len(fields) < 4:
        while position < len(data) and data[position : position + 1].isspace():
            position += 1
        if data[position : position + 1] == b"#":
            while position < len(data) and data[position : position + 1] != b"\n":
                position += 1
            continue
        start = position
        while position < len(data) and not data[position : position + 1].isspace():
            position += 1
        if start == position:
            raise ValueError("not a PGM picture")
        fields.append(data[start:position])
    if fields[0] != b"P5" or int(fields[3]) != 255:
        raise ValueError("not an 8-bit binary PGM picture")
    width, height = int(fields[1]), int(fields[2])
    body = data[position + 1 : position + 1 + width * height]
    if len(body) != width * height:
        raise ValueError("the PGM picture is cut short")
    return [float(value) for value in body], width, height


def _level_points(pyramid: _Pyramid, level: int, stride: int, box=None):
    values, slope, w, h = pyramid.levels[level]
    size = 2**level
    points = []
    for j in range(0, h, stride):
        y = (j + 0.5) * size - 0.5
        for i in range(0, w, stride):
            x = (i + 0.5) * size - 0.5
            if box is not None and not (box[0] <= x <= box[2] and box[1] <= y <= box[3]):
                continue
            k = j * w + i
            points.append((x, y, values[k], slope[k]))
    return tuple(points)


def build_template(values, width: int, height: int, points: dict) -> Template:
    """Make a :class:`Template` from a picture and its marked points."""
    values = [float(value) for value in values]
    pyramid = _Pyramid(values, width, height)
    box = head_box(values, width, height)
    if box is None:
        raise ValueError("no head was found on the template picture")
    landmarks = {}
    marked = dict(points.get("landmarks", {}))
    marked.update(points.get("guides", {}))
    for name, entry in marked.items():
        at = (float(entry["at"][0]), float(entry["at"][1]))
        inside = (float(entry["inside"][0]), float(entry["inside"][1]))
        length = math.hypot(at[0] - inside[0], at[1] - inside[1])
        if length <= 0:
            raise ValueError(f"template landmark {name}: 'at' and 'inside' are the same point")
        beyond = (at[0] + (at[0] - inside[0]) / length * 2.5, at[1] + (at[1] - inside[1]) / length * 2.5)
        within = _bilinear(values, width, height, inside[0], inside[1])
        outside = _bilinear(values, width, height, beyond[0], beyond[1])
        landmarks[name] = (at, inside, 1.0 if outside > within else -1.0)
    return Template(
        width=width,
        height=height,
        mm_per_pixel=float(points.get("mm_per_pixel", 1.0)),
        values=tuple(values),
        landmarks=landmarks,
        source=str(points.get("source", "")),
        box=box,
        coarse=_level_points(pyramid, 2, 1),
        middle=_level_points(pyramid, 1, 2),
        centre=_level_points(pyramid, 0, 2, CENTRE_BOX),
        centre_coarse=_level_points(pyramid, 2, 1, CENTRE_BOX),
        centre_middle=_level_points(pyramid, 1, 2, CENTRE_BOX),
        kind=str(points.get("kind", "plain")),
        edges=_template_edges(values, width, height),
    )


def _box_mean(values, width: int, height: int, radius: int) -> List[float]:
    """The mean over the square of side ``2 * radius + 1`` round every pixel, cut off at the picture's edge."""
    if radius <= 0:
        return list(values)
    across = width + 1
    table = [0.0] * (across * (height + 1))
    for y in range(height):
        run = 0.0
        base, above, row = (y + 1) * across, y * across, y * width
        for x in range(width):
            run += values[row + x]
            table[base + x + 1] = table[above + x + 1] + run
    out = [0.0] * (width * height)
    for y in range(height):
        y0, y1 = max(0, y - radius), min(height, y + radius + 1)
        top, bottom = y0 * across, y1 * across
        for x in range(width):
            x0, x1 = max(0, x - radius), min(width, x + radius + 1)
            total = table[bottom + x1] - table[top + x1] - table[bottom + x0] + table[top + x0]
            out[y * width + x] = total / ((y1 - y0) * (x1 - x0))
    return out


def _template_edges(values, width: int, height: int):
    """The strong edges in the centre of a template picture, for :func:`_edge_agreement`."""
    smooth = _box_mean(values, width, height, 1)
    step = EDGE_STEP
    slopes = {}
    for y in range(step, height - step):
        row = y * width
        for x in range(step, width - step):
            across = smooth[row + x + step] - smooth[row + x - step]
            down = smooth[row + step * width + x] - smooth[row - step * width + x]
            if across or down:
                slopes[(x, y)] = (across, down, math.hypot(across, down))
    if not slopes:
        return ()
    strengths = sorted(entry[2] for entry in slopes.values())
    least = strengths[int((1.0 - EDGE_SHARE) * (len(strengths) - 1))]
    left, top, right, bottom = EDGE_PART
    return tuple(
        (x, y, across, down, strength)
        for (x, y), (across, down, strength) in sorted(slopes.items())
        if strength >= least and left <= x < right and top <= y < bottom
    )


def _edge_agreement(template: Template, values, width: int, height: int, matrix) -> Optional[float]:
    """The second check of a placement: do the edges of the centre of the head step the same way on the picture?

    ``matrix`` takes a template place to the picture ``values``. Returns
    the share of the template's strong central edges (by strength) that step
    the same way on the picture less the share that step the other way,
    over the edges that fall on the picture; None when under half of them do.
    """
    m00, m01, bx, m10, m11, by = matrix
    size = math.sqrt(abs(m00 * m11 - m01 * m10))
    smooth = _box_mean(values, width, height, int(round(size)))

    def at(tx, ty):
        x = m00 * tx + m01 * ty + bx
        y = m10 * tx + m11 * ty + by
        if 0.0 <= x < width - 0.5 and 0.0 <= y < height - 0.5:
            return smooth[int(y + 0.5) * width + int(x + 0.5)]
        return None

    seen = []
    for ty in range(0, template.height, 3):
        for tx in range(0, template.width, 3):
            value = at(tx, ty)
            if value is not None:
                seen.append(value)
    if len(seen) < 50:
        return None
    seen.sort()
    flat = EDGE_FLAT * max(seen[int(0.95 * (len(seen) - 1))] - seen[int(0.05 * (len(seen) - 1))], 1e-6)
    step = EDGE_STEP
    same = other = inside = total = 0.0
    for tx, ty, across, down, strength in template.edges:
        total += strength
        right, left, below, above = at(tx + step, ty), at(tx - step, ty), at(tx, ty + step), at(tx, ty - step)
        if right is None or left is None or below is None or above is None:
            continue
        inside += strength
        seen_across, seen_down = right - left, below - above
        if math.hypot(seen_across, seen_down) < flat:
            continue
        if across * seen_across + down * seen_down > 0:
            same += strength
        else:
            other += strength
    if total <= 0 or inside < 0.5 * total:
        return None
    return (same - other) / inside


def _edges_pass(template: Template, edges: Optional[float]) -> bool:
    """Whether the second check accepts a placement (the first average only: the check was tried on no other)."""
    return template.kind == "plain" and edges is not None and edges >= EDGES_ACCEPT


def _edges_fail(template: Template, edges: Optional[float]) -> bool:
    """Whether the second check refuses a placement whatever its agreement number (the further averages only)."""
    return template.kind != "plain" and (edges is None or edges < EDGES_LEAST_MORE)


@lru_cache(maxsize=1)
def load_template() -> Template:
    """The first template that comes with the program: the average of healthy adults, no contrast agent."""
    folder = resources.files("isophoricbrain") / "data"
    values, width, height = _read_pgm((folder / TEMPLATE_PICTURE).read_bytes())
    points = json.loads((folder / TEMPLATE_POINTS).read_text(encoding="utf-8"))
    return build_template(values, width, height, points)


@lru_cache(maxsize=1)
def load_templates() -> Tuple[Template, ...]:
    """Every template that comes with the program, the first one first.

    The others (:data:`MORE_TEMPLATES`) are averages of other kinds of
    picture, learnt from open scans and brought into the frame of the first,
    so that the same landmarks apply to all of them.
    """
    folder = resources.files("isophoricbrain") / "data"
    out = [load_template()]
    for stem in MORE_TEMPLATES:
        values, width, height = _read_pgm((folder / (stem + ".pgm")).read_bytes())
        points = json.loads((folder / (stem + ".json")).read_text(encoding="utf-8"))
        out.append(build_template(values, width, height, points))
    return tuple(out)


# ------------------------------------------------------------------ matching


@dataclass(frozen=True)
class _Pose:
    """Where the template lies on the working picture.

    A template point ``(tx, ty)`` lands on ``centre + size * turn(angle) *
    (flip * stretch * (tx - mid_x), (ty - mid_y) / stretch)``.
    """

    cx: float
    cy: float
    log_size: float
    angle: float
    log_stretch: float
    flip: int
    mid_x: float
    mid_y: float

    def matrix(self) -> Tuple[float, float, float, float, float, float]:
        size = math.exp(self.log_size)
        stretch = math.exp(self.log_stretch)
        cos, sin = math.cos(self.angle), math.sin(self.angle)
        m00 = size * cos * stretch * self.flip
        m01 = -size * sin / stretch
        m10 = size * sin * stretch * self.flip
        m11 = size * cos / stretch
        bx = self.cx - m00 * self.mid_x - m01 * self.mid_y
        by = self.cy - m10 * self.mid_x - m11 * self.mid_y
        return m00, m01, bx, m10, m11, by

    def moved(self, index: int, amount: float) -> "_Pose":
        values = [self.cx, self.cy, self.log_size, self.angle, self.log_stretch]
        values[index] += amount
        return _Pose(*values, self.flip, self.mid_x, self.mid_y)


def _agreement(points, level, pose: _Pose) -> Tuple[float, float, float]:
    """How well the template points agree with the working picture.

    Returns ``(score, brightness_correlation, slope_correlation)``. The score
    is what the search maximises: mostly the correlation of the slope
    pictures, which holds whichever tissue is bright, plus the size of the
    brightness correlation, lowered when part of the template falls outside
    the picture.
    """
    values, slope, w, h, inverse = level
    m00, m01, bx, m10, m11, by = pose.matrix()
    a0, a1, a2 = m00 * inverse, m01 * inverse, (bx + 0.5) * inverse
    b0, b1, b2 = m10 * inverse, m11 * inverse, (by + 0.5) * inverse
    n = 0
    st = stt = sv = svv = stv = 0.0
    sg = sgg = ss = sss = sgs = 0.0
    for tx, ty, tv, tg in points:
        x = a0 * tx + a1 * ty + a2
        if x < 0.0 or x >= w:
            continue
        y = b0 * tx + b1 * ty + b2
        if y < 0.0 or y >= h:
            continue
        k = int(y) * w + int(x)
        v = values[k]
        s = slope[k]
        n += 1
        st += tv
        stt += tv * tv
        sv += v
        svv += v * v
        stv += tv * v
        sg += tg
        sgg += tg * tg
        ss += s
        sss += s * s
        sgs += tg * s
    total = len(points)
    if n < 0.5 * total:
        return -1.0, 0.0, 0.0
    var_t = n * stt - st * st
    var_v = n * svv - sv * sv
    var_g = n * sgg - sg * sg
    var_s = n * sss - ss * ss
    bright = (n * stv - st * sv) / math.sqrt(var_t * var_v) if var_t > 0 and var_v > 0 else 0.0
    edges = (n * sgs - sg * ss) / math.sqrt(var_g * var_s) if var_g > 0 and var_s > 0 else 0.0
    score = (0.6 * edges + 0.4 * bright) * math.sqrt(n / total)
    return score, bright, edges


def _climb(points, level, pose: _Pose, steps: Sequence[float], smallest: Sequence[float], budget: int):
    """Pattern search: try each setting a step up and down, keep what helps, then halve the steps."""
    steps = list(steps)
    best = _agreement(points, level, pose)[0]
    used = 1
    while used < budget:
        improved = False
        for index, step in enumerate(steps):
            if step <= 0.0:
                continue
            for amount in (step, -step):
                trial = pose.moved(index, amount)
                score = _agreement(points, level, trial)[0]
                used += 1
                if score > best:
                    best, pose, improved = score, trial, True
                    break
        if not improved:
            if all(step <= low for step, low in zip(steps, smallest)):
                break
            steps = [max(step * 0.5, low) if step > low else step for step, low in zip(steps, smallest)]
    return pose, best


def _patch(values, width: int, height: int, matrix, x: float, y: float, half: int) -> List[float]:
    """The picture under a square of template pixels centred on template point (x, y)."""
    m00, m01, bx, m10, m11, by = matrix
    out = []
    for dy in range(-half, half + 1):
        ty = y + dy
        for dx in range(-half, half + 1):
            tx = x + dx
            out.append(_bilinear(values, width, height, m00 * tx + m01 * ty + bx, m10 * tx + m11 * ty + by))
    return out


def _correlation(a: Sequence[float], b: Sequence[float]) -> float:
    n = len(a)
    sa = sum(a)
    sb = sum(b)
    saa = sum(value * value for value in a)
    sbb = sum(value * value for value in b)
    sab = sum(p * q for p, q in zip(a, b))
    var_a = n * saa - sa * sa
    var_b = n * sbb - sb * sb
    if var_a <= 0 or var_b <= 0:
        return 0.0
    return (n * sab - sa * sb) / math.sqrt(var_a * var_b)


def _settle(
    template: Template,
    working,
    matrix,
    at: Tuple[float, float],
    patch_half: int = PATCH_HALF,
    search_half: int = SEARCH_HALF,
    pull: float = 0.004,
    start: Tuple[float, float] = (0.0, 0.0),
):
    """Move one template point to where the picture round it agrees best.

    Returns ``(dx, dy, agreement)`` with the shift in template pixels. The
    search is ``search_half`` template pixels each way round ``start``, a
    shift already known, and compares a square of ``patch_half`` pixels each
    way; ``pull`` is how strongly a far shift is held back.
    """
    values, width, height = working
    reach = patch_half + search_half
    side = 2 * reach + 1
    window = _patch(values, width, height, matrix, at[0] + start[0], at[1] + start[1], reach)
    identity = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    wanted = _patch(template.values, template.width, template.height, identity, at[0], at[1], patch_half)
    size = 2 * patch_half + 1
    scores: Dict[Tuple[int, int], float] = {}
    best = None
    for dy in range(-search_half, search_half + 1):
        for dx in range(-search_half, search_half + 1):
            seen: List[float] = []
            for row in range(size):
                begin = (dy + search_half + row) * side + dx + search_half
                seen.extend(window[begin : begin + size])
            score = _correlation(wanted, seen)
            scores[(dx, dy)] = score
            # A small pull towards the place the whole match gave.
            weighed = score - pull * (dx * dx + dy * dy)
            if best is None or weighed > best[0]:
                best = (weighed, dx, dy, score)
    _, dx, dy, score = best
    fine_x, fine_y = float(dx), float(dy)
    if abs(dx) < search_half:
        left, right = scores[(dx - 1, dy)], scores[(dx + 1, dy)]
        bend = left - 2.0 * score + right
        if bend < 0:
            fine_x += max(-0.5, min(0.5, 0.5 * (left - right) / bend))
    if abs(dy) < search_half:
        up, down = scores[(dx, dy - 1)], scores[(dx, dy + 1)]
        bend = up - 2.0 * score + down
        if bend < 0:
            fine_y += max(-0.5, min(0.5, 0.5 * (up - down) / bend))
    return fine_x + start[0], fine_y + start[1], score


def _border(read, at, inside, way: float) -> Optional[float]:
    """Distance from ``inside`` to the border of its structure, on the line through ``at``.

    ``read(x, y)`` gives the picture's brightness under a template point.
    ``way`` is +1 when the picture should get brighter on leaving the
    structure and -1 when it should get darker.
    The picture is read along the line from ``inside`` outwards, three lines
    wide, to a few millimetres past where the template expects the border.
    The border is the first strong step in brightness of the expected kind,
    taken where the brightness is half-way between the level before the step
    and the level after it. Returns the distance in
    template pixels, or None when the picture shows no clear step there.
    """
    length = math.hypot(at[0] - inside[0], at[1] - inside[1])
    if length <= 0:
        return None
    ux, uy = (at[0] - inside[0]) / length, (at[1] - inside[1]) / length
    last = length + BORDER_REACH
    count = int(last / BORDER_STEP) + 1
    profile = []
    for index in range(count):
        s = index * BORDER_STEP
        x, y = inside[0] + ux * s, inside[1] + uy * s
        profile.append(
            (read(x, y) * 2.0 + read(x - uy, y + ux) + read(x + uy, y - ux)) * 0.25
        )
    for _ in range(2):
        profile = [profile[0]] + [
            (profile[i - 1] + 2.0 * profile[i] + profile[i + 1]) * 0.25 for i in range(1, count - 1)
        ] + [profile[-1]]

    # Steps of the expected kind: places where the slope is at a local peak.
    slopes = [0.0] + [way * (profile[i + 1] - profile[i - 1]) for i in range(1, count - 1)] + [0.0]
    first = max(1, int(math.ceil((length - BORDER_REACH) / BORDER_STEP)))
    peaks = [
        index
        for index in range(first, count - 1)
        if slopes[index] > 0 and slopes[index] >= slopes[index - 1] and slopes[index] > slopes[index + 1]
    ]
    if not peaks:
        return None
    strongest = max(slopes[index] for index in peaks)
    # Leaving the structure, its border is the first step that is strong enough.
    best_index = next(index for index in peaks if slopes[index] >= BORDER_SHARE * strongest)
    peak = slopes[best_index]
    low = best_index
    while low > 1 and way * (profile[low] - profile[low - 1]) > 0.3 * peak * 0.5:
        low -= 1
    high = best_index
    while high < count - 2 and way * (profile[high + 1] - profile[high]) > 0.3 * peak * 0.5:
        high += 1
    if abs(profile[high] - profile[low]) < BORDER_MIN_STEP:
        return None
    half = (profile[low] + profile[high]) / 2.0
    for index in range(low, high):
        a, b = profile[index], profile[index + 1]
        if (a - half) * (b - half) <= 0 and a != b:
            return (index + (half - a) / (b - a)) * BORDER_STEP
    return None


# -------------------------------------------------------------------- result


@dataclass(frozen=True)
class FoundPoint:
    name: str
    x: float
    y: float
    agreement: float
    # True when the border of the structure was found on the picture itself;
    # False when the point is only where the template puts it.
    on_border: bool
    certain: bool
    # True for a point found by following the brainstem down the picture
    # (see :mod:`isophoricbrain.skullbase`) and not by the template.
    traced: bool = False
    # True for a tonsil put well below the place that looks like one (see :mod:`isophoricbrain.unlike`).
    lower: bool = False


@dataclass(frozen=True)
class FoundLine:
    """A proposed gap line: it crosses the fluid space named by ``measurement``."""

    measurement: str
    a: Tuple[float, float]
    b: Tuple[float, float]
    width_px: float  # the gap as the program measures it on this line


@dataclass(frozen=True)
class FindResult:
    ok: bool
    reason: str = ""
    match: float = 0.0
    points: Tuple[FoundPoint, ...] = ()
    lines: Tuple[FoundLine, ...] = ()
    # (measurement key, why no line is proposed for it)
    lines_missing: Tuple[Tuple[str, str], ...] = ()
    not_covered: Tuple[str, ...] = ()
    facing: str = ""
    turned_deg: float = 0.0
    head_box: Optional[Tuple[int, int, int, int]] = None
    notes: Tuple[str, ...] = field(default_factory=tuple)
    anchored: Tuple[str, ...] = ()  # the hand-placed points the template was laid on, if any
    template: str = ""  # the kind of average the picture was matched to (see Template.kind)
    # Where the average head lies on the picture: (a, b, c, d, e, f), with a
    # place (tx, ty) of the template, in its millimetres, at x = a*tx + b*ty
    # + c, y = d*tx + e*ty + f on the picture. None when nothing was found.
    frame: Optional[Tuple[float, float, float, float, float, float]] = None
    # The second check of the placement (see EDGES_ACCEPT): 1 when every
    # strong edge in the centre of the average head steps the same way on
    # the picture, 0 at chance. None when it was not taken.
    edges: Optional[float] = None

    def scale(self) -> Optional[float]:
        """Picture pixels to one millimetre of the average head, as the fit has it; None when nothing was found.

        With the pixel size known, ``scale() * pixel size`` says how large
        this head is against the average (1.0: the same size).
        """
        if self.frame is None:
            return None
        a, b, _, d, e, _ = self.frame
        return math.sqrt(abs(a * e - b * d))

    def landmarks(self) -> Dict[str, List[float]]:
        return {point.name: [point.x, point.y] for point in self.points}

    def inferior_direction(self) -> Optional[List[float]]:
        """Which way is down for the head, as ``[dx, dy]`` on the picture; None while the head stands about upright.

        "Below the line" (the cerebellar tonsils below the foramen magnum,
        say) means toward the feet, which is the bottom of the picture only
        when the head stands upright on it.
        """
        if not self.ok or abs(self.turned_deg) <= UPRIGHT_WITHIN_DEG:
            return None
        angle = math.radians(self.turned_deg) * (1.0 if self.facing == "left" else -1.0)
        return [round(-math.sin(angle), 4), round(math.cos(angle), 4)]

    def placement(self) -> Optional[Dict[str, object]]:
        """How the points came to be placed, for a landmarks document (its ``placement`` entry).

        It says which average the picture matched, on which the exactness of
        the points depends, and how the placement did in its checks (see
        :mod:`isophoricbrain.margins`). None when no points were placed.
        """
        if not self.ok:
            return None
        scale = self.scale()
        return {
            "average": self.template,
            "match": round(self.match, 3),
            "edge_agreement": round(self.edges, 3) if self.edges is not None else None,
            "weak": WEAK_NOTE in self.notes,
            "on_edges_alone": EDGES_NOTE in self.notes,
            "from_two_points": bool(self.anchored),
            "pixels_per_mm": round(scale, 5) if scale is not None else None,
            "uncertain": [point.name for point in self.points if not point.certain],
            "no_border": [point.name for point in self.points if not point.on_border],
            "reaches_lower": [point.name for point in self.points if point.lower],
        }

    def as_dict(self) -> Dict[str, object]:
        return {
            "ok": self.ok,
            "reason": self.reason,
            "match": round(self.match, 3),
            "landmarks": {
                point.name: [round(point.x, 2), round(point.y, 2)] for point in self.points
            },
            "agreement": {point.name: round(point.agreement, 3) for point in self.points},
            "uncertain": [point.name for point in self.points if not point.certain],
            "no_border": [point.name for point in self.points if not point.on_border],
            "traced": [point.name for point in self.points if point.traced],
            "lines": [
                {
                    "kind": "gap",
                    "measurement": line.measurement,
                    "from": [round(line.a[0], 2), round(line.a[1], 2)],
                    "to": [round(line.b[0], 2), round(line.b[1], 2)],
                    "width_px": round(line.width_px, 2),
                }
                for line in self.lines
            ],
            "lines_not_proposed": [key for key, _ in self.lines_missing],
            "lines_not_proposed_reason": "; ".join(
                f"{titles.measurement_title(key)}: {reason}" for key, reason in self.lines_missing
            ),
            "rulers_not_proposed_reason": RULERS_NOT_PROPOSED_REASON,
            "not_covered": list(self.not_covered),
            "not_covered_reason": NOT_COVERED_REASON if self.not_covered else "",
            "facing": self.facing,
            "turned_deg": round(self.turned_deg, 1),
            "inferior_direction": self.inferior_direction(),
            "head_box": list(self.head_box) if self.head_box else None,
            "frame": [round(value, 5) for value in self.frame] if self.frame else None,
            "edge_agreement": round(self.edges, 3) if self.edges is not None else None,
            "template": self.template,
            "placement": self.placement(),
            "anchored": list(self.anchored),
            "notes": list(self.notes),
        }


def _all_landmark_names() -> List[str]:
    from . import measure

    names: List[str] = []
    for definition in measure.MEASUREMENTS:
        for slot in definition.landmarks:
            for name in slot:
                if name not in names:
                    names.append(name)
    return names


def _frame(matrix, crop, crop_size, work_size):
    """The numbers of :attr:`FindResult.frame` from the template's place on the working picture."""
    m00, m01, bx, m10, m11, by = matrix
    sx, sy = crop_size[0] / work_size[0], crop_size[1] / work_size[1]
    return (
        m00 * sx,
        m01 * sx,
        (bx + 0.5) * sx - 0.5 + crop[0],
        m10 * sy,
        m11 * sy,
        (by + 0.5) * sy - 0.5 + crop[1],
    )


def _place(
    template: Template, full, crop, work, matrix, size, skip=(), by_area: bool = False, picture=None
):
    """Place every template landmark once the template lies on the picture.

    Returns ``(points, lines, missing lines, notes)``. ``picture`` is the
    whole picture as it was given, ``(values, width, height)``; the proposed
    gap lines are tried on it.

    ``full`` is the cropped picture at its own size and ``work`` the same
    picture at the template's scale, each as ``(values, width, height)``;
    ``matrix`` takes template pixels to ``work`` pixels; ``crop`` is the box
    the two were cut from; ``size`` is the whole picture's width and height.
    Landmarks named in ``skip`` are left out.

    With ``by_area`` each group of neighbouring landmarks (:data:`AREAS`) is
    first moved as one block, over a wider search, before its landmarks are
    settled one by one. That is for a template laid on two points only, which
    can leave the brainstem or the pituitary gland several millimetres off.
    """
    area_shift: Dict[str, Tuple[float, float]] = {}
    if by_area:
        for members in AREAS:
            names = [name for name in members if name in template.landmarks]
            if not names:
                continue
            middle = (
                sum(template.landmarks[name][1][0] for name in names) / len(names),
                sum(template.landmarks[name][1][1] for name in names) / len(names),
            )
            dx, dy, _ = _settle(template, work, matrix, middle, AREA_PATCH_HALF, AREA_SEARCH_HALF, AREA_PULL)
            for name in names:
                area_shift[name] = (dx, dy)
    values, crop_w, crop_h = full
    to_picture_x = crop_w / work[1]
    to_picture_y = crop_h / work[2]
    m00, m01, bx, m10, m11, by = matrix

    def crop_point(tx: float, ty: float) -> Tuple[float, float]:
        wx = m00 * tx + m01 * ty + bx
        wy = m10 * tx + m11 * ty + by
        return (wx + 0.5) * to_picture_x - 0.5, (wy + 0.5) * to_picture_y - 0.5

    def read(tx: float, ty: float) -> float:
        # The picture at full size under a template point.
        return _bilinear(values, crop_w, crop_h, *crop_point(tx, ty))

    def to_picture(tx: float, ty: float) -> Tuple[float, float]:
        x, y = crop_point(tx, ty)
        return x + crop[0], y + crop[1]

    def read_or_outside(tx: float, ty: float) -> float:
        x, y = crop_point(tx, ty)
        if -0.5 <= x <= crop_w - 0.5 and -0.5 <= y <= crop_h - 0.5:
            return _bilinear(values, crop_w, crop_h, x, y)
        return -1.0

    points: List[FoundPoint] = []
    on_template: Dict[str, Tuple[Tuple[float, float], bool]] = {}
    settled: Dict[Tuple[float, float], Tuple[float, float, float]] = {}
    for name in _all_landmark_names() + [name for name in GUIDES if name in template.landmarks]:
        if name not in template.landmarks or name in skip:
            continue
        at, inside, way = template.landmarks[name]
        if name in GUIDES and GUIDES[name] in area_shift:
            area_shift[name] = area_shift[GUIDES[name]]
        if inside not in settled:
            if name in area_shift:
                settled[inside] = _settle(
                    template, work, matrix, inside, search_half=AREA_POINT_SEARCH_HALF, start=area_shift[name]
                )
            else:
                settled[inside] = _settle(template, work, matrix, inside)
        dx, dy, agreement = settled[inside]
        moved_inside = (inside[0] + dx, inside[1] + dy)
        moved_at = (at[0] + dx, at[1] + dy)
        distance = _border(read, moved_at, moved_inside, way)
        on_border = distance is not None
        if on_border:
            length = math.hypot(at[0] - inside[0], at[1] - inside[1])
            moved_at = (
                moved_inside[0] + (at[0] - inside[0]) / length * distance,
                moved_inside[1] + (at[1] - inside[1]) / length * distance,
            )
        x, y = to_picture(*moved_at)
        if not (-0.5 <= x <= size[0] - 0.5 and -0.5 <= y <= size[1] - 0.5):
            continue
        certain = on_border and agreement >= MIN_POINT_MATCH
        on_template[name] = (moved_at, on_border)
        if name in GUIDES:
            continue
        points.append(FoundPoint(name, x, y, agreement, on_border, certain))

    lines: List[FoundLine] = []
    missing: List[Tuple[str, str]] = []
    notes: List[str] = []
    per_mm = math.hypot(*(a - b for a, b in zip(to_picture(1.0, 0.0), to_picture(0.0, 0.0))))
    traced = None
    if "pons_anterior_far" in on_template:
        top = on_template.get("pons_superior")
        traced = skullbase.trace(
            read_or_outside, on_template["pons_anterior_far"][0], top[0][1] if top else None
        )
        have = {point.name for point in points} | set(skip)
        for name in _all_landmark_names():
            if name in traced.points and name not in have:
                tx, ty, certain = traced.points[name]
                x, y = to_picture(tx, ty)
                if -0.5 <= x <= size[0] - 0.5 and -0.5 <= y <= size[1] - 0.5:
                    points.append(
                        FoundPoint(name, x, y, 0.0, certain, certain, traced=True, lower=name in traced.lower)
                    )
        if any(point.traced for point in points):
            notes.append(TRACE_NOTE)
        notes.extend("Skull base: " + note + "." for note in traced.notes)

    def propose(key: str, near, far) -> None:
        """A gap line from inside the tissue at ``near`` to inside the tissue at ``far``."""
        if picture is None:
            return
        a, b = to_picture(*near), to_picture(*far)
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length < 1.0:
            missing.append((key, "the two sides of the fluid space were found in the same place"))
            return
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        reason = ""
        for start_inside in GAP_START_INSIDE:
            start = (a[0] - ux * start_inside * per_mm, a[1] - uy * start_inside * per_mm)
            for inside in GAP_END_INSIDE[key]:
                end = (b[0] + ux * inside * per_mm, b[1] + uy * inside * per_mm)
                inside_picture = all(
                    0 <= p[0] <= picture[1] - 1 and 0 <= p[1] <= picture[2] - 1 for p in (start, end)
                )
                if not inside_picture:
                    reason = reason or "the line would run off the picture"
                    continue
                result = profile.gap_between_points(picture[0], picture[1], picture[2], start, end)
                # The gap must be the space between the two borders that were
                # found, not some other dark stretch on the line.
                if result.ok and 0.6 * length <= result.width_px <= 1.5 * length + per_mm:
                    lines.append(FoundLine(key, start, end, result.width_px))
                    return
                reason = result.reason if not result.ok else (
                    "the gap measured on the line does not agree with the two borders that were found"
                )
        missing.append((key, "lines were tried across it and the gap could not be measured (" + reason + ")"))

    chiasm = on_template.get("optic_chiasm_inferior")
    gland = on_template.get("pituitary_top")
    if chiasm and gland and chiasm[1] and gland[1]:
        propose("suprasellar_cistern_mm", gland[0], chiasm[0])
    else:
        missing.append(
            (
                "suprasellar_cistern_mm",
                "the lower border of the optic chiasm or the top of the pituitary gland was not found "
                "clearly on the picture",
            )
        )
    if traced is not None and traced.pons_mid and traced.clivus_at_pons:
        propose("prepontine_cistern_mm", traced.pons_mid, traced.clivus_at_pons)
    else:
        missing.append(
            ("prepontine_cistern_mm", "the clivus was not found in front of the middle of the pons")
        )
    return points, lines, missing, notes


def _anchor_points(anchors, template: Template):
    """The two hand-placed points as ``((template point, picture point), ...)``."""
    pairs = []
    for name in ANCHORS:
        try:
            x, y = (float(value) for value in anchors[name])
        except (KeyError, TypeError, ValueError):
            raise ValueError(
                "anchors must give both " + " and ".join(ANCHORS) + " as [x, y] in picture pixels"
            ) from None
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError("anchors must be finite numbers")
        pairs.append((template.landmarks[name][0], (x, y)))
    return pairs


def _find_anchored(values, width: int, height: int, region, template: Template, anchors, not_covered) -> FindResult:
    """Lay the template on the two hand-placed points and place the other landmarks."""
    (t1, p1), (t2, p2) = _anchor_points(anchors, template)
    template_span = math.hypot(t2[0] - t1[0], t2[1] - t1[1])
    picture_span = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    if picture_span < 12:
        raise ValueError("the two placed points are too close together to work from")
    size0 = picture_span / template_span  # picture pixels per template pixel

    # The head is taken to be upright, which settles which way the face looks.
    turn = {}
    for flip in (1, -1):
        turn[flip] = math.atan2(p2[1] - p1[1], p2[0] - p1[0]) - math.atan2(t2[1] - t1[1], flip * (t2[0] - t1[0]))
    flip = max((1, -1), key=lambda side: math.cos(turn[side]))
    angle = math.atan2(math.sin(turn[flip]), math.cos(turn[flip]))

    def on_picture(tx: float, ty: float) -> Tuple[float, float]:
        dx, dy = flip * (tx - t1[0]), ty - t1[1]
        return (
            p1[0] + size0 * (math.cos(angle) * dx - math.sin(angle) * dy),
            p1[1] + size0 * (math.sin(angle) * dx + math.cos(angle) * dy),
        )

    # Work on the part of the picture that the template covers, and on down to
    # the lower edge: the template ends at the foramen magnum, and the neck
    # below it is followed on the picture itself.
    corners = [on_picture(x, y) for x in (0, template.width) for y in (0, template.height)]
    limit = _check_region(region, width, height) if region is not None else (0, 0, width, height)
    crop = (
        max(limit[0], int(min(c[0] for c in corners))),
        max(limit[1], int(min(c[1] for c in corners))),
        min(limit[2], int(math.ceil(max(c[0] for c in corners)))),
        limit[3],
    )
    picture = (values, width, height)
    if crop[2] - crop[0] < 16 or crop[3] - crop[1] < 16:
        raise ValueError("the two placed points do not lie on a head inside the picture")
    values, crop_w, crop_h = _crop(values, width, crop)
    values = _stretch(values)
    factor = max(1, int(size0 / 1.25))
    if factor > 1:
        reduced, red_w, red_h = _reduce(values, crop_w, crop_h, factor)
    else:
        reduced, red_w, red_h = values, crop_w, crop_h
    work_w = max(8, int(round(crop_w / size0)))
    work_h = max(8, int(round(crop_h / size0)))
    working = _resample(reduced, red_w, red_h, work_w, work_h)

    def on_work(point) -> Tuple[float, float]:
        return (
            (point[0] - crop[0] + 0.5) * work_w / crop_w - 0.5,
            (point[1] - crop[1] + 0.5) * work_h / crop_h - 0.5,
        )

    mid_x, mid_y = template.width / 2.0, template.height / 2.0
    centre = on_work(on_picture(mid_x, mid_y))
    pose = _Pose(centre[0], centre[1], math.log(size0 * work_w / crop_w), angle, 0.0, flip, mid_x, mid_y)
    pyramid = _Pyramid(working, work_w, work_h)
    level = (*pyramid.levels[0][:4], 1.0)
    match = max(_agreement(template.centre, level, pose)[0], 0.0)

    points, lines, missing, notes = _place(
        template,
        (values, crop_w, crop_h),
        crop,
        (working, work_w, work_h),
        pose.matrix(),
        (width, height),
        skip=ANCHORS,
        by_area=True,
        picture=picture,
    )
    placed = {point.name for point in points} | set(ANCHORS)
    return FindResult(
        ok=True,
        match=match,
        points=tuple(points),
        lines=tuple(lines),
        lines_missing=tuple(missing),
        not_covered=tuple(name for name in _all_landmark_names() if name not in placed),
        facing="left" if flip > 0 else "right",
        turned_deg=math.degrees(angle) * flip,
        head_box=crop,
        notes=(ANCHOR_NOTE, CHECK_NOTE, *notes),
        anchored=ANCHORS,
        frame=_frame(pose.matrix(), crop, (crop_w, crop_h), (work_w, work_h)),
    )


def _check_region(region, width: int, height: int) -> Tuple[int, int, int, int]:
    try:
        x0, y0, x1, y1 = (float(value) for value in region)
    except (TypeError, ValueError):
        raise ValueError("region must be four numbers: x0, y0, x1, y1") from None
    if not all(math.isfinite(value) for value in (x0, y0, x1, y1)):
        raise ValueError("region must be four numbers: x0, y0, x1, y1")
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    box = (max(0, int(x0)), max(0, int(y0)), min(width, int(math.ceil(x1))), min(height, int(math.ceil(y1))))
    if box[2] - box[0] < 16 or box[3] - box[1] < 16:
        raise ValueError("the region is too small")
    return box


def _working(values, crop_w: int, crop_h: int, size0: float):
    """The picture brought to about the template's size, with its pyramid levels; None when it would be too large."""
    factor = max(1, int(size0 / 1.25))
    if factor > 1:
        reduced, red_w, red_h = _reduce(values, crop_w, crop_h, factor)
    else:
        reduced, red_w, red_h = values, crop_w, crop_h
    work_w = max(8, int(round(crop_w / size0)))
    work_h = max(8, int(round(crop_h / size0)))
    if work_w * work_h > WORK_LIMIT:
        return None
    working = _resample(reduced, red_w, red_h, work_w, work_h)
    pyramid = _Pyramid(working, work_w, work_h)
    levels = [(lv[0], lv[1], lv[2], lv[3], 1.0 / (2**index)) for index, lv in enumerate(pyramid.levels)]
    return working, work_w, work_h, levels


def _starts(template: Template, level, work_box):
    """Where the search begins: the template laid in the box round the bright area, either way round, at five sizes and three leans; best first."""
    mid_x = template.width / 2.0
    mid_y = template.height / 2.0
    template_mid_x = (template.box[0] + template.box[2]) / 2.0
    starts = []
    for flip in (1, -1):
        for scale in (0.8, 0.9, 1.0, 1.12, 1.25):
            for angle in (-0.22, 0.0, 0.22):
                cx = (work_box[0] + work_box[2]) / 2.0 + flip * scale * (mid_x - template_mid_x)
                cy = work_box[1] + scale * (mid_y - template.box[1])
                pose = _Pose(cx, cy, math.log(scale), angle, 0.0, flip, mid_x, mid_y)
                starts.append((_agreement(template.coarse, level, pose)[0], len(starts), pose))
    starts.sort(reverse=True)
    return starts


def _find_upright(values, width: int, height: int, region, template: Template, not_covered) -> FindResult:
    """Match the template to a head that stands roughly upright on the picture (within about 25 degrees)."""
    whole = (0, 0, width, height)
    crop = _check_region(region, width, height) if region is not None else whole
    picture = (values, width, height)
    if crop != whole:
        values, crop_w, crop_h = _crop(values, width, crop)
    else:
        crop_w, crop_h = width, height
    values = _stretch(values)

    found_box = head_box(values, crop_w, crop_h)
    box = found_box or (0, 0, crop_w, crop_h)
    if region is not None and found_box is not None:
        # A drawn box is trusted when the bright area inside it is much smaller.
        if (found_box[2] - found_box[0]) < 0.5 * crop_w and (found_box[3] - found_box[1]) < 0.5 * crop_h:
            box = (0, 0, crop_w, crop_h)

    # Bring the picture to about the size of the template: first whole steps, then exactly.
    template_span = template.box[2] - template.box[0]
    size0 = max((box[2] - box[0]) / template_span, 1e-6)  # picture pixels per template pixel
    made = _working(values, crop_w, crop_h, size0)
    if made is None and region is None and found_box is not None:
        # Too large to work on at the template's sharpness (a head that fills
        # little of the picture): keep the bright area and a margin round it,
        # as a drawn box would.
        margin = int(TIGHT_MARGIN * max(found_box[2] - found_box[0], found_box[3] - found_box[1])) + 1
        tight = (
            max(0, found_box[0] - margin),
            max(0, found_box[1] - margin),
            min(crop_w, found_box[2] + margin),
            min(crop_h, found_box[3] + margin),
        )
        values, crop_w, crop_h = _crop(values, crop_w, tight)
        crop = tight
        box = (box[0] - tight[0], box[1] - tight[1], box[2] - tight[0], box[3] - tight[1])
        made = _working(values, crop_w, crop_h, size0)
    if made is None:
        # Still too large: work on it less sharp rather than refuse it.
        size0 = math.sqrt(crop_w * crop_h / WORK_LIMIT) * 1.01
        made = _working(values, crop_w, crop_h, size0)
    if made is None:
        return FindResult(False, NO_MATCH_REASON, not_covered=not_covered)
    working, work_w, work_h, levels = made
    to_picture_x = crop_w / work_w
    to_picture_y = crop_h / work_h
    mid_x = template.width / 2.0
    mid_y = template.height / 2.0

    work_box = (box[0] / to_picture_x, box[1] / to_picture_y, box[2] / to_picture_x, box[3] / to_picture_y)
    starts = _starts(template, levels[2], work_box)
    climbed = []
    for _, _, pose in starts[:4]:
        pose, _ = _climb(
            template.coarse, levels[2], pose, (8.0, 8.0, 0.08, 0.10, 0.0), (1.0, 1.0, 0.01, 0.0125, 0.0), 70
        )
        # Judged one level sharper than it was climbed on: a template shrunk
        # onto any bright patch can score well on the blurred level only.
        climbed.append((_agreement(template.middle, levels[1], pose)[0], -len(climbed), pose))
    # The best few are each settled one level sharper, from wider first steps,
    # and the best of those goes on: the blurred level alone can leave the
    # right placement a few degrees or a few per cent off, or rank it second.
    climbed.sort(reverse=True)
    settled = []
    for _, order, start in climbed[:SETTLE_BEST]:
        after, score = _climb(
            template.middle, levels[1], start, (6.0, 6.0, 0.06, 0.08, 0.03), (0.5, 0.5, 0.005, 0.005, 0.0075), 120
        )
        settled.append((score, order, after))
    _, _, pose = max(settled, key=lambda entry: (entry[0], entry[1]))
    pose, match = _climb(
        template.centre, levels[0], pose, (4.0, 4.0, 0.03, 0.04, 0.02), (0.25, 0.25, 0.0025, 0.004, 0.005), 130
    )
    size = math.exp(pose.log_size)
    if not (1.0 / RESIZE_WHEN <= size <= RESIZE_WHEN):
        # The head is not the size the working picture was made for (a bright
        # area much wider than the head, a neck and chest in view). Make the
        # working picture again at the size found and settle once more, so
        # that the points are placed on a picture as sharp as the template.
        made = _working(values, crop_w, crop_h, size0 * size)
        if made is None:
            # The whole picture at that sharpness is too large. Keep only the
            # part the template now covers, with a margin round it.
            m00, m01, bx, m10, m11, by = pose.matrix()
            xs, ys = [], []
            for tx, ty in ((0, 0), (template.width, 0), (0, template.height), (template.width, template.height)):
                xs.append((m00 * tx + m01 * ty + bx) * to_picture_x)
                ys.append((m10 * tx + m11 * ty + by) * to_picture_y)
            margin = TIGHT_MARGIN * max(max(xs) - min(xs), max(ys) - min(ys)) + 1
            window = (
                max(0, int(min(xs) - margin)),
                max(0, int(min(ys) - margin)),
                min(crop_w, int(max(xs) + margin) + 1),
                min(crop_h, int(max(ys) + margin) + 1),
            )
            if window[2] - window[0] >= 8 and window[3] - window[1] >= 8:
                cut, cut_w, cut_h = _crop(values, crop_w, window)
                made = _working(cut, cut_w, cut_h, size0 * size)
                if made is not None:
                    values, crop_w, crop_h = cut, cut_w, cut_h
                    crop = (crop[0] + window[0], crop[1] + window[1], crop[0] + window[2], crop[1] + window[3])
                    box = (box[0] - window[0], box[1] - window[1], box[2] - window[0], box[3] - window[1])
                    pose = _Pose(
                        pose.cx - window[0] / to_picture_x,
                        pose.cy - window[1] / to_picture_y,
                        pose.log_size,
                        pose.angle,
                        pose.log_stretch,
                        pose.flip,
                        mid_x,
                        mid_y,
                    )
        if made is not None:
            working, work_w, work_h, levels = made
            new_x, new_y = crop_w / work_w, crop_h / work_h
            pose = _Pose(
                pose.cx * to_picture_x / new_x,
                pose.cy * to_picture_y / new_y,
                math.log(size * to_picture_x / new_x),
                pose.angle,
                pose.log_stretch,
                pose.flip,
                mid_x,
                mid_y,
            )
            to_picture_x, to_picture_y = new_x, new_y
            pose, _ = _climb(
                template.middle, levels[1], pose, (3.0, 3.0, 0.03, 0.04, 0.03), (0.5, 0.5, 0.005, 0.005, 0.0075), 90
            )
            pose, match = _climb(
                template.centre, levels[0], pose, (4.0, 4.0, 0.03, 0.04, 0.02), (0.25, 0.25, 0.0025, 0.004, 0.005), 130
            )
    whole_match = _agreement(template.middle, levels[1], pose)[0]
    match = min(match, whole_match + 0.15) if whole_match >= 0 else -1.0

    edges = _edge_agreement(template, working, work_w, work_h, pose.matrix()) if whole_match >= 0 else None
    by_edges = match < MIN_MATCH and _edges_pass(template, edges)
    if (match < MIN_MATCH and not by_edges) or _edges_fail(template, edges):
        return FindResult(
            False,
            NO_MATCH_REASON,
            match=max(match, 0.0),
            not_covered=not_covered,
            head_box=_box_out(box, crop),
            edges=edges,
        )
    match = max(match, 0.0)

    points, lines, missing, more_notes = _place(
        template,
        (values, crop_w, crop_h),
        crop,
        (working, work_w, work_h),
        pose.matrix(),
        (width, height),
        picture=picture,
    )

    notes = [CHECK_NOTE]
    if by_edges:
        notes.append(EDGES_NOTE)
    elif match < WEAK_MATCH and not _edges_pass(template, edges):
        notes.append(WEAK_NOTE)
    notes.extend(more_notes)
    placed = {point.name for point in points}
    return FindResult(
        ok=True,
        match=match,
        points=tuple(points),
        lines=tuple(lines),
        lines_missing=tuple(missing),
        not_covered=tuple(name for name in _all_landmark_names() if name not in placed),
        facing="left" if pose.flip > 0 else "right",
        turned_deg=((math.degrees(pose.angle) * pose.flip + 180.0) % 360.0) - 180.0,
        head_box=_box_out(box, crop),
        notes=tuple(notes),
        frame=_frame(pose.matrix(), crop, (crop_w, crop_h), (work_w, work_h)),
        edges=edges,
    )


def _centre_scan(template: Template, level, work_w: int, work_h: int, head):
    """Lay the centre of the template over the blurred working picture; the best few places, apart from one another.

    ``head`` is the box round the bright area, in working pixels. The centre
    of the brain lies in the middle part of it (CENTRE_WITHIN), whether or
    not the neck is in view or the top of the head is cut off, so only places
    there are tried.
    """
    box = CENTRE_BOX
    mid_x = (box[0] + box[2]) / 2.0
    mid_y = (box[1] + box[3]) / 2.0
    thin = template.centre_coarse[::2]
    head_w, head_h = head[2] - head[0], head[3] - head[1]
    found = []
    for flip in (1, -1):
        for scale in CENTRE_SCALES:
            reach = 0.5 * scale * (box[2] - box[0])
            x_from = max(reach * 0.8, head[0] + CENTRE_WITHIN[0] * head_w)
            x_to = min(work_w - reach * 0.8, head[0] + CENTRE_WITHIN[2] * head_w)
            y_from = max(reach * 0.6, head[1] + CENTRE_WITHIN[1] * head_h)
            y_to = min(work_h - reach * 0.6, head[1] + CENTRE_WITHIN[3] * head_h)
            for angle in CENTRE_LEANS:
                cy = y_from
                while cy <= y_to:
                    cx = x_from
                    while cx <= x_to:
                        pose = _Pose(cx, cy, math.log(scale), angle, 0.0, flip, mid_x, mid_y)
                        found.append((_agreement(thin, level, pose)[0], len(found), pose))
                        cx += CENTRE_STEP
                    cy += CENTRE_STEP
    found.sort(reverse=True)
    chosen = []
    for entry in found:
        pose = entry[2]
        if all(
            abs(pose.cx - other[2].cx) > 12 or abs(pose.cy - other[2].cy) > 12 or pose.flip != other[2].flip
            for other in chosen
        ):
            chosen.append(entry)
            if len(chosen) >= CENTRE_BEST:
                break
    return chosen


def _centre_settle(template: Template, source, crop_w: int, crop_h: int, size0: float, box):
    """Scan for the centre of the template on ``source`` and settle the best place: ``(pose, match, size0, work_w, work_h)`` or None.

    ``box`` is the box round the bright area, in pixels of ``source``.
    """
    made = _working(source, crop_w, crop_h, size0)
    if made is None:
        # Too large to work on at the template's sharpness: work on it less sharp.
        size0 = math.sqrt(crop_w * crop_h / WORK_LIMIT) * 1.01
        made = _working(source, crop_w, crop_h, size0)
    if made is None:
        return None
    _, work_w, work_h, levels = made
    settled = []
    head = (box[0] * work_w / crop_w, box[1] * work_h / crop_h, box[2] * work_w / crop_w, box[3] * work_h / crop_h)
    for _, order, pose in _centre_scan(template, levels[2], work_w, work_h, head):
        pose, _ = _climb(
            template.centre_coarse, levels[2], pose, (6.0, 6.0, 0.08, 0.10, 0.0), (1.0, 1.0, 0.01, 0.0125, 0.0), 70
        )
        pose, score = _climb(
            template.centre_middle, levels[1], pose, (4.0, 4.0, 0.05, 0.06, 0.03), (0.5, 0.5, 0.005, 0.005, 0.0075), 100
        )
        settled.append((score, -order, pose))
    if not settled:
        return None
    _, _, pose = max(settled, key=lambda entry: (entry[0], entry[1]))
    pose, match = _climb(
        template.centre, levels[0], pose, (3.0, 3.0, 0.03, 0.04, 0.02), (0.25, 0.25, 0.0025, 0.004, 0.005), 130
    )
    size = math.exp(pose.log_size)
    if not (1.0 / RESIZE_WHEN <= size <= RESIZE_WHEN):
        # Not the size the working picture was made for: make it again at
        # the size found, so that the points are placed on a picture as sharp
        # as the template, and settle once more.
        again = _working(source, crop_w, crop_h, size0 * size)
        if again is not None:
            _, new_w, new_h, levels = again
            pose = _Pose(
                pose.cx * new_w / work_w,
                pose.cy * new_h / work_h,
                math.log(size * new_w / work_w),
                pose.angle,
                pose.log_stretch,
                pose.flip,
                pose.mid_x,
                pose.mid_y,
            )
            work_w, work_h = new_w, new_h
            size0 *= size
            pose, _ = _climb(
                template.centre_middle, levels[1], pose, (3.0, 3.0, 0.03, 0.04, 0.03), (0.5, 0.5, 0.005, 0.005, 0.0075), 90
            )
            pose, match = _climb(
                template.centre, levels[0], pose, (3.0, 3.0, 0.03, 0.04, 0.02), (0.25, 0.25, 0.0025, 0.004, 0.005), 130
            )
    return pose, match, size0, work_w, work_h


def _find_centre(values, width: int, height: int, region, template: Template, not_covered) -> FindResult:
    """Match only the centre of the template: corpus callosum, thalamus, midbrain, pons and pituitary gland.

    The whole-head match leans on the scalp, the face and the neck, which
    differ most from scan to scan: very bright fat, a face cut away to hide
    who it is, a long neck in view, the top of the head outside the picture.
    The centre of the brain is there on every midline picture. Here the
    centre of the template is laid everywhere on the picture, at several
    sizes and leans and both ways round, on a copy whose tissue brightness
    was spread evenly; the best places are climbed from, and the best of
    those is settled as in the whole-head match. The head must stand within
    about 35 degrees of upright.
    """
    whole = (0, 0, width, height)
    crop = _check_region(region, width, height) if region is not None else whole
    picture = (values, width, height)
    if crop != whole:
        values, crop_w, crop_h = _crop(values, width, crop)
    else:
        crop_w, crop_h = width, height
    values = _stretch(values)
    spread = _respread(values)

    found_box = head_box(values, crop_w, crop_h)
    box = found_box or (0, 0, crop_w, crop_h)
    if region is not None and found_box is not None:
        if (found_box[2] - found_box[0]) < 0.5 * crop_w and (found_box[3] - found_box[1]) < 0.5 * crop_h:
            box = (0, 0, crop_w, crop_h)
    template_span = template.box[2] - template.box[0]
    size0 = max((box[2] - box[0]) / template_span, 1e-6)
    settled = _centre_settle(template, spread, crop_w, crop_h, size0, box)
    if settled is None:
        return FindResult(False, NO_MATCH_REASON, not_covered=not_covered)
    pose, match, size0, work_w, work_h = settled

    # There is no lower bar for a picture "known" to be the midline. One was
    # tried (accept a poorer agreement when two searches came to the same
    # place) and checked against points placed by experts: every placement
    # it let through was wrong, by 11 to 87 mm. A poor agreement is refused.
    # The points are placed, and the second check is made, on the picture as
    # it was, not on the copy with the brightness spread.
    working, work_w, work_h, _ = _working(values, crop_w, crop_h, size0)
    edges = _edge_agreement(template, working, work_w, work_h, pose.matrix())
    bar = MIN_CENTRE if template.kind == "plain" else MIN_CENTRE_MORE
    by_edges = match < bar and _edges_pass(template, edges)
    if (match < bar and not by_edges) or _edges_fail(template, edges):
        return FindResult(
            False,
            NO_MATCH_REASON,
            match=max(match, 0.0),
            not_covered=not_covered,
            head_box=_box_out(box, crop),
            edges=edges,
        )
    match = max(match, 0.0)

    points, lines, missing, more_notes = _place(
        template,
        (values, crop_w, crop_h),
        crop,
        (working, work_w, work_h),
        pose.matrix(),
        (width, height),
        picture=picture,
    )
    notes = [CHECK_NOTE, CENTRE_NOTE]
    if by_edges:
        notes.append(EDGES_NOTE)
    elif match < WEAK_MATCH and not _edges_pass(template, edges):
        notes.append(WEAK_NOTE)
    notes.extend(more_notes)
    placed = {point.name for point in points}
    return FindResult(
        ok=True,
        match=match,
        points=tuple(points),
        lines=tuple(lines),
        lines_missing=tuple(missing),
        not_covered=tuple(name for name in _all_landmark_names() if name not in placed),
        facing="left" if pose.flip > 0 else "right",
        turned_deg=((math.degrees(pose.angle) * pose.flip + 180.0) % 360.0) - 180.0,
        head_box=_box_out(box, crop),
        notes=tuple(notes),
        frame=_frame(pose.matrix(), crop, (crop_w, crop_h), (work_w, work_h)),
        edges=edges,
    )


def _turned(values, width: int, height: int, angle: float, outline, fill: float = 0.0):
    """The picture turned back by ``angle`` (radians), cut to the bright area and a margin round it.

    Returns ``(values, width, height, back)``, where ``back(x, y)`` gives the
    place on the picture as given of a place on the turned one. A quarter or
    half turn moves the pixels as they are; any other turn reads between them.
    """
    quarter = int(round(angle / (math.pi / 2.0)))
    exact = abs(angle - quarter * math.pi / 2.0) < 1e-9
    if exact:
        cos, sin = ((1, 0), (0, 1), (-1, 0), (0, -1))[quarter % 4]
    else:
        cos, sin = math.cos(angle), math.sin(angle)
    corners = ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1))
    us = [cos * x + sin * y for x, y in corners]
    vs = [cos * y - sin * x for x, y in corners]
    u0, v0, u1, v1 = min(us), min(vs), max(us), max(vs)
    if outline:
        a0, b0, a1, b1 = _slanted_box(outline, angle) if not exact else (
            min(cos * x + sin * y for x, y in outline),
            min(cos * y - sin * x for x, y in outline),
            max(cos * x + sin * y for x, y in outline),
            max(cos * y - sin * x for x, y in outline),
        )
        margin = TURN_MARGIN * max(a1 - a0, b1 - b0) + 2.0
        u0, v0, u1, v1 = max(u0, a0 - margin), max(v0, b0 - margin), min(u1, a1 + margin), min(v1, b1 + margin)
    u0, v0 = int(math.floor(u0)), int(math.floor(v0))
    new_w = int(math.ceil(u1)) - u0 + 1
    new_h = int(math.ceil(v1)) - v0 + 1
    out: List[float] = []
    if exact:
        for j in range(new_h):
            v = v0 + j
            for i in range(new_w):
                u = u0 + i
                x = cos * u - sin * v
                y = sin * u + cos * v
                out.append(values[y * width + x] if 0 <= x < width and 0 <= y < height else fill)
    else:
        far_x, far_y = width - 0.5, height - 0.5
        for j in range(new_h):
            v = v0 + j
            x_row, y_row = -sin * v, cos * v
            for i in range(new_w):
                u = u0 + i
                x = cos * u + x_row
                y = sin * u + y_row
                if -0.5 <= x <= far_x and -0.5 <= y <= far_y:
                    out.append(_bilinear(values, width, height, x, y))
                else:
                    out.append(fill)

    def back(x: float, y: float) -> Tuple[float, float]:
        u, v = u0 + x, v0 + y
        return (cos * u - sin * v, sin * u + cos * v)

    return out, new_w, new_h, back


def _ways_round(values, width: int, height: int, template: Template):
    """The other ways round the head may lie, likeliest first.

    Returns ``(angles, outline, fill)``: the turns to undo in radians, the rim
    of the bright area in picture pixels, and the brightness to put where a
    turned picture shows nothing. The picture is made small, turned back by
    each step in turn, and the first, blurred stage of the upright search is
    run on it; the turns are ranked by how well the template then agrees.
    """
    factor = max(1, int(math.ceil(max(width, height) / float(TURN_SMALL))))
    small, small_w, small_h = _reduce(values, width, height, factor)
    fill = min(small)
    outline: List[Tuple[float, float]] = []
    if head_box(_stretch(small), small_w, small_h, outline) is None or not outline:
        return [], [], fill
    thin = template.coarse[::3]
    sparse = template.middle[::3]
    span = template.box[2] - template.box[0]

    def agrees(degrees: int) -> float:
        turned, turned_w, turned_h, _ = _turned(small, small_w, small_h, math.radians(degrees), outline, fill)
        if turned_w < 8 or turned_h < 8:
            return -2.0
        turned = _stretch(turned)
        box = head_box(turned, turned_w, turned_h)
        if box is None:
            return -2.0
        made = _working(turned, turned_w, turned_h, max((box[2] - box[0]) / span, 1e-6))
        if made is None:
            # Too large at the template's sharpness: less sharp, as the upright search does.
            made = _working(turned, turned_w, turned_h, math.sqrt(turned_w * turned_h / WORK_LIMIT) * 1.01)
        if made is None:
            return -2.0
        _, work_w, work_h, levels = made
        to_x, to_y = turned_w / work_w, turned_h / work_h
        best = -2.0
        for _, _, pose in _starts(template, levels[2], (box[0] / to_x, box[1] / to_y, box[2] / to_x, box[3] / to_y))[:4]:
            pose, _ = _climb(thin, levels[2], pose, (8.0, 8.0, 0.08, 0.10, 0.0), (1.0, 1.0, 0.01, 0.0125, 0.0), 70)
            _, sharper = _climb(sparse, levels[1], pose, (6.0, 6.0, 0.06, 0.08, 0.0), (1.0, 1.0, 0.01, 0.0125, 0.0), 60)
            best = max(best, sharper)
        return best

    scores = {degrees: agrees(degrees) for degrees in range(TURN_STEP_DEG, 360, TURN_STEP_DEG)}
    # The upright search expects the neck to hang about straight down, so a
    # turn that is half a step out can fail where the right one works: the
    # turns half a step either side of the likeliest ones are scored too.
    half = TURN_STEP_DEG // 2
    for degrees in sorted(scores, key=lambda key: (-scores[key], key))[:TURN_CLOSER]:
        for near in ((degrees - half) % 360, (degrees + half) % 360):
            if near not in scores:
                scores[near] = agrees(near)
    ranked = sorted(scores, key=lambda key: (-scores[key], key))
    _ways_round.last = dict(scores)  # kept for the development tools
    return [math.radians(degrees) for degrees in ranked], [(x * factor, y * factor) for x, y in outline], fill


def _turn_back(result: FindResult, back, angle: float, width: int, height: int, offset) -> FindResult:
    """A result found on a turned picture, with every place put back on the picture as given."""

    def place(x: float, y: float) -> Tuple[float, float]:
        px, py = back(x, y)
        return (px + offset[0], py + offset[1])

    points = []
    for point in result.points:
        x, y = place(point.x, point.y)
        points.append(replace(point, x=x, y=y))
    lines = [replace(line, a=place(*line.a), b=place(*line.b)) for line in result.lines]
    head = result.head_box
    if head is not None:
        corners = [place(head[0], head[1]), place(head[2], head[1]), place(head[0], head[3]), place(head[2], head[3])]
        head = (
            max(0, int(min(x for x, _ in corners))),
            max(0, int(min(y for _, y in corners))),
            min(width, int(math.ceil(max(x for x, _ in corners)))),
            min(height, int(math.ceil(max(y for _, y in corners)))),
        )
    sign = 1.0 if result.facing == "left" else -1.0
    turned = ((result.turned_deg + sign * math.degrees(angle) + 180.0) % 360.0) - 180.0
    frame = result.frame
    if frame is not None:
        # Turning back is a turn and a shift: three places carry the frame over.
        a, b, c, d, e, f = frame
        origin, along, down = place(c, f), place(a + c, d + f), place(b + c, e + f)
        frame = (
            along[0] - origin[0],
            down[0] - origin[0],
            origin[0],
            along[1] - origin[1],
            down[1] - origin[1],
            origin[1],
        )
    return replace(
        result,
        points=tuple(points),
        lines=tuple(lines),
        head_box=head,
        frame=frame,
        turned_deg=turned,
        notes=tuple(result.notes) + (TURNED_NOTE,),
    )


def find(
    pixels,
    width: int,
    height: int,
    region: Optional[Sequence[float]] = None,
    template: Optional[Template] = None,
    anchors: Optional[Mapping[str, Sequence[float]]] = None,
    upright: bool = False,
    spacing_mm: Union[float, Sequence[float], None] = None,
) -> FindResult:
    """Propose the landmark points for a T1-weighted midline sagittal picture.

    ``pixels`` is a flat sequence of ``width * height`` brightness values (for
    example ``bytes``) or a list of rows. ``region`` is ``(x0, y0, x1, y1)``
    in picture pixels: a box drawn round the head, for a picture that shows
    other things too. All positions in the result are in picture pixels.

    The head may lie any way round on the picture. It is first looked for
    upright; if that does not give a good match, the picture is turned in
    steps, the likeliest ways round are worked through in full, and the
    places found are put back on the picture as given.

    ``anchors`` gives the two ends of the corpus callosum (the names in
    :data:`ANCHORS`) as placed by a person, in picture pixels. The template is
    then laid on those two points instead of being matched to the whole head,
    and the other landmarks are placed from there; the picture is not refused
    for a low match. This is the way in for a picture the whole-head match
    cannot handle, such as a dim or blurred clinical scan.

    ``upright`` says that the head is known to stand upright on the picture,
    apart from being bent forward or back (the caller cut the picture from a
    scan file whose header says which way is up). The picture is then turned
    back by no more than :data:`UPRIGHT_TURN_MOST_DEG`.

    ``spacing_mm`` is the size of a picture pixel in millimetres, when it is
    known: one number, or two (across, down) for pixels that are not square.
    The program then knows how large the head it laid down would be, and
    refuses a placement whose head is not the size of a head (see
    :data:`HEAD_SIZE_RANGE`); with ``anchors`` the points are kept and a note
    says so. Without it no such check can be made. A picture whose pixels are
    not square shows the head stretched, so it is searched on a copy with
    square pixels, and the places found are put back on the picture as given.

    The picture is tried against every average the program carries (see
    :func:`load_templates`); the result's ``template`` says which it matched.
    ``template`` given here limits the search to that one.
    """
    templates = (template,) if template is not None else load_templates()
    values = _flat(pixels, width, height)
    if width < 16 or height < 16:
        raise ValueError("the picture is too small")
    if spacing_mm is not None:
        across, down = geometry.normalize_spacing(spacing_mm)
        if abs(across - down) >= SQUARE_WITHIN * min(across, down):
            return _find_unsquare(values, width, height, region, template, anchors, upright, (across, down))
        spacing_mm = math.sqrt(across * down)
    not_covered = tuple(_all_landmark_names())
    if anchors:
        # Laid on the two points with each average the program carries; the one that agrees better is kept.
        laid = [
            _of_kind(_find_anchored(values, width, height, region, one, anchors, not_covered), one) for one in templates
        ]
        return _anchors_sized(max(laid, key=lambda result: result.match), spacing_mm)

    # As the picture stands, with each average in turn. A good match ends it.
    standing = []
    for one in templates:
        result = _sized(_of_kind(_find_standing(values, width, height, region, one, not_covered), one), spacing_mm)
        if result.ok and _trust(result, one.kind) >= TURN_ACCEPT:
            return result
        standing.append(result)

    # No good match as it stands: the head may lie at a slant, on its side or
    # upside down. Every way round is worked through with the first average;
    # with the others only the likeliest few.
    best = None
    for index, (one, first) in enumerate(zip(templates, standing)):
        most = TURN_TRIES_MOST if index == 0 else TURN_TRIES
        # The search for the centre of the brain alone, on a turned picture,
        # is kept to the first average: with a second, more blurred average
        # it took a view from the front, turned a third of a circle, for a
        # midline picture (one of 70 pictures that must be refused).
        result = _sized(
            _of_kind(
                _find_turned(values, width, height, region, one, not_covered, first, most, upright, index == 0), one
            ),
            spacing_mm,
        )
        if best is None or _better(result, best):
            best = result
        if best.ok and _trust(best, best.template) >= TURN_GOOD:
            break
    return best


def _sized(result: FindResult, spacing_mm: Optional[float]) -> FindResult:
    """The result, or a refusal when the pixel size is known and the head laid down is not the size of a head."""
    if not result.ok or spacing_mm is None or result.frame is None:
        return result
    size = result.scale() * float(spacing_mm)
    if HEAD_SIZE_RANGE[0] <= size <= HEAD_SIZE_RANGE[1]:
        return result
    return FindResult(
        False,
        SIZE_REASON.format(size=size, low=HEAD_SIZE_RANGE[0], high=HEAD_SIZE_RANGE[1]),
        match=result.match,
        not_covered=tuple(_all_landmark_names()),
        head_box=result.head_box,
        template=result.template,
        edges=result.edges,
    )


def _anchors_sized(result: FindResult, spacing_mm: Optional[float]) -> FindResult:
    """The same check for a head laid on two points a person placed: the points stay, and a note tells the outcome.

    The size then follows from the distance between the two points, so a
    corpus callosum that is itself unusually short or long can fail it too.
    """
    if not result.ok or spacing_mm is None or result.frame is None:
        return result
    size = result.scale() * float(spacing_mm)
    if HEAD_SIZE_RANGE[0] <= size <= HEAD_SIZE_RANGE[1]:
        return result
    note = ANCHOR_SIZE_NOTE.format(size=size, low=HEAD_SIZE_RANGE[0], high=HEAD_SIZE_RANGE[1])
    return replace(result, notes=(result.notes[0], note) + tuple(result.notes[1:]))


def _find_unsquare(values, width: int, height: int, region, template, anchors, upright: bool, spacing) -> FindResult:
    """:func:`find` for a picture whose pixels are not square, worked on a copy whose pixels are."""
    size = min(spacing)
    new_w = max(1, int(round(width * spacing[0] / size)))
    new_h = max(1, int(round(height * spacing[1] / size)))
    kx, ky = width / new_w, height / new_h  # pixels of the picture as given to one pixel of the copy

    def back(x: float, y: float) -> Tuple[float, float]:
        return (x + 0.5) * kx - 0.5, (y + 0.5) * ky - 0.5

    if region is not None:
        x0, y0, x1, y1 = _check_region(region, width, height)
        region = (x0 / kx, y0 / ky, x1 / kx, y1 / ky)
    if anchors:
        _anchor_points(anchors, template or load_template())  # explains anchors that are not two points
        anchors = {
            name: [(float(anchors[name][0]) + 0.5) / kx - 0.5, (float(anchors[name][1]) + 0.5) / ky - 0.5]
            for name in ANCHORS
        }
    copy = _resample(values, width, height, new_w, new_h)
    result = find(copy, new_w, new_h, region, template, anchors, upright, size)

    points = []
    for point in result.points:
        x, y = back(point.x, point.y)
        points.append(replace(point, x=x, y=y))
    lines, missing = [], list(result.lines_missing)
    for line in result.lines:
        # The gap is measured on the picture as given, whose pixels lie further
        # apart along the line: its far end may have to reach a little deeper.
        length = math.dist(line.a, line.b)
        ux, uy = (line.b[0] - line.a[0]) / length, (line.b[1] - line.a[1]) / length
        for deeper in UNSQUARE_DEEPER:
            step = deeper / size
            # rounded as in the points file, so that measuring from it gives the same
            a, b = (
                tuple(round(value, 2) for value in back(*end))
                for end in (line.a, (line.b[0] + ux * step, line.b[1] + uy * step))
            )
            wanted = line.width_px * math.dist(a, b) / (length + step)
            gap = profile.gap_between_points(values, width, height, a, b)
            if gap.ok and 0.6 * wanted <= gap.width_px <= 1.5 * wanted:
                lines.append(replace(line, a=a, b=b, width_px=gap.width_px))
                break
        else:
            missing.append((line.measurement, "the gap could not be measured on the picture as given, whose pixels are not square"))
    head, frame = result.head_box, result.frame
    if head is not None:
        head = (
            int(head[0] * kx),
            int(head[1] * ky),
            min(width, int(math.ceil(head[2] * kx))),
            min(height, int(math.ceil(head[3] * ky))),
        )
    if frame is not None:
        a, b, c, d, e, f = frame
        cx, cy = back(c, f)
        frame = (a * kx, b * kx, cx, d * ky, e * ky, cy)
    return replace(
        result, points=tuple(points), lines=tuple(lines), lines_missing=tuple(missing), head_box=head, frame=frame
    )


def _trust(result: FindResult, kind: str) -> float:
    """What the search ranks a placement by.

    Its agreement number; or, when the second check passed (see
    EDGES_ACCEPT) and the agreement number is lower, the number of a good
    match, so that a placement the second check stands behind ends the
    search as a good match does.
    """
    if result.ok and kind == "plain" and result.edges is not None and result.edges >= EDGES_ACCEPT:
        return max(result.match, TURN_GOOD)
    return result.match


def _of_kind(result: FindResult, template: Template) -> FindResult:
    """The result with the kind of average it was matched to, and that kind's note."""
    notes = tuple(result.notes)
    if result.ok and template.kind in KIND_NOTES:
        notes += (KIND_NOTES[template.kind],)
    return replace(result, template=template.kind, notes=notes)


def _better(result: FindResult, best: FindResult) -> bool:
    """Whether a result from a later average should replace the best so far."""
    if result.ok != best.ok:
        return result.ok
    return _trust(result, result.template) > _trust(best, best.template) + (TEMPLATE_BETTER if result.ok else 0.0)


def _find_standing(values, width, height, region, template, not_covered) -> FindResult:
    """The search on the picture as it stands: the whole head, then the centre of the brain by itself."""
    kind = template.kind
    first = _find_upright(values, width, height, region, template, not_covered)
    if first.ok and _trust(first, kind) >= TURN_ACCEPT:
        return first

    # No good whole-head match as the picture stands. Before turning it, look
    # for the centre of the brain by itself: scalp, face and neck differ most
    # between scans and can defeat the whole-head match on an upright head.
    centre = _find_centre(values, width, height, region, template, not_covered)
    if centre.ok and (not first.ok or _trust(centre, kind) >= _trust(first, kind) + CENTRE_OVER_WHOLE):
        first = centre
    return first


def _find_turned(
    values, width, height, region, template, not_covered, first, most, upright=False, centre_too=True
) -> FindResult:
    """The search on the picture turned back each of the likeliest ways round; ``first`` is the result as it stands.

    Each way round is worked through in full, by the same steps as an upright
    picture, on the picture turned back; at most ``most`` of them. With
    ``upright`` only turns of up to UPRIGHT_TURN_MOST_DEG are tried. Without
    ``centre_too`` only the whole head is looked for on the turned pictures.
    """
    if region is not None:
        crop = _check_region(region, width, height)
        part, part_w, part_h = _crop(values, width, crop)
        offset = (crop[0], crop[1])
    else:
        part, part_w, part_h = values, width, height
        offset = (0, 0)

    def whole(picture, picture_w, picture_h):
        return _find_upright(picture, picture_w, picture_h, None, template, not_covered)

    def centre_only(picture, picture_w, picture_h):
        return _find_centre(picture, picture_w, picture_h, None, template, not_covered)

    angles, outline, fill = _ways_round(part, part_w, part_h, template)
    if upright:
        most_turn = math.radians(UPRIGHT_TURN_MOST_DEG)
        angles = [angle for angle in angles if abs(math.atan2(math.sin(angle), math.cos(angle))) <= most_turn]
    kind = template.kind
    best, best_score = first, (_trust(first, kind) + TURN_BETTER if first.ok else -1.0)
    found = None  # (result on the turned picture, the angle it was turned by, the search that found it)
    for tried, angle in enumerate(angles[:most]):
        if tried >= TURN_TRIES and best.ok:
            break  # something was found among the likeliest; the less likely are left
        turned, turned_w, turned_h, back = _turned(part, part_w, part_h, angle, outline, fill)
        if turned_w < 16 or turned_h < 16:
            continue
        result = whole(turned, turned_w, turned_h)
        if result.ok and _trust(result, kind) > best_score:
            best, best_score = _turn_back(result, back, angle, width, height, offset), _trust(result, kind)
            found = (result, angle, whole)
            if _trust(result, kind) >= TURN_GOOD:
                break
    if not best.ok and centre_too:
        # Nothing matched as a whole head any way round: the centre search on the likeliest of them.
        for angle in angles[:TURN_CENTRE_TRIES]:
            turned, turned_w, turned_h, back = _turned(part, part_w, part_h, angle, outline, fill)
            if turned_w < 16 or turned_h < 16:
                continue
            result = centre_only(turned, turned_w, turned_h)
            if result.ok and _trust(result, kind) > best_score:
                best, best_score = _turn_back(result, back, angle, width, height, offset), _trust(result, kind)
                found = (result, angle, centre_only)

    if found is not None and abs(found[0].turned_deg) > STRAIGHTEN_OVER_DEG:
        # Found, but still leaning on the turned picture: once more, turned by all of it.
        result, angle, search = found
        sign = 1.0 if result.facing == "left" else -1.0
        angle += sign * math.radians(result.turned_deg)
        quarter = round(angle / (math.pi / 2.0)) * (math.pi / 2.0)
        if abs(angle - quarter) < math.radians(STRAIGHTEN_SNAP_DEG):
            angle = quarter
        turned, turned_w, turned_h, back = _turned(part, part_w, part_h, angle, outline, fill)
        if turned_w >= 16 and turned_h >= 16:
            again = search(turned, turned_w, turned_h)
            if again.ok and _trust(again, kind) >= _trust(result, kind) - STRAIGHTEN_LOSS:
                best = _turn_back(again, back, angle, width, height, offset)
    return best


def _box_out(box, crop) -> Tuple[int, int, int, int]:
    return (int(box[0] + crop[0]), int(box[1] + crop[1]), int(box[2] + crop[0]), int(box[3] + crop[1]))


def as_document(result: FindResult, spacing_mm=None) -> Dict[str, object]:
    """A landmarks document (see :mod:`isophoricbrain.document`) from a result."""
    comment = "Points placed by the program's landmark finder; check each one against the picture."
    unsure = [point.name for point in result.points if not point.certain]
    if unsure:
        comment += " Uncertain: " + titles.listed(unsure) + "."
    if result.not_covered:
        comment += " Not placed: " + titles.listed(result.not_covered) + "."
    data: Dict[str, object] = {"comment": comment}
    if spacing_mm is not None:
        data["spacing_mm"] = spacing_mm
    down = result.inferior_direction()
    if down is not None:
        data["inferior_direction"] = down
    data["landmarks"] = {point.name: [round(point.x, 2), round(point.y, 2)] for point in result.points}
    if result.lines:
        data["gaps"] = [
            {
                "measurement": line.measurement,
                "from": [round(line.a[0], 2), round(line.a[1], 2)],
                "to": [round(line.b[0], 2), round(line.b[1], 2)],
            }
            for line in result.lines
        ]
    data["placed_by_program"] = [point.name for point in result.points] + [
        line.measurement for line in result.lines
    ]
    placement = result.placement()
    if placement is not None:
        data["placement"] = placement
    return data
