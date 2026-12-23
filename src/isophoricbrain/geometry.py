"""Plane geometry on image points.

Points are ``(x, y)`` pixel coordinates in the usual image convention: x grows
to the right, y grows downwards. ``spacing`` is the pixel size in millimetres,
either one number (square pixels) or ``(sx, sy)``. Every length and angle is
computed after converting the points to millimetres, so anisotropic pixels are
handled correctly.
"""

from __future__ import annotations

import math
from typing import Sequence, Tuple, Union

Point = Sequence[float]
Spacing = Union[float, Sequence[float]]


def normalize_spacing(spacing: Spacing = 1.0) -> Tuple[float, float]:
    """Return ``(sx, sy)`` in mm per pixel from a number or a pair."""
    if isinstance(spacing, bool):
        raise ValueError("spacing must be a number or a pair of numbers")
    if isinstance(spacing, (int, float)):
        sx = sy = float(spacing)
    else:
        try:
            sx, sy = (float(v) for v in spacing)
        except (TypeError, ValueError):
            raise ValueError("spacing must be a number or a pair of numbers") from None
    if not (math.isfinite(sx) and math.isfinite(sy)) or sx <= 0 or sy <= 0:
        raise ValueError("spacing must be finite and greater than zero")
    return sx, sy


def to_mm(point: Point, spacing: Spacing = 1.0) -> Tuple[float, float]:
    """Convert a pixel point to millimetres."""
    sx, sy = normalize_spacing(spacing)
    return float(point[0]) * sx, float(point[1]) * sy


def distance_mm(a: Point, b: Point, spacing: Spacing = 1.0) -> float:
    """Distance between two points in millimetres."""
    ax, ay = to_mm(a, spacing)
    bx, by = to_mm(b, spacing)
    return math.hypot(bx - ax, by - ay)


def _angle_between_vectors(ux: float, uy: float, vx: float, vy: float) -> float:
    if (ux == 0 and uy == 0) or (vx == 0 and vy == 0):
        raise ValueError("angle is undefined: two of the points coincide")
    cross = ux * vy - uy * vx
    dot = ux * vx + uy * vy
    return math.degrees(math.atan2(abs(cross), dot))


def angle_deg(a: Point, vertex: Point, b: Point, spacing: Spacing = 1.0) -> float:
    """Angle at ``vertex`` between the rays to ``a`` and to ``b``, 0 to 180 degrees."""
    ax, ay = to_mm(a, spacing)
    vx, vy = to_mm(vertex, spacing)
    bx, by = to_mm(b, spacing)
    return _angle_between_vectors(ax - vx, ay - vy, bx - vx, by - vy)


def angle_between_lines_deg(
    p1: Point, p2: Point, q1: Point, q2: Point, spacing: Spacing = 1.0
) -> float:
    """Angle between the direction ``p1 -> p2`` and the direction ``q1 -> q2``.

    The result is between 0 and 180 degrees. The order of the points matters:
    reversing one of the two lines gives the supplementary angle
    (180 minus the result).
    """
    p1x, p1y = to_mm(p1, spacing)
    p2x, p2y = to_mm(p2, spacing)
    q1x, q1y = to_mm(q1, spacing)
    q2x, q2y = to_mm(q2, spacing)
    return _angle_between_vectors(p2x - p1x, p2y - p1y, q2x - q1x, q2y - q1y)


def signed_distance_to_line_mm(
    point: Point, line_a: Point, line_b: Point, spacing: Spacing = 1.0
) -> float:
    """Perpendicular distance from ``point`` to the line through ``line_a`` and ``line_b``.

    Sign convention: the result is positive when the point is on the left of
    the direction ``line_a -> line_b`` as the image is displayed (y pointing
    down), and negative when it is on the right.

    Example: with ``line_a = (0, 0)`` and ``line_b = (10, 0)`` the direction
    points to the right of the screen. A point above the line on screen, such
    as ``(5, -3)``, is on the left of that direction and gives ``+3``; a point
    below the line on screen, such as ``(5, 3)``, gives ``-3``.
    """
    px, py = to_mm(point, spacing)
    ax, ay = to_mm(line_a, spacing)
    bx, by = to_mm(line_b, spacing)
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    if length == 0:
        raise ValueError("line is undefined: its two points coincide")
    cross = dx * (py - ay) - dy * (px - ax)
    # With y pointing down, a positive cross product means the point is on the
    # right of the direction as displayed, so the sign is reversed here.
    return -cross / length


def foot_of_perpendicular(
    point: Point, line_a: Point, line_b: Point, spacing: Spacing = 1.0
) -> Tuple[float, float]:
    """Point on the line through ``line_a`` and ``line_b`` closest to ``point``.

    The input and the result are pixel coordinates. The projection is done in
    millimetres, so with anisotropic ``spacing`` the result is the true foot of
    the perpendicular and not the one that merely looks perpendicular in pixels.
    """
    sx, sy = normalize_spacing(spacing)
    px, py = to_mm(point, spacing)
    ax, ay = to_mm(line_a, spacing)
    bx, by = to_mm(line_b, spacing)
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    if length_sq == 0:
        raise ValueError("line is undefined: its two points coincide")
    t = ((px - ax) * dx + (py - ay) * dy) / length_sq
    return (ax + t * dx) / sx, (ay + t * dy) / sy
