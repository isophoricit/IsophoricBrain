"""The midline plane of a head that does not lie straight in the scanner.

A head turned or rolled to one side has a midline plane that crosses several
slices of the scan, and no single slice then shows the whole midline. The
plane is found from the head's own symmetry: the head is mirrored in a trial
plane, and the plane is moved, turned and rolled until the head and its
mirror image are most alike (:func:`fit`). The picture is then cut along it
(:func:`cut`). No anatomy enters, and nothing is learnt.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, List, Optional, Sequence, Tuple

if TYPE_CHECKING:
    from .volume import Volume

CELL_MM = 4.0  # the head is mirrored on a copy of about this spacing
NEAR_MM = 3.0  # places nearer the plane than this say little about it
FAR_MM = 60.0
AIR = 0.25  # of the root brightness range: darker places are air and are not mirrored
FEWEST = 200  # places that must have a mirror image inside the scan
LEAST_LIKENESS = 0.5  # below this the two halves are too different to tell the plane
LEAN_LEAST_DEG = 1.0  # a smaller lean moves the two ends of the brain by under 1.5 mm: the slice serves
LEAN_MOST_DEG = 20.0  # a larger lean is taken for a failed fit
NOTE = (
    "The head is turned {yaw:.0f} and rolled {roll:.0f} degrees to one side in this scan. The picture was cut "
    "along the midline plane of the head, not along one slice of the file."
)


@dataclass(frozen=True)
class Plane:
    """The plane in which a head is most like its own mirror image, in the scan's millimetres."""

    point: Tuple[float, float, float]  # a place on it, in the middle of the head
    normal: Tuple[float, float, float]  # unit length, pointing to the right
    yaw_deg: float  # how far the head is turned to one side
    roll_deg: float  # how far it is rolled towards one shoulder
    likeness: float  # of the head and its mirror image, -1 to 1

    def distance_mm(self, place: Sequence[float]) -> float:
        """How far a place lies from the plane; positive to the right."""
        return sum((a - b) * n for a, b, n in zip(place, self.point, self.normal))

    @property
    def leans(self) -> bool:
        """Whether the plane leans enough to be worth cutting along, and not so much that the fit is in doubt."""
        return LEAN_LEAST_DEG <= max(abs(self.yaw_deg), abs(self.roll_deg)) <= LEAN_MOST_DEG


