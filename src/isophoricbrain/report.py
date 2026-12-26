"""Build a result dictionary and render it as JSON or plain text.

Wording rule: the program never gives a verdict of its own. A value is
reported as "within the published range" or "outside the published cut-off",
always with the source. Words taken from a source are shown as the source's
wording.
"""

from __future__ import annotations

import json
import math
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Union

from . import __version__, margins as margin_module, titles, unlike
from .bern import BERN_MEASUREMENT_KEYS, CLASS_LABELS, BernResult, bern_from_measurements
from .bern import ITEMS as BERN_ITEMS
from .leads import (
    LEADS_NOTE,
    NOT_GIVEN_NOTE,
    ORDER_NOTE,
    STATUS_BELOW_SCORE,
    STATUS_LEAD,
    STATUS_NOT_CHECKED,
    STATUS_WITHIN,
)
from .leads import WHY_NOT_GIVEN, WHY_OTHER_PERSON, build_leads, summary_line
from .measure import MeasureResult
from .references import CUTOFF_SYMBOLS, SEXES, Comparison, Reference, compare, unit_for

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


def statement(comparison: Comparison, applies: Optional[bool] = True) -> str:
    """One-line result of a comparison, with the source.

    ``applies`` is the answer of :meth:`Reference.applies_to` for the person
    scanned: False when the row is for another age or sex, None when the row
    is for an age range or a sex that was not given.
    """
    reference = comparison.reference
    if applies is False:
        return (
            f"not applied: this row is for {reference.restriction_text} "
            f"({reference.citation})"
        )
    if applies is None:
        return (
            f"not used: this row is for {reference.restriction_text}, and the age or sex "
            f"was not given ({reference.citation})"
        )
    if comparison.flagged is None:
        text = f"no cut-off in the reference table for this row ({reference.citation})"
    elif comparison.flagged:
        text = f"outside the published cut-off ({cutoff_text(reference)}; {reference.citation})"
    else:
        text = f"within the published range (cut-off {cutoff_text(reference)}; {reference.citation})"
    return text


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
        "condition": reference.condition,
        "age_min": reference.age_min,
        "age_max": reference.age_max,
        "sex": reference.sex,
        "for_whom": reference.restriction_text,
        "weight": reference.weight,
        "display": {
            "mean": reference.mean_text,
            "sd": reference.sd_text,
            "cutoff": reference.cutoff_text,
        },
    }


