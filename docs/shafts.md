<!-- SPDX-License-Identifier: MIT -->

# Shadows in a spotlight

The [camera depth example](rendering.md#light-through-dusty-air) stops each
view ray at the first visible surface. A bracket can also block the light
before it reaches the dust along that ray. Use `pcf.shafts.visibility` as
part of the `density` callback to account for this second path. The helpers
use NumPy and work in metres.

## Try a half-lit sample

This synthetic lamp points along +Z. A screen one metre above the aperture
blocks the two leftmost columns of a five-column depth map. Other light rays
travel the full six metres. The camera looks parallel to the beam, halfway
between the last blocked column and the first clear one.

```python
import numpy as np
from pcf.shafts import beam_frame, integrate, visibility

lamp = dict(origin=(0, 0, 0), axis=(0, 0, 1), radius=1.0, slope=0.0)
length = 6.0
depths = np.full((5, 5), length)
depths[:, :2] = 1.0


def lit(points):
    return visibility(points, **lamp, depths=depths)


samples = [(-0.25, 0, 0.5), (-0.25, 0, 2), (-0.5, 0, 2)]
np.testing.assert_allclose(lit(samples), [1, 0.5, 0])

eye = (-0.25, 0, 1.5)
rays = np.array([[0.0, 0.0, 1.0]])
depth = np.array([3.0])
path = integrate(eye, rays, depth, **lamp, length=length, density=lit)
np.testing.assert_allclose(path, [1.318359375])
```

The three metres of visible dust have a constant radial weight of
`(1 - 0.25**2)**2` and half visibility. The result is an effective path
length. If the dust density varies, return `dust(points) * lit(points)` from
the callback, with one nonnegative finite multiplier per sample.

## Construct the lamp depth map

Use the same world coordinates, origin, unit axis, positive aperture radius
and nonnegative slope as the camera integration. The slope is the tangent of
the beam's half-angle. A slope of zero gives a cylinder.

`u, v = beam_frame(axis)` defines the two grid directions. The first is the
normalised cross product of world Z with the axis. For
`abs(axis[2]) > 0.99` the reference switches to world Y. The second is
`cross(axis, u)`. With the +Z lamp above, increasing columns run along +X
and increasing rows along +Y.

Use an odd square array with at least three rows. Grid coordinates include
both endpoints and the centre. For a row `j` and column `i` on an `n × n`
grid, the following function gives the ray start and travel per axial metre.

```python
def lamp_ray(j, i, n, *, origin, axis, radius, slope):
    u, v = beam_frame(axis)
    s = 2 * i / (n - 1) - 1
    t = 2 * j / (n - 1) - 1
    q = s * u + t * v
    return np.asarray(origin) + radius * q, np.asarray(axis) + slope * q


start, travel = lamp_ray(2, 1, 5, **lamp)
np.testing.assert_allclose(start, [-0.5, 0, 0])
np.testing.assert_allclose(travel, [0, 0, 1])
```

Store the **first positive axial hit distance** in `depths[j, i]`. A point
at depth `z` is `start + z * travel`. A ray tracer that normalises directions
returns distance along the slanted ray. Divide that distance by
`np.linalg.norm(travel)` to get `z`. For a miss, store a finite positive
value at least as large as the lamp length. Populate the entire square,
including the corner rays used by filtering near the circular rim.

## Sampling limits

`visibility(points, **lamp, depths=depths, bias=0.0)` accepts an `(N, 3)`
array of world positions and returns `N` floating-point values in `[0, 1]`.
Behind the aperture or outside the circular beam it returns zero. Within
the beam, each of four neighbours passes light when `z <= depth + bias`.
The function bilinearly blends those four decisions. A small nonnegative
axial bias can compensate for depth quantisation. Too much bias lets light
through thin occluders.

`integrate` still sets the finite beam length and camera hit distance. Its
three samples per interval approximate shadow transitions. A narrow shadow
between samples can be missed. Increasing the lamp grid resolution refines
the shadow edges across the beam but leaves the camera sampling unchanged.
