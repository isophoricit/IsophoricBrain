"""Build a result dictionary and render it as JSON or plain text.

Wording rule: the program never gives a verdict of its own. A value is
reported as "within the published range" or "outside the published cut-off",
always with the source. Words taken from a source are shown as the source's
wording.
"""

from __future__ import annotations

import json
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Union

from . import __version__
from .bern import BERN_MEASUREMENT_KEYS, CLASS_LABELS, BernResult, bern_from_measurements
from .measure import MeasureResult
from .references import CUTOFF_SYMBOLS, Comparison, Reference, compare, unit_for

SOFTWARE = "isophoricbrain"

NOTICE = (
    "This is not a medical device and does not diagnose. It does arithmetic on points and "
    "values supplied by the user and compares the results with published values."
)

GENERAL_CAVEATS = (
    "Landmark placement follows the user's reading of the cited papers; the program only "
    "does the arithmetic. The landmark definitions used by the source papers have not all "
    "been checked against the papers' supplements.",
    "Results depend on where the landmarks are put. A low-resolution or screen-captured "
    "image raises the measurement error.",
    "Reference rows with evidence 'abstract' were taken from the abstract of the source only.",
    "A value outside a published cut-off is a reason to ask a specialist to look at the "
    "images, and nothing more.",
)


def format_number(value: Optional[float]) -> str:
    """Short form of a table number, for example 4, 6.5 or 9.35."""
    if value is None:
        return ""
    return f"{value:g}"


def format_value(value: float, unit: str) -> str:
    """A measured value with two decimals and its unit."""
    text = f"{value:.2f}"
    if unit in ("mm", "deg"):
        return f"{text} {unit}"
    return text


def _unit_suffix(unit: str) -> str:
    return f" {unit}" if unit in ("mm", "deg") else ""


def cutoff_text(reference: Reference) -> str:
    """The cut-off of a row as text, for example ``<= 4.0 mm``."""
    if not reference.has_cutoff:
        return ""
    symbol = CUTOFF_SYMBOLS[reference.cutoff_direction]
    number = reference.cutoff_text or format_number(reference.cutoff)
    return f"{symbol} {number}{_unit_suffix(reference.unit)}"


def _shown(reference: Mapping[str, object], name: str) -> str:
    """A table number as written in the table, else in short form."""
    return str(reference.get("display", {}).get(name) or format_number(reference[name]))


def statement(comparison: Comparison) -> str:
    """One-line result of a comparison, with the source."""
    reference = comparison.reference
    if comparison.flagged is None:
        return f"no cut-off in the reference table for this row ({reference.citation})"
    if comparison.flagged:
        return f"outside the published cut-off ({cutoff_text(reference)}; {reference.citation})"
    return (
        f"within the published range (cut-off {cutoff_text(reference)}; {reference.citation})"
    )


def reference_to_dict(reference: Reference) -> Dict[str, object]:
    return {
        "id": reference.id,
        "measurement": reference.measurement,
        "unit": reference.unit,
        "population": reference.population,
        "mean": reference.mean,
        "sd": reference.sd,
        "cutoff": reference.cutoff,
        "cutoff_direction": reference.cutoff_direction,
        "meaning": reference.meaning,
        "citation": reference.citation,
        "url": reference.url,
        "evidence": reference.evidence,
        "notes": reference.notes,
        "display": {
            "mean": reference.mean_text,
            "sd": reference.sd_text,
            "cutoff": reference.cutoff_text,
        },
    }


def comparison_to_dict(comparison: Comparison) -> Dict[str, object]:
    return {
        "measurement": comparison.measurement,
        "value": comparison.value,
        "z_score": comparison.z_score,
        "outside_cutoff": comparison.flagged,
        "statement": statement(comparison),
        "reference": reference_to_dict(comparison.reference),
    }


def bern_to_dict(result: BernResult) -> Dict[str, object]:
    return {
        "points": result.points,
        "min_total": result.min_total,
        "max_total": result.max_total,
        "class_min": result.class_min,
        "class_max": result.class_max,
        "complete": result.complete,
        "items": [
            {
                "key": item.key,
                "label": item.label,
                "max_points": item.max_points,
                "present": item.present,
                "points": item.points,
                "value_mm": item.value_mm,
                "cutoff_mm": item.cutoff_mm,
            }
            for item in result.items
        ],
        "unassessed": list(result.unassessed),
        "caveats": list(result.caveats),
        "citation": result.citation,
        "url": result.url,
    }