def comparison_to_dict(
    comparison: Comparison,
    age_years: Optional[float] = None,
    sex: Optional[str] = None,
    margin: Optional[margin_module.Margin] = None,
    check: Optional[Mapping[str, str]] = None,
) -> Dict[str, object]:
    """One comparison as a dictionary.

    With the ``margin`` of the value and what the checks of its placement
    said, ``reading`` tells whether the value is past the cut-off (or inside
    it) by more than it can be off. It is None for a row that has no cut-off
    or is not used.
    """
    reference = comparison.reference
    applies = reference.applies_to(age_years, sex)
    reading = None
    if margin is not None and check is not None and applies is True and comparison.flagged is not None:
        reading = margin_module.reading(comparison.value, reference.cutoff, comparison.flagged, margin, check)
    return {
        "measurement": comparison.measurement,
        "value": comparison.value,
        "z_score": comparison.z_score,
        "outside_cutoff": comparison.flagged,
        "applies": applies,
        "statement": statement(comparison, applies),
        "margin_text": margin_module.margin_text(margin, reference.unit) if margin is not None else "",
        "reading": reading,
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
    age_years: Optional[float] = None,
    sex: Optional[str] = None,
    margins: Optional[Mapping[str, margin_module.Margin]] = None,
    checks: Optional[Mapping[str, object]] = None,
    placement: Optional[Mapping[str, object]] = None,
    placed: Sequence[str] = (),
) -> Dict[str, object]:
    """Build the result dictionary.

    ``measurements`` is a :class:`isophoricbrain.measure.MeasureResult` or a
    plain mapping of measurement key -> value. Every value is compared with
    the reference table. The Bern score is included when ``bern`` is given, or
    else when ``findings`` or any of its three distance measurements are
    present; otherwise the ``bern`` entry is None.

    ``age_years`` and ``sex`` ("female" or "male") describe the person
    scanned. A reference row that is for another age or sex is not applied.
    The ``leads`` entry groups the findings by the condition the sources
    link them to (see :mod:`isophoricbrain.leads`).

    ``margins`` (:func:`isophoricbrain.margins.work_out`) says how far each
    value can be off and ``checks``
    (:func:`isophoricbrain.margins.placement_checks`) how the placement did.
    :func:`isophoricbrain.document.measure_document` gives both. A value
    without a margin is reported as "margin not known", with the reason.

    ``placement`` is the entry of that name of the landmarks document and
    ``placed`` names the points still as the program put them. From them come
    the ``unlike_average`` entry, the places that do not look like the average
    (:mod:`isophoricbrain.unlike`; None when the program placed no point), and
    the line of that name with each measurement that rests on such a place.
    They are an addition: no other entry depends on them.
    """
    if age_years is not None:
        age_years = float(age_years)
        if not math.isfinite(age_years) or age_years < 0 or age_years > 130:
            raise ValueError("age_years must be between 0 and 130")
    if sex is not None and sex not in SEXES:
        raise ValueError(f"sex must be one of {', '.join(SEXES)}")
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

    checks = checks if checks is not None else margin_module.placement_checks({}, ())
    of_value, check_of = {}, {}
    for entry in measured:
        key, method = entry["key"], entry["method"]
        margin = (margins or {}).get(key)
        if margin is None:
            supplied = method == "supplied"
            margin = margin_module.Margin(
                None,
                reason=margin_module.SUPPLIED_REASON if supplied else margin_module.NOT_WORKED_OUT_REASON,
            )
            check = {
                "status": margin_module.CHECK_NOT_APPLICABLE if supplied else margin_module.CHECK_NOT_MADE,
                "text": "not applicable to a supplied value" if supplied else "how the points were placed is not known",
            }
        else:
            check = margin_module.value_check(method, margin, checks)
        of_value[key], check_of[key] = margin, check
        entry["margin"] = {
            "value": margin.value,
            "at_least": margin.at_least,
            "text": margin_module.margin_text(margin, entry["unit"]),
            "basis": margin_module.margin_basis(margin),
            "points": [
                {"name": one.name, "placed_by_program": one.by_program, "off_by_mm": one.value}
                for one in margin.points
            ]
            if spacing_mm is not None
            else [],
        }
        entry["check"] = check
    rests_on = {key: [one.name for one in margin.points if one.by_program] for key, margin in of_value.items()}
    places = unlike.section(placement, placed, rests_on)
    for entry in measured:
        entry["unlike_average"] = unlike.measurement_line(places, entry["key"])

    values = {entry["key"]: entry["value"] for entry in measured}
    comparisons: List[Dict[str, object]] = []
    for key, value in values.items():
        comparisons.extend(
            comparison_to_dict(c, age_years, sex, of_value[key], check_of[key]) for c in compare(key, value)
        )
    outside = []
    for entry in comparisons:
        # A row for another age or sex, or for one that was not given, does
        # not put a measurement outside a cut-off.
        if entry["applies"] is not True:
            continue
        if entry["outside_cutoff"] and entry["measurement"] not in outside:
            outside.append(entry["measurement"])
    without_reference = [
        key for key in values if not any(c["measurement"] == key for c in comparisons)
    ]

    if bern is None:
        has_findings = any(value is not None for value in (findings or {}).values())
        if has_findings or any(key in values for key in BERN_MEASUREMENT_KEYS):
            bern = bern_from_measurements(values, findings)

    bern_dict = bern_to_dict(bern) if bern is not None else None
    if bern_dict is not None:
        # An item met or missed by less than the value can be off is as open as the value itself.
        for item, (_, _, _, cutoff, key) in zip(bern_dict["items"], BERN_ITEMS):
            if key in values and item["value_mm"] == values[key]:
                item["reading"] = margin_module.reading(
                    values[key], cutoff, bool(item["present"]), of_value[key], check_of[key]
                )
    return {
        "software": SOFTWARE,
        "version": __version__,
        "notice": NOTICE,
        "spacing_mm": list(spacing_mm) if spacing_mm is not None else None,
        "person": {"age_years": age_years, "sex": sex},
        "unlike_average": places,
        "measurements": measured,
        "skipped": skipped,
        "comparisons": comparisons,
        "outside_published_cutoff": outside,
        "outside_readings": {key: _strongest_reading(comparisons, key) for key in outside},
        "placement_checks": {name: checks[name] for name in ("failed", "doubts", "passed", "not_made", "uncertain")},
        "margins_note": margin_module.MARGINS_NOTE,
        "take_over_note": margin_module.TAKE_OVER_NOTE,
        "without_reference": without_reference,
        "bern": bern_dict,
        "leads": build_leads(comparisons, skipped, bern_dict),
        "leads_note": LEADS_NOTE,
        "caveats": list(GENERAL_CAVEATS),
    }