def _small_copy(volume: "Volume") -> Tuple[List[float], List[int], List[int], List[float]]:
    """The scan on a coarse grid: (values, cells each way, voxels a cell, the middle of the first cell in voxels).

    A cell holds the mean of up to eight of its voxels.
    """
    shape, data = volume.shape, volume.data
    sizes = [sum(volume.affine[r][k] ** 2 for r in range(3)) ** 0.5 for k in range(3)]
    steps = [max(1, int(round(CELL_MM / size))) for size in sizes]
    cells = [shape[k] // steps[k] for k in range(3)]
    halves = [step // 2 for step in steps]
    row, slab = shape[0], shape[0] * shape[1]
    values: List[float] = []
    for z in range(cells[2]):
        for y in range(cells[1]):
            total = [0.0] * cells[0]
            for dz in sorted({0, halves[2]}):
                for dy in sorted({0, halves[1]}):
                    base = (z * steps[2] + dz) * slab + (y * steps[1] + dy) * row
                    for dx in sorted({0, halves[0]}):
                        line = data[base + dx : base + dx + (cells[0] - 1) * steps[0] + 1 : steps[0]]
                        total = [a + b for a, b in zip(total, line)]
            values.extend(total)
    return values, cells, steps, [half / 2.0 for half in halves]


def _inverse(m: Sequence[Sequence[float]]) -> List[List[float]]:
    """The inverse of a 3 x 3 matrix."""

    def minor(r: int, k: int) -> float:
        a, b, c, d = (r + 1) % 3, (r + 2) % 3, (k + 1) % 3, (k + 2) % 3
        return m[a][c] * m[b][d] - m[a][d] * m[b][c]

    whole = sum(m[0][k] * minor(0, k) for k in range(3))
    if abs(whole) < 1e-12:
        raise ValueError("the scan file's orientation is not usable")
    return [[minor(k, r) / whole for k in range(3)] for r in range(3)]


def fit(volume: "Volume", position: float) -> Optional[Plane]:
    """The midline plane, looked for from the slice at ``position``; None when it cannot be told.

    The brightness at every place to the right of a trial plane is
    correlated with the brightness at its mirror image on the left. The
    plane is moved, turned and rolled, by ever smaller steps, to where the
    correlation is highest.
    """
    values, cells, steps, middle = _small_copy(volume)
    if min(cells) < 6:
        return None
    ordered = sorted(values)
    low, high = ordered[len(ordered) // 50], ordered[int(0.98 * (len(ordered) - 1))]
    if not high > low:
        return None
    # The root draws the bright end together, so that fat does not outweigh the brain.
    level = [min(1.0, max(0.0, (value - low) / (high - low))) ** 0.5 for value in values]
    affine = volume.affine
    m = [[affine[r][k] * steps[k] for k in range(3)] for r in range(3)]
    shift = [affine[r][3] + sum(affine[r][k] * middle[k] for k in range(3)) for r in range(3)]
    (a0, a1, a2), (b0, b1, b2), (c0, c1, c2) = _inverse(m)
    nx, ny, nz = cells
    slab = nx * ny
    places = []
    for z in range(1, nz - 1, 2):
        for y in range(1, ny - 1, 2):
            for x in range(1, nx - 1):
                value = level[z * slab + y * nx + x]
                if value > AIR:
                    places.append(tuple(shift[r] + m[r][0] * x + m[r][1] * y + m[r][2] * z for r in range(3)) + (value,))
    if len(places) < FEWEST:
        return None
    mid_y = sum(place[1] for place in places) / len(places)
    mid_z = sum(place[2] for place in places) / len(places)

    def normal_of(yaw: float, roll: float) -> Tuple[float, float, float]:
        across, up = math.tan(yaw), math.tan(roll)
        length = math.sqrt(1.0 + across * across + up * up)
        return 1.0 / length, across / length, up / length

    def alike(at: float, yaw: float, roll: float) -> float:
        px, py, pz = normal_of(yaw, roll)
        base = px * at + py * mid_y + pz * mid_z
        n = 0
        sa = sb = saa = sbb = sab = 0.0
        for x, y, z, here in places:
            away = px * x + py * y + pz * z - base
            if not NEAR_MM < away < FAR_MM:
                continue
            qx, qy, qz = x - 2.0 * away * px - shift[0], y - 2.0 * away * py - shift[1], z - 2.0 * away * pz - shift[2]
            i = a0 * qx + a1 * qy + a2 * qz
            j = b0 * qx + b1 * qy + b2 * qz
            k = c0 * qx + c1 * qy + c2 * qz
            if not (0.0 <= i < nx - 1 and 0.0 <= j < ny - 1 and 0.0 <= k < nz - 1):
                continue
            there = _between(level, nx, slab, i, j, k, int(i), int(j), int(k))
            n += 1
            sa += here
            sb += there
            saa += here * here
            sbb += there * there
            sab += here * there
        if n < FEWEST:
            return -1.0
        spread = (n * saa - sa * sa) * (n * sbb - sb * sb)
        return (n * sab - sa * sb) / math.sqrt(spread) if spread > 0 else -1.0

    # Start on the slice, where it crosses the middle of the scan.
    (ax, _, _), _, _ = volume.axes()
    inside = [(volume.shape[k] - 1) / 2.0 for k in range(3)]
    inside[ax] = position
    setting = [sum(affine[0][k] * inside[k] for k in range(3)) + affine[0][3], 0.0, 0.0]
    change = [3.0, 0.06, 0.06]  # millimetres, radians, radians
    best = alike(*setting)
    while change[0] > 0.2:
        improved = False
        for index in range(3):
            for amount in (change[index], -change[index]):
                trial = list(setting)
                trial[index] += amount
                found = alike(*trial)
                if found > best:
                    best, setting, improved = found, trial, True
                    break
        if not improved:
            change = [amount / 2.0 for amount in change]
    if best < LEAST_LIKENESS:
        return None
    at, yaw, roll = setting
    return Plane((at, mid_y, mid_z), normal_of(yaw, roll), math.degrees(yaw), math.degrees(roll), best)


def _between(data, row: int, slab: int, i: float, j: float, k: float, i0: int, j0: int, k0: int) -> float:
    """The value at (i, j, k), from the eight voxels round it; the lowest of them is (i0, j0, k0)."""
    fx, fy, fz = i - i0, j - j0, k - k0
    p = k0 * slab + j0 * row + i0
    q = p + slab
    near = (data[p] * (1 - fx) + data[p + 1] * fx) * (1 - fy) + (data[p + row] * (1 - fx) + data[p + row + 1] * fx) * fy
    far = (data[q] * (1 - fx) + data[q + 1] * fx) * (1 - fy) + (data[q + row] * (1 - fx) + data[q + row + 1] * fx) * fy
    return near * (1 - fz) + far * fz


def view(volume: "Volume", plane: Plane):
    """How a picture lies on the plane: (first pixel, step along a row, step down a column, width, height, mm a pixel).

    The first pixel and the steps are in the scan's millimetres. The face is
    to the left and the top of the head up, as on a slice cut from the file,
    and the picture is wide enough to hold the whole scan.
    """
    n = plane.normal
    length = math.sqrt(1.0 - n[2] * n[2])
    up = tuple(((1.0 if r == 2 else 0.0) - n[2] * n[r]) / length for r in range(3))
    front = (up[1] * n[2] - up[2] * n[1], up[2] * n[0] - up[0] * n[2], up[0] * n[1] - up[1] * n[0])
    _, (_, _, my), (_, _, mz) = volume.axes()
    spacing = min(my, mz)
    along, high = [], []
    for corner in range(8):
        at = [(volume.shape[k] - 1) * ((corner >> k) & 1) for k in range(3)]
        place = [sum(volume.affine[r][k] * at[k] for k in range(3)) + volume.affine[r][3] - plane.point[r] for r in range(3)]
        along.append(sum(a * b for a, b in zip(place, front)))
        high.append(sum(a * b for a, b in zip(place, up)))
    width = int((max(along) - min(along)) / spacing) + 1
    height = int((max(high) - min(high)) / spacing) + 1
    first = tuple(plane.point[r] + front[r] * max(along) + up[r] * max(high) for r in range(3))
    return first, tuple(-spacing * v for v in front), tuple(-spacing * v for v in up), width, height, spacing


def cut(volume: "Volume", plane: Plane, thick_mm: float) -> Tuple[List[float], int, int, float, int]:
    """The picture along the plane, averaged over ``thick_mm`` across it: (values, width, height, mm a pixel, layers)."""
    first, right, down, width, height, spacing = view(volume, plane)
    back = _inverse([row[:3] for row in volume.affine])

    def voxels(vector: Sequence[float]) -> List[float]:
        return [sum(back[k][r] * vector[r] for r in range(3)) for k in range(3)]

    start = voxels([first[r] - volume.affine[r][3] for r in range(3)])
    (s0, s1, s2), step_y, step_n = voxels(right), voxels(down), voxels(plane.normal)
    layers = max(1, int(round(thick_mm)))  # a millimetre apart
    offsets = [index - (layers - 1) / 2.0 for index in range(layers)]
    n0, n1, n2 = volume.shape
    slab = n0 * n1
    data = volume.data
    outside = float(min(data[:: max(1, len(data) // 100_000)]))  # for the corners the scan does not reach
    values: List[float] = []
    for row in range(height):
        rows = [[start[k] + row * step_y[k] + offset * step_n[k] for k in range(3)] for offset in offsets]
        for col in range(width):
            total, seen = 0.0, 0
            for r0, r1, r2 in rows:
                i, j, k = r0 + col * s0, r1 + col * s1, r2 + col * s2
                if 0.0 <= i <= n0 - 1 and 0.0 <= j <= n1 - 1 and 0.0 <= k <= n2 - 1:
                    total += _between(data, n0, slab, i, j, k, min(int(i), n0 - 2), min(int(j), n1 - 2), min(int(k), n2 - 2))
                    seen += 1
            values.append(total / seen if seen else outside)
    return values, width, height, spacing, layers
