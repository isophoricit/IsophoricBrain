"""Turn a landmarks document into a report.

A landmarks document is the JSON object described in the README: landmark
points, gap lines, ruler lines, the pixel spacing, directly supplied values
and the Bern score findings. The command line and the measuring screen both
go through :func:`measure_document`, so they give the same numbers.
"""

from __future__ import annotations

import math
from typing import Dict, Mapping, Optional, Sequence, Tuple

from . import geometry, margins, measure, report, titles

KNOWN_ENTRIES = (
    "landmarks",
    "gaps",
    "rulers",
    "spacing_mm",
    "values",
    "findings",
    "inferior_direction",
    "age_years",
    "sex",
    "placed_by_program",
    "placement",
    "slice",
    "comment",
)

# The entries of ``placement`` (see FindResult.placement) and of ``slice``,
# with the types each may have. All of them may be left out or null.
_NUMBER = (int, float)
PLACEMENT_ENTRIES = {
    "average": str,
    "match": _NUMBER,
    "edge_agreement": _NUMBER,
    "weak": bool,
    "on_edges_alone": bool,
    "from_two_points": bool,
    "pixels_per_mm": _NUMBER,
    "uncertain": list,
    # what raises the finding "this place does not look like the average" (see unlike.py)
    "no_border": list,
    "reaches_lower": list,
}
SLICE_ENTRIES = {
    "off_midline_mm": _NUMBER,
    "off_midline_from_mm": _NUMBER,
    # which picture of the scan file the points lie on (see volume.cut_again)
    "number": _NUMBER,
    "along_plane": bool,
    "width": int,
    "height": int,
}

NO_SPACING_REASON = "no pixel size given; a length in millimetres needs it"

NO_SPACING_CAVEAT = (
    "No pixel size was given, so lengths in millimetres were not computed. Angles and "
    "ratios were computed taking the pixels as square."
)

PLACED_BY_PROGRAM_CAVEAT = (
    "Placed by the program's landmark finder and not moved by a person since: {names}. "
    "The finder lays an average adult brain over the picture; check these against the "
    "picture before relying on the numbers that rest on them."
)

# Methods whose millimetre values come from pixel positions.
_FROM_PIXELS = ("landmarks", "gap", "ruler")


def check_document(data) -> None:
    """Raise ValueError when ``data`` is not a well-formed landmarks document."""
    if not isinstance(data, dict):
        raise ValueError("the landmarks file must hold a JSON object")
    unknown = sorted(set(data) - set(KNOWN_ENTRIES))
    if unknown:
        raise ValueError("unknown entry in the landmarks file: " + ", ".join(unknown))
    findings = data.get("findings")
    if findings is not None and not isinstance(findings, dict):
        raise ValueError("findings must be an object of Bern item -> true, false or null")
    for key, value in (findings or {}).items():
        if value is not None and not isinstance(value, bool):
            raise ValueError(f"finding {key} must be true, false or null")
    age = data.get("age_years")
    if age is not None and (isinstance(age, bool) or not isinstance(age, (int, float))):
        raise ValueError("age_years must be a number")
    sex = data.get("sex")
    if sex is not None and sex not in ("", "female", "male"):
        raise ValueError('sex must be "female" or "male"')
    placed = data.get("placed_by_program")
    if placed is not None and (
        not isinstance(placed, list) or not all(isinstance(name, str) for name in placed)
    ):
        raise ValueError("placed_by_program must be a list of landmark names and gap measurement keys")
    _check_entries(data.get("placement"), "placement", PLACEMENT_ENTRIES)
    _check_entries(data.get("slice"), "slice", SLICE_ENTRIES)
    placement = data.get("placement") or {}
    if placement.get("average") not in (None, "", *margins.KINDS):
        raise ValueError("placement: average must be one of " + ", ".join(margins.KINDS))
    for entry in ("uncertain", "no_border", "reaches_lower"):
        if not all(isinstance(name, str) for name in placement.get(entry) or []):
            raise ValueError(f"placement: {entry} must be a list of landmark names")


def _check_entries(entries, name: str, allowed) -> None:
    if entries is None:
        return
    if not isinstance(entries, dict):
        raise ValueError(f"{name} must be an object")
    unknown = sorted(set(entries) - set(allowed))
    if unknown:
        raise ValueError(f"{name}: unknown entry: " + ", ".join(unknown))
    for key, value in entries.items():
        if value is None:
            continue
        kind = allowed[key]
        ok = isinstance(value, kind) and (kind is bool or not isinstance(value, bool))
        if ok and kind is _NUMBER:
            ok = math.isfinite(value) and (value >= 0 or key in ("match", "edge_agreement"))
        if not ok:
            raise ValueError(f"{name}: {key} is not of the right kind")


def measure_document(
    data: Mapping[str, object],
    spacing: Optional[Sequence[float]] = None,
    image: Optional[Tuple[object, int, int]] = None,
    require_spacing: bool = True,
) -> Dict[str, object]:
    """Measure a landmarks document and return the report dictionary.

    ``spacing`` overrides ``spacing_mm`` in the document. ``image`` is
    ``(pixels, width, height)`` for the gap measurements.

    With ``require_spacing=False`` a document without a pixel size is still
    measured: angles and ratios are reported, with the pixels taken as
    square, and every length that would have come from pixel positions is
    listed as not measured. Values supplied directly are kept as they are.
    """
    check_document(data)
    if spacing is not None:
        spacing = geometry.normalize_spacing(spacing)
    elif data.get("spacing_mm") is not None:
        spacing = geometry.normalize_spacing(data["spacing_mm"])
    elif require_spacing:
        raise ValueError("no pixel spacing: give --spacing MM or spacing_mm in the landmarks file")

    result = measure.measure(
        landmarks=data.get("landmarks") or {},
        spacing_mm=spacing if spacing is not None else 1.0,
        gaps=data.get("gaps") or [],
        image=image,
        values=data.get("values"),
        inferior_direction=data.get("inferior_direction", "down"),
        rulers=data.get("rulers") or [],
    )
    placed = placed_by_program(data)
    worked_out = margins.work_out(result, data, placed, spacing, image)
    if spacing is None:
        result = _without_lengths(result)
    built = report.build_report(
        result,
        findings=data.get("findings"),
        spacing_mm=spacing,
        age_years=data.get("age_years"),
        sex=data.get("sex") or None,
        margins=worked_out,
        checks=margins.placement_checks(data, placed, spacing),
        placement=data.get("placement"),
        placed=placed,
    )
    if spacing is None:
        built["caveats"] = [NO_SPACING_CAVEAT] + list(built["caveats"])
    built["placed_by_program"] = placed
    if placed:
        built["caveats"] = [PLACED_BY_PROGRAM_CAVEAT.format(names=titles.listed(placed))] + list(built["caveats"])
    return built


def placed_by_program(data: Mapping[str, object]) -> list:
    """The names in ``placed_by_program`` that are still in the document.

    A name counts when the document holds a landmark of that name or a gap
    line for that measurement key.
    """
    present = set(data.get("landmarks") or {})
    present.update(str(gap.get("measurement")) for gap in data.get("gaps") or [] if isinstance(gap, dict))
    return [name for name in data.get("placed_by_program") or [] if name in present]


def _without_lengths(result: measure.MeasureResult) -> measure.MeasureResult:
    kept = []
    skipped = list(result.skipped)
    for item in result.measurements:
        if item.unit == "mm" and item.method in _FROM_PIXELS:
            skipped.append(measure.Skipped(item.key, NO_SPACING_REASON))
        else:
            kept.append(item)
    return measure.MeasureResult(tuple(kept), tuple(skipped))