def build_report(
    measurements: Union[MeasureResult, Mapping[str, float]],
    bern: Optional[BernResult] = None,
    findings: Optional[Mapping[str, Optional[bool]]] = None,
    spacing_mm: Optional[Sequence[float]] = None,
) -> Dict[str, object]:
    """Build the result dictionary.

    ``measurements`` is a :class:`isophoricbrain.measure.MeasureResult` or a
    plain mapping of measurement key -> value. Every value is compared with
    the reference table. The Bern score is included when ``bern`` is given, or
    else when ``findings`` or any of its three distance measurements are
    present; otherwise the ``bern`` entry is None.
    """
    if isinstance(measurements, MeasureResult):
        measured = [
            {
                "key": m.key,
                "value": m.value,
                "unit": m.unit,
                "method": m.method,
                "landmarks": list(m.landmarks),
                "detail": m.detail,
            }
            for m in measurements.measurements
        ]
        skipped = [{"key": s.key, "reason": s.reason} for s in measurements.skipped]
    else:
        measured = [
            {
                "key": key,
                "value": float(value),
                "unit": unit_for(key),
                "method": "supplied",
                "landmarks": [],
                "detail": "",
            }
            for key, value in measurements.items()
        ]
        skipped = []

    values = {entry["key"]: entry["value"] for entry in measured}
    comparisons: List[Dict[str, object]] = []
    for key, value in values.items():
        comparisons.extend(comparison_to_dict(c) for c in compare(key, value))
    outside = []
    for entry in comparisons:
        if entry["outside_cutoff"] and entry["measurement"] not in outside:
            outside.append(entry["measurement"])
    without_reference = [
        key for key in values if not any(c["measurement"] == key for c in comparisons)
    ]

    if bern is None:
        has_findings = any(value is not None for value in (findings or {}).values())
        if has_findings or any(key in values for key in BERN_MEASUREMENT_KEYS):
            bern = bern_from_measurements(values, findings)

    return {
        "software": SOFTWARE,
        "version": __version__,
        "notice": NOTICE,
        "spacing_mm": list(spacing_mm) if spacing_mm is not None else None,
        "measurements": measured,
        "skipped": skipped,
        "comparisons": comparisons,
        "outside_published_cutoff": outside,
        "without_reference": without_reference,
        "bern": bern_to_dict(bern) if bern is not None else None,
        "caveats": list(GENERAL_CAVEATS),
    }


def render_json(report: Mapping[str, object]) -> str:
    return json.dumps(report, indent=2)


def reference_lines(reference: Mapping[str, object], indent: str = "  ") -> List[str]:
    """Plain-text lines describing one reference row (given as a dictionary)."""
    unit = str(reference["unit"])
    lines = []
    if reference["population"]:
        lines.append(f"{indent}population: {reference['population']}")
    if reference["mean"] is not None:
        text = f"{indent}mean {_shown(reference, 'mean')}"
        if reference["sd"] is not None:
            text += f", SD {_shown(reference, 'sd')}"
        lines.append(text + _unit_suffix(unit))
    if reference["cutoff"] is not None:
        symbol = CUTOFF_SYMBOLS[str(reference["cutoff_direction"])]
        text = f"{indent}cut-off: {symbol} {_shown(reference, 'cutoff')}{_unit_suffix(unit)}"
        lines.append(text)
        if reference["meaning"]:
            lines.append(f"{indent}source wording for values past the cut-off: {reference['meaning']}")
    if reference["notes"]:
        lines.append(f"{indent}note: {reference['notes']}")
    lines.append(f"{indent}source: {reference['citation']}")
    lines.append(f"{indent}        {reference['url']}")
    lines.append(f"{indent}evidence: {reference['evidence']}")
    return lines


def render_references_text(references: Iterable[Reference]) -> str:
    """The reference table as plain text, one block per row."""
    lines: List[str] = []
    count = 0
    for reference in references:
        count += 1
        lines.append(f"{reference.measurement}  [{reference.id}]")
        lines.extend(reference_lines(reference_to_dict(reference)))
        lines.append("")
    lines.append(f"{count} reference row(s).")
    return "\n".join(lines)


def comparison_lines(entry: Mapping[str, object], indent: str = "  ") -> List[str]:
    """Plain-text lines for one comparison dictionary."""
    reference = entry["reference"]
    unit = str(reference["unit"])
    lines = [f"{indent}- {entry['statement']}"]
    inner = indent + "    "
    if entry["outside_cutoff"] and reference["meaning"]:
        lines.append(f"{inner}source wording: {reference['meaning']}")
    if entry["z_score"] is not None:
        text = (
            f"{inner}z-score {entry['z_score']:+.2f} against mean "
            f"{_shown(reference, 'mean')}, SD {_shown(reference, 'sd')}"
            f"{_unit_suffix(unit)}"
        )
        if reference["population"]:
            text += f" ({reference['population']})"
        lines.append(text)
    if reference["notes"]:
        lines.append(f"{inner}note: {reference['notes']}")
    lines.append(f"{inner}evidence: {reference['evidence']}; {reference['url']}")
    return lines


