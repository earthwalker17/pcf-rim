# SPDX-License-Identifier: MIT
"""Create an independent paint map for one polygon mesh.

Each UV belongs to a polygon corner. The input triangulation supplies the
winding and preserves any pre-existing diagonals. All calculations are local
to the installed mesh data. Instances deliberately share the same chart.
"""

import bisect
import itertools
import math
from dataclasses import dataclass

import numpy as np

from .uv_audit import verify

# Binary coordinates on this lattice survive the glTF flip 1-v and return.
_GRID = 1 << 24
_DIRECTIONS = np.array([d for d in itertools.product((-1, 0, 1), repeat=3) if any(d)], dtype=float)
_DIRECTIONS /= np.linalg.norm(_DIRECTIONS, axis=1, keepdims=True)


@dataclass(frozen=True)
class Layout:
    uv: np.ndarray
    chart: np.ndarray
    metrics: dict


def _length(x):
    return np.sqrt(np.einsum("ij,ij->i", x, x))


def _unit(x):
    lengths = _length(x)[:, None]
    return x / np.where(lengths > 0, lengths, 1.0)


def _axes(n):
    # Choose a reproducible right-handed frame for each island.
    cross = np.eye(3)[np.argmin(np.abs(n), axis=1)]
    u = _unit(np.cross(cross, n))
    return u, np.cross(n, u)


def _sum_groups(values, groups, count):
    result = np.zeros((count, values.shape[1]), dtype=float)
    np.add.at(result, groups, values)
    return result


def _roots(size, lo, hi):
    roots = np.arange(size)
    # Hook roots only to a smaller root, then shorten all paths together.
    while lo.size:
        np.minimum.at(roots, np.maximum(hi, lo), np.minimum(hi, lo))
        roots = roots[roots]
        lo, hi = roots[lo], roots[hi]
        keep = lo != hi
        lo, hi = lo[keep], hi[keep]
    while np.any(roots[roots] != roots):
        roots = roots[roots]
    return np.unique(roots, return_inverse=True)[1].ravel()