def _strongest_reading(comparisons: Sequence[Mapping[str, object]], key: str) -> Optional[Dict[str, str]]:
    """The reading of a value that is past several cut-offs: the one for the cut-off it is furthest past.

    A failed check comes first for every cut-off alike. A value past one
    cut-off by more than its margin is past that one, whatever the others.
    """
    order = (
        margin_module.SYSTEM_ERROR,
        margin_module.BEYOND_MARGIN,
        margin_module.WITHIN_MARGIN,
        margin_module.NOT_KNOWN,
    )
    found = [
        entry["reading"]
        for entry in comparisons
        if entry["measurement"] == key and entry["outside_cutoff"] and entry["reading"] is not None
    ]
    # With the margin not known, "within" holds for the nearer cut-offs only.
    if any(one["code"] == margin_module.NOT_KNOWN for one in found):
        order = (margin_module.SYSTEM_ERROR, margin_module.NOT_KNOWN)
        found = [one for one in found if one["code"] in order]
    return min(found, key=lambda one: order.index(one["code"])) if found else None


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
        if reference.get("condition"):
            lines.append(f"{indent}lead for the clinician: {reference['condition']}")
    if reference.get("for_whom"):
        lines.append(f"{indent}row is for: {reference['for_whom']}")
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
    if entry.get("applies", True) is not True:
        lines.append(f"{inner}evidence: {reference['evidence']}; {reference['url']}")
        return lines
    if entry.get("reading"):
        lines.append(f"{inner}{entry['reading']['text']}")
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


def row_list(ids: Sequence[str], most: int = 6) -> str:
    """Row ids as one phrase; a long run is cut to its first three and a count."""
    ids = [str(item) for item in ids]
    if len(ids) <= most:
        return ", ".join(ids)
    return ", ".join(ids[:3]) + f" and {len(ids) - 3} more"


def comparisons_block(entries: Sequence[Mapping[str, object]], indent: str = "  ") -> List[str]:
    """Plain-text lines for the comparisons of one measurement.

    The rows that are used come first, each in full. The rows for another age
    or sex, and the rows for an age or sex that was not given, follow as one
    line each kind, by row id, so a long run of age rows stays readable.
    """
    lines: List[str] = []
    other, not_given = [], []
    for entry in entries:
        applies = entry.get("applies", True)
        if applies is False:
            other.append(str(entry["reference"]["id"]))
        elif applies is None:
            not_given.append(str(entry["reference"]["id"]))
        else:
            lines.extend(comparison_lines(entry, indent=indent))
    if other:
        lines.append(f"{indent}- not applied, rows for another age or sex: {row_list(other)}")
    if not_given:
        lines.append(
            f"{indent}- not used, rows for a set age or sex that was not given: "
            f"{row_list(not_given)}"
        )
    return lines


