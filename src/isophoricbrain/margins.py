"""How far each measured value can be off, and what that says about a cut-off.

A value can be past a published cut-off for three reasons: the placement
failed (a system error), the points are a little off (the method's own
error), or neither of the two explains it. This module works out the second,
carries the first along where it is known, and says which of the three is
left for each comparison.

The margin of a value

* Every landmark has a radius: how far it can be off. For a point as the
  program placed it, that is the distance within which nine in ten of the
  program's placements lay from the reference mark
  (``data/point_accuracy.json``), by the kind of average picture the scan
  matched, joined in quadrature with half a pixel diagonal. For a point a
  person placed or moved it is half a pixel diagonal: the farthest a place
  can lie from the middle of its pixel. A person's own error in choosing the
  place is not known to the program and is not in it.
* Each landmark is moved by its radius in :data:`DIRECTIONS` directions and
  the value is measured again. The largest change is that landmark's share.
  (Four directions along the picture's axes would make the margin depend on
  how the head leans: a length at 45 degrees would get a margin 29 in 100
  too small.)
* The shares are joined in quadrature, as for errors that do not depend on
  each other. The margin is in the value's own unit.
* A point with no figure makes the margin "not known". The rest is still
  worked out and given as ``at_least``: the margin cannot be smaller.

Lengths, angles and ratios all go through the same steps, so the margin
follows the pixel size, the length of the lines and the way the head lies.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from . import geometry, measure, titles
from .finder import HEAD_SIZE_RANGE

DIRECTIONS = 16
KINDS = ("plain", "contrast")

# What a comparison with a cut-off comes to (the ``code`` of a reading).
SYSTEM_ERROR = "system_error"
WITHIN_MARGIN = "within_margin"
BEYOND_MARGIN = "beyond_margin"
NOT_KNOWN = "not_known"

# What the checks of the placement say about one value (``status``).
CHECK_FAILED = "failed"
CHECK_DOUBT = "doubt"
CHECK_PASSED = "passed"
CHECK_NOT_MADE = "not_made"
CHECK_BY_HAND = "by_hand"
CHECK_NOT_APPLICABLE = "not_applicable"

MARGINS_NOTE = (
    "A value can be past a cut-off for three reasons, and each value is held against them in turn. "
    "(1) A system error: the placement failed a check, or the slice is off the midline. "
    "(2) The method's own error: the margin given with each value. For points as the program placed them "
    "it is how far nine in ten of its placements lay from the reference marks on thin-slice research "
    "scans, carried through to the value. On clinical scans with thick slices only "
    "about six in ten of the points at the foramen magnum lay within it, so there a value can be "
    "further off than its margin says. For points placed or moved by a person it is the pixel alone, "
    "and the person's own error comes on top. "
    "(3) Neither of these: the value is past the cut-off by more than the margin."
)
TAKE_OVER_NOTE = (
    "A point counts as the program's until a person moves it. On the measuring screen, a point that is "
    "already right is taken over by moving it a step and back with the arrow keys."
)

SUPPLIED_REASON = "the value was supplied, so how it was measured is not known"
NOT_WORKED_OUT_REASON = "it was not worked out, because the points were not given with the value"
NO_PIXEL_SIZE_REASON = "no pixel size was given, so millimetres cannot be turned into pixels"
SHORT_LINE_REASON = "the points of one of its lines lie as close together as they can be off"
GAP_BY_PROGRAM_REASON = "the program's gap lines have not been checked against reference lines"
GAP_LOST_REASON = "the gap can no longer be measured when the line is moved by half a pixel"


@dataclass(frozen=True)
class Radius:
    """How far one landmark can be off, in millimetres."""

    name: str
    by_program: bool
    floor: float  # half a pixel diagonal
    value: Optional[float]  # None: not known
    reason: str = ""


@dataclass(frozen=True)
class Margin:
    """How far one value can be off, in the value's unit.

    ``value`` is None when it is not known; ``reason`` then says why, and
    ``at_least`` is the part of it that is known (None when no part is).
    """

    value: Optional[float]
    at_least: Optional[float] = None
    reason: str = ""
    points: Tuple[Radius, ...] = ()

    @property
    def by_program(self) -> bool:
        return any(point.by_program for point in self.points)


@lru_cache(maxsize=1)
def load_point_accuracy() -> Dict[str, object]:
    """The table of how exact the program's points are (``data/point_accuracy.json``)."""
    source = resources.files("isophoricbrain") / "data" / "point_accuracy.json"
    return json.loads(source.read_text(encoding="utf-8"))