def _adjacency(vertex_count, indices, owner):
    # Ignore non-manifold edges and non-opposing winding. Positions of
    # disconnected shells may coincide, so use source vertex indices.
    start = indices.ravel()
    end = indices[:, [1, 2, 0]].ravel()
    forward = start < end
    edge = np.minimum(start, end) * np.int64(vertex_count) + np.maximum(start, end)
    order = np.argsort(edge, kind="stable")
    values = edge[order]
    matches = values[1:] == values[:-1]
    pairs = np.flatnonzero(matches & ~np.r_[False, matches[:-1]] & ~np.r_[matches[1:], False])
    a, b = order[pairs], order[pairs + 1]
    ok = forward[a] != forward[b]
    a, b = owner[a[ok] // 3], owner[b[ok] // 3]
    return a[a != b], b[a != b]


def _validate(vertices, loops, triangles, polygons):
    xyz, lv, tri, owner = map(np.asarray, (vertices, loops, triangles, polygons))
    if xyz.ndim != 2 or xyz.shape[1] != 3 or not len(xyz) or xyz.dtype.kind not in "fiu":
        raise ValueError("Expected real (V, 3) mesh vertices")
    if not np.isfinite(xyz).all():
        raise ValueError("Nonfinite vertex coordinate")
    if (
        lv.ndim != 1
        or not len(lv)
        or lv.dtype.kind not in "iu"
        or lv.min() < 0
        or lv.max() >= len(xyz)
    ):
        raise ValueError("Expected vertex indices at every polygon corner")
    if tri.ndim != 2 or tri.shape[1] != 3 or not len(tri) or tri.dtype.kind not in "iu":
        raise ValueError("Expected integer triangles of corner indices")
    if tri.min() < 0 or tri.max() >= len(lv) or (tri == tri[:, [1, 2, 0]]).any():
        raise ValueError("Invalid triangulation corner index")
    if owner.shape != (len(tri),) or owner.dtype.kind not in "iu" or owner.min() < 0:
        raise ValueError("Expected one nonnegative polygon index per triangle")
    owner = np.unique(owner, return_inverse=True)[1].ravel()
    loop_face = np.full(len(lv), -1, dtype=np.intp)
    loop_face[tri] = owner[:, None]
    if loop_face.min() < 0 or np.any(loop_face[tri] != owner[:, None]):
        raise ValueError("Every corner must belong to exactly one polygon")
    if np.any(np.bincount(loop_face) != np.bincount(owner) + 2):
        raise ValueError("The polygons and their triangulation disagree")
    xyz = xyz.astype(float, copy=False)
    extent = float(np.max(np.ptp(xyz, axis=0)))
    if not math.isfinite(extent) or extent <= 0:
        raise ValueError("A mesh needs a finite extent")
    # Translation and uniform scaling have no effect on UVs. Work at unit size.
    xyz = (xyz - np.min(xyz, axis=0)) / extent
    return xyz, lv.astype(np.intp, copy=False), tri.astype(np.intp, copy=False), owner, loop_face


def _directions(cross, owner, count):
    normals = _sum_groups(cross, owner, count)
    labels = np.zeros(count, dtype=np.int32)
    # Small, fixed batches avoid raising peak memory on a very large mesh.
    for i in range(0, count, 8192):
        s = slice(i, i + 8192)
        dots = np.einsum("ik,jk->ij", normals[s], _DIRECTIONS)
        labels[s] = np.argmax(dots, axis=1)
    areas = _length(cross)
    alignment = np.einsum("ij,ij->i", cross, _DIRECTIONS[labels[owner]])
    # A strongly warped face gets its own fitted projection. Preserve all its
    # loops together, even if only one of the triangles tipped past the limit.
    lone = np.zeros(count, bool)
    lone[owner[alignment <= 0.5 * areas]] = True
    return labels, lone


def _circle(tri, scale):
    """Map a single collapsed or folded polygon to an ordered simple ring."""
    edges = set()
    for a, b, c in tri.tolist():
        for i, j in ((a, b), (b, c), (c, a)):
            if (j, i) in edges:
                edges.remove((j, i))
            else:
                edges.add((i, j))
    link = dict(edges)
    if len(link) != len(tri) + 2 or len(edges) != len(link):
        raise ValueError("Inconsistent polygon boundary")
    order = [min(link)]
    for _ in range(len(link) - 1):
        if order[-1] not in link:
            raise ValueError("Open polygon boundary")
        order.append(link[order[-1]])
    if len(set(order)) != len(link) or link.get(order[-1]) != order[0]:
        raise ValueError("Disconnected polygon boundary")
    angle = np.arange(len(order)) * (2 * math.pi / len(order))
    return np.asarray(order), scale * np.column_stack((np.cos(angle), np.sin(angle)))


def _orient(points, ids, count, tri):
    """Fit an oriented rectangle, keeping face winding in both quarter turns."""
    # Test principal directions, the longest edge, and regularly spaced angles.
    # Planar panels such as the side of a rotated box should use a tight box.
    centre = _sum_groups(points, ids, count) / np.bincount(ids)[:, None]
    xy = points - centre[ids]
    x, y = xy.T
    second = np.bincount(ids, weights=x * x - y * y)
    moment = 2.0 * np.bincount(ids, weights=x * y)
    pca = np.arctan2(moment, second) * 0.5
    start = tri.ravel()
    edges = points[tri[:, [1, 2, 0]].ravel()] - points[start]
    squared = np.einsum("ij,ij->i", edges, edges)
    longest = np.zeros(count)
    owner = ids[start]
    np.maximum.at(longest, owner, squared)
    selected = squared == longest[owner]
    edge_angle = np.empty(count)
    edge_angle[owner[selected]] = np.arctan2(edges[selected, 1], edges[selected, 0])
    least = np.full(count, np.inf)
    angle = np.zeros(count)
    for theta in (
        np.zeros(count),
        pca,
        edge_angle,
        *(np.full(count, i * math.pi / 16) for i in range(1, 8)),
    ):
        c = np.cos(theta)[ids]
        s = np.sin(theta)[ids]
        u, v = c * x + s * y, c * y - s * x
        mm = np.column_stack((u, v, -u, -v))
        ext = np.full((count, 4), -np.inf)
        np.maximum.at(ext, ids, mm)
        area = (ext[:, 0] + ext[:, 2]) * (ext[:, 1] + ext[:, 3])
        change = area < least
        angle[change] = theta[change]
        least[change] = area[change]
    co, si = np.cos(angle)[ids], np.sin(angle)[ids]
    uv = np.column_stack((co * x + si * y, co * y - si * x))
    minima = np.full((count, 2), np.inf)
    np.minimum.at(minima, ids, uv)
    uv -= minima[ids]
    dims = np.zeros_like(minima)
    np.maximum.at(dims, ids, uv)
    swap = dims[:, 1] > dims[:, 0]
    turn = swap[ids]
    uv[turn] = np.column_stack((uv[turn, 1], dims[ids[turn], 0] - uv[turn, 0]))
    dims[swap] = dims[swap, ::-1]
    return uv, dims


def _shelves(sizes, width):
    # Best fit on a shelf, ordered by decreasing height. The narrow strips
    # tend to fill the spaces left at the ends of the broadest rectangles.
    heights = []
    remaining = []
    rows = []
    total = 0.0
    high = 0.0
    for i, (w, h) in sizes:
        at = bisect.bisect_left(remaining, (w, -1))
        if at == len(remaining):
            first = len(heights)
            heights.append(total)
            total += h
            space = width
        else:
            space, first = remaining.pop(at)
        x = width - space
        rows.append((i, x, heights[first]))
        high = max(high, x + w)
        bisect.insort(remaining, (space - w, first))
    return max(high, total), rows, (high, total)


def _pack(points, ids, dims):
    count = len(dims)
    span = max(math.sqrt(dims[:, 0] @ dims[:, 1]), float(dims.max()))
    if not span > 0 or not math.isfinite(span):
        raise ValueError("No finite area for paint")
    # Reserve a minimum extent for tiny free parts, without stretching
    # one dimension relative to the other.
    stretch = np.maximum(1.0, span * 0.0016 / np.maximum(dims[:, 0], 1.0e-19))
    dims = dims * stretch[:, None]
    points = points * stretch[ids, None]
    pad = span * min(0.00315, 0.067 / math.sqrt(count))
    boxes = dims + 2 * pad
    area = math.sqrt(boxes[:, 0] @ boxes[:, 1])
    ordered = sorted(enumerate(boxes.tolist()), key=lambda d: (-d[1][1], -d[1][0], d[0]))
    widest = boxes[:, 0].max().item()
    attempts = set()
    best = math.inf
    for factor in (0.91, 0.985, 1.026, 1.093, 1.161, 1.272):
        width = max(widest, factor * area)
        if width in attempts:
            continue
        attempts.add(width)
        extent, places, limits = _shelves(ordered, width)
        if extent < best:
            best, solution, frame = extent, places, limits
    origin = np.empty((count, 2))
    for i, x, y in solution:
        origin[i] = (x, y)
    origin += pad + (best - np.array(frame)) * 0.5
    mapped = (points + origin[ids]) / best
    # Reserve a full binary tick at each border even after rounding.
    lattice = np.rint(mapped * _GRID).clip(1, _GRID - 1)
    return (lattice / _GRID).astype("f"), float(pad / best), int(np.sum(stretch > 1))


def _singular_faces(uv, tri, owner):
    # Validate the *quantised* surface. At this precision each cross product
    # and its sign are exact in binary64 for the full unit square.
    t = uv[tri].astype(float, copy=False)
    a, b = (t[:, 1] - t[:, 0]), (t[:, 2] - t[:, 0])
    twice = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    if uv.dtype == np.float32:
        # A near-collinear machining sliver may alternate between valid and
        # collapsed whenever another chart moves it one grid cell. Repair
        # one local neighbourhood at once, including the unstable neighbours.
        longest = np.maximum(np.maximum(_length(a), _length(b)), _length(a - b))
        return np.unique(owner[twice <= longest * (3.0 / _GRID)])
    return np.unique(owner[twice <= 0])


def _conflicts(uv, tri, chart):
    """Find colliding patches by subdivision only on a failed layout."""

    # Disjoint padded rectangles establish an island boundary. Within a
    # patch an overhang can still wrap around and cover an earlier face.
    def check(subset):
        try:
            verify(uv, tri[subset])
            return []
        except ValueError:
            groups = np.unique(chart[subset])
            if len(groups) == 1:
                return groups.tolist()
            flag = chart[subset] < groups[len(groups) // 2]
            invalid = check(subset[flag]) + check(subset[~flag])
            if not invalid:
                raise ValueError("Overlapping paint rectangles")
            return invalid

    return check(np.arange(len(tri)))


def _seam(oriented, sizes, tri, owner, loop_face, group, a, b):
    # A long strip or a narrow ring can leave most of its square unused.
    # Try cutting at existing face boundaries across the chart's long axis.
    # Faces from a planar panel stay together unless that island is itself
    # responsible for restricting the available drawing scale.
    corners = oriented[tri]
    e, f = (corners[:, 1] - corners[:, 0]), (corners[:, 2] - corners[:, 0])
    areas = (e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]) * 0.5
    used = np.bincount(group[owner], weights=areas)
    total = float(np.sum(used))
    width, height = sizes.T
    voids = (used < 0.55 * width * height) & (width * height > 0.056 * total)
    skinny = (width**2 > 2.62 * total) & (width > 2.5 * height)
    eligible = ((np.bincount(group) >= 4) & voids) | skinny
    centres = np.bincount(loop_face, weights=oriented[:, 0]) / np.bincount(loop_face)
    side = centres > 0.5 * width[group]
    return ~(eligible[group[a]] & (group[a] == group[b]) & (side[a] != side[b]))


def unwrap(vertices, loop_vertices, triangles, polygon_indices):
    """Lay out a single mesh, without changing positions or triangulation.

    Supply vertex coordinates (V,3), vertex IDs per corner (L,), oriented
    triangles of corner indices (T,3) and one original polygon ID per
    triangle (T,). For a pure triangle mesh, use the flattened original
    triangle vertex indices as loop_vertices, reshape arange(3*T) to
    (T,3) for triangles and use arange(T) for polygon_indices.

    Returns float32 UVs for all L corners, an island index for each triangle
    and layout statistics. Coverage is the fraction of the unit square used.
    The reported rectangle padding is per side, before snapping to the grid.
    A face whose triangles cannot be projected reliably gets a separate
    convex UV outline. Its 3D shape is preserved.
    """
    xyz, lv, tri, owner, loop_face = _validate(vertices, loop_vertices, triangles, polygon_indices)
    count = int(owner.max()) + 1
    q = xyz[lv[tri]]
    cross = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])
    areas = _length(cross) * 0.5
    buckets, alone = _directions(cross, owner, count)
    a, b = _adjacency(len(xyz), lv[tri], owner)
    same = buckets[a] == buckets[b]
    a, b = a[same], b[same]
    round_face = np.zeros(count, bool)
    best = None
    splits = 0
    for _ in range(24):
        near = ~(alone[a] | alone[b])
        group = _roots(count, a[near], b[near])
        chart = group[owner]
        groups = int(group.max()) + 1
        ids = group[loop_face]
        # Use an area-weighted normal where it represents the entire patch.
        # Retain the initial direction for very broad curved patches.
        normals = _unit(_sum_groups(cross, chart, groups))
        fit = np.einsum("ij,ij->i", cross, normals[chart])
        bad = (fit <= 0.96 * areas) & ~alone[owner]
        normals[chart[bad]] = _DIRECTIONS[buckets[owner[bad]]]
        left, up = _axes(normals)
        points = xyz[lv]
        xy = np.column_stack([np.einsum("ij,ij->i", points, v[ids]) for v in (left, up)])
        for face in np.flatnonzero(round_face):
            mask = owner == face
            order, outline = _circle(
                tri[mask], max(0.00095, math.sqrt(areas[mask].sum() / math.pi))
            )
            xy[order] = outline
        # Repair singular polygons before considering any chart area.
        singular = _singular_faces(xy, tri, owner)
        if singular.size:
            separate = singular[~alone[singular]]
            round_face[singular[alone[singular]]] = True
            alone[separate] = True
            continue
        oriented, sizes = _orient(xy, ids, groups, tri)
        uv, padding, enlarged = _pack(oriented, ids, sizes)
        singular = _singular_faces(uv, tri, owner)
        if singular.size:
            round_face[singular[alone[singular]]] = True
            alone[singular] = True
            continue
        conflicts = _conflicts(uv, tri, chart)
        if conflicts:
            change = np.flatnonzero(np.isin(group, conflicts))
            round_face[change[alone[change]]] = True
            alone[change] = True
            continue
        t = uv[tri].astype(float)
        edge = t[:, 1:] - t[:, :1]
        area2 = edge[:, 0, 0] * edge[:, 1, 1] - edge[:, 0, 1] * edge[:, 1, 0]
        layout = Layout(
            uv,
            chart.astype(np.int32),
            dict(
                charts=groups,
                refinements=splits,
                fallback_faces=int(round_face.sum()),
                isolated_faces=int(alone.sum()),
                enlarged_charts=enlarged,
                coverage=float(area2.sum() * 0.5),
                minimum_area=float(area2.min() * 0.5),
                padding=padding,
                grid=_GRID,
            ),
        )
        if best is None or layout.metrics["coverage"] > 1.055 * best.metrics["coverage"]:
            best = layout
        if best.metrics["coverage"] >= 0.39 or splits >= 4:
            return best
        keep = _seam(oriented, sizes, tri, owner, loop_face, group, a, b)
        if np.all(keep):
            return best
        a, b = a[keep], b[keep]
        splits += 1
    if best is not None:
        return best
    raise ValueError("Cannot give every face a positive, non-overlapping paint chart")
