# SPDX-License-Identifier: MIT
"""Create tiled texture coordinates and tangent frames for glTF triangles.

Projection is in mesh space, measured in metres. Use repeat wrapping on both
texture axes. This optional module requires NumPy 2 or later.
"""

from hashlib import blake2s

import numpy as np

# Rows are dU and dV, indexed by the discarded axis. glTF is Y-up. V runs
# down both vertical charts, and U x V always points along the negative axis.
_PLANES = np.array(
    [[[0, 0, -1], [0, -1, 0]], [[1, 0, 0], [0, 0, 1]], [[1, 0, 0], [0, -1, 0]]], dtype=np.float64
)


def _dot(a, b):
    return np.einsum("ij,ij->i", a, b)


def _dominant(v):
    # Break near-ties consistently on adjacent triangles of a 45 degree bevel.
    size = np.abs(v)
    return (size >= size.max(axis=1, keepdims=True) * (1 - 1e-6)).argmax(axis=1)


def _unreliable(uv, area):
    """Check the stored float32 coordinates against the signed projected area."""
    p = uv.astype(np.float64)
    a, b = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    actual = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    return (area != 0) & (np.abs(actual - area) > np.abs(area) * 0.005)


def _repair(uv, xy, area, planes, tile, phase):
    """Split only the faces whose rounded UVs lose orientation or scale."""
    split = _unreliable(uv, area)
    todo = np.flatnonzero(split)
    if not len(todo):
        return split
    # First shift by whole tiles, exactly equivalent under repeat sampling.
    anchor = xy[todo, :1] / tile + phase
    relative = (xy[todo] - xy[todo, :1]) / tile
    uv[todo] = relative + (anchor - np.rint(anchor))
    bad = _unreliable(uv[todo], area[todo])
    todo, relative = todo[bad], relative[bad]
    if not len(todo):
        return split
    # A tiny face may be smaller than one float32 step even within one tile.
    # Sacrifice the phase on that face before changing its orientation.
    uv[todo] = relative
    bad = _unreliable(uv[todo], area[todo])
    if not bad.any():
        return split
    # An extremely thin diagonal sliver can lose its altitude to cancellation.
    # Align one axis to its longer incident edge and store the altitude directly.
    todo, relative = todo[bad], relative[bad]
    a, b = relative[:, 1], relative[:, 2]
    first = _dot(a, a) >= _dot(b, b)
    edge = np.where(first[:, None], a, b)
    length = np.sqrt(_dot(edge, edge))
    axis = edge / length[:, None]
    x, y = axis[:, :1], axis[:, 1:]
    u, v = planes[todo, 0], planes[todo, 1]
    planes[todo, 0], planes[todo, 1] = x * u + y * v, x * v - y * u
    uv[todo, 1, 0], uv[todo, 2, 0] = _dot(a, axis), _dot(b, axis)
    uv[todo, 1, 1] = np.where(first, 0.0, -area[todo] / length)
    uv[todo, 2, 1] = np.where(first, area[todo] / length, 0.0)
    if _unreliable(uv[todo], area[todo]).any():
        raise ValueError("Projected geometry exceeds float32 UV precision")
    return split


def _seams(triangles, count, charts, split):
    """Keep every input row at its own index. Append copies only at seams."""
    extra = int(split.sum())
    charts[split] = 6 + np.arange(extra)
    keys = triangles * (6 + extra) + charts[:, None]
    unique, inverse = np.unique(keys.ravel(), return_inverse=True)
    source = unique // (6 + extra)
    copy = np.diff(source, prepend=-1) == 0
    target = source.copy()
    target[copy] = count + np.arange(copy.sum())
    return np.concatenate((np.arange(count, dtype=np.int64), source[copy])), target[inverse.ravel()]


def _tangents(normals, planes, signs):
    # The intersection of a constant-V plane and the smooth shading plane
    # is dP/du. The glTF bitangent is sign * cross(N,T), pointing towards +V.
    tangent = np.cross(planes[:, 1], normals) * signs[:, None]
    length = np.sqrt(_dot(tangent, tangent))
    bad = length < 1e-10
    if bad.any():
        # At a smooth pole V is parallel to the normal. U is then well defined.
        u, n = planes[bad, 0], normals[bad]
        tangent[bad] = u - n * _dot(u, n)[:, None]
        length[bad] = np.linalg.norm(tangent[bad], axis=1)
    result = np.empty((len(normals), 4), dtype=np.float32)
    result[:, :3] = tangent / length[:, None]
    result[:, 3] = signs
    return result