def accuracy_mm(name: str, kind: str = "") -> Tuple[Optional[float], str]:
    """The nine-in-ten distance of the program's placement of ``name``, or None and the reason.

    With the kind of average not known the worse of the two counts, and one
    that was never checked is worse than any figure.
    """
    entry = load_point_accuracy()["points"].get(name)
    title = titles.quoted([name])
    if entry is None:
        return None, f"the program's placement of {title} has not been checked against reference marks"
    if kind in KINDS:
        if kind not in entry:
            return None, (
                f"the program's placement of {title} has not been checked against reference marks "
                "on scans made with a contrast agent"
            )
        return float(entry[kind]["nine_in_ten_mm"]), ""
    missing = [one for one in KINDS if one not in entry]
    if missing:
        return None, (
            f"which of the program's average pictures placed {title} is not recorded, and for one of them "
            "the placement has not been checked against reference marks"
        )
    return max(float(entry[one]["nine_in_ten_mm"]) for one in KINDS), ""


# --------------------------------------------------------- moving the points


def _moved(point, radius: float, spacing) -> List[Tuple[float, float]]:
    """``point`` moved by ``radius`` millimetres in every direction, in pixels."""
    out = []
    for step in range(DIRECTIONS):
        angle = 2.0 * math.pi * step / DIRECTIONS
        out.append(
            (point[0] + radius * math.cos(angle) / spacing[0], point[1] + radius * math.sin(angle) / spacing[1])
        )
    return out


def spread(
    value_of: Callable[[Sequence[Tuple[float, float]]], float],
    points: Sequence[Tuple[float, float]],
    radii: Sequence[float],
    spacing,
) -> float:
    """The change of ``value_of(points)`` when each point is off by its radius (mm), joined in quadrature.

    A ValueError from ``value_of`` (a value that cannot be measured with a
    point moved) is passed on.
    """
    spacing = geometry.normalize_spacing(spacing)
    base = value_of(points)
    total = 0.0
    for index, radius in enumerate(radii):
        most = 0.0
        for at in _moved(points[index], radius, spacing):
            changed = list(points)
            changed[index] = at
            most = max(most, abs(value_of(changed) - base))
        total += most * most
    return math.sqrt(total)


def _lines_too_short(kind: str, points, radii, spacing) -> bool:
    """True when a line of the measurement could point any way, its two points being off by their radii."""
    pairs = {"angle": ((0, 1), (2, 3)), "below_line": ((0, 1),), "above_line": ((0, 1),)}.get(kind, ())
    return any(
        math.hypot(radii[a], radii[b]) >= geometry.distance_mm(points[a], points[b], spacing) for a, b in pairs
    )


class _Placement:
    """What a landmarks document says about how its points came to be where they are."""

    def __init__(self, data: Mapping[str, object], placed: Sequence[str], spacing):
        self.points = measure.parse_landmarks(data.get("landmarks") or {})
        self.placed = set(placed)
        self.record = data.get("placement") if isinstance(data.get("placement"), Mapping) else {}
        self.slice = data.get("slice") if isinstance(data.get("slice"), Mapping) else {}
        self.kind = str(self.record.get("average") or "")
        self.known_spacing = spacing is not None
        self.spacing = geometry.normalize_spacing(spacing if spacing is not None else 1.0)
        self.floor = 0.5 * math.hypot(*self.spacing)

    def radius(self, name: str) -> Radius:
        if name not in self.placed:
            return Radius(name, False, self.floor, self.floor)
        figure, reason = accuracy_mm(name, self.kind)
        if figure is not None and self.record.get("from_two_points"):
            figure = None
            reason = (
                f"the program placed {titles.quoted([name])} from two points given by a person, and its exactness when it "
                "works that way has not been checked against reference marks"
            )
        if figure is not None and not self.known_spacing:
            figure, reason = None, NO_PIXEL_SIZE_REASON
        value = None if figure is None else math.hypot(figure, self.floor)
        return Radius(name, True, self.floor, value, reason)


