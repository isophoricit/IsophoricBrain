"""Leads for the clinician: what the published sources link the findings to.

A reference row with a cut-off can name the condition its source links to
values past that cut-off. This module turns the comparisons of a report
round: for each condition in the table it lists the measurements that are
past a cut-off, the ones that are within it, and the ones that were not
measured.

Wording rule: a lead is never a diagnosis. Each one repeats what a cited
source reported, in the source's wording, next to the measured value. The
order of the leads follows how much published evidence is behind the
findings and is not a probability: each measurement past a cut-off counts
once, at the weight of its best-read source (numbers read from the full text
of a paper count for more than numbers read from its abstract).
"""

from __future__ import annotations

from typing import Dict, List, Mapping, Optional, Sequence

from .bern import LOW, classify
from .references import CUTOFF_SYMBOLS, load_references

LEADS_NOTE = (
    "These are leads for a clinician to look into, not diagnoses. Each one says that a "
    "published study linked a value on that side of its cut-off with the condition named. "
    "A value past a cut-off can have other causes, and a value within a cut-off does not "
    "rule the condition out."
)

ORDER_NOTE = (
    "The order follows how much published evidence is behind the findings (full text of a "
    "peer-reviewed paper before abstract only). It is not a probability."
)

STATUS_LEAD = "lead"
STATUS_BELOW_SCORE = "below_score"
STATUS_WITHIN = "within"
STATUS_NOT_CHECKED = "not_checked"

# The condition of the Bern score has a published rule of its own: the six
# items are added up, and the source reads a total of 2 or less as a low
# likelihood. In a check on scans of healthy volunteers about half had at
# least one value past one of this condition's cut-offs, so for this
# condition a lead is made only when the points counted reach the score's
# next class. Below that the findings are still listed, each with its
# source, under their own heading.
SCORE_NOTE = (
    "The source of the Bern score adds its six items up and reads a total of 2 or less as a "
    "low likelihood. Values past a single cut-off do not reach that on their own, so they "
    "are listed here and are not counted as a lead until the points counted reach 3."
)
SCORE_NAME = "Bern score"

# Why a condition was not checked (the ``why_not_checked`` entry of a lead).
WHY_NOT_MEASURED = "not_measured"
WHY_NOT_GIVEN = "age_or_sex_not_given"
WHY_OTHER_PERSON = "other_age_or_sex"

NOT_GIVEN_NOTE = (
    "Rows for a set age or sex are used only when the age and sex of the person scanned are "
    "given. Without them such a row is listed but makes no lead and rules nothing out."
)


def conditions(references=None) -> List[str]:
    """Condition names in the reference table, in order of first appearance."""
    rows = load_references() if references is None else references
    names: List[str] = []
    for row in rows:
        if row.condition and row.condition not in names:
            names.append(row.condition)
    return names


def bern_condition(references=None) -> str:
    """The condition the Bern score rows of the table point to ("" if none)."""
    rows = load_references() if references is None else references
    for row in rows:
        if row.condition and row.meaning.startswith("Bern score item"):
            return row.condition
    return ""


def _entry(comparison: Mapping[str, object]) -> Dict[str, object]:
    reference = comparison["reference"]
    unit = str(reference["unit"])
    suffix = f" {unit}" if unit in ("mm", "deg") else ""
    shown = reference.get("display", {}).get("cutoff") or f"{reference['cutoff']:g}"
    return {
        "measurement": comparison["measurement"],
        "value": comparison["value"],
        "value_text": f"{comparison['value']:.2f}{suffix}",
        "unit": unit,
        "margin_text": comparison.get("margin_text", ""),
        "reading": comparison.get("reading"),
        "cutoff": reference["cutoff"],
        "cutoff_direction": reference["cutoff_direction"],
        "cutoff_text": f"{CUTOFF_SYMBOLS[str(reference['cutoff_direction'])]} {shown}{suffix}",
        "source_wording": reference["meaning"],
        "population": reference["population"],
        "notes": reference.get("notes", ""),
        "citation": reference["citation"],
        "url": reference["url"],
        "evidence": reference["evidence"],
        "weight": reference.get("weight", 0.0),
        "row": reference["id"],
        "for_whom": reference.get("for_whom", ""),
        "applies": comparison.get("applies", True),
    }


