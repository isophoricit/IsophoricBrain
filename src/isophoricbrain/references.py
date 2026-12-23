"""Published reference values and comparison of a measured value with them.

The values live in ``data/references.csv``. Every row carries its source
(citation and URL) and an ``evidence`` field that says whether the numbers
were taken from the full text of the source or from its abstract only.

A row can hold a mean and standard deviation, a cut-off, or both. The cut-off
direction says which side of the cut-off the source reports as a finding:

``le``  value at or below the cut-off
``lt``  value below the cut-off
``ge``  value at or above the cut-off
``gt``  value above the cut-off
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from typing import List, Optional, Tuple

COLUMNS = (
    "id",
    "measurement",
    "unit",
    "population",
    "mean",
    "sd",
    "cutoff",
    "cutoff_direction",
    "meaning",
    "citation",
    "url",
    "evidence",
    "notes",
)

CUTOFF_DIRECTIONS = ("le", "lt", "ge", "gt")
CUTOFF_SYMBOLS = {"le": "<=", "lt": "<", "ge": ">=", "gt": ">"}
EVIDENCE_LEVELS = ("full text", "abstract")


@dataclass(frozen=True)
class Reference:
    """One row of the reference table."""

    id: str
    measurement: str
    unit: str
    population: str
    mean: Optional[float]
    sd: Optional[float]
    cutoff: Optional[float]
    cutoff_direction: str
    meaning: str
    citation: str
    url: str
    evidence: str
    notes: str
    # The numbers as written in the table (for example "7.0"), for display.
    mean_text: str = field(default="", compare=False)
    sd_text: str = field(default="", compare=False)
    cutoff_text: str = field(default="", compare=False)

    @property
    def has_distribution(self) -> bool:
        return self.mean is not None and self.sd is not None and self.sd > 0

    @property
    def has_cutoff(self) -> bool:
        return self.cutoff is not None


@dataclass(frozen=True)
class Comparison:
    """A measured value set against one reference row.

    ``z_score`` is None when the row has no mean and standard deviation.
    ``flagged`` is None when the row has no cut-off, True when the value is on
    the side of the cut-off that the source reports as a finding, else False.
    """

    measurement: str
    value: float
    z_score: Optional[float]
    flagged: Optional[bool]
    reference: Reference


def _number(text: str, column: str, row_id: str) -> Optional[float]:
    text = text.strip()
    if text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"reference row {row_id!r}: {column} is not a number: {text!r}") from None
    if not math.isfinite(value):
        raise ValueError(f"reference row {row_id!r}: {column} is not finite")
    return value


def _row_to_reference(row: dict) -> Reference:
    row = {key: (value or "").strip() for key, value in row.items() if key is not None}
    row_id = row.get("id", "")
    if not row_id or not row.get("measurement"):
        raise ValueError("reference row without id or measurement")
    cutoff = _number(row["cutoff"], "cutoff", row_id)
    direction = row["cutoff_direction"]
    if cutoff is None and direction:
        raise ValueError(f"reference row {row_id!r}: cutoff_direction given without a cutoff")
    if cutoff is not None and direction not in CUTOFF_DIRECTIONS:
        raise ValueError(
            f"reference row {row_id!r}: cutoff_direction must be one of {', '.join(CUTOFF_DIRECTIONS)}"
        )
    if not row["citation"] or not row["url"]:
        raise ValueError(f"reference row {row_id!r}: citation and url are required")
    if row["evidence"] not in EVIDENCE_LEVELS:
        raise ValueError(
            f"reference row {row_id!r}: evidence must be one of {', '.join(EVIDENCE_LEVELS)}"
        )
    return Reference(
        id=row_id,
        measurement=row["measurement"],
        unit=row["unit"],
        population=row["population"],
        mean=_number(row["mean"], "mean", row_id),
        sd=_number(row["sd"], "sd", row_id),
        cutoff=cutoff,
        cutoff_direction=direction,
        meaning=row["meaning"],
        citation=row["citation"],
        url=row["url"],
        evidence=row["evidence"],
        notes=row["notes"],
        mean_text=row["mean"],
        sd_text=row["sd"],
        cutoff_text=row["cutoff"],
    )


def _read(handle) -> Tuple[Reference, ...]:
    reader = csv.DictReader(handle)
    missing = [name for name in COLUMNS if name not in (reader.fieldnames or [])]
    if missing:
        raise ValueError("reference table is missing columns: " + ", ".join(missing))
    rows = tuple(_row_to_reference(row) for row in reader)
    ids = [row.id for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("reference table has duplicate ids")
    return rows


@lru_cache(maxsize=1)
def _packaged() -> Tuple[Reference, ...]:
    source = resources.files("isophoricbrain") / "data" / "references.csv"
    with source.open("r", encoding="utf-8", newline="") as handle:
        return _read(handle)


def load_references(path=None) -> Tuple[Reference, ...]:
    """Load the reference table.

    Without ``path`` the table shipped with the package is returned. With
    ``path`` a CSV file with the same columns is read and checked.
    """
    if path is None:
        return _packaged()
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return _read(handle)


def measurement_keys(references=None) -> List[str]:
    """Measurement keys in the table, in order of first appearance."""
    rows = load_references() if references is None else references
    keys: List[str] = []
    for row in rows:
        if row.measurement not in keys:
            keys.append(row.measurement)
    return keys


def find(measurement: str, references=None) -> List[Reference]:
    """All reference rows for one measurement key (an empty list if none)."""
    rows = load_references() if references is None else references
    return [row for row in rows if row.measurement == measurement]


def unit_for(measurement: str, references=None) -> str:
    """Unit of a measurement key: from the table, else from the key's suffix."""
    rows = find(measurement, references)
    if rows:
        return rows[0].unit
    if measurement.endswith("_mm"):
        return "mm"
    if measurement.endswith("_deg"):
        return "deg"
    if measurement.endswith("_ratio"):
        return "ratio"
    return ""


def is_flagged(value: float, cutoff: float, direction: str) -> bool:
    """True when ``value`` is on the reported side of ``cutoff``."""
    if direction == "le":
        return value <= cutoff
    if direction == "lt":
        return value < cutoff
    if direction == "ge":
        return value >= cutoff
    if direction == "gt":
        return value > cutoff
    raise ValueError(f"unknown cutoff_direction: {direction!r}")


def compare(measurement: str, value: float, references=None) -> List[Comparison]:
    """Compare a value with every reference row for its measurement key.

    Returns one :class:`Comparison` per row, in table order, and an empty
    list when the table has no row for the key. The value is compared as
    given: no rounding is applied before a cut-off test.
    """
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("value must be a finite number")
    results = []
    for row in find(measurement, references):
        z_score = (value - row.mean) / row.sd if row.has_distribution else None
        flagged = is_flagged(value, row.cutoff, row.cutoff_direction) if row.has_cutoff else None
        results.append(
            Comparison(
                measurement=measurement,
                value=value,
                z_score=z_score,
                flagged=flagged,
                reference=row,
            )
        )
    return results
