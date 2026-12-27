# SPDX-License-Identifier: MIT
"""Synthetic checks for the optional NumPy UV projection module."""

import unittest

import numpy as np

from pcf.uv import coordinates


class ProjectionTests(unittest.TestCase):
    def make(self, points, normal, faces=(0, 1, 2), tile=1.0, key="housing"):
        p = np.asarray(points, dtype=np.float32)
        n = np.broadcast_to(np.asarray(normal, dtype=np.float32), p.shape).copy()
        ix = np.asarray(faces, dtype=np.uint16)
        before = tuple(v.tobytes() for v in (p, n, ix))
        rows, uv, tangent, ids = coordinates(p, n, ix, tile_m=tile, mesh_key=key)
        self.assertEqual(before, tuple(v.tobytes() for v in (p, n, ix)))
        self.assertEqual(rows.ndim, 1)
        self.assertEqual(ids.shape, ix.shape)
        for v in (rows, ids):
            self.assertIn(v.dtype.kind, "iu")
            self.assertTrue((v >= 0).all())
        np.testing.assert_array_equal(rows[: len(p)], np.arange(len(p)))
        np.testing.assert_array_equal(rows[ids], ix)
        for v, width in ((uv, 2), (tangent, 4)):
            self.assertEqual(v.shape, (len(rows), width))
            self.assertEqual(v.dtype, np.float32)
            self.assertTrue(np.isfinite(v).all())
            self.assertTrue(v.flags.c_contiguous)
        np.testing.assert_allclose(np.linalg.norm(tangent[:, :3], axis=1), 1.0, atol=2e-6)
        np.testing.assert_allclose((n[rows] * tangent[:, :3]).sum(axis=1), 0.0, atol=2e-6)
        self.assertTrue((np.abs(tangent[:, 3]) == 1).all())
        signs = tangent[ids, 3].reshape(-1, 3)
        self.assertTrue((signs == signs[:, :1]).all())
        triangles = p[ix].reshape(-1, 3, 3).astype(float)
        area = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        q = uv[ids].reshape(-1, 3, 2).astype(float)
        du, dv = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
        coverage = du[:, 0] * dv[:, 1] - du[:, 1] * dv[:, 0]
        live = area.any(axis=1)
        self.assertTrue((coverage[live] != 0).all())
        np.testing.assert_allclose(
            abs(coverage[live]) * tile**2, np.abs(area[live]).max(axis=1), rtol=0.0051, atol=0
        )
        return rows, uv, tangent, ids

    def test_vertical_charts_keep_down_and_mirrored_handedness(self):
        x, y, z = np.eye(3)
        for normal, u in ((x, -z), (z, x)):
            with self.subTest(axis=normal):
                for side in (-1, 1):
                    _, q, t, _ = self.make(
                        [normal, normal + u * 2, normal - y * 2], side * normal, tile=2
                    )
                    np.testing.assert_allclose(q[1:] - q[0], np.eye(2), atol=1e-6)
                    np.testing.assert_allclose(t[0, :3], u)
                    np.testing.assert_allclose(t[0, 3] * np.cross(side * normal, t[0, :3]), -y)
                    self.assertEqual(t[0, 3], -side)

    def test_horizontal_tiling_across_materials_and_repeated_calls(self):
        points = [[1, 2, 4], [4, 2, 4], [4, 2, 7], [1, 2, 7]]
        n = [0, 1, 0]
        joined = self.make(points, n, [0, 2, 1, 0, 3, 2], tile=0.5)
        for a, b in zip(joined, self.make(points, n, [0, 2, 1, 0, 3, 2], tile=0.5)):
            np.testing.assert_array_equal(a, b)
        rows, q, _, _ = joined
        self.assertEqual(len(rows), 4)
        np.testing.assert_allclose(q[2] - q[0], [6, 6])
        _, other, _, _ = self.make(points[::-1], n, [3, 0, 1], tile=0.5)
        np.testing.assert_array_equal(q, other[::-1])
        self.assertFalse(np.array_equal(q, self.make(points, n, tile=0.5, key="other")[1]))

    def test_smooth_edge_splits_only_the_shared_rows_that_change_chart(self):
        points = [[0, 0, 0], [0, 1, 0], [1, 0, 0], [0, 0, 1], [0, 0, 0]]
        normals = [[0.6, 0, 0.8], [0.6, 0, 0.8], [0, 0, 1], [1, 0, 0], [0, 0, 1]]
        rows, _, _, ids = self.make(points, normals, [0, 2, 1, 0, 1, 3, 4, 2, 1])
        self.assertEqual(len(rows), 7)
        self.assertNotEqual(ids[0], ids[3])
        self.assertNotEqual(ids[2], ids[4])
        self.assertNotEqual(ids[0], ids[6])
        self.assertEqual(ids[2], ids[8])

    def test_oblique_plane_and_reversed_winding(self):
        points = np.array([[0, 0, 0], [1, 0, 0.6], [0, -1, -0.2]])
        n = np.cross(points[1], points[2])
        n /= np.linalg.norm(n)
        rows, _, t, _ = self.make(points, n, [0, 1, 2, 0, 2, 1])
        self.assertEqual(len(rows), 3)
        np.testing.assert_allclose(t[0, :3], points[1] / np.linalg.norm(points[1]), atol=1e-6)
        self.assertGreater(t[0, 3] * np.dot(np.cross(n, t[0, :3]), points[2]), 0)

    def test_narrow_bevel_uses_geometry_even_with_unhelpful_normals(self):
        p = [[0, 0, 0], [0, 1e-5, 0], [1e-7, 0, 1.00001e-7]]
        self.make(p, [[0, 1, 0], [0, 1, 0], [0, 0, 1]], tile=2.35)

    def test_float32_cancellation_does_not_erase_small_faces(self):
        for points in (
            [[0, 0, 0], [1e-17, 0, 0], [0, 3e-16, 0]],
            [[0, 0, 0], [1, 1, 0], [2, 2.00000024, 0]],
            [[10000, 0, 0], [10000.001, 0, 0], [10000, 0.0001, 0]],
        ):
            with self.subTest(shape=points):
                self.make(points, [0, 0, 1], tile=0.37)

    def test_degenerate_and_unreferenced_vertices_are_retained(self):
        p = [[0, 0, 0], [0, 1, 0], [0, 2, 0], [2, 2, 0]]
        self.make(p, [0, 0, 1], [0, 1, 2, 1, 1, 1])
        self.make(p, [0, 0, 1], [])

    def test_invalid_input(self):
        p = np.eye(3, dtype=np.float32)
        ids = np.arange(3, dtype=np.uint32)
        for a, b, c, tile in (
            (p, p[:2], ids, 1.0),
            (p, p * 0, ids, 1.0),
            (p, p, [0, 1], 1.0),
            (p, p, [0, 1, 3], 1.0),
            (p, p, [0, -1, 2], 1.0),
            (p, p, ids, 0.0),
            (p, p, ids, np.nan),
            (p * np.nan, p, ids, 1.0),
        ):
            with self.assertRaises(ValueError):
                coordinates(a, b, c, tile_m=tile, mesh_key="test")

    def test_unsupported_arrays_and_indices(self):
        p = np.eye(3, dtype=np.float32)
        ix = np.arange(3, dtype=np.uint32)
        bad = p.copy()
        bad[1, 2] = np.inf
        for a, b, c in (
            (p.ravel(), p.ravel(), ix),
            (p, bad, ix),
            (bad, p, ix),
            (p.astype(complex), p, ix),
            (p, p, ix.reshape(1, 3)),
            (p, p, ix.astype(float)),
            (p, p, ix.astype(bool)),
            (p, p, np.array([0, 1, 2**64 - 1], dtype=np.uint64)),
        ):
            with self.subTest(dtype=c.dtype, shape=c.shape), self.assertRaises(ValueError):
                coordinates(a, b, c, tile_m=1, mesh_key="unit")
        with self.assertRaises(ValueError):
            coordinates(p, p, ix, tile_m=1, mesh_key=None)

    def test_extreme_tile_widths_raise_without_nonfinite_results(self):
        p = np.eye(3, dtype=np.float32)
        ix = np.arange(3, dtype=np.uint8)
        for tile in (
            np.finfo(float).max,
            1e100,
            1e-40,
            np.finfo(float).smallest_subnormal,
            -1,
            np.inf,
            True,
            None,
            [1.0],
        ):
            with self.subTest(tile=tile), np.errstate(all="raise"), self.assertRaises(ValueError):
                coordinates(p, p, ix, tile_m=tile, mesh_key="unit")

    def test_index_width_and_strided_read_only_inputs(self):
        points = np.zeros((300, 6), dtype=np.float32)
        points[:3, ::2] = np.eye(3)
        p = points[:, ::2]
        n = np.broadcast_to(np.array([1, 1, 1], dtype=np.float32), p.shape)
        p.flags.writeable = False
        expected = coordinates(p.copy(), n.copy(), [0, 1, 2], tile_m=0.5, mesh_key="cover")
        for dtype in (np.uint8, np.uint16, np.uint32, np.uint64, np.int32):
            ix = np.arange(3, dtype=dtype)
            actual = coordinates(p, n, ix, tile_m=np.float32(0.5), mesh_key="cover")
            for a, b in zip(expected, actual):
                self.assertEqual(a.dtype, b.dtype)
                self.assertEqual(a.tobytes(), b.tobytes())


if __name__ == "__main__":
    unittest.main()
