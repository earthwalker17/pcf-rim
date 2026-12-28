# SPDX-License-Identifier: MIT
"""Independent analytic checks for a finite spotlight in a static photograph."""

import math
import unittest

import numpy as np

from pcf.shafts import integrate


class Shafts(unittest.TestCase):
    def setUp(self):
        self.config = dict(origin=(0, 0, 0), axis=(0, 0, 1), length=8, radius=0.5, slope=0.25)

    def path(self, eye, ray, depth=50, **kw):
        return integrate(eye, ray, depth, **{**self.config, **kw})

    def test_axial_caps_inside_and_reversed(self):
        # Integral from 0 to d of 4 / (z+2)**2 equals 2d/(d+2).
        up, down = (0, 0, 1), (0, 0, -1)
        eyes = [(0, 0, -1), (0, 0, 0), (0, 0, 4), (0, 0, 8), (0, 0, 20)]
        for eye in eyes:
            z = min(8, max(0, eye[-1]))
            below = 2 * z / (z + 2)
            self.assertAlmostEqual(self.path(eye, down), below, places=11)
            self.assertAlmostEqual(self.path(eye, up), 1.6 - below, places=11)
        self.assertAlmostEqual(self.path((0, 0, -2), up, 5), 1.2)
        self.assertEqual(self.path((0, 0, -2), up, 2), 0)

    def test_one_finite_radius_cylinder(self):
        # At constant radius a chord at offset h integrates to
        # radius * 16/15 * (1 - (h/radius)**2)**(5/2).
        for z in (-1, 0, 2, 8, 9):
            for h in (0, 0.25, 0.499999998, 0.5, 0.55, 100):
                expected = 0.5 * 16 / 15 * max(1 - (h / 0.5) ** 2, 0) ** 2.5 if 0 <= z <= 8 else 0
                for depth, fraction in ((2, 0), (4, 0.5), (6, 1)):
                    actual = self.path((-4, h, z), (1, 0, 0), depth, slope=0)
                    self.assertAlmostEqual(actual, expected * fraction, places=12)

    def test_axial_gradient_at_an_angle(self):
        # A ray from the virtual apex traverses a constant normalised radius.
        angle = 0.16
        scale = math.hypot(1, angle)
        value = self.path((0, 0, -2), np.array([angle, 0, 1]) / scale)
        self.assertAlmostEqual(value, scale * 1.6 * (1 - (angle / 0.25) ** 2) ** 2, places=11)

    def test_depth_and_density(self):
        options = dict(origin=(4, 8, 35), axis=(1, 0, 0), slope=0)
        origins = (4, 8, 35)
        rays = [(1, 0, 0)] * 4
        expected = np.array([0.1, 0.5, 3.0, 8.0])
        depth = [0.1, 0.5, 3.0, 12.0]
        result = self.path(origins, rays, depth, density=lambda p: p[:, 0] - 3, **options)
        np.testing.assert_allclose(result, expected + 0.5 * expected**2, atol=1e-12)
        self.assertAlmostEqual(self.path((6, 8, 35), (1, 0, 0), **options), 6)

    def test_batches_and_non_contiguous_pixels(self):
        v = np.array([[0.12, 0, 1], [0.0, 0, 1], [0.92, 0.62, -0.83], [0.02, 0.018, -1]], dtype="f")
        v /= np.linalg.norm(v, axis=1, keepdims=True)
        rays = np.tile(v, (5003, 1, 1))
        d = np.arange(1, 5004, dtype="f")[:, None] * np.ones(4, dtype="f")
        expected = self.path((0, 0, -2), rays, d)
        rev = self.path(
            (0, 0, -2), rays[:, ::-1], d[:, ::-1], density=lambda p: np.ones(p.shape[0])
        )
        self.assertEqual(expected.shape, d.shape)
        np.testing.assert_allclose(rev[:, ::-1], expected, atol=1e-12)
        self.assertTrue(np.isfinite(rev).all() and (rev >= 0).all())
        self.assertAlmostEqual(rev[-1, 2], 1.6)
        self.assertEqual(self.path((0, 0, 0), np.empty((0, 3)), []).size, 0)

    def test_clip_across_nearly_parallel_end_cap(self):
        angle = 1.0e-7
        start = (-0.75, 0, -angle * 0.75)
        ray = np.array([1.0, 0, angle]) / math.hypot(1, angle)
        self.assertAlmostEqual(self.path(start, ray, slope=0), 0.5 * 8 / 15, places=10)

    def test_invalid_arguments(self):
        eye, ray = (0, 0, -1), (0, 0, 1)
        for kw in [
            {"axis": (0, 0, 0)},
            {"radius": 0},
            {"radius": float("inf")},
            {"length": -1},
            {"slope": -0.1},
            {"length": float("nan")},
            {"origin": (1, 0)},
            {"density": lambda p: -np.ones(len(p))},
            {"density": lambda p: p},
            {"density": lambda p: np.full(len(p), np.nan)},
        ]:
            with self.subTest(fields=list(kw)), self.assertRaises(ValueError):
                self.path(eye, ray, **kw)
        for r, d in [
            ((1, 1, 1), 3),
            ((0, 0, 0), 1),
            (ray, -1),
            (ray, float("inf")),
            (ray, [1]),
            ([ray], ["a"]),
        ]:
            with self.assertRaises(ValueError):
                self.path(eye, r, d)