def render_comparisons_text(
    measurement: str, value: float, comparisons: Sequence[Comparison]
) -> str:
    """Plain text for one value compared with its reference rows."""
    lines = [f"{measurement} = {format_value(value, unit_for(measurement))}"]
    lines.extend(comparisons_block([comparison_to_dict(c) for c in comparisons]))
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
            if item.get("reading"):
                state += f"; {item['reading']['text']}"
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


def _with_margin(value: float, unit: str, margin_text: str) -> str:
    """A value with its margin, for example ``6.02 mm +/- 0.5 mm``."""
    shown = format_value(value, unit)
    if not margin_text:
        return shown
    return f"{shown} {margin_text}" if margin_text.startswith("+/-") else f"{shown} ({margin_text})"


def _lead_entry_lines(entry: Mapping[str, object], indent: str) -> List[str]:
    value = _with_margin(entry["value"], str(entry["unit"]), str(entry.get("margin_text") or ""))
    text = f"{indent}- {entry['measurement']} = {value} (cut-off {entry['cutoff_text']})"
    lines = [text]
    inner = indent + "  "
    if entry.get("reading"):
        lines.append(f"{inner}{entry['reading']['text']}")
    if entry["source_wording"]:
        lines.append(f"{inner}source wording: {entry['source_wording']}")
    if entry["population"]:
        lines.append(f"{inner}source wording for the group studied: {entry['population']}")
    if entry.get("notes"):
        lines.append(f"{inner}note: {entry['notes']}")
    lines.append(f"{inner}{entry['citation']} (evidence: {entry['evidence']}); {entry['url']}")
    return lines


def lead_lines(lead: Mapping[str, object], indent: str = "  ") -> List[str]:
    """Plain-text lines for one lead dictionary of a report."""
    lines = [f"{indent}{lead['condition']}", f"{indent}  {summary_line(lead)}"]
    inner = indent + "    "
    if lead["past_cutoff"]:
        lines.append(f"{indent}  Past a published cut-off:")
        for entry in lead["past_cutoff"]:
            lines.extend(_lead_entry_lines(entry, inner))
    if lead["judged_by_eye"]:
        lines.append(f"{indent}  Judged by eye and marked present:")
        for entry in lead["judged_by_eye"]:
            lines.append(f"{inner}- {entry['label']}")
            lines.append(f"{inner}  source wording: {entry['source_wording']}")
            lines.append(f"{inner}  {entry['citation']} (evidence: {entry['evidence']}); {entry['url']}")
    if lead["within_cutoff"]:
        lines.append(f"{indent}  Within the published cut-off:")
        for entry in lead["within_cutoff"]:
            lines.append(
                f"{inner}- {entry['measurement']} = "
                f"{_with_margin(entry['value'], str(entry['unit']), str(entry.get('margin_text') or ''))} "
                f"(cut-off {entry['cutoff_text']}; {entry['citation']})"
            )
            if entry.get("reading"):
                lines.append(f"{inner}  {entry['reading']['text']}")
    if lead["not_measured"]:
        lines.append(
            f"{indent}  Not measured, so not ruled in or out: "
            + ", ".join(str(item["measurement"]) for item in lead["not_measured"])
        )
    if lead["not_for_this_person"]:
        rows = row_list([str(entry["row"]) for entry in lead["not_for_this_person"]])
        lines.append(f"{indent}  Rows for another age or sex, not applied: {rows}")
    if lead.get("age_or_sex_not_given"):
        lines.append(f"{indent}  {not_given_line(lead)}")
    bern = lead["bern"]
    if bern is not None:
        if bern["complete"]:
            lines.append(
                f"{indent}  Bern score: {bern['min_total']} ({CLASS_LABELS[str(bern['class_min'])]})"
            )
        else:
            lines.append(
                f"{indent}  Bern score: between {bern['min_total']} and {bern['max_total']}; "
                "see the Bern score section"
            )
    return lines


