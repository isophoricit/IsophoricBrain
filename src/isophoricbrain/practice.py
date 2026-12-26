"""A practice picture for the measuring screen.

The picture is a drawing of straight bands, a bar and a few crosses of known
size and position. It is not anatomy and was not made from any scan. It lets
a user try the screen, and lets the tests check the screen's numbers against
values that are known in advance.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

WIDTH = 360
HEIGHT = 260
SPACING_MM = 0.5

BACKGROUND = 150
DARK = 20
BRIGHT = 240

# (centre, angle in degrees with 0 = along x, width in pixels, value)
BANDS: Tuple[Tuple[Tuple[float, float], float, float, int], ...] = (
    ((180.0, 40.0), 0.0, 8.0, DARK),
    ((250.0, 130.0), 60.0, 12.0, DARK),
    ((60.0, 120.0), 90.0, 6.0, BRIGHT),
)

# A bright bar exactly BAR_LENGTH pixels long, for the calibration line.
BAR_Y = 236
BAR_X0 = 40
BAR_LENGTH = 100

# Crosses to put points on.
CROSSES: Dict[str, Tuple[int, int]] = {
    "a": (120, 190),
    "b": (160, 190),
    "c": (120, 160),
}


def _coverage(x: float, y: float, centre, angle_deg: float, band_width: float) -> float:
    theta = math.radians(angle_deg)
    nx, ny = -math.sin(theta), math.cos(theta)
    distance = abs((x - centre[0]) * nx + (y - centre[1]) * ny)
    return min(1.0, max(0.0, band_width / 2.0 - distance + 0.5))


def practice_rows() -> List[List[float]]:
    """The picture as ``HEIGHT`` rows of ``WIDTH`` numbers from 0 to 255.

    Band edges are anti-aliased so that the half-height points sit on the
    true edges of each band.
    """
    rows: List[List[float]] = []
    for y in range(HEIGHT):
        row: List[float] = []
        for x in range(WIDTH):
            value = float(BACKGROUND)
            for centre, angle, band_width, inside in BANDS:
                cover = _coverage(x, y, centre, angle, band_width)
                if cover > 0:
                    value = value + (inside - value) * cover
            row.append(value)
        rows.append(row)
    for x in range(BAR_X0, BAR_X0 + BAR_LENGTH + 1):
        for y in (BAR_Y - 1, BAR_Y, BAR_Y + 1):
            rows[y][x] = float(BRIGHT)
    for cx, cy in CROSSES.values():
        for offset in range(-4, 5):
            rows[cy][cx + offset] = float(BRIGHT)
            rows[cy + offset][cx] = float(BRIGHT)
    return rows


def practice_bytes() -> bytes:
    """The picture as ``WIDTH * HEIGHT`` bytes in row order."""
    return bytes(int(round(value)) for row in practice_rows() for value in row)


def guide() -> List[str]:
    """What the picture holds and what the screen should read on it."""
    top = BANDS[0]
    slanted = BANDS[1]
    upright = BANDS[2]
    a, b, c = CROSSES["a"], CROSSES["b"], CROSSES["c"]
    return [
        "This is a drawing for practice. It is not anatomy and was not made from a scan.",
        f"The bright bar at the bottom left is {BAR_LENGTH} pixels long. Calibrating on it "
        f"as {BAR_LENGTH * SPACING_MM:g} mm gives a pixel size of {SPACING_MM:g} mm.",
        f"A gap line drawn straight across the dark band at the top should read "
        f"{top[2] * SPACING_MM:.2f} mm ({top[2]:g} pixels).",
        f"A gap line drawn at a right angle across the slanted dark band should read "
        f"{slanted[2] * SPACING_MM:.2f} mm ({slanted[2]:g} pixels).",
        f"A gap line across the upright bright band, with the line set to 'bright', should "
        f"read {upright[2] * SPACING_MM:.2f} mm ({upright[2]:g} pixels).",
        f"The two crosses side by side are {b[0] - a[0]} pixels apart "
        f"({(b[0] - a[0]) * SPACING_MM:g} mm). The third cross is {a[1] - c[1]} pixels "
        f"({(a[1] - c[1]) * SPACING_MM:g} mm) straight above the left one.",
    ]
