# SPDX-License-Identifier: MIT
"""Measure the XZ union of projected support faces, including holes and overlaps.

Use the exact binary input positions to decide whether two faces share any
interior. Only a pair with a positive overlap needs rational clipping.
"""

import math
from fractions import Fraction

from .kit_io import require


def _turn(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def _twice(shape):
    # Convex polygons only. With the scaled grid even tiny positive areas
    # survive a large offset from the origin.
    return sum(_turn(shape[0], shape[j - 1], shape[j]) for j in range(2, len(shape)))


def _sides(shape):
    return zip(shape, shape[1:] + shape[:1])


def _apart(first, second):
    # For convex polygons a supporting line can separate the two interiors.
    # Passing a common vertex or edge is allowed.
    return any(all(_turn(a, b, p) <= 0 for p in second) for a, b in _sides(first))


def _cut(shape, a, b):
    """Partition a convex polygon on the directed line from a to b."""
    left, right = [], []
    for p, q in _sides(shape):
        h, k = _turn(a, b, p), _turn(a, b, q)
        if h >= 0:
            left.append(p)
        if h <= 0:
            right.append(p)
        if (h > 0 > k) or (h < 0 < k):
            t = Fraction(h, h - k)
            hit = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
            left.append(hit)
            right.append(hit)
    return left, right


def _subtract(shape, triangle):
    """Return disjoint outside pieces and the intersection."""
    pieces = []
    for a, b in _sides(triangle):
        shape, out = _cut(shape, a, b)
        if _twice(out):
            pieces.append(out)
        if not _twice(shape):
            return pieces, []
    return pieces, shape


def _frame(faces):
    """Turn the complete set of finite base-two coordinates into integers."""
    scale = 1
    for _, triangle in faces:
        require(len(triangle) == 3, "expected three floor vertices")
        for point in triangle:
            require(len(point) == 2, "expected an XZ pair")
            for v in point:
                require(type(v) in (float, int) and math.isfinite(v), "invalid floor coordinate")
                scale = max(scale, v.as_integer_ratio()[1])

    def scale_value(value):
        n, d = value.as_integer_ratio()
        return n * (scale // d)

    table = []
    for uid, triangle in faces:
        a, b, c = (tuple(map(scale_value, p)) for p in triangle)
        sign = _turn(a, b, c)
        require(sign != 0, "zero projected area")
        shape = (a, b, c) if sign > 0 else (a, c, b)
        x, z = zip(*shape)
        table.append((min(x), max(x), min(z), max(z), uid, shape))
    return scale, sorted(table)


def triangle_union(faces, *, outlines=False):
    """Measure labelled overlaps without filling gaps between support pads.

    Supply (part ID, triangle) pairs. Each triangle is three (x,z) pairs.
    Every repeated layer adds to repeated_area_m2. A region under three
    triangles contributes once to union_area_m2 and twice to repeated_area_m2.
    The optional polygons describe the repeated layers in the same sense.
    """
    scale, table = _frame(list(faces))
    full = repeated = pairs = 0
    crossings = set()
    shapes = []
    active = []
    for left, right, low, high, uid, face in table:
        # Subtract earlier triangles from only the uncovered pieces. This
        # handles arbitrary depth without a pairwise area double subtraction.
        full += _twice(face)
        pieces = [face]
        active = [row for row in active if row[0] > left]
        for _, bottom, top, name, older in active:
            if high <= bottom or low >= top or _apart(face, older) or _apart(older, face):
                continue
            pairs += 1
            if uid != name:
                crossings.add(tuple(sorted([uid, name])))
            free = []
            for piece in pieces:
                remaining, covered = _subtract(piece, older)
                free.extend(remaining)
                if covered:
                    repeated += _twice(covered)
                    if outlines:
                        shapes.append(
                            {
                                "parts": [name, uid],
                                "xz": [[float(x / scale), float(z / scale)] for x, z in covered],
                            }
                        )
            pieces = free
        active.append((right, low, high, uid, face))

    den = 2 * scale * scale
    result = {
        "union_area_m2": float((full - repeated) / den),
        "repeated_area_m2": float(repeated / den),
        "overlap_pairs": pairs,
        "overlapping_parts": [list(pair) for pair in sorted(crossings)],
    }
    if outlines:
        result["repeated_layers"] = shapes
    return result
