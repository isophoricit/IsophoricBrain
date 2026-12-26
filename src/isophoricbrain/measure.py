"""Derive measurements from landmark points on a midline sagittal image.

The program only does the arithmetic. Where each landmark goes follows the
user's reading of the cited paper: the exact anatomical landmark definitions
used by the source papers have not all been checked against the papers'
supplements, and this module does not find or verify landmarks. A result is
only as good as the placement of the points it was computed from.

Landmarks are a dictionary of name -> ``[x, y]`` in pixels (x to the right,
y downwards). ``MEASUREMENTS`` below is the single table of which landmarks
produce which measurement. A measurement is computed when all of its
landmarks are present and skipped otherwise.

Conventions

* Distances are straight lines between two points, in millimetres.
* ``angle`` measurements are the angle between two directions, each given by
  two landmarks in the order listed in the table (first -> second and
  third -> fourth). The clivo-axial angle is taken between the direction up
  the clivus (bottom -> top) and the direction down the posterior surface of
  the C2 body (top -> bottom), so a clivus and C2 surface in one straight line
  give 180 degrees. The pontomesencephalic angle is taken between the two
  directions that lead away from the pontomesencephalic junction, one along
  the anterior surface of the midbrain and one along the anterior surface of
  the pons.
* ``below_line`` and ``above_line`` measurements are perpendicular distances
  from a point to the line through two landmarks, with a sign. "Below" means
  towards the feet. By default the feet are taken to be at the bottom of the
  image (``inferior_direction="down"``, the y axis), which holds for a
  standard sagittal view whether the face is to the left or to the right.
  For an image shown in another orientation pass ``inferior_direction`` as
  "up", "left", "right" or a ``(dx, dy)`` vector in image coordinates.
* ``gaps`` are widths of a dark or bright band measured on the image along a
  line between two points with :func:`isophoricbrain.profile.gap_width`.
* ``rulers`` are plain straight-line distances between two points, reported
  under a measurement key that the user names. They serve the measurement
  keys that have no landmark definition in the table.
* A ratio in ``DERIVED_RATIOS`` is computed when both of its lengths have
  been measured and the ratio itself was not supplied.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Sequence, Tuple, Union

from . import geometry, profile, titles
from .references import unit_for

# Each landmark slot lists the accepted names in order of preference.
Slot = Tuple[str, ...]


@dataclass(frozen=True)
class MeasurementDef:
    key: str
    kind: str  # "distance", "angle", "below_line" or "above_line"
    landmarks: Tuple[Slot, ...]
    description: str


MEASUREMENTS: Tuple[MeasurementDef, ...] = (
    MeasurementDef(
        "mamillopontine_distance_mm",
        "distance",
        (("mamillary_body_inferior",), ("pons_superior",)),
        "Distance from the inferior border of the mamillary body to the superior border of the pons.",
    ),
    MeasurementDef(
        "pituitary_height_mm",
        "distance",
        (("pituitary_top",), ("pituitary_bottom",)),
        "Distance from the top to the bottom of the pituitary gland.",
    ),
    MeasurementDef(
        "corpus_callosum_length_mm",
        "distance",
        (("cc_genu_anterior",), ("cc_splenium_posterior",)),
        "Distance from the most anterior point of the genu to the most posterior point of the splenium.",
    ),
    MeasurementDef(
        "tonsil_below_foramen_magnum_mm",
        "below_line",
        (("basion",), ("opisthion",), ("tonsil_tip",)),
        "Perpendicular distance from the tonsil tip to the basion-opisthion line; "
        "positive when the tip is below the line.",
    ),
    MeasurementDef(
        "dens_above_mcrae_mm",
        "above_line",
        (("basion",), ("opisthion",), ("dens_tip",)),
        "Perpendicular distance from the dens tip to the basion-opisthion (McRae) line; "
        "positive when the tip is above the line.",
    ),
    MeasurementDef(
        "clivo_axial_angle_deg",
        "angle",
        (
            ("clivus_bottom", "basion"),
            ("clivus_top",),
            ("c2_posterior_top",),
            ("c2_posterior_bottom",),
        ),
        "Angle between the clivus line (bottom -> top) and the posterior C2 body line "
        "(top -> bottom); 180 degrees when the two are in one straight line. "
        "basion is used when clivus_bottom is not given.",
    ),
    MeasurementDef(
        "pontomesencephalic_angle_deg",
        "angle",
        (
            ("midbrain_anterior_near_junction",),
            ("midbrain_anterior_far",),
            ("pons_anterior_near_junction",),
            ("pons_anterior_far",),
        ),
        "Angle between the anterior surface of the midbrain and the anterior surface of the "
        "pons, each taken as a direction leading away from the pontomesencephalic junction.",
    ),
)

GAP_POLARITIES = ("dark", "bright")

# (ratio key, numerator key, denominator key)
DERIVED_RATIOS: Tuple[Tuple[str, str, str], ...] = (
    ("midbrain_pons_ratio", "midbrain_diameter_mm", "pons_diameter_mm"),
)

_DIRECTIONS = {"down": (0.0, 1.0), "up": (0.0, -1.0), "left": (-1.0, 0.0), "right": (1.0, 0.0)}


@dataclass(frozen=True)
class Measurement:
    """One measured value.

    ``method`` is "landmarks" (derived from landmark points), "gap" (measured
    on the image along a line), "ruler" (a straight line between two points),
    "ratio" (one measured length divided by another) or "supplied" (given
    directly by the user).
    """

    key: str
    value: float
    unit: str
    method: str
    landmarks: Tuple[str, ...] = ()
    detail: str = ""


@dataclass(frozen=True)
class Skipped:
    """A measurement that could not be made, with the reason."""

    key: str
    reason: str


@dataclass(frozen=True)
class MeasureResult:
    measurements: Tuple[Measurement, ...]
    skipped: Tuple[Skipped, ...]

    @property
    def values(self) -> Dict[str, float]:
        return {m.key: m.value for m in self.measurements}


def landmark_names() -> List[str]:
    """Every landmark name used by the table, in table order."""
    names: List[str] = []
    for definition in MEASUREMENTS:
        for slot in definition.landmarks:
            for name in slot:
                if name not in names:
                    names.append(name)
    return names


def _as_point(value, what: str) -> Tuple[float, float]:
    ok = (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
        and all(math.isfinite(v) for v in value)
    )
    if not ok:
        raise ValueError(f"{what} must be a pair of numbers [x, y]")
    return float(value[0]), float(value[1])


def parse_landmarks(raw: Mapping[str, Sequence[float]]) -> Dict[str, Tuple[float, float]]:
    """Check a landmarks mapping and return name -> ``(x, y)`` floats."""
    if not isinstance(raw, Mapping):
        raise ValueError("landmarks must be an object of name -> [x, y]")
    return {str(name): _as_point(value, f"landmark {name!r}") for name, value in raw.items()}


def parse_inferior_direction(value: Union[str, Sequence[float], None]) -> Tuple[float, float]:
    """Return the inferior direction as a ``(dx, dy)`` vector in image coordinates."""
    if value is None:
        return _DIRECTIONS["down"]
    if isinstance(value, str):
        if value not in _DIRECTIONS:
            raise ValueError('inferior_direction must be "down", "up", "left", "right" or [dx, dy]')
        return _DIRECTIONS[value]
    dx, dy = _as_point(value, "inferior_direction")
    if dx == 0 and dy == 0:
        raise ValueError("inferior_direction must not be [0, 0]")
    return dx, dy


def distance_below_line_mm(point, line_a, line_b, spacing, inferior_direction="down") -> float:
    """Signed perpendicular distance from ``point`` to the line ``line_a``-``line_b``.

    Positive when the point lies on the inferior side of the line, negative on
    the superior side. The inferior side is the side that ``inferior_direction``
    points to, so the result does not depend on the order of the two line
    points or on whether the face is to the left or to the right.
    """
    direction = parse_inferior_direction(inferior_direction)
    reference = (line_a[0] + direction[0], line_a[1] + direction[1])
    side = geometry.signed_distance_to_line_mm(reference, line_a, line_b, spacing)
    if abs(side) < 1e-9:
        raise ValueError("the line runs along the inferior direction, so it has no inferior side")
    signed = geometry.signed_distance_to_line_mm(point, line_a, line_b, spacing)
    return signed if side > 0 else -signed


def _resolve(definition: MeasurementDef, landmarks: Mapping[str, Tuple[float, float]]):
    used: List[str] = []
    missing: List[str] = []
    for slot in definition.landmarks:
        for name in slot:
            if name in landmarks:
                used.append(name)
                break
        else:
            missing.append(slot[0])
    return used, missing


def _shared_names() -> set:
    counts: Dict[str, int] = {}
    for definition in MEASUREMENTS:
        for slot in definition.landmarks:
            for name in slot:
                counts[name] = counts.get(name, 0) + 1
    return {name for name, count in counts.items() if count > 1}


def measure_landmarks(
    landmarks: Mapping[str, Sequence[float]],
    spacing_mm,
    inferior_direction: Union[str, Sequence[float], None] = "down",
) -> MeasureResult:
    """Compute every measurement in ``MEASUREMENTS`` whose landmarks are present.

    A measurement with none of its own landmarks is left out without comment.
    One with some but not all of them is listed in ``skipped`` with the names
    that are missing. Landmarks that several measurements use (basion,
    opisthion) do not on their own cause a skip entry.
    """
    points = parse_landmarks(landmarks)
    spacing = geometry.normalize_spacing(spacing_mm)
    shared = _shared_names()
    measurements: List[Measurement] = []
    skipped: List[Skipped] = []
    for definition in MEASUREMENTS:
        used, missing = _resolve(definition, points)
        if missing:
            if any(name not in shared for name in used):
                skipped.append(
                    Skipped(definition.key, "point(s) not placed: " + titles.listed(missing))
                )
            continue
        p = [points[name] for name in used]
        try:
            if definition.kind == "distance":
                value = geometry.distance_mm(p[0], p[1], spacing)
            elif definition.kind == "angle":
                value = geometry.angle_between_lines_deg(p[0], p[1], p[2], p[3], spacing)
            elif definition.kind == "below_line":
                value = distance_below_line_mm(p[2], p[0], p[1], spacing, inferior_direction)
            elif definition.kind == "above_line":
                value = -distance_below_line_mm(p[2], p[0], p[1], spacing, inferior_direction)
            else:
                raise ValueError(f"unknown measurement kind: {definition.kind}")
        except ValueError as error:
            skipped.append(Skipped(definition.key, str(error)))
            continue
        measurements.append(
            Measurement(
                key=definition.key,
                value=value + 0.0,
                unit=unit_for(definition.key),
                method="landmarks",
                landmarks=tuple(used),
            )
        )
    return MeasureResult(tuple(measurements), tuple(skipped))


class _MissingLandmark(ValueError):
    pass


def _gap_point(value, landmarks, what: str):
    if isinstance(value, str):
        if value not in landmarks:
            raise _MissingLandmark(f"{what} names a point that is not given: {titles.point_title(value)}")
        return landmarks[value], value
    point = _as_point(value, what)
    return point, f"[{point[0]:g}, {point[1]:g}]"


def measure_gaps(
    gaps: Sequence[Mapping],
    landmarks: Mapping[str, Sequence[float]],
    spacing_mm,
    image: Optional[Tuple[object, int, int]] = None,
) -> MeasureResult:
    """Measure gap widths on an image.

    ``gaps`` is a list of objects with ``measurement`` (the key to report),
    ``from`` and ``to`` (each a landmark name or ``[x, y]``), optional
    ``polarity`` ("dark", the default, or "bright") and optional
    ``half_width`` (pixels averaged on either side of the line, default 1;
    a larger value averages image noise down). ``image`` is
    ``(pixels, width, height)`` as returned by
    :func:`isophoricbrain.profile.load_grayscale`. Without an image every gap
    is listed in ``skipped``. The width is converted to millimetres along the
    direction of the line, so anisotropic pixels are handled.
    """
    points = parse_landmarks(landmarks)
    spacing = geometry.normalize_spacing(spacing_mm)
    measurements: List[Measurement] = []
    skipped: List[Skipped] = []
    if not isinstance(gaps, (list, tuple)):
        raise ValueError("gaps must be a list")
    for index, gap in enumerate(gaps):
        if not isinstance(gap, Mapping) or not isinstance(gap.get("measurement"), str):
            raise ValueError(f"gap {index + 1} must be an object with a measurement key")
        key = gap["measurement"]
        for field in ("from", "to"):
            if field not in gap:
                raise ValueError(f"gap {key}: {field!r} is required")
        polarity = gap.get("polarity", "dark")
        if polarity not in GAP_POLARITIES:
            raise ValueError(f'gap {key}: polarity must be "dark" or "bright"')
        half_width = gap.get("half_width", 1)
        if isinstance(half_width, bool) or not isinstance(half_width, int) or half_width < 0:
            raise ValueError(f"gap {key}: half_width must be a whole number, zero or greater")
        unknown = sorted(set(gap) - {"measurement", "from", "to", "polarity", "half_width"})
        if unknown:
            raise ValueError(f"gap {key}: unknown entry: " + ", ".join(unknown))
        try:
            a, a_name = _gap_point(gap["from"], points, f"gap {key}: from")
            b, b_name = _gap_point(gap["to"], points, f"gap {key}: to")
        except _MissingLandmark as error:
            skipped.append(Skipped(key, str(error)))
            continue
        if image is None:
            skipped.append(Skipped(key, "no image supplied; a gap is measured on the image"))
            continue
        pixels, width, height = image
        length_px = math.hypot(b[0] - a[0], b[1] - a[1])
        if length_px == 0:
            skipped.append(Skipped(key, "the two end points of the line coincide"))
            continue
        result = profile.gap_between_points(
            pixels, width, height, a, b, polarity=polarity, half_width=half_width
        )
        if not result.ok:
            skipped.append(Skipped(key, "gap not measured: " + result.reason))
            continue
        mm_per_px = geometry.distance_mm(a, b, spacing) / length_px
        measurements.append(
            Measurement(
                key=key,
                value=result.width_px * mm_per_px,
                unit=unit_for(key),
                method="gap",
                landmarks=(a_name, b_name),
                detail=(
                    f"{polarity} gap, half-height edges, width {result.width_px:.2f} px, "
                    f"contrast {result.contrast:.4g}"
                ),
            )
        )
    return MeasureResult(tuple(measurements), tuple(skipped))


def measure_rulers(
    rulers: Sequence[Mapping],
    landmarks: Mapping[str, Sequence[float]],
    spacing_mm,
) -> MeasureResult:
    """Straight-line distances between two points.

    ``rulers`` is a list of objects with ``measurement`` (the key to report),
    ``from`` and ``to`` (each a landmark name or ``[x, y]``). The distance is
    computed in millimetres, so anisotropic pixels are handled. Where the two
    points belong is the user's reading of the source of the reference value.
    """
    points = parse_landmarks(landmarks)
    spacing = geometry.normalize_spacing(spacing_mm)
    measurements: List[Measurement] = []
    skipped: List[Skipped] = []
    if not isinstance(rulers, (list, tuple)):
        raise ValueError("rulers must be a list")
    for index, ruler in enumerate(rulers):
        if not isinstance(ruler, Mapping) or not isinstance(ruler.get("measurement"), str):
            raise ValueError(f"ruler {index + 1} must be an object with a measurement key")
        key = ruler["measurement"]
        for field in ("from", "to"):
            if field not in ruler:
                raise ValueError(f"ruler {key}: {field!r} is required")
        unknown = sorted(set(ruler) - {"measurement", "from", "to"})
        if unknown:
            raise ValueError(f"ruler {key}: unknown entry: " + ", ".join(unknown))
        try:
            a, a_name = _gap_point(ruler["from"], points, f"ruler {key}: from")
            b, b_name = _gap_point(ruler["to"], points, f"ruler {key}: to")
        except _MissingLandmark as error:
            skipped.append(Skipped(key, str(error)))
            continue
        if a == b:
            skipped.append(Skipped(key, "the two end points of the line coincide"))
            continue
        measurements.append(
            Measurement(
                key=key,
                value=geometry.distance_mm(a, b, spacing),
                unit=unit_for(key),
                method="ruler",
                landmarks=(a_name, b_name),
            )
        )
    return MeasureResult(tuple(measurements), tuple(skipped))


def derive_ratios(measurements: Sequence[Measurement]) -> Tuple[Measurement, ...]:
    """Ratios in ``DERIVED_RATIOS`` whose two lengths are both in ``measurements``.

    A ratio that is already in ``measurements`` is left alone.
    """
    values = {item.key: item.value for item in measurements}
    ratios: List[Measurement] = []
    for key, numerator, denominator in DERIVED_RATIOS:
        if key in values or numerator not in values or denominator not in values:
            continue
        if values[denominator] == 0:
            continue
        ratios.append(
            Measurement(
                key=key,
                value=values[numerator] / values[denominator],
                unit=unit_for(key),
                method="ratio",
                landmarks=(numerator, denominator),
            )
        )
    return tuple(ratios)


def measure(
    landmarks: Optional[Mapping[str, Sequence[float]]] = None,
    spacing_mm=1.0,
    gaps: Optional[Sequence[Mapping]] = None,
    image: Optional[Tuple[object, int, int]] = None,
    values: Optional[Mapping[str, float]] = None,
    inferior_direction: Union[str, Sequence[float], None] = "down",
    rulers: Optional[Sequence[Mapping]] = None,
) -> MeasureResult:
    """Landmark, gap and ruler measurements and directly supplied values together.

    ``values`` maps measurement keys to numbers that the user measured some
    other way; they are passed through unchanged with method "supplied".
    A measurement key may come from one place only: a key that appears twice
    (for example both in ``values`` and derived from landmarks) is an error.
    Ratios in ``DERIVED_RATIOS`` are added when both of their lengths are
    present and the ratio was not supplied.
    """
    landmarks = landmarks or {}
    derived = measure_landmarks(landmarks, spacing_mm, inferior_direction)
    measured = measure_gaps(gaps or [], landmarks, spacing_mm, image)
    ruled = measure_rulers(rulers or [], landmarks, spacing_mm)
    supplied: List[Measurement] = []
    if values is not None and not isinstance(values, Mapping):
        raise ValueError("values must be an object of measurement key -> number")
    for key, value in (values or {}).items():
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        if not ok:
            raise ValueError(f"value for {key} must be a finite number")
        supplied.append(Measurement(str(key), float(value), unit_for(str(key)), "supplied"))
    measurements = (
        derived.measurements + measured.measurements + ruled.measurements + tuple(supplied)
    )
    seen = set()
    for item in measurements:
        if item.key in seen:
            raise ValueError(f"measurement {item.key} is given more than once")
        seen.add(item.key)
    measurements = measurements + derive_ratios(measurements)
    return MeasureResult(measurements, derived.skipped + measured.skipped + ruled.skipped)