def _reasons(radii: Sequence[Radius]) -> str:
    """Why the radii are not known, points with the same reason named together."""
    named: Dict[str, List[str]] = {}
    for one in radii:
        if one.value is None:
            names = named.setdefault(one.reason.replace(titles.quoted([one.name]), "{names}"), [])
            if one.name not in names:
                names.append(one.name)
    return "; ".join(reason.replace("{names}", titles.quoted(names)) for reason, names in named.items())


def _from_points(value_of, points, radii: Sequence[Radius], spacing, kind: str = "distance") -> Margin:
    """The margin of a value that is worked out from points."""
    radii = tuple(radii)
    sizes = [one.floor if one.value is None else one.value for one in radii]
    if _lines_too_short(kind, points, sizes, spacing):
        reason = "; ".join(part for part in (_reasons(radii), SHORT_LINE_REASON) if part)
        return Margin(None, None, reason, radii)
    try:
        size = spread(value_of, points, sizes, spacing)
    except ValueError:
        return Margin(None, None, SHORT_LINE_REASON, radii)
    reason = _reasons(radii)
    return Margin(None, size, reason, radii) if reason else Margin(size, size, "", radii)


def _landmark_margin(item: measure.Measurement, placement: _Placement, inferior_direction) -> Margin:
    names = item.landmarks
    kind = next(one.kind for one in measure.MEASUREMENTS if one.key == item.key)

    def value_of(points):
        result = measure.measure_landmarks(dict(zip(names, points)), placement.spacing, inferior_direction)
        values = result.values
        if item.key not in values:
            raise ValueError("not measurable")
        return values[item.key]

    return _from_points(
        value_of,
        [placement.points[name] for name in names],
        [placement.radius(name) for name in names],
        placement.spacing,
        kind,
    )


def _ends(entry: Mapping, placement: _Placement):
    """The two end points of a gap or ruler line, and the radius of each."""
    points, radii = [], []
    for field in ("from", "to"):
        value = entry[field]
        if isinstance(value, str):
            points.append(placement.points[value])
            radii.append(placement.radius(value))
        else:
            points.append((float(value[0]), float(value[1])))
            radii.append(Radius(field, False, placement.floor, placement.floor))
    return points, radii


def _ruler_margin(entry: Mapping, placement: _Placement) -> Margin:
    points, radii = _ends(entry, placement)
    return _from_points(
        lambda p: geometry.distance_mm(p[0], p[1], placement.spacing), points, radii, placement.spacing
    )


def _gap_margin(entry: Mapping, placement: _Placement, image) -> Margin:
    """A gap is off by where its two edges are read and by where the line is drawn."""
    points, radii = _ends(entry, placement)
    if entry["measurement"] in placement.placed:
        radii = [Radius(one.name, True, one.floor, None, GAP_BY_PROGRAM_REASON) for one in radii]

    def value_of(p):
        found = measure.measure_gaps(
            [{**entry, "from": list(p[0]), "to": list(p[1])}], {}, placement.spacing, image
        ).values
        if entry["measurement"] not in found:
            raise ValueError(GAP_LOST_REASON)
        return found[entry["measurement"]]

    # Moving the line by a named point's whole radius would take it out of
    # the gap; the line's own share is taken at the pixel.
    unknown = _reasons(radii)
    if not unknown and any(one.by_program for one in radii):
        unknown = GAP_BY_PROGRAM_REASON
    edges = math.sqrt(2.0) * placement.floor  # two edges, each read to half a pixel diagonal
    try:
        moved = spread(value_of, points, [placement.floor] * 2, placement.spacing)
    except ValueError:
        reason = "; ".join(part for part in (unknown, GAP_LOST_REASON) if part)
        return Margin(None, edges, reason, tuple(radii))
    size = math.hypot(edges, moved)
    return Margin(None, size, unknown, tuple(radii)) if unknown else Margin(size, size, "", tuple(radii))


def _ratio_margin(item: measure.Measurement, values: Mapping[str, float], margins: Mapping[str, Margin]) -> Margin:
    top, bottom = item.landmarks
    parts = (margins[top], margins[bottom])
    points = parts[0].points + parts[1].points
    reasons = "; ".join(dict.fromkeys(part.reason for part in parts if part.reason))
    sizes = [part.at_least or 0.0 for part in parts]
    if sizes[1] >= abs(values[bottom]):
        title = titles.measurement_title(bottom)
        return Margin(None, None, reasons or f'"{title}" is no larger than its own margin', points)
    share_top = sizes[0] / abs(values[bottom])
    share_bottom = abs(values[top] / (abs(values[bottom]) - sizes[1])) - abs(values[top] / values[bottom])
    size = math.hypot(share_top, share_bottom)
    if reasons:
        return Margin(None, size or None, reasons, points)
    return Margin(size, size, "", points)