def coordinates(positions, normals, indices, *, tile_m, mesh_key):
    """Project a Y-up mesh primitive onto its dominant planes.

    Pass matching (N, 3) positions and nonzero normals, a flat integer triangle
    index array, a positive tile width in metres and a stable string key. Reuse
    the same key on all material primitives of a mesh to align their tile phase.

    Return (source_rows, uv, tangents, new_indices). Index the input attributes
    with source_rows to duplicate seam vertices. Both index arrays are flat.
    The float32 UVs and tangents have two and four columns respectively. The
    glTF bitangent is tangent.w * cross(normal, tangent.xyz).

    Degenerate faces keep their corner order and use a normal-based projection.
    Raise ValueError for invalid arrays or unrepresentable texture coordinates.
    """
    p, n, idx = np.asarray(positions), np.asarray(normals), np.asarray(indices)
    scale = np.asarray(tile_m)
    if scale.ndim or scale.dtype.kind not in "fiu" or not isinstance(mesh_key, str):
        raise ValueError("Expected a scalar tile width and a string mesh key")
    if (
        p.ndim != 2
        or p.shape[1] != 3
        or p.shape != n.shape
        or p.dtype.kind not in "fiu"
        or n.dtype.kind not in "fiu"
    ):
        raise ValueError("Expected matching real Nx3 positions and normals")
    if (
        idx.ndim != 1
        or idx.size % 3
        or idx.dtype.kind not in "ui"
        or (idx.size and (int(idx.min()) < 0 or int(idx.max()) >= len(p)))
    ):
        raise ValueError("Expected flat, valid triangle indices")
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise", under="ignore"):
            return _project(
                p.astype(np.float64, copy=False),
                n.astype(np.float64, copy=False),
                idx,
                float(scale),
                mesh_key,
            )
    except (OverflowError, FloatingPointError) as exc:
        raise ValueError("Coordinates or tile width exceed the supported numerical range") from exc


def _project(pos, n, idx, tile, mesh_key):
    if not np.isfinite(tile) or tile <= 0:
        raise ValueError("Expected a positive finite tile width")
    if not np.isfinite(pos).all() or not np.isfinite(n).all():
        raise ValueError("Expected finite positions and normals")
    lengths = np.sqrt(_dot(n, n))
    if not np.isfinite(lengths).all() or not np.all(lengths > 0):
        raise ValueError("Expected finite nonzero normal lengths")
    n = n / lengths[:, None]
    triangles = idx.astype(np.int64, copy=False).reshape(-1, 3)
    xyz = pos[triangles]
    face = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
    shading = n[triangles].sum(axis=1)
    degenerate = ~face.any(axis=1)
    direction = np.where(degenerate[:, None], shading, face)
    axes = _dominant(direction)
    planes = _PLANES[axes]
    component = direction[np.arange(len(axes)), axes]
    # Keep W constant on each face, including when mirrored triangles have
    # reversed winding relative to their supplied shading normals.
    negative = (component > 0) ^ (_dot(face, shading) < 0)
    signs = np.where(negative, -1.0, 1.0)
    area = -np.where(degenerate, 0.0, component) / tile / tile
    if not np.isfinite(area).all() or np.any((area == 0) & ~degenerate):
        raise ValueError("Projected triangle area exceeds the supported numerical range")
    # A stable fractional translation varies the paint across different meshes.
    digest = blake2s(mesh_key.encode("utf8"), digest_size=4).digest()
    phase = np.frombuffer(digest, dtype="<u2").astype(np.float64) / 65536 - 0.5
    xy = np.einsum("fik,fjk->fij", xyz, planes)
    uv = (xy / tile + phase).astype(np.float32)
    split = _repair(uv, xy, area, planes, tile, phase)
    rows, output = _seams(triangles, len(pos), 2 * axes + negative, split)

    # Start with valid frames for any unreferenced input vertices as well.
    normals_out = n[rows]
    default = _dominant(normals_out)
    bases = _PLANES[default]
    handedness = np.where(normals_out[np.arange(len(rows)), default] > 0, -1.0, 1.0)
    texcoords = (np.einsum("ik,ijk->ij", pos[rows], bases) / tile + phase).astype(np.float32)
    for corner in range(3):
        dest = output[corner::3]
        texcoords[dest] = uv[:, corner]
        bases[dest] = planes
        handedness[dest] = signs
    if not np.isfinite(texcoords).all():
        raise ValueError("Nonfinite texture coordinates")
    tangents = _tangents(normals_out, bases, handedness)
    if not np.isfinite(tangents).all():
        raise ValueError("Nonfinite tangent frame")
    return rows, texcoords, tangents, output