def render_comparisons_text(
    measurement: str, value: float, comparisons: Sequence[Comparison]
) -> str:
    """Plain text for one value compared with its reference rows."""
    lines = [f"{measurement} = {format_value(value, unit_for(measurement))}"]
    for comparison in comparisons:
        lines.extend(comparison_lines(comparison_to_dict(comparison)))
    lines.append("")
    lines.append(NOTICE)
    return "\n".join(lines)


def bern_lines(bern: Mapping[str, object]) -> List[str]:
    """Plain-text lines for a Bern result dictionary."""
    lines = [f"Bern score ({bern['citation']}; {bern['url']})"]
    for item in bern["items"]:
        if item["present"] is None:
            state = f"not assessed (would add {item['max_points']})"
        else:
            if item["cutoff_mm"] is not None:
                state = "criterion met" if item["present"] else "criterion not met"
            else:
                state = "present" if item["present"] else "absent"
            if item["value_mm"] is not None:
                state += f" ({item['value_mm']:.2f} mm)"
            state += f", {item['points']} of {item['max_points']}"
        lines.append(f"  {item['label']}: {state}")
    lines.append(f"  Points from assessed items: {bern['points']}")
    if bern["complete"]:
        lines.append(f"  Total: {bern['min_total']}")
        lines.append(f"  Class: {CLASS_LABELS[str(bern['class_min'])]}")
    else:
        lines.append(f"  Total: between {bern['min_total']} and {bern['max_total']}")
        if bern["class_min"] == bern["class_max"]:
            lines.append(
                f"  Class: {CLASS_LABELS[str(bern['class_min'])]}, "
                "whatever the unassessed items turn out to be"
            )
        else:
            lines.append(
                f"  Class if all unassessed items are absent: {CLASS_LABELS[str(bern['class_min'])]}"
            )
            lines.append(
                f"  Class if all unassessed items are present: {CLASS_LABELS[str(bern['class_max'])]}"
            )
    lines.append("  Caveats:")
    lines.extend(f"  - {caveat}" for caveat in bern["caveats"])
    return lines


def render_bern_text(result: BernResult) -> str:
    """Plain text for a Bern result on its own."""
    return "\n".join(bern_lines(bern_to_dict(result)) + ["", NOTICE])


def render_text(report: Mapping[str, object]) -> str:
    """Plain text for a report dictionary from :func:`build_report`."""
    lines = [f"{report['software']} {report['version']}", str(report["notice"]), ""]
    spacing = report.get("spacing_mm")
    if spacing:
        lines.append(f"Pixel spacing: {format_number(spacing[0])} x {format_number(spacing[1])} mm")
        lines.append("")

    lines.append("Measurements")
    if not report["measurements"]:
        lines.append("  none")
    width = max((len(m["key"]) for m in report["measurements"]), default=0)
    for m in report["measurements"]:
        if m["method"] == "landmarks":
            origin = "from landmarks: " + ", ".join(m["landmarks"])
        elif m["method"] == "gap":
            origin = "on the image from " + " to ".join(m["landmarks"]) + "; " + m["detail"]
        else:
            origin = "supplied value"
        lines.append(f"  {m['key']:<{width}}  {format_value(m['value'], m['unit']):>11}  ({origin})")
    lines.append("")

    if report["skipped"]:
        lines.append("Not measured")
        lines.extend(f"  {s['key']}: {s['reason']}" for s in report["skipped"])
        lines.append("")

    lines.append("Comparison with published values")
    if not report["comparisons"]:
        lines.append("  none")
    by_key: Dict[str, List[Mapping[str, object]]] = {}
    for entry in report["comparisons"]:
        by_key.setdefault(entry["measurement"], []).append(entry)
    for key, entries in by_key.items():
        unit = str(entries[0]["reference"]["unit"])
        lines.append(f"  {key} = {format_value(entries[0]['value'], unit)}")
        for entry in entries:
            lines.extend(comparison_lines(entry, indent="    "))
    for key in report["without_reference"]:
        lines.append(f"  {key}: no row in the reference table")
    lines.append("")

    if report["outside_published_cutoff"]:
        lines.append("Outside a published cut-off (worth a specialist's look)")
        lines.extend(f"  {key}" for key in report["outside_published_cutoff"])
    else:
        lines.append("No measurement is outside a published cut-off in the reference table.")
    lines.append("")

    if report["bern"] is not None:
        lines.extend(bern_lines(report["bern"]))
        lines.append("")

    lines.append("Caveats")
    lines.extend(f"  - {caveat}" for caveat in report["caveats"])
    return "\n".join(lines)
