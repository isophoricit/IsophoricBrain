"""The finding "this place does not look like the average".

The program lays an average head over the picture and looks, near each point,
for the border the average has there. Where it finds none, the picture is
unlike the average at that place. That has two possible causes: the point was
put in the wrong place, or the anatomy there is unusual. Either way it is a
finding: a person should look at that place first.

The finding is added to the report. It changes no value, margin, comparison,
lead or score. A point a person placed or moved never raises it.

Two lists
---------
How much a missing border says depends on how often it is missing where there
is nothing to find. ``data/unlike_rates.json`` has that for every point, by
the kind of average the picture matched. A point whose border is missing on
at most one control picture in five is listed first (``look_first``). The
others are listed after them (``often``) with the same numbers beside them.

For the tonsil a missing border says little (it is missing on most healthy
scans). There the finding is raised by bright tissue that reaches lower than
the place that looks like a tonsil (see :func:`isophoricbrain.skullbase.trace`).
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from . import titles

# title -> its points
STRUCTURES: Dict[str, Tuple[str, ...]] = {
    "Pituitary gland": ("pituitary_top", "pituitary_bottom"),
    "Mamillary body": ("mamillary_body_inferior",),
    "Corpus callosum": ("cc_genu_anterior", "cc_splenium_posterior"),
    "Midbrain": ("midbrain_anterior_near_junction", "midbrain_anterior_far"),
    "Pons": ("pons_superior", "pons_anterior_near_junction", "pons_anterior_far"),
    "Cerebellar tonsil": ("tonsil_tip",),
    "Basion": ("basion",),
    "Opisthion": ("opisthion",),
    "Dens": ("dens_tip",),
    "Clivus": ("clivus_top", "clivus_bottom"),
    "C2 body": ("c2_posterior_top", "c2_posterior_bottom"),
}
# These are found by following the brainstem down the picture and by likeness, not by the average's borders.
FOLLOWED = frozenset(
    name
    for structure in ("Cerebellar tonsil", "Basion", "Opisthion", "Dens", "Clivus", "C2 body")
    for name in STRUCTURES[structure]
)
LOWER = "tonsil_lower"  # the row of the table for a tonsil that reaches lower
SELDOM = 0.2  # listed first when at most this share of the control pictures has it

TITLE = "Look here first: places that do not look like the average"
NOTE = (
    "At each place listed here the program put its points without finding the border it expected, so the picture "
    "there does not look like the average of the scans the program learnt from. There are two possible causes: "
    "the program put the point in the wrong place, or the anatomy there is unusual, for example a mass or a "
    "deformity. A person should look at these places first and move the points onto what they see. A place whose "
    "points a person has moved is no longer listed."
)
OFTEN_NOTE = (
    "Also placed without the border the program expected. This happens on many pictures with nothing unusual known "
    "at that place, so by itself it says less. The two possible causes are the same."
)
_NOT_ALL_CLEAR = (
    "That does not rule out unusual anatomy: in the program's checks 10 of 29 people with a tumour at the "
    "pituitary gland raised no finding there."
)
NONE_NOTE = "The program found the borders it expected at every point it placed. " + _NOT_ALL_CLEAR
NONE_FIRST_NOTE = "No place stands out: only places where this is common are listed. " + _NOT_ALL_CLEAR

WHY_NO_BORDER = "the border the average has there was not found on the picture"
WHY_FOLLOWED = "the place could not be found with certainty on the picture"
WHY_LOWER = (
    "the bright tissue behind the medulla reaches more than 4 mm lower than the place that looks like the tonsils "
    "of the scans the program learnt from"
)
SEEN_IN = {
    "plain": "in the program's checks the same was seen on {n} of {of} healthy people",
    "contrast": (
        "in the program's checks the same was seen on {n} of {of} people scanned with a contrast agent who had "
        "no known mass (they had Parkinson's disease)"
    ),
}


@lru_cache(maxsize=1)
def load_rates() -> Dict[str, Dict[str, List[int]]]:
    """How often each point raises this on pictures of controls (``data/unlike_rates.json``)."""
    source = resources.files("isophoricbrain") / "data" / "unlike_rates.json"
    return json.loads(source.read_text(encoding="utf-8"))["rates"]


def _seldom(key: str, kind: str) -> bool:
    """True when at most :data:`SELDOM` of the controls have it; with the average not known, of both groups."""
    rates = load_rates()
    counts = [rates[one][key] for one in ([kind] if kind in rates else rates)]
    return all(of > 0 and n <= SELDOM * of for n, of in counts)


def _seen_in(key: str, kind: str) -> str:
    counts = load_rates().get(kind, {}).get(key)
    if not counts or not counts[1]:
        return ""
    return SEEN_IN[kind].format(n=counts[0], of=counts[1])


def places(placement: Optional[Mapping[str, object]], placed: Sequence[str]) -> List[Dict[str, object]]:
    """The structures that raise the finding.

    ``placement`` is the entry of that name of a landmarks document and
    ``placed`` the points that are still as the program put them. Each item
    has ``structure``, ``points``, ``first`` (listed first or not), ``why``
    and ``seen_in``. The points of one structure can fall in both lists.
    """
    placement = placement if isinstance(placement, Mapping) else {}
    missing = placement.get("no_border")
    if missing is None:  # a points file of an earlier version has the wider mark only
        missing = placement.get("uncertain") or []
    lower = placement.get("reaches_lower") or []
    kind = str(placement.get("average") or "")
    # The controls were not placed from two points given by a person.
    counted = "" if placement.get("from_two_points") else kind
    found = []
    for structure, names in STRUCTURES.items():
        lists: Dict[bool, List[Tuple[str, str, str]]] = {True: [], False: []}
        for name in names:
            if name not in placed:
                continue
            if name in lower:
                lists[True].append((name, LOWER, WHY_LOWER))
            elif name in missing:
                lists[_seldom(name, kind)].append((name, name, WHY_FOLLOWED if name in FOLLOWED else WHY_NO_BORDER))
        for first, group in lists.items():
            if group:
                rates = load_rates().get(counted, {})
                # Of several points, the number of the one that is missing least often.
                key = min((one[1] for one in group), key=lambda k: rates[k][0] / max(1, rates[k][1]) if k in rates else 0.0)
                found.append(
                    {
                        "structure": structure,
                        "points": [one[0] for one in group],
                        "first": first,
                        "why": group[0][2],
                        "seen_in": _seen_in(key, counted),
                    }
                )
    return found


def section(
    placement: Optional[Mapping[str, object]],
    placed: Sequence[str],
    rests_on: Mapping[str, Sequence[str]],
) -> Optional[Dict[str, object]]:
    """The section of a report, or None when the program placed no point.

    ``rests_on`` gives, for each measurement key, the points still as the
    program put them that its value rests on.
    """
    known = {name for names in STRUCTURES.values() for name in names}
    if not placement or not any(name in known for name in placed):
        return None
    entries: Dict[bool, List[Dict[str, object]]] = {True: [], False: []}
    for place in places(placement, placed):
        keys = [key for key, names in rests_on.items() if set(names) & set(place["points"])]
        entries[bool(place["first"])].append(
            {
                "structure": place["structure"],
                "points": [{"name": name, "title": titles.point_title(name)} for name in place["points"]],
                "why": place["why"],
                "seen_in": place["seen_in"],
                "measurements": [{"key": key, "title": titles.measurement_title(key)} for key in keys],
            }
        )
    first, often = entries[True], entries[False]
    return {
        "title": TITLE,
        "note": NOTE if first else NONE_FIRST_NOTE if often else NONE_NOTE,
        "look_first": first,
        "often_note": OFTEN_NOTE if often else "",
        "often": often,
    }


def measurement_line(built: Optional[Mapping[str, object]], key: str) -> str:
    """What the measurement ``key`` says on its own line, or "" when it rests on no such point."""
    if built is None:
        return ""
    names: List[str] = []
    for place in list(built["look_first"]) + list(built["often"]):
        if any(one["key"] == key for one in place["measurements"]):
            names.extend(point["name"] for point in place["points"])
    if not names:
        return ""
    return f'rests on {titles.quoted(names)}, where the picture does not look like the average; see "{TITLE}"'


def lines(built: Mapping[str, object]) -> List[str]:
    """The section as plain text."""
    out = [str(built["title"]), f"  {built['note']}"]

    def tell(place: Mapping[str, object], mark: str) -> None:
        points = "; ".join(point["title"] for point in place["points"])
        out.append(f"  {mark} {place['structure']} ({points})")
        out.append(f"       {place['why']}" + (f"; {place['seen_in']}" if place["seen_in"] else ""))
        if place["measurements"]:
            out.append("       measurements that rest on it: " + "; ".join(one["title"] for one in place["measurements"]))

    for number, place in enumerate(built["look_first"], start=1):
        tell(place, f"{number}.")
    if built["often"]:
        out.append(f"  {built['often_note']}")
        for place in built["often"]:
            tell(place, "- ")
    return out