def not_given_line(lead: Mapping[str, object]) -> str:
    """One line naming the rows of a lead that wait on the age or sex."""
    entries = lead.get("age_or_sex_not_given") or []
    past = sum(1 for entry in entries if entry.get("past"))
    rows = row_list([str(entry["row"]) for entry in entries])
    verb = "is" if past == 1 else "are"
    return (
        f"Rows for a set age or sex, not used because it was not given "
        f"({past} of {len(entries)} {verb} past the cut-off of the row): {rows}"
    )


def leads_lines(report: Mapping[str, object]) -> List[str]:
    """Plain-text lines for the leads section of a report."""
    leads = report.get("leads") or []
    lines = ["Leads for the clinician", f"  {report.get('leads_note', LEADS_NOTE)}"]
    found = [lead for lead in leads if lead["status"] == STATUS_LEAD]
    within = [lead for lead in leads if lead["status"] == STATUS_WITHIN]
    not_checked = [lead for lead in leads if lead["status"] == STATUS_NOT_CHECKED]
    waiting = [lead for lead in not_checked if lead.get("why_not_checked") == WHY_NOT_GIVEN]
    other_person = [lead for lead in not_checked if lead.get("why_not_checked") == WHY_OTHER_PERSON]
    unchecked = [lead for lead in not_checked if lead not in waiting and lead not in other_person]
    if not found:
        lines.append("  No measurement taken is past a cut-off that a source links to a condition.")
    else:
        lines.append(f"  {ORDER_NOTE}")
    for number, lead in enumerate(found, start=1):
        lines.append("")
        block = lead_lines(lead, indent="     ")
        block[0] = f"  {number}. " + block[0].strip()
        lines.extend(block)
    below = [lead for lead in leads if lead["status"] == STATUS_BELOW_SCORE]
    if below:
        lines.append("")
        lines.append("  Findings below the threshold of a published score, not counted as a lead:")
        for lead in below:
            lines.append(f"    {lead['score']['note']}")
            lines.extend(lead_lines(lead, indent="    "))
    if within:
        lines.append("")
        lines.append("  Checked, with nothing past a published cut-off:")
        for lead in within:
            taken = ", ".join(str(key) for key in lead["measurements_checked"])
            line = f"    - {lead['condition']} (taken: {taken}"
            if lead["not_measured"]:
                line += "; not measured: " + ", ".join(
                    str(item["measurement"]) for item in lead["not_measured"]
                )
            lines.append(line + ")")
    if waiting:
        lines.append("")
        lines.append("  Not checked, because the rows are for a set age or sex that was not given:")
        lines.append(f"    {NOT_GIVEN_NOTE}")
        for lead in waiting:
            lines.append(f"    - {lead['condition']}")
            lines.append(f"      {not_given_line(lead)}")
    if other_person:
        lines.append("")
        lines.append("  Not checked, because the rows are for another age or sex:")
        for lead in other_person:
            lines.append(f"    - {lead['condition']}")
    if unchecked:
        lines.append("")
        lines.append("  Not checked, because none of their measurements was taken:")
        for lead in unchecked:
            needs = ", ".join(str(key) for key in lead["measurements_in_table"])
            lines.append(f"    - {lead['condition']} (needs: {needs})")
    return lines


def render_bern_text(result: BernResult) -> str:
    """Plain text for a Bern result on its own."""
    return "\n".join(bern_lines(bern_to_dict(result)) + ["", NOTICE])


def check_lines(report: Mapping[str, object]) -> List[str]:
    """Plain-text lines for the checks of the placement and the slice."""
    checks = report["placement_checks"]
    lines = []
    for name, word in (("failed", "FAILED"), ("doubts", "doubt"), ("passed", "passed"), ("not_made", "not made")):
        lines.extend(f"  {word}: {item['text']}" for item in checks[name])
    if checks["uncertain"]:
        lines.append("  doubt: the program was not certain of " + titles.quoted(checks["uncertain"]))
    return lines