def work_out(
    result: measure.MeasureResult,
    data: Mapping[str, object],
    placed: Sequence[str] = (),
    spacing=None,
    image=None,
) -> Dict[str, Margin]:
    """The margin of every value of ``result``, which was measured from the landmarks document ``data``.

    ``placed`` names the points and gap lines that are still as the program
    put them. ``spacing`` is the pixel size, or None when it is not known;
    the values must then have been measured with a pixel size of 1.
    """
    placement = _Placement(data, placed, spacing)
    lines = {"gap": {}, "ruler": {}}
    for method, name in (("gap", "gaps"), ("ruler", "rulers")):
        for entry in data.get(name) or []:
            lines[method][entry["measurement"]] = entry
    values = result.values
    margins: Dict[str, Margin] = {}
    for item in result.measurements:
        if item.method == "landmarks":
            margins[item.key] = _landmark_margin(item, placement, data.get("inferior_direction", "down"))
        elif item.method == "gap":
            margins[item.key] = _gap_margin(lines["gap"][item.key], placement, image)
        elif item.method == "ruler":
            margins[item.key] = _ruler_margin(lines["ruler"][item.key], placement)
        elif item.method != "ratio":
            margins[item.key] = Margin(None, None, SUPPLIED_REASON)
    for item in result.measurements:
        if item.method == "ratio":
            margins[item.key] = _ratio_margin(item, values, margins)
    return margins


# --------------------------------------------------- checks of the placement


def placement_checks(data: Mapping[str, object], placed: Sequence[str], spacing=None) -> Dict[str, object]:
    """What is known about system errors: the checks of the placement and the slice.

    Returns ``failed``, ``doubts``, ``passed`` and ``not_made``, each a list
    of ``{"about": "placement" or "slice", "text": ...}``, and ``uncertain``,
    the program's points that it marked as uncertain itself.
    """
    out: Dict[str, object] = {"failed": [], "doubts": [], "passed": [], "not_made": [], "uncertain": []}

    def say(which: str, about: str, text: str) -> None:
        out[which].append({"about": about, "text": text})

    placement = _Placement(data, placed, spacing)
    record, cut = placement.record, placement.slice
    off, start = cut.get("off_midline_mm"), cut.get("off_midline_from_mm")
    if off is None:
        say("not_made", "slice", "whether the slice is the midline is not recorded; a single picture cannot tell it")
    elif start is not None and off >= start:
        say("failed", "slice", f"the slice lies {off:.1f} mm to one side of the midline of the scan")
    else:
        say("passed", "slice", f"the slice lies {off:.1f} mm from the midline the program found in the scan")

    if not placement.placed:
        return out
    if not record:
        say("not_made", "placement", "how the program's placement did in its checks is not recorded")
        return out
    out["uncertain"] = [name for name in record.get("uncertain") or [] if name in placement.placed]
    if record.get("from_two_points"):
        say(
            "not_made",
            "placement",
            "the average head was laid on two points given by a person, and the picture was not checked against it",
        )
    elif record.get("weak"):
        say("doubts", "placement", "the picture agreed only weakly with the average head")
    else:
        text = "the picture agreed with the average head"
        if record.get("on_edges_alone"):
            text = "the picture's brightness differs from the average head's, but its edges agreed"
        say("passed", "placement", text)
    scale = record.get("pixels_per_mm")
    if scale is None or spacing is None:
        say("not_made", "placement", "the size of the head was not checked, because the pixel size is not known")
    else:
        size = scale * math.sqrt(placement.spacing[0] * placement.spacing[1])
        low, high = HEAD_SIZE_RANGE
        if low <= size <= high:
            say("passed", "placement", f"the head is {size:.2f} times the size of the average head")
        else:
            cause = "so the placement or the pixel size is wrong"
            if record.get("from_two_points"):
                cause = (
                    "so the two points given or the pixel size may be wrong, or the corpus callosum is itself "
                    "unusually short or long"
                )
            say(
                "failed",
                "placement",
                f"the head would be {size:.2f} times the size of the average head (an adult head lies between "
                f"{low:.2f} and {high:.2f}), {cause}",
            )
    return out


