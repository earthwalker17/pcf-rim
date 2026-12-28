# SPDX-License-Identifier: MIT
"""Audit one non-repeating UV layout in Blender's V-up convention.

This optional module uses NumPy. All triangle indices refer to face corners.
Mesh vertices may have different coordinates on opposite sides of a seam.
"""

import math

import numpy as np

_CHUNK = 2048
_LEFT = np.array([0, 0, 1, 1], dtype=np.intp)
_RIGHT = np.array([0, 1, 0, 1], dtype=np.intp)


def _spread(x):
    """Place 16 coordinate bits at even bit positions for a Morton sort."""
    bits = (x * 65535).astype(np.uint32)
    for shift, mask in ((8, 0x00FF00FF), (4, 0x0F0F0F0F), (2, 0x33333333), (1, 0x55555555)):
        bits = (bits | (bits << shift)) & mask
    return bits


def _intersecting(low, high, i, j):
    # An intersection confined to the boundary of either box has zero area.
    keep = (low[i, 0] < high[j, 0]) & (low[j, 0] < high[i, 0])
    keep &= (low[i, 1] < high[j, 1]) & (low[j, 1] < high[i, 1])
    return i[keep], j[keep]


def _descend(levels, depth, start, end):
    """Visit upper-triangular pairs in bounded batches, including sibling boxes."""
    low, high = levels[depth]
    for k in range(0, len(start), _CHUNK):
        i = (2 * start[k : k + _CHUNK, None] + _LEFT).ravel()
        j = (2 * end[k : k + _CHUNK, None] + _RIGHT).ravel()
        # At internal levels the diagonal still contains distinct descendants.
        valid = (j < len(low)) & ((i <= j) if depth else (i < j))
        i, j = _intersecting(low, high, i[valid], j[valid])
        if len(i):
            if depth:
                yield from _descend(levels, depth - 1, i, j)
            else:
                yield i, j


def _pairs(points):
    """Spatially order triangle boxes and merge adjacent pairs into a tree."""
    low = points.min(axis=1)
    high = points.max(axis=1)
    if len(points) <= 64:
        i, j = _intersecting(low, high, *np.triu_indices(len(points), k=1))
        if len(i):
            yield i, j
        return

    # Quantization affects ordering only. Every test uses the unrounded boxes.
    x, y = ((low + high) * 0.5).T
    order = np.argsort(_spread(x) | (_spread(y) << 1), kind="stable")
    low, high = low[order], high[order]
    levels = [(low, high)]
    while len(low) > 1:
        first = np.arange(0, len(low), 2)
        low = np.minimum.reduceat(low, first, axis=0)
        high = np.maximum.reduceat(high, first, axis=0)
        levels.append((low, high))
    root = np.zeros(1, dtype=np.intp)
    for i, j in _descend(levels, len(levels) - 2, root, root):
        yield order[i], order[j]


def _exact_turn(a, b, p):
    """Resolve cancellation on arbitrary binary64 inputs using a common denominator."""
    ratios = [float(v).as_integer_ratio() for pair in (a, b, p) for v in pair]
    scale = max(den for _, den in ratios)
    x, y, u, v, s, t = (n * (scale // den) for n, den in ratios)
    det = (u - x) * (t - y) - (v - y) * (s - x)
    value = det / (scale * scale)
    if value == 0 and det:
        return math.ulp(0.0) if det > 0 else -math.ulp(0.0)
    return value


def _turns(a, b, p, grid):
    """Signed double areas from one directed edge to one or more test points."""
    dx = (b[:, 0] - a[:, 0])[:, None]
    dy = (b[:, 1] - a[:, 1])[:, None]
    x = p[:, :, 0] - a[:, None, 0]
    y = p[:, :, 1] - a[:, None, 1]
    left, right = dx * y, dy * x
    det = left - right
    if not grid:
        # A sign near the accumulated roundoff bound needs an exact test.
        # Shared endpoints and axis-aligned collinearity are exact zeros.
        error = (abs(left) + abs(right)) * (8 * math.ulp(1.0)) + np.finfo(float).tiny
        uncertain = abs(det) <= error
        at_tip = (p[:, :, 0] == b[:, None, 0]) & (p[:, :, 1] == b[:, None, 1])
        uncertain &= ~(((x == 0) & (y == 0)) | at_tip)
        uncertain &= ~(((x == 0) & (dx == 0)) | ((y == 0) & (dy == 0)))
        for i, j in zip(*np.nonzero(uncertain)):
            det[i, j] = _exact_turn(a[i], b[i], p[i, j])
    return det


def _overlap(a, b, grid):
    """A CCW edge separates interiors if all opposite corners lie on or to its right."""
    possible = np.ones(len(a), dtype=bool)
    for source, target in ((a, b), (b, a)):
        for k in range(3):
            signs = _turns(source[:, k - 1], source[:, k], target, grid)
            possible &= (signs > 0).any(axis=1)
            if not possible.any():
                return None
    return int(np.argmax(possible))


def verify(uv, triangles, *, groups=None):
    """Check that UV triangles have positive area and disjoint interiors.

    Supply real (L, 2) corner coordinates in [0, 1] and integer (T, 3)
    indices. Flip glTF V back to Blender V before calling. Optional integer
    island labels of shape (T,) provide diagnostic context only. Cross-island
    pairs and pairs within the same island undergo identical checks.

    Shared edges, isolated contacts and seams are allowed. Raises ValueError on
    invalid data or overlaps, reporting zero-based triangle numbers. Returns a
    JSON-compatible dict with the triangle count, summed UV area (coverage)
    and smallest individual UV area. This does not measure texture padding.
    """
    uv, faces = np.asarray(uv), np.asarray(triangles)
    if uv.ndim != 2 or uv.shape[1] != 2 or uv.dtype.kind not in "fiu":
        raise ValueError("Expected real (L, 2) UV coordinates")
    if not np.isfinite(uv).all() or (uv < 0).any() or (uv > 1).any():
        raise ValueError("UV coordinates must be finite and in [0, 1]")
    if (
        faces.ndim != 2
        or faces.shape[1] != 3
        or not len(faces)
        or faces.dtype.kind not in "iu"
        or int(faces.min()) < 0
        or int(faces.max()) >= len(uv)
    ):
        raise ValueError("Expected nonempty (T, 3) integer indices into the UV array")
    if groups is not None:
        groups = np.asarray(groups)
        if groups.shape != (len(faces),) or groups.dtype.kind not in "iu":
            raise ValueError("Expected one integer group label per triangle")

    points = uv[faces].astype(np.float64, copy=False)
    # On a 2^-24 lattice, each determinant needs at most 49 significant bits.
    # Binary64 therefore handles all signs exactly, even at one grid step.
    scaled = points * (1 << 24)
    grid = np.equal(scaled, np.rint(scaled)).all()
    del scaled
    with np.errstate(under="ignore"):
        area = _turns(points[:, 0], points[:, 1], points[:, 2:], grid).ravel() * 0.5
        if (area <= 0).any():
            raise ValueError(f"UV triangle {int(np.argmax(area <= 0))} has nonpositive area")
        for i, j in _pairs(points):
            conflict = _overlap(points[i], points[j], grid)
            if conflict is not None:
                a, b = sorted((int(i[conflict]), int(j[conflict])))
                context = "" if groups is None else f" (groups {groups[a]} and {groups[b]})"
                raise ValueError(f"UV triangles {a} and {b} overlap{context}")
    return {
        "triangles": len(faces),
        "coverage": float(area.sum()),
        "minimum_area": float(area.min()),
    }