def render_text(report: Mapping[str, object]) -> str:
    """Plain text for a report dictionary from :func:`build_report`."""
    lines = [f"{report['software']} {report['version']}", str(report["notice"]), ""]
    spacing = report.get("spacing_mm")
    if spacing:
        lines.append(f"Pixel spacing: {format_number(spacing[0])} x {format_number(spacing[1])} mm")
        lines.append("")
    person = report.get("person") or {}
    if person.get("age_years") is not None or person.get("sex"):
        parts = []
        if person.get("age_years") is not None:
            parts.append(f"age {format_number(person['age_years'])}")
        if person.get("sex"):
            parts.append(str(person["sex"]))
        lines.append("Person scanned: " + ", ".join(parts))
        lines.append("")

    if report.get("unlike_average"):
        lines.extend(unlike.lines(report["unlike_average"]))
        lines.append("")

    lines.append("Measurements")
    if not report["measurements"]:
        lines.append("  none")
    width = max((len(m["key"]) for m in report["measurements"]), default=0)
    for m in report["measurements"]:
        if m["method"] == "landmarks":
            origin = "from landmarks: " + titles.listed(m["landmarks"])
        elif m["method"] == "gap":
            origin = "on the image from " + " to ".join(map(titles.any_title, m["landmarks"])) + "; " + m["detail"]
        elif m["method"] == "ruler":
            origin = "straight line from " + " to ".join(map(titles.any_title, m["landmarks"]))
        elif m["method"] == "ratio":
            origin = " divided by ".join(map(titles.any_title, m["landmarks"]))
        else:
            origin = "supplied value"
        lines.append(
            f"  {m['key']:<{width}}  {format_value(m['value'], m['unit']):>11}  {m['margin']['text']}  ({origin})"
        )
        if m.get("unlike_average"):
            lines.append(f"      look first: {m['unlike_average']}")
        lines.append(f"      margin: {m['margin']['basis']}")
        lines.append(f"      check: {m['check']['text']}")
    lines.append("")

    if report["measurements"]:
        lines.append("System errors: checks of the placement and the slice")
        lines.extend(check_lines(report))
        lines.append("")
        lines.append("How to read a value past a cut-off")
        lines.append(f"  {report['margins_note']}")
        if report.get("placed_by_program"):
            lines.append(f"  {report['take_over_note']}")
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
        lines.append(f"  {key} = {_with_margin(entries[0]['value'], unit, str(entries[0]['margin_text']))}")
        lines.extend(comparisons_block(entries, indent="    "))
    for key in report["without_reference"]:
        lines.append(f"  {key}: no row in the reference table")
    lines.append("")

    if report["outside_published_cutoff"]:
        lines.append("Outside a published cut-off (worth a specialist's look)")
        for key in report["outside_published_cutoff"]:
            lines.append(f"  {key}")
            told = report["outside_readings"].get(key)
            if told:
                lines.append(f"      {told['text']}")
    else:
        lines.append("No measurement is outside a published cut-off in the reference table.")
    lines.append("")

    if report["bern"] is not None:
        lines.extend(bern_lines(report["bern"]))
        lines.append("")

    if "leads" in report:
        lines.extend(leads_lines(report))
        lines.append("")

    lines.append("Caveats")
    lines.extend(f"  - {caveat}" for caveat in report["caveats"])
    return "\n".join(lines)


def _edge_check_line(found: Mapping[str, object]) -> List[str]:
    """The line for the second check of the placement, when it was taken."""
    edges = found.get("edge_agreement")
    if edges is None:
        return []
    return [
        f"Second check, edges of the centre of the brain stepping the same way as on the template: {edges:.2f} "
        "(0 = chance, 1 = all of them)."
    ]


def scan_slice_sentence(cut: Mapping[str, object]) -> str:
    """One sentence on which slice of a scan file was used (``MidlinePicture.as_dict()``)."""
    used = f"Slice {cut['slice']:g} of the scan file was used"
    if cut["slices_averaged"] > 1:
        used += f" (the mean of {cut['slices_averaged']} neighbouring slices)"
    off = float(cut["off_midline_mm"])
    if not cut["off_midline"]:
        where = f"the program found the midline at slice {cut['midline_slice']:g}"
    else:
        where = (
            f"this is {off:.1f} mm to one side of the midline, which the program found at slice "
            f"{cut['midline_slice']:g}: the measurements are defined on the midline and may be wrong here"
        )
    return f"{used}; {where}."


