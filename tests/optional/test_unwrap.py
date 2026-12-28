# SPDX-License-Identifier: MIT
"""Paint layout tests on synthetic polygon meshes."""

import unittest

import numpy as np

from pcf.unwrap import unwrap
from pcf.uv_audit import verify


def polygons(vertices, faces):
    loops, tri, owner = [], [], []
    for f, face in enumerate(faces):
        a = len(loops)
        loops.extend(face)
        for j in range(2, len(face)):
            tri.append((a, a + j - 1, a + j))
            owner.append(f)
    return np.array(vertices, dtype=float), np.array(loops), np.array(tri), np.array(owner)


def cube(extent=(1, 1, 1)):
    return polygons(
        np.array(
            [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]]
        )
        * np.array(extent),
        [[3, 2, 1, 0], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]],
    )


class PaintCharts(unittest.TestCase):
    def checked(self, args):
        result = unwrap(*args)
        _, loops, tri, owner = args
        self.assertEqual(result.uv.shape, (len(loops), 2))
        self.assertEqual(result.chart.shape, (len(tri),))
        self.assertEqual(result.uv.dtype, np.float32)
        self.assertEqual(result.metrics["charts"], len(np.unique(result.chart)))
        self.assertEqual(len(set(zip(result.chart, owner))), len(np.unique(owner)))
        data = verify(result.uv, tri, groups=result.chart)
        for k in ("coverage", "minimum_area"):
            self.assertAlmostEqual(result.metrics[k], data[k], places=12)
        self.assertGreater(result.metrics["padding"], 0)
        self.assertTrue(np.all((result.uv > 0) & (result.uv < 1)))
        np.testing.assert_array_equal(1 - (1 - result.uv), result.uv)
        return result

    def test_cube(self):
        args = cube()
        kept = [x.copy() for x in args]
        answer = self.checked(args)
        self.assertEqual(answer.metrics["charts"], 6)
        self.assertEqual(answer.metrics["fallback_faces"], 0)
        self.assertGreater(answer.metrics["coverage"], 0.6)
        for a, b in zip(args, kept):
            np.testing.assert_array_equal(a, b)
        other = self.checked(args)
        self.assertEqual(answer.metrics, other.metrics)
        np.testing.assert_array_equal(answer.uv, other.uv)

    def test_rectangle_at_arbitrary_installation(self):
        c, s = np.cos(0.731), np.sin(0.731)
        vertices, lv, tri, poly = cube((0.24, 14, 6))
        rotated = vertices @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) + [28, -177, 3]
        result = self.checked((rotated, lv, tri, poly))
        self.assertEqual(result.metrics["charts"], 6)
        self.assertGreater(result.metrics["coverage"], 0.63)

    def test_two_coincident_shells_are_separate(self):
        p, loops, tri, owners = cube()
        args = (
            np.tile(p, (2, 1)),
            np.r_[loops, loops + len(p)],
            np.vstack((tri, tri + len(loops))),
            np.r_[owners, owners + 6],
        )
        self.assertEqual(self.checked(args).metrics["charts"], 12)

    def test_contiguous_paint_spans_the_shared_edge(self):
        p = np.array([[i, j, 0] for j in (0, 12) for i in range(18)])
        faces = [[i, i + 1, 19 + i, 18 + i] for i in range(17)]
        result = self.checked(polygons(p, faces))
        self.assertEqual(result.metrics["charts"], 1)
        for i in range(16):
            np.testing.assert_array_equal(result.uv[i * 4 + 1], result.uv[i * 4 + 4])

    def test_improve_long_strip_coverage_without_cutting_faces(self):
        points = [[i, j, 0] for j in (0, 1) for i in range(30)]
        faces = [[i, i + 1, i + 31, i + 30] for i in range(29)]
        result = self.checked(polygons(points, faces))
        self.assertGreater(result.metrics["coverage"], 0.3)
        self.assertGreater(result.metrics["refinements"], 0)
        self.assertLess(result.metrics["charts"], 12)

    def test_irregular_cube_shape_has_six_fitted_sides(self):
        p, loops, tri, poly = cube((0.77, 0.55, 0.41))
        p[-1, :] += (0.01, -0.02, 0.07)
        result = self.checked((p, loops, tri, poly))
        self.assertEqual(result.metrics["fallback_faces"], 0)
        self.assertEqual(result.metrics["charts"], 6)

    def test_layered_winding_and_holes(self):
        # A two-turn ribbon. All faces can point up, yet the second turn
        # would cover the first if the layout used only face normals.
        p = []
        faces = []
        for i, a in enumerate(np.linspace(0, 4 * np.pi, 41)):
            for radius in [1.0, 1.33]:
                p.append((radius * np.cos(a), radius * np.sin(a), 0.003 * a))
            j = 2 * i
            if i:
                faces.append([j - 2, j - 1, j + 1, j])
        result = self.checked(polygons(p, faces))
        self.assertGreater(result.metrics["charts"], 1)
        self.assertEqual(result.metrics["fallback_faces"], 0)

    def test_slivers_and_collapsed_polygons(self):
        coords = [[0, 0, 0], [0, 1, 0], [1, 1, 0.013], [1.0e-11, 0.5, 0], [0, 0.5, 0], [0, 0.81, 0]]
        result = self.checked(polygons(coords, [[0, 2, 1], [0, 3, 1], [4, 5, 1]]))
        self.assertGreaterEqual(result.metrics["fallback_faces"], 2)

    def test_reject_malformed_input(self):
        v, loops, t, f = cube()
        for args in [
            (v[:-1], loops, t, f),
            (v, loops.astype(float), t, f),
            (v, loops, t[1:], f),
            (v, loops, t[:-1], f[:-1]),
            (v, loops, t[:, [0, 0, 2]], f),
            (v, loops, t, f * 0),
            (v, loops, t[:, 0], f),
            (np.zeros_like(v), loops, t, f),
            (v, loops, t, -f),
            (np.full_like(v, np.nan), loops, t, f),
            (v, np.r_[loops, 0], t, f),
        ]:
            with self.assertRaises(ValueError):
                unwrap(*args)