def value_check(
    method: str, margin: Margin, checks: Mapping[str, object], by_program: Optional[bool] = None
) -> Dict[str, str]:
    """What the checks say about one value: ``{"status": ..., "text": ...}``.

    The slice counts for every value taken from the picture; the placement
    only for a value that rests on a point the program placed.
    """
    if method == "supplied":
        return {"status": CHECK_NOT_APPLICABLE, "text": "not applicable to a supplied value"}
    by_program = margin.by_program if by_program is None else by_program

    def about(which: str) -> List[str]:
        return [
            item["text"] for item in checks[which] if item["about"] == "slice" or (by_program and item["about"] == "placement")
        ]

    failed = about("failed")
    if failed:
        return {"status": CHECK_FAILED, "text": "; ".join(failed)}
    if not by_program:
        return {"status": CHECK_BY_HAND, "text": "the points were placed or moved by a person; no check failed"}
    doubts = about("doubts")
    unsure = [point.name for point in margin.points if point.by_program and point.name in checks["uncertain"]]
    if unsure:
        doubts.append(
            "the program was not certain of " + titles.quoted(unsure) + " (on research scans such points "
            "lay within the nine-in-ten distance three times in four; clinical scans may do worse)"
        )
    not_made = [item["text"] for item in checks["not_made"] if item["about"] == "placement"]
    if doubts:
        return {"status": CHECK_DOUBT, "text": "; ".join(doubts + not_made)}
    if not_made:
        return {"status": CHECK_NOT_MADE, "text": "; ".join(not_made)}
    return {"status": CHECK_PASSED, "text": "the program's placement passed its checks"}


# ----------------------------------------------------- margins in words


def number(value: float) -> str:
    """A margin to two figures, for example 3.4, 0.35 or 12."""
    return f"{value:.0f}" if value >= 10 else f"{value:.2g}"


def margin_text(margin: Margin, unit: str) -> str:
    """The margin in short, for printing beside the value."""
    suffix = f" {unit}" if unit in ("mm", "deg") else ""
    if margin.value is not None:
        return f"+/- {number(margin.value)}{suffix}"
    if margin.at_least:
        return f"margin not known, at least +/- {number(margin.at_least)}{suffix}"
    return "margin not known"


def margin_basis(margin: Margin) -> str:
    """What the margin rests on, or why it is not known."""
    if margin.reason:
        return margin.reason
    placed = [f"{titles.quoted([one.name])} {number(one.value)} mm" for one in margin.points if one.by_program]
    if not placed:
        return "the pixel alone; a person's own error in placing the points comes on top"
    text = "how far the program's points were off on research scans, nine times in ten: " + ", ".join(placed)
    if len(placed) < len(margin.points):
        text += "; for the points placed by a person the pixel alone"
    return text


def reading(value: float, cutoff: float, past: bool, margin: Margin, check: Mapping[str, str]) -> Dict[str, str]:
    """Which of the three reasons is left for a value set against a cut-off."""
    if check["status"] == CHECK_FAILED:
        return {
            "code": SYSTEM_ERROR,
            "text": f"system error first: {check['text']}. Put that right before reading the value against the cut-off",
        }
    apart = abs(value - cutoff)
    if margin.at_least is not None and apart <= margin.at_least:
        if not margin.by_program:
            cause = "a small shift of the points could account for it"
        elif margin.value is not None:
            cause = "a placement error of the size seen in checks could account for it"
        else:
            cause = "the part of the program's own error that is known could already account for it"
        return {"code": WITHIN_MARGIN, "text": f"within the margin of the cut-off: {cause}; check the points"}
    if margin.value is None:
        text = f"margin not known: {margin.reason}"
        if margin.by_program:
            text += ". The value cannot be told from the program's own error; check the points"
        return {"code": NOT_KNOWN, "text": text}
    side = "past" if past else "inside"
    text = f"{side} the cut-off by more than this measurement's margin"
    if not margin.by_program:
        text += " (the pixel alone, without the person's own error)"
    if check["status"] in (CHECK_DOUBT, CHECK_NOT_MADE):
        text += f"; but {check['text']}"
    return {"code": BEYOND_MARGIN, "text": text}