def render_scan_slice_text(cut: Mapping[str, object]) -> str:
    """Plain text on the slice cut from a scan file, to go above the finder's result."""
    lines = ["Scan file", scan_slice_sentence(cut)]
    lines.append(
        f"Likeness of the left and right halves round the midline: {cut['symmetry']:.2f} (1 = mirror images). "
        f"Slices are {cut['slice_spacing_mm']:g} mm apart."
    )
    lines.append(
        f"Picture: {cut['width']} x {cut['height']} pixels of {cut['spacing_mm']:g} mm, "
        "face to the left, top of the head up."
    )
    lines.extend(str(note) for note in cut["notes"])
    return "\n".join(lines)


def render_find_text(found: Mapping[str, object]) -> str:
    """Plain text for a landmark finder result (``FindResult.as_dict()``)."""
    lines = ["IsophoricBrain landmark finder", "Not a medical device. Does not diagnose.", ""]
    if not found["ok"]:
        lines.append("No points proposed.")
        lines.append(str(found["reason"]))
        lines.append(f"Agreement of the picture with the template: {found['match']:.2f} (0 = none, 1 = identical).")
        lines.extend(_edge_check_line(found))
        return "\n".join(lines)
    if found["anchored"]:
        lines.append("Worked from the two points given: " + titles.listed(found["anchored"]) + ".")
    lines.append(
        f"Agreement of the picture with the template: {found['match']:.2f} (0 = none, 1 = identical)."
    )
    lines.extend(_edge_check_line(found))
    lines.append(f"The face is to the {found['facing']}.")
    lines.append("")
    lines.append("Proposed points (picture pixels; agreement round the point)")
    unsure = set(found["uncertain"])
    no_border = set(found["no_border"])
    traced = set(found.get("traced", ()))
    for name, at in found["landmarks"].items():
        if name in traced:
            continue
        note = ""
        if name in no_border:
            note = "  uncertain: no clear border on the picture, placed where the template has it"
        elif name in unsure:
            note = "  uncertain: weak agreement"
        lines.append(f"  {titles.point_title(name)}: {at[0]:.1f}, {at[1]:.1f}  ({found['agreement'][name]:.2f}){note}")
    if traced:
        lines.append("")
        lines.append("Proposed points at the skull base and on C2 (found by following the brainstem down the picture)")
        for name, at in found["landmarks"].items():
            if name in traced:
                note = "  uncertain: see the notes" if name in unsure else ""
                lines.append(f"  {titles.point_title(name)}: {at[0]:.1f}, {at[1]:.1f}{note}")
    if found["not_covered"]:
        lines.append("")
        lines.append("Points not proposed (" + str(found["not_covered_reason"]) + ")")
        lines.extend(f"  {titles.point_title(name)}" for name in found["not_covered"])
    if found.get("lines"):
        lines.append("")
        lines.append("Proposed gap lines (picture pixels; the gap as measured on the line)")
        for line in found["lines"]:
            lines.append(
                f"  {titles.measurement_title(line['measurement'])}: {line['from'][0]:.1f}, {line['from'][1]:.1f} to "
                f"{line['to'][0]:.1f}, {line['to'][1]:.1f}  (gap {line['width_px']:.1f} pixels)"
            )
    if found["lines_not_proposed"]:
        lines.append("")
        lines.append("Gap lines not proposed (draw them by hand)")
        lines.extend(f"  {part}" for part in str(found["lines_not_proposed_reason"]).split("; "))
    if found.get("rulers_not_proposed_reason"):
        lines.append("")
        lines.append("Ruler lines: " + str(found["rulers_not_proposed_reason"]) + ".")
    lines.append("")
    lines.append("Notes")
    lines.extend(f"  - {note}" for note in found["notes"])
    return "\n".join(lines)
