# SPDX-License-Identifier: MIT
"""Light-space occlusion on a finite beam, using only small synthetic grids."""

import math
import unittest

import numpy as np

from pcf.shafts import beam_frame, integrate, visibility


class BeamDepth(unittest.TestCase):
    def setUp(self):
        self.beam = dict(origin=(0, 0, 0), axis=(0, 0, 1), radius=1, slope=0)
        self.depths = np.full((3, 3), 4.0)

    def light(self, points, **options):
        return visibility(points, **{**self.beam, "depths": self.depths, **options})

    def test_frame_signs_handedness_and_polar_switch(self):
        for axis, u, v in [
            ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
            ((0, 0, -1), (-1, 0, 0), (0, 1, 0)),
            ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
            ((0, 1, 0), (-1, 0, 0), (0, 0, 1)),
        ]:
            a, b = beam_frame(axis)
            np.testing.assert_array_equal(a, u)
            np.testing.assert_array_equal(b, v)
        for z in (0.98, 0.99, 0.991, -0.992):
            axis = [math.sqrt(1 - z * z), 0, z]
            a, b = beam_frame(axis)
            expected = [0, 1, 0] if abs(z) <= 0.99 else [z, 0, -axis[0]]
            np.testing.assert_allclose(a, expected, atol=1e-15)
            np.testing.assert_allclose(np.cross(a, b), axis, atol=1e-15)
            np.testing.assert_allclose(np.linalg.norm([a, b], axis=1), 1, atol=1e-15)

    def test_endpoints_and_disc_in_world_coordinates(self):
        # Along +X, the depth grid increases along +Y (columns) and +Z (rows).
        depths = np.array([[1, 2, 3], [8, 9, 4], [5, 7, 6]], dtype=np.float32)
        origin = np.array([30, -3, 12])
        points = origin + np.array(
            [
                [6, -1, 0],
                [6, 1, 0],
                [6, 0, -1],
                [6, 0, 1],
                [6, 0, 0],
                [0, 0, 0],
                [-0.0001, 0, 0],
                [0, 0.6, 0.8],
                [1, 0.8, 0.8],
                [1, 1.000001, 0],
            ]
        )
        actual = self.light(points, origin=origin, axis=(1, 0, 0), depths=depths)
        np.testing.assert_allclose(actual, [1, 0, 0, 1, 1, 1, 0, 1, 0, 0], atol=1e-14)

    def test_filter_the_decisions_instead_of_the_depth(self):
        # Only the far upper-right sample is clear. Filtering depths first
        # would produce a fully lit point instead of the 1/8 bilinear weight.
        depths = np.ones((3, 3))
        depths[2, 2] = 100
        points = [[0.25, 0.5, z] for z in (0.5, 1, 1.01, 5, 100, 101)]
        np.testing.assert_array_equal(
            self.light(points, depths=depths), [1, 1, 0.125, 0.125, 0.125, 0]
        )

    def test_axial_metres_finite_emitter_and_bias(self):
        # At s=1 the propagation vector has length sqrt(2), yet a hit at z=4
        # stores 4 metres. This ray begins half a metre off the lamp axis.
        points = [[0.5 + z, 0, z] for z in (0, 4, 4.25, 4.25001)]
        np.testing.assert_array_equal(self.light(points, radius=0.5, slope=1), [1, 1, 0, 0])
        np.testing.assert_array_equal(
            self.light(points, radius=0.5, slope=1, bias=0.25), [1, 1, 1, 0]
        )
        depths = np.full((3, 3), 0.1, dtype=np.float32)
        self.assertEqual(self.light([[0, 0, 0.3]], depths=depths, bias=0.2)[0], 1)

    def test_oblique_expanding_map_matches_independent_ray_samples(self):
        axis = np.array([2 / 3, -2 / 3, 1 / 3])
        u = np.array([1, 1, 0]) / math.sqrt(2)
        v = np.array([-1, 1, 4]) / math.sqrt(18)
        origin = np.array([-0.4, 0.7, 0.2])
        depths = (np.arange(49).reshape(7, 7) % 9 + 1)[:, ::-1]
        points, expected = [], []
        for s, t in [(0.2, 0.4), (-0.73, 0.12), (1, 0), (-0.6, -0.8), (0, 0)]:
            q = s * u + t * v
            for z in (0, 0.2, 3.25, 7.75, 10):
                points.append(origin + 0.2 * q + z * (axis + 0.31 * q))
                # Sum tent weights over all grid nodes, independently of the
                # implementation's four-sample cell selection.
                expected.append(
                    sum(
                        max(1 - abs(i - 3 * s - 3), 0) * max(1 - abs(j - 3 * t - 3), 0)
                        for (j, i), limit in np.ndenumerate(depths)
                        if z <= limit
                    )
                )
        actual = self.light(points, origin=origin, axis=axis, depths=depths, radius=0.2, slope=0.31)
        np.testing.assert_allclose(actual, expected, rtol=0, atol=3e-14)
        self.assertTrue(((0 <= actual) & (actual <= 1)).all())

    def test_small_translated_aperture_keeps_the_rim(self):
        axis = np.array([0.36, 0.48, 0.8])
        origin = np.array([31.592, -80.295, 132.141])
        u, v = beam_frame(axis)
        angle = np.linspace(0, 2 * np.pi, 25)[:, None]
        q = np.cos(angle) * u + np.sin(angle) * v
        options = dict(origin=origin, axis=axis, radius=0.035, slope=0.035)
        for z in (0.0, 0.2, 3.0):
            rim = origin + z * axis + (0.035 + z * 0.035) * q
            np.testing.assert_array_equal(self.light(rim, **options), 1)
            np.testing.assert_array_equal(self.light(rim + 1e-8 * q, **options), 0)
        np.testing.assert_array_equal(self.light([origin - 1e-8 * axis], **options), 0)

    def test_density_callback_combines_with_camera_depth(self):
        depths = np.full((5, 5), 6.0)
        depths[:, :2] = 1
        eye, rays, distance = (-0.25, 0, 1.5), [(0, 0, 1)] * 3, [0, 3, 9]
        kwargs = dict(**self.beam, length=6)
        clear = integrate(eye, rays, distance, **kwargs)
        shadowed = integrate(
            eye, rays, distance, **kwargs, density=lambda p: self.light(p, depths=depths)
        )
        np.testing.assert_allclose(clear, np.array([0, 3, 4.5]) * (1 - 0.25**2) ** 2)
        np.testing.assert_allclose(shadowed, clear * 0.5)

    def test_empty_and_strided_batches(self):
        self.assertEqual(self.light(np.empty((0, 3))).shape, (0,))
        base = np.array([[0, 0, 0], [0, 0, 8], [0, 0, 2]], dtype=np.float32)
        points = np.tile(base, (5601, 1))[::-1]
        result = self.light(points)
        self.assertEqual(result.shape, (len(points),))
        self.assertEqual(result.dtype.kind, "f")
        np.testing.assert_array_equal(result, points[:, 2] <= 4)

    def test_reject_invalid_inputs(self):
        for axis in ((0, 0, 0), [0, 0, 2], (0, 1), [np.nan, 0, 1], [0j, 0, 1], ["0", "0", "1"]):
            with self.subTest(axis=axis), self.assertRaises(ValueError):
                beam_frame(axis)
        for points in ([0, 0, 1], [[1, 0]], [[1, np.inf, 0]], [["0", "0", "1"]], [[True] * 3]):
            with self.subTest(points=points), self.assertRaises(ValueError):
                self.light(points)
        for depths in (
            1,
            [1, 1, 1],
            [[1]],
            np.ones((2, 2)),
            np.ones((3, 5)),
            np.ones((3, 3, 1)),
            np.ones((3, 3), dtype=bool),
            np.ones((3, 3), dtype=complex),
        ):
            with self.subTest(depths=depths), self.assertRaises(ValueError):
                self.light([[0, 0, 1]], depths=depths)
        for bad in (0, -1, np.inf, np.nan):
            depths = self.depths.copy()
            depths[0, 0] = bad
            with self.subTest(value=bad), self.assertRaises(ValueError):
                self.light([[0, 0, 1]], depths=depths)
        for options in (
            dict(radius=0),
            dict(radius=True),
            dict(radius=[1]),
            dict(slope=-1),
            dict(bias=-1),
            dict(origin=[1, 2]),
            dict(origin=(np.nan, 0, 0)),
            dict(axis=(0, 0, 0)),
            dict(slope=np.nan),
            dict(bias=np.inf),
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.light([[0, 0, 1]], **options)
