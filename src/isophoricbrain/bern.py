"""The Bern score for spontaneous intracranial hypotension.

Source: Dobrocky T, et al. JAMA Neurol 2019;76(5):580-587
(https://pubmed.ncbi.nlm.nih.gov/30776059/).

Six brain MRI items are scored:

====================================  ======
item                                  points
====================================  ======
pachymeningeal enhancement               2
venous sinus engorgement                 2
suprasellar cistern <= 4.0 mm            2
subdural fluid collection                1
prepontine cistern <= 5.0 mm             1
mamillopontine distance <= 6.5 mm        1
====================================  ======

A total of 2 or less is the low class, 3 to 4 the intermediate class and
5 or more the high class for the probability of a spinal CSF leak.

Each item may be True (present), False (absent) or None (not assessable, for
example enhancement when there are no contrast-enhanced images). The three
distance items may instead be given as a value in millimetres. When some items
are None the total is reported as a range: the lowest total if every
unassessed item were absent and the highest if every one were present.

The score is arithmetic on the findings it is given. It does not diagnose.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Mapping, Optional, Tuple, Union

SOURCE_CITATION = "Dobrocky T, et al. JAMA Neurol 2019;76(5):580-587"
SOURCE_URL = "https://pubmed.ncbi.nlm.nih.gov/30776059/"

SPECIFICITY_CAVEAT_URL = "https://www.ajnr.org/content/46/9/1925"
SPECIFICITY_CAVEAT = (
    "Reported, not independently checked from full text: in one study of 90 people "
    "without suspected intracranial hypotension, 22% scored in the intermediate class "
    f"({SPECIFICITY_CAVEAT_URL})."
)

LOW = "low"
INTERMEDIATE = "intermediate"
HIGH = "high"

CLASS_LABELS = {
    LOW: "low probability of a spinal CSF leak (total 2 or less)",
    INTERMEDIATE: "intermediate probability of a spinal CSF leak (total 3 to 4)",
    HIGH: "high probability of a spinal CSF leak (total 5 or more)",
}

# key, label, points, cut-off in mm (None for items that are present/absent only),
# measurement key in the reference table for the distance items
ITEMS: Tuple[Tuple[str, str, int, Optional[float], Optional[str]], ...] = (
    ("pachymeningeal_enhancement", "Pachymeningeal enhancement", 2, None, None),
    ("venous_sinus_engorgement", "Venous sinus engorgement", 2, None, None),
    ("suprasellar_cistern", "Suprasellar cistern <= 4.0 mm", 2, 4.0, "suprasellar_cistern_mm"),
    ("subdural_fluid_collection", "Subdural fluid collection", 1, None, None),
    ("prepontine_cistern", "Prepontine cistern <= 5.0 mm", 1, 5.0, "prepontine_cistern_mm"),
    (
        "mamillopontine_distance",
        "Mamillopontine distance <= 6.5 mm",
        1,
        6.5,
        "mamillopontine_distance_mm",
    ),
)

ITEM_KEYS = tuple(item[0] for item in ITEMS)
BERN_MEASUREMENT_KEYS = tuple(item[4] for item in ITEMS if item[4] is not None)
MAX_TOTAL = sum(item[2] for item in ITEMS)

Finding = Union[bool, float, int, None]


@dataclass(frozen=True)
class BernItem:
    """One item of the score as it was assessed.

    ``present`` is None when the item was not assessed, and then ``points`` is
    None too. ``value_mm`` is set when a distance item was given as a value.
    """

    key: str
    label: str
    max_points: int
    present: Optional[bool]
    points: Optional[int]
    value_mm: Optional[float]
    cutoff_mm: Optional[float]


@dataclass(frozen=True)
class BernResult:
    """Result of :func:`bern_score`.

    ``points`` is the sum over the assessed items. ``min_total`` equals
    ``points``; ``max_total`` adds the points of every unassessed item.
    ``class_min`` and ``class_max`` are the classes ("low", "intermediate",
    "high") of those two totals. When every item was assessed the two totals
    and the two classes are equal.
    """

    points: int
    min_total: int
    max_total: int
    class_min: str
    class_max: str
    items: Tuple[BernItem, ...]
    unassessed: Tuple[str, ...]
    caveats: Tuple[str, ...]
    citation: str = SOURCE_CITATION
    url: str = SOURCE_URL

    @property
    def complete(self) -> bool:
        return not self.unassessed


def classify(total: int) -> str:
    """Class of a Bern total: "low" (<= 2), "intermediate" (3-4) or "high" (>= 5)."""
    if total <= 2:
        return LOW
    if total <= 4:
        return INTERMEDIATE
    return HIGH


def _assess(key: str, finding: Finding, cutoff: Optional[float]):
    """Return ``(present, value_mm)`` for one finding."""
    if finding is None:
        return None, None
    if isinstance(finding, bool):
        return finding, None
    if isinstance(finding, (int, float)):
        if cutoff is None:
            raise TypeError(f"{key} must be True, False or None")
        value = float(finding)
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"{key} must be a finite distance in mm, zero or greater")
        return value <= cutoff, value
    raise TypeError(f"{key} must be True, False, None or a distance in mm")


def bern_score(
    pachymeningeal_enhancement: Optional[bool] = None,
    venous_sinus_engorgement: Optional[bool] = None,
    suprasellar_cistern: Finding = None,
    subdural_fluid_collection: Optional[bool] = None,
    prepontine_cistern: Finding = None,
    mamillopontine_distance: Finding = None,
) -> BernResult:
    """Compute the Bern score from six findings.

    The three distance items accept True/False/None or a value in millimetres,
    which is compared with the item's cut-off (at or below the cut-off counts).
    """
    findings = {
        "pachymeningeal_enhancement": pachymeningeal_enhancement,
        "venous_sinus_engorgement": venous_sinus_engorgement,
        "suprasellar_cistern": suprasellar_cistern,
        "subdural_fluid_collection": subdural_fluid_collection,
        "prepontine_cistern": prepontine_cistern,
        "mamillopontine_distance": mamillopontine_distance,
    }
    items: List[BernItem] = []
    points = 0
    open_points = 0
    unassessed: List[str] = []
    for key, label, max_points, cutoff, _measurement in ITEMS:
        present, value_mm = _assess(key, findings[key], cutoff)
        if present is None:
            item_points = None
            open_points += max_points
            unassessed.append(key)
        else:
            item_points = max_points if present else 0
            points += item_points
        items.append(
            BernItem(
                key=key,
                label=label,
                max_points=max_points,
                present=present,
                points=item_points,
                value_mm=value_mm,
                cutoff_mm=cutoff,
            )
        )
    min_total = points
    max_total = points + open_points

    caveats: List[str] = []
    if unassessed:
        labels = ", ".join(item.label for item in items if item.present is None)
        caveats.append(
            f"{len(unassessed)} of {len(ITEMS)} items were not assessed ({labels}). "
            f"The total lies between {min_total} and {max_total}; the points shown count "
            "the assessed items only."
        )
        if classify(min_total) != classify(max_total):
            caveats.append(
                "The class cannot be fixed until the unassessed items are assessed: it is "
                f"{classify(min_total)} if all of them are absent and {classify(max_total)} "
                "if all of them are present."
            )
    if any(item.value_mm is not None for item in items):
        caveats.append(
            "The distance items depend on where the measurement points were placed and on "
            "the image resolution."
        )
    caveats.append(
        "The classes are the probability classes for a spinal CSF leak published in "
        f"{SOURCE_CITATION} ({SOURCE_URL}). The score does not diagnose."
    )
    caveats.append(SPECIFICITY_CAVEAT)

    return BernResult(
        points=points,
        min_total=min_total,
        max_total=max_total,
        class_min=classify(min_total),
        class_max=classify(max_total),
        items=tuple(items),
        unassessed=tuple(unassessed),
        caveats=tuple(caveats),
    )


def bern_from_measurements(
    measurements: Mapping[str, float],
    findings: Optional[Mapping[str, Optional[bool]]] = None,
) -> BernResult:
    """Compute the score from a measurement dictionary.

    ``measurements`` maps measurement keys (``suprasellar_cistern_mm``,
    ``prepontine_cistern_mm``, ``mamillopontine_distance_mm``) to values in
    millimetres. ``findings`` may give any of the six item keys as True, False
    or None; an entry there takes precedence over a measured value. Items
    found in neither are left unassessed.
    """
    findings = dict(findings or {})
    unknown = sorted(set(findings) - set(ITEM_KEYS))
    if unknown:
        raise ValueError(
            "unknown Bern item(s): " + ", ".join(unknown) + ". Known items: " + ", ".join(ITEM_KEYS)
        )
    arguments = {}
    for key, _label, _points, _cutoff, measurement in ITEMS:
        if key in findings and findings[key] is not None:
            arguments[key] = findings[key]
        elif measurement is not None and measurements.get(measurement) is not None:
            arguments[key] = measurements[measurement]
        else:
            arguments[key] = None
    return bern_score(**arguments)
