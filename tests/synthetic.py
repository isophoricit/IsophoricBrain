"""Synthetic test images, built in memory. No image file is stored in the repository."""

import math


def band_image(width, height, centre, angle_deg, band_width, inside, outside):
    """Rows of an image with one straight band of ``band_width`` pixels.

    The band passes through ``centre`` and runs in the direction ``angle_deg``
    (0 = along x). Each pixel holds the area-weighted mix of ``inside`` and
    ``outside`` for a one-pixel-wide box across the band edge, so the edges
    are anti-aliased and the half-height points sit on the true edges.
    """
    theta = math.radians(angle_deg)
    # Unit normal to the band direction.
    nx, ny = -math.sin(theta), math.cos(theta)
    rows = []
    for y in range(height):
        row = []
        for x in range(width):
            distance = abs((x - centre[0]) * nx + (y - centre[1]) * ny)
            coverage = min(1.0, max(0.0, band_width / 2.0 - distance + 0.5))
            row.append(outside + (inside - outside) * coverage)
        rows.append(row)
    return rows


def across_band(centre, angle_deg, half_length):
    """End points of a line through ``centre`` at a right angle to the band."""
    theta = math.radians(angle_deg)
    nx, ny = -math.sin(theta), math.cos(theta)
    a = (centre[0] - nx * half_length, centre[1] - ny * half_length)
    b = (centre[0] + nx * half_length, centre[1] + ny * half_length)
    return a, b
