"""Width of a dark gap or a bright band along a line on a grayscale image.

The width is measured between the two half-height edges of an intensity
profile: on each side of the gap the edge is the place where the profile is
halfway between the bottom of the gap and the level of the tissue next to it
(the "shoulder").

The line should cross the gap at a right angle and should start and end well
inside the tissue on either side. A line that crosses at a slant measures a
longer path than the true width.

Only :func:`load_grayscale` needs Pillow, and it imports it when called.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class GapResult:
    """Result of :func:`gap_width`.

    ``left_edge`` and ``right_edge`` are distances in pixels from the first
    sample. ``trough_value`` is the lowest value in the gap (the highest value
    for ``polarity="bright"``). ``contrast`` is the smaller of the two
    differences between a shoulder and the trough, and is never negative.
    When ``ok`` is False the measurement must not be used; ``reason`` says why.
    """

    width_px: Optional[float]
    left_edge: Optional[float]
    right_edge: Optional[float]
    trough_value: Optional[float]
    shoulder_left: Optional[float]
    shoulder_right: Optional[float]
    contrast: Optional[float]
    ok: bool
    reason: str


def _pixel_reader(pixels, width: int, height: int):
    if width < 1 or height < 1:
        raise ValueError("width and height must be at least 1")
    if len(pixels) == 0:
        raise ValueError("pixels is empty")
    first = pixels[0]
    if isinstance(first, (int, float)):
        if len(pixels) != width * height:
            raise ValueError("flat pixel sequence does not have width * height items")
        return lambda x, y: pixels[y * width + x]
    if len(pixels) != height or len(first) != width:
        raise ValueError("pixel rows do not match the given width and height")
    return lambda x, y: pixels[y][x]


def _bilinear(read, width: int, height: int, x: float, y: float) -> float:
    x = min(max(x, 0.0), width - 1.0)
    y = min(max(y, 0.0), height - 1.0)
    x0 = int(math.floor(x))
    y0 = int(math.floor(y))
    x1 = min(x0 + 1, width - 1)
    y1 = min(y0 + 1, height - 1)
    fx = x - x0
    fy = y - y0
    top = read(x0, y0) * (1.0 - fx) + read(x1, y0) * fx
    bottom = read(x0, y1) * (1.0 - fx) + read(x1, y1) * fx
    return top * (1.0 - fy) + bottom * fy


def sample_line(
    pixels,
    width: int,
    height: int,
    a: Sequence[float],
    b: Sequence[float],
    step: float = 0.5,
    half_width: int = 1,
) -> List[float]:
    """Sample intensities along the line from ``a`` to ``b``.

    ``pixels`` is either a flat sequence of ``width * height`` numbers in row
    order or a list of ``height`` rows of ``width`` numbers. Samples are taken
    every ``step`` pixels starting at ``a`` using bilinear interpolation. Each
    sample is the mean over a strip that extends ``half_width`` pixels to
    either side of the line (``half_width=0`` samples the line alone).
    Positions outside the image are clamped to the nearest edge pixel.
    """
    if step <= 0:
        raise ValueError("step must be greater than zero")
    if half_width < 0:
        raise ValueError("half_width must not be negative")
    read = _pixel_reader(pixels, width, height)
    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    length = math.hypot(bx - ax, by - ay)
    if length == 0:
        raise ValueError("the two end points of the line coincide")
    ux, uy = (bx - ax) / length, (by - ay) / length
    nx, ny = -uy, ux
    offsets = range(-int(half_width), int(half_width) + 1)
    count = int(math.floor(length / step + 1e-9)) + 1
    samples = []
    for i in range(count):
        cx = ax + ux * step * i
        cy = ay + uy * step * i
        total = 0.0
        for k in offsets:
            total += _bilinear(read, width, height, cx + nx * k, cy + ny * k)
        samples.append(total / len(offsets))
    return samples


def _fail(reason: str, **known) -> GapResult:
    fields = dict(
        width_px=None,
        left_edge=None,
        right_edge=None,
        trough_value=None,
        shoulder_left=None,
        shoulder_right=None,
        contrast=None,
    )
    fields.update(known)
    return GapResult(ok=False, reason=reason, **fields)


def _shoulder(
    work: Sequence[float], start: int, direction: int, tol: float, needed: float, plateau_n: int
):
    """Walk outwards from the trough and return ``(level, status)``.

    The walk follows the rising edge. Steps smaller than ``tol`` are treated
    as ripple. Once the profile has risen by at least ``needed`` above the
    trough, the walk stops when the profile has stayed level for
    ``plateau_n`` samples or has fallen back by more than half of the rise.
    The shoulder level is the median of the level stretch.

    ``status`` is "ok"; "no rise" (the gap reaches the end of the profile);
    "low" (the profile rose, but by less than ``needed``; the level reached is
    returned); or "still rising" (the profile ends before the shoulder levels
    off).
    """
    trough = work[start]
    level = trough
    window: List[float] = []
    risen = False
    i = start + direction
    while 0 <= i < len(work):
        value = work[i]
        if value > level + tol:
            level = value
            window = []
            risen = level - trough >= needed
        else:
            if risen and value < level - max(tol, 0.5 * (level - trough)):
                break
            window.append(value)
            if risen and len(window) >= plateau_n:
                break
        i += direction
    if not risen:
        if level - trough <= tol:
            return None, "no rise"
        return (statistics.median(window) if window else level), "low"
    if not window:
        if 0 <= i < len(work):
            # A sharp peak followed directly by a drop: use the peak itself.
            return level, "ok"
        return None, "still rising"
    return statistics.median(window), "ok"


def _crossing(work: Sequence[float], start: int, direction: int, level: float) -> Optional[float]:
    """Fractional sample index where the profile first reaches ``level``."""
    i = start + direction
    while 0 <= i < len(work):
        if work[i] >= level:
            inner = work[i - direction]
            outer = work[i]
            if outer == inner:
                return float(i)
            fraction = (level - inner) / (outer - inner)
            return (i - direction) + direction * fraction
        i += direction
    return None


def gap_width(
    samples: Sequence[float],
    step_px: float,
    polarity: str = "dark",
    min_contrast: float = 0.15,
    min_contrast_abs: float = 0.0,
    noise_tolerance: float = 0.05,
    plateau_px: float = 3.0,
) -> GapResult:
    """Measure the width of the main gap in an intensity profile.

    ``samples`` are evenly spaced values ``step_px`` pixels apart, as returned
    by :func:`sample_line`. With ``polarity="dark"`` the gap is the lowest
    trough of the profile (for example fluid on a T1-weighted image); with
    ``polarity="bright"`` it is the highest peak.

    Method: find the lowest sample; walk outwards on each side up the rising
    edge until the profile levels off, and take the median of that level
    stretch as the shoulder; on each side find where the profile crosses the
    level halfway between the trough and that side's shoulder, interpolating
    linearly between samples. The width is the distance between the two
    crossings. The shoulder is the tissue next to the gap, not the brightest
    point further along the line.

    The result has ``ok=False`` and a ``reason`` when

    * the profile is too short or completely flat,
    * the contrast (smaller shoulder minus trough) is below
      ``min_contrast`` times the range of the whole profile, or below
      ``min_contrast_abs`` in intensity units, or
    * an edge runs off the end of the profile, so one side has no shoulder.

    ``min_contrast`` is relative to the profile's own range, so it cannot
    reject a profile that holds nothing but noise; set ``min_contrast_abs``
    to a value above the noise level of the image to cover that case.
    ``noise_tolerance`` (a fraction of the profile's range) is the size of
    ripple that is ignored while looking for the shoulders, and ``plateau_px``
    is how long the profile must stay level to count as a shoulder.

    Noise: the trough is the single lowest sample and no smoothing is applied
    here, so on a noisy image the result can be wrong while ``ok`` is still
    True. Sampling with a wider strip (``half_width`` in :func:`sample_line`)
    averages the noise down before this function sees the profile.
    """
    if polarity not in ("dark", "bright"):
        raise ValueError('polarity must be "dark" or "bright"')
    if step_px <= 0:
        raise ValueError("step_px must be greater than zero")
    values = [float(v) for v in samples]
    if len(values) < 5:
        return _fail("profile is too short (fewer than 5 samples)")
    if any(not math.isfinite(v) for v in values):
        return _fail("profile contains values that are not finite")
    sign = 1.0 if polarity == "dark" else -1.0
    work = [sign * v for v in values]
    low = min(work)
    span = max(work) - low
    if span <= 0:
        return _fail("profile is flat: no gap to measure")
    tol = noise_tolerance * span
    plateau_n = max(1, int(round(plateau_px / step_px)))

    first = work.index(low)
    last = first
    while last + 1 < len(work) and work[last + 1] == low:
        last += 1
    trough_value = sign * low

    needed = max(min_contrast * span, min_contrast_abs, tol)
    left_level, left_status = _shoulder(work, first, -1, tol, needed, plateau_n)
    right_level, right_status = _shoulder(work, last, +1, tol, needed, plateau_n)
    for side, status in (("left", left_status), ("right", right_status)):
        if status == "no rise":
            return _fail(
                f"the gap runs off the {side} end of the profile",
                trough_value=trough_value,
            )
        if status == "still rising":
            return _fail(
                f"the profile ends before the {side} shoulder levels off",
                trough_value=trough_value,
            )

    contrast = min(left_level - low, right_level - low)
    known = dict(
        trough_value=trough_value,
        shoulder_left=sign * left_level,
        shoulder_right=sign * right_level,
        contrast=contrast,
    )
    if "low" in (left_status, right_status) or contrast < needed or contrast <= 0:
        return _fail(
            f"no clear gap: contrast {contrast:.4g} is below the required {needed:.4g}",
            **known,
        )

    left_pos = _crossing(work, first, -1, low + (left_level - low) / 2.0)
    right_pos = _crossing(work, last, +1, low + (right_level - low) / 2.0)
    if left_pos is None or right_pos is None:
        side = "left" if left_pos is None else "right"
        return _fail(f"no half-height edge found on the {side} side", **known)

    return GapResult(
        width_px=(right_pos - left_pos) * step_px,
        left_edge=left_pos * step_px,
        right_edge=right_pos * step_px,
        ok=True,
        reason="",
        **known,
    )


def gap_between_points(
    pixels,
    width: int,
    height: int,
    a: Sequence[float],
    b: Sequence[float],
    polarity: str = "dark",
    step: float = 0.5,
    half_width: int = 1,
    **gap_options,
) -> GapResult:
    """Sample the line from ``a`` to ``b`` and measure the gap on it.

    Extra keyword arguments are passed to :func:`gap_width`.
    """
    samples = sample_line(pixels, width, height, a, b, step=step, half_width=half_width)
    return gap_width(samples, step, polarity=polarity, **gap_options)


def load_grayscale(path) -> Tuple[List[List[float]], int, int]:
    """Read an image file and return ``(rows, width, height)``.

    ``rows`` is a list of rows of numbers. 8-bit and colour images are
    converted to 8-bit grayscale; 16-bit, 32-bit integer and floating point
    images keep their values. Needs Pillow, which is an optional dependency.
    """
    try:
        from PIL import Image
    except ImportError:
        raise ImportError(
            "Reading image files needs Pillow, which is not installed. "
            'Install it with: pip install "isophoricbrain[image]"'
        ) from None
    from array import array

    with Image.open(path) as image:
        width, height = image.size
        if image.mode in ("I", "F") or image.mode.startswith("I;16"):
            data = array("f")
            data.frombytes(image.convert("F").tobytes())
        else:
            data = image.convert("L").tobytes()
    rows = [list(data[y * width:(y + 1) * width]) for y in range(height)]
    return rows, width, height