def build_leads(
    comparisons: Sequence[Mapping[str, object]],
    skipped: Sequence[Mapping[str, object]] = (),
    bern: Optional[Mapping[str, object]] = None,
    references=None,
) -> List[Dict[str, object]]:
    """Group the comparisons of a report by the condition their rows name.

    ``comparisons``, ``skipped`` and ``bern`` are the entries of a report
    dictionary. Returns one dictionary per condition in the reference table:
    first the leads (at least one finding), strongest evidence first, then
    the conditions that were checked with nothing past a cut-off, then the
    ones for which nothing was measured.
    """
    rows = load_references() if references is None else references
    reasons = {str(item["key"]): str(item["reason"]) for item in skipped}
    score_condition = bern_condition(rows)
    bern_name = score_condition if bern is not None else ""
    leads = []
    for position, name in enumerate(conditions(rows)):
        table_keys: List[str] = []
        for row in rows:
            if row.condition == name and row.measurement not in table_keys:
                table_keys.append(row.measurement)

        past, within, not_for_person, not_given = [], [], [], []
        for comparison in comparisons:
            if comparison["reference"].get("condition") != name:
                continue
            entry = _entry(comparison)
            applies = comparison.get("applies", True)
            if applies is False:
                not_for_person.append(entry)
            elif applies is None:
                # The row is for a set age or sex and that was not given, so
                # it is listed but makes no lead and rules nothing out.
                entry["past"] = bool(comparison["outside_cutoff"])
                not_given.append(entry)
            elif comparison["outside_cutoff"]:
                past.append(entry)
            else:
                within.append(entry)

        by_eye = []
        bern_summary = None
        if bern is not None and name == bern_name:
            for item in bern["items"]:
                if item["cutoff_mm"] is None and item["present"]:
                    by_eye.append(
                        {
                            "label": item["label"],
                            "source_wording": f"Bern score item ({item['max_points']} points)",
                            "citation": bern["citation"],
                            "url": bern["url"],
                            "evidence": "full text",
                            "weight": 1.0,
                        }
                    )
            bern_summary = {
                "min_total": bern["min_total"],
                "max_total": bern["max_total"],
                "class_min": bern["class_min"],
                "class_max": bern["class_max"],
                "complete": bern["complete"],
            }

        checked_keys = []
        for entry in past + within:
            if entry["measurement"] not in checked_keys:
                checked_keys.append(entry["measurement"])
        past_keys = []
        for entry in past:
            if entry["measurement"] not in past_keys:
                past_keys.append(entry["measurement"])
        seen_keys = checked_keys + [e["measurement"] for e in not_for_person + not_given]
        not_measured = [
            {"measurement": key, "reason": reasons.get(key, "not placed")}
            for key in table_keys
            if key not in seen_keys
        ]

        # The points counted so far: items not assessed count as absent.
        score = None
        if score_condition and name == score_condition:
            counted = int(bern["min_total"]) if bern is not None else 0
            score = {
                "name": SCORE_NAME,
                "points_counted": counted,
                "reached": classify(counted) != LOW,
                "note": SCORE_NOTE,
            }

        why_not = ""
        if (past or by_eye) and (score is None or score["reached"]):
            status = STATUS_LEAD
        elif past or by_eye:
            status = STATUS_BELOW_SCORE
        elif within:
            status = STATUS_WITHIN
        else:
            status = STATUS_NOT_CHECKED
            if not_given:
                why_not = WHY_NOT_GIVEN
            elif not_for_person:
                why_not = WHY_OTHER_PERSON
            else:
                why_not = WHY_NOT_MEASURED
        # One measurement counts once, at the weight of its best-read source,
        # however many rows it is past.
        best: Dict[str, float] = {}
        for entry in past:
            key = str(entry["measurement"])
            best[key] = max(best.get(key, 0.0), float(entry["weight"]))
        weight = sum(best.values()) + sum(float(e["weight"]) for e in by_eye)
        leads.append(
            {
                "condition": name,
                "status": status,
                "weight": round(weight, 3),
                "measurements_past": past_keys,
                "measurements_checked": checked_keys,
                "measurements_in_table": table_keys,
                "past_cutoff": past,
                "judged_by_eye": by_eye,
                "within_cutoff": within,
                "not_for_this_person": not_for_person,
                "age_or_sex_not_given": not_given,
                "why_not_checked": why_not,
                "not_measured": not_measured,
                "bern": bern_summary,
                "score": score,
                "_position": position,
            }
        )

    order = {STATUS_LEAD: 0, STATUS_BELOW_SCORE: 1, STATUS_WITHIN: 2, STATUS_NOT_CHECKED: 3}
    leads.sort(key=lambda lead: (order[lead["status"]], -lead["weight"], lead["_position"]))
    for lead in leads:
        del lead["_position"]
        lead["summary"] = summary_line(lead)
    return leads


def summary_line(lead: Mapping[str, object]) -> str:
    """One sentence saying how many of a condition's measurements point to it."""
    total = len(lead["measurements_in_table"])
    checked = len(lead["measurements_checked"])
    past = len(lead["measurements_past"])
    noun = "measurement" if total == 1 else "measurements"
    if checked == 0 and lead.get("why_not_checked") == WHY_NOT_GIVEN:
        text = "its rows for what was taken are for a set age or sex, which was not given"
    elif checked == 0 and lead.get("why_not_checked") == WHY_OTHER_PERSON:
        text = "its rows for what was taken are for another age or sex"
    elif checked == 0:
        text = "none of them was taken"
    elif checked == 1:
        text = "the 1 taken is past a published cut-off" if past else "the 1 taken is within the published cut-off"
    else:
        verb = "is" if past == 1 else "are"
        text = f"{past} of the {checked} taken {verb} past a published cut-off"
    line = f"The table has {total} {noun} for this; {text}."
    score = lead.get("score")
    if score and lead.get("status") == STATUS_BELOW_SCORE:
        points = int(score["points_counted"])
        line += (
            f" The {score['name']} counts {points} point{'s' if points != 1 else ''} from what "
            "was assessed, which its source reads as a low likelihood, so this is not counted as a lead."
        )
    if lead["judged_by_eye"]:
        count = len(lead["judged_by_eye"])
        line += f" {count} finding{'s' if count != 1 else ''} judged by eye marked present."
    not_given = len(lead.get("age_or_sex_not_given") or [])
    if not_given and checked:
        verb = "was" if not_given == 1 else "were"
        line += (
            f" {not_given} row{'s' if not_given != 1 else ''} for a set age or sex "
            f"{verb} not used, because the age or sex was not given."
        )
    return line
