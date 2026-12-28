# SPDX-License-Identifier: MIT
"""Integrate a finite, soft-edged spotlight up to the first visible surface.

Ray distances and dimensions are in metres. The result is an effective path
length. The caller supplies lamp colour, scattering intensity and phase.
"""

import math

import numpy as np

# Use a fixed batch to keep the temporary coordinate and chord arrays small.
_BLOCK = 16_384
_QUAD = ((-math.sqrt(0.6), 5 / 9), (0.0, 8 / 9), (math.sqrt(0.6), 5 / 9))


def _vector(name, value):
    x = np.asarray(value, dtype=np.float64)
    if x.shape != (3,) or not np.isfinite(x).all():
        raise ValueError(f"{name} must have three finite coordinates")
    return x


def _dot(a, b):
    return np.einsum("ij,ij->i", a, b)


def _clip(offset, direction, distance, axis, length):
    """Intersect the visible segment with the two flat caps."""
    z = float(offset @ axis)
    cosine = np.einsum("ij,j->i", direction, axis)
    parallel = cosine == 0
    with np.errstate(over="ignore"):
        denom = np.where(parallel, 1.0, cosine)
        start = -z / denom
        stop = (length - z) / denom
    low = np.maximum(0, np.minimum(start, stop))
    high = np.minimum(distance, np.maximum(start, stop))
    low[parallel] = 0
    high[parallel] = distance[parallel] if 0 <= z <= length else 0.0
    keep = np.flatnonzero(high > low)
    return keep, low[keep], high[keep]


def _chord(s, t):
    """Find the part of s + u (t - s) within the unit disc, for 0 <= u <= 1."""
    d = t - s
    dd = _dot(d, d)
    moving = dd > 0
    centre = np.divide(-_dot(s, d), dd, out=np.zeros_like(dd), where=moving)
    # Work at closest approach to avoid subtracting two large squared lengths.
    foot = s + centre[:, None] * d
    clearance = 1.0 - _dot(foot, foot)
    half = np.sqrt(np.divide(np.maximum(clearance, 0), dd, out=np.ones_like(dd), where=moving))
    low = np.maximum(centre - half, 0)
    high = np.minimum(centre + half, 1)
    keep = np.flatnonzero((high > low) & (clearance > 0))
    return keep, (high[keep] + low[keep]) * 0.5, (high[keep] - low[keep]) * 0.5


def _piece(out, eye, rays, depth, offset, axis, radius, slope, length, density):
    rays = np.asarray(rays, dtype=np.float64)
    depth = np.asarray(depth, dtype=np.float64)
    norm = _dot(rays, rays)
    if not np.all(np.isfinite(norm) & (np.abs(norm - 1) < 2e-5)):
        raise ValueError("Expected unit directions for all rays")
    if not np.all(np.isfinite(depth) & (depth >= 0)):
        raise ValueError("Depth must be a nonnegative finite ray distance")
    rays = rays / np.sqrt(norm[:, None])
    ids, near, far = _clip(offset, rays, depth, axis, length)
    if not ids.size:
        return

    def endpoint(distance):
        point = offset + distance[:, None] * rays[ids]
        axial = np.einsum("ij,j->i", point, axis)
        width = radius + slope * np.clip(axial, 0, length)
        lateral = point - axial[:, None] * axis
        return lateral / width[:, None], width

    # Dividing by the local radius maps the cone to a unit cylinder.
    # Straight segments remain straight under this projective transform.
    a, r0 = endpoint(near)
    b, r1 = endpoint(far)
    visible, mid, half = _chord(a, b)
    if not visible.size:
        return
    a, b = a[visible], b[visible]
    r0, r1 = r0[visible], r1[visible]
    idx = ids[visible]
    start, stop = near[visible], far[visible]

    # Along a ray segment of length D the transformed coordinate satisfies
    # du/dt = r0*r1 / (D*r(t)**2). This cancels the quadratic falloff.
    # Three Gauss points integrate the remaining quartic profile exactly
    # for uniform density. A variable density is sampled in world space.
    values = np.zeros_like(mid)
    for point, weight in _QUAD:
        u = mid + half * point
        v = (1 - u[:, None]) * a + u[:, None] * b
        profile = np.maximum(0, 1.0 - _dot(v, v)) ** 2
        if density is not None:
            fraction = u * r0 / ((1 - u) * r1 + u * r0)
            distance = start + (stop - start) * fraction
            world = eye + distance[:, None] * rays[idx]
            sample = np.asarray(density(world), dtype=np.float64)
            if sample.shape != u.shape or not np.all(np.isfinite(sample) & (sample >= 0)):
                raise ValueError("Density must return one nonnegative finite scalar per point")
            profile *= sample
        values += weight * profile
    out[idx] = (stop - start) * (radius / r0) * (radius / r1) * half * values


def integrate(eye, rays, depth, *, origin, axis, radius, slope, length, density=None):
    """Return a depth-shaped array of effective path lengths through one beam.

    Supply a shared camera centre, unit ray directions of shape (..., 3) and
    matching distances to the first hit. An unoccluded sample should use a
    finite far distance. Measuring along the optical axis gives a different
    quantity from distance along each ray.

    The beam starts at origin, points along the unit axis, and ends at length.
    At axial coordinate z, the radius r is radius + z*slope. Within this
    disc, radial distance h receives (radius/r)**2 * (1 - (h/r)**2)**2.
    An optional density(points) takes an N by 3 array of world positions and
    returns N nonnegative multipliers. Lighting-side shadows must be supplied
    by the caller, for instance by limiting the clear throw of the lamp.
    """
    eye = _vector("eye", eye)
    offset = eye - _vector("origin", origin)
    axis = _vector("axis", axis)
    norm = math.hypot(*axis)
    if abs(norm - 1) >= 1e-5:
        raise ValueError("Expected a unit axis")
    axis = axis / norm
    radius, slope, length = float(radius), float(slope), float(length)
    if not (
        radius > 0
        and slope >= 0
        and length > 0
        and math.isfinite(radius + slope * length)
        and math.isfinite(length)
    ):
        raise ValueError("Use a positive radius and length and a nonnegative finite slope")
    rays = np.asarray(rays)
    depth = np.asarray(depth)
    if rays.shape != depth.shape + (3,):
        raise ValueError("Provide one ray per depth sample")
    if rays.dtype.kind not in "iuf" or depth.dtype.kind not in "iuf":
        raise ValueError("Expected real numeric directions and distances")
    output = np.zeros(depth.size, dtype=np.float64)
    directions = rays.reshape(-1, 3)
    distances = depth.reshape(-1)
    for a in range(0, len(output), _BLOCK):
        s = slice(a, a + _BLOCK)
        _piece(
            output[s],
            eye,
            directions[s],
            distances[s],
            offset,
            axis,
            radius,
            slope,
            length,
            density,
        )
    return output.reshape(depth.shape)
