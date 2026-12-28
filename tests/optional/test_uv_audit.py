# SPDX-License-Identifier: MIT
"""Synthetic UV audit tests, including an independent rational clipping oracle."""

import json
import unittest
from fractions import Fraction

import numpy as np

from pcf.uv_audit import verify


def turn(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def clipped_area(a, b):
    """Clip an integer triangle successively by three half-planes using exact fractions."""
    polygon = list(a)
    for start, end in zip(b[-1:] + b[:-1], b):
        if not polygon:
            return 0
        output = []
        previous = polygon[-1]
        before = turn(start, end, previous)
        for point in polygon:
            after = turn(start, end, point)
            if before * after < 0:
                t = Fraction(before, before - after)
                output.append(tuple(x + t * (y - x) for x, y in zip(previous, point)))
            if after >= 0:
                output.append(point)
            previous, before = point, after
        polygon = output
    edges = zip(polygon[-1:] + polygon[:-1], polygon)
    return abs(sum(turn((0, 0), p, q) for p, q in edges)) / 2


def tessellation(width, height):
    y, x = np.indices((height + 1, width + 1))
    uv = np.column_stack((x.ravel() / width, y.ravel() / height)).astype(np.float32)
    a = np.arange(len(uv), dtype=np.int32).reshape(height + 1, width + 1)[:-1, :-1].ravel()
    b, c, d = a + 1, a + width + 2, a + width + 1
    return uv, np.column_stack((a, b, c, a, c, d)).reshape(-1, 3)


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.square = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32)
        self.faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint16)

    def test_square_and_independent_corners_are_read_only(self):
        for uv, faces in (
            (self.square, self.faces),
            (self.square[self.faces.ravel()], np.arange(6).reshape(2, 3)),
            (np.asfortranarray(self.square), self.faces[::-1]),
        ):
            groups = np.asarray([7, 11], dtype=np.int64)
            for array in (uv, faces, groups):
                array.flags.writeable = False
            result = verify(uv, faces, groups=groups)
            self.assertEqual(result, {"triangles": 2, "coverage": 1.0, "minimum_area": 0.5})
            self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_partial_shared_edge_and_point_only(self):
        # Both bounding boxes have positive intersection. The diagonal is a seam.
        first = [[0, 0], [1, 1], [0, 1]]
        for other in (
            [[0.25, 0.25], [0.75, 0], [0.75, 0.75]],
            [[0.5, 0.5], [0.5, 0], [1, 0.5]],
        ):
            data = np.asarray(first + other)
            self.assertEqual(verify(data, [[0, 1, 2], [3, 4, 5]])["triangles"], 2)

    def test_same_and_different_groups_cannot_hide_overlap(self):
        for groups in (None, [1, 1], np.array([2, 1000], dtype=np.uint64)):
            with self.assertRaisesRegex(ValueError, "triangles 0 and 1 overlap"):
                verify(self.square, [[0, 1, 2], [2, 0, 1]], groups=groups)
        with self.assertRaisesRegex(ValueError, "groups 25 and 3"):
            verify(self.square, [[0, 1, 2]] * 2, groups=[25, 3])

    def test_containment_and_crossing_without_contained_vertices(self):
        outer = [[0, 0], [1, 0], [0, 1]]
        inner = [[0.1, 0.1], [0.2, 0.1], [0.1, 0.2]]
        up = [[0, 0.25], [1, 0.25], [0.5, 1]]
        down = [[0, 0.75], [0.5, 0], [1, 0.75]]
        for pair in (outer + inner, inner + outer, up + down):
            with self.assertRaisesRegex(ValueError, "overlap"):
                verify(pair, [[0, 1, 2], [3, 4, 5]])

    def test_one_grid_step_overlap_and_smallest_lattice_triangle(self):
        e = 2.0**-24
        uv = np.array([[0, 0], [1 - e, 1 - 2 * e], [1, 1 - e]], dtype=np.float32)
        self.assertEqual(verify(uv, [[0, 1, 2]])["minimum_area"], e**2 / 2)
        touching = np.array(
            [[0, 0], [1, 1], [0, 1], [0.25, 0.25], [0.75, 0], [0.75, 0.75]],
            dtype=np.float32,
        )
        faces = np.arange(6).reshape(2, 3)
        verify(touching, faces)
        touching[5, 1] += e
        with self.assertRaisesRegex(ValueError, "overlap"):
            verify(touching, faces)

    def test_non_lattice_cancellation_is_resolved_without_a_tolerance_gap(self):
        e = 2.0**-52
        uv = [[0, 0], [1 - e, 1 - 2 * e], [1, 1 - e]]
        self.assertEqual(verify(uv, [[0, 1, 2]])["minimum_area"], e**2 / 2)
        # Subtracting the origin alone rounds the third corner onto the second.
        uv = [[1, 1], [0, 0], [2.0**-64, 0]]
        self.assertEqual(verify(uv, [[0, 1, 2]])["minimum_area"], 2.0**-65)
        with self.assertRaisesRegex(ValueError, "nonpositive"):
            verify(uv, [[0, 2, 1]])

    def test_invalid_coordinates_even_if_unreferenced(self):
        for uv in (
            self.square.ravel(),
            self.square[:, None],
            self.square.astype(str),
            self.square.astype(complex),
            self.square.astype(bool),
            *(np.vstack((self.square, [v, 0.0])) for v in (np.nan, np.inf, -1e-16, 1.01)),
        ):
            with self.assertRaises(ValueError):
                verify(uv, self.faces)

    def test_bad_indices_groups_and_orientation(self):
        for faces in (
            [0, 1, 2],
            [[0, 1]],
            [[0, 1, 4]],
            [[0, 1, -1]],
            np.array([[2**64 - 1, 0, 1]], dtype=np.uint64),
            self.faces.astype(float),
            self.faces.astype(bool),
            np.empty((0, 3), dtype=int),
        ):
            with self.assertRaises(ValueError):
                verify(self.square, faces)
        for groups in ([2], 4, [4, 5, 6], [[1], [1]], [0.5, 1.0], [True, False]):
            with self.assertRaises(ValueError):
                verify(self.square, self.faces, groups=groups)
        for bad in ([2, 2, 3], [0, 3, 2]):
            with self.assertRaisesRegex(ValueError, "triangle 1"):
                verify(self.square, [[0, 1, 2], bad])

    def test_seeded_pairs_against_polygon_clipping(self):
        rng = np.random.default_rng(247)
        cases = 0
        while cases < 96:
            pair = rng.integers(0, 17, (2, 3, 2)).tolist()
            if any(turn(*p) == 0 for p in pair):
                continue
            for triangle in pair:
                if turn(*triangle) < 0:
                    triangle.reverse()
            uv = np.asarray(pair).reshape(-1, 2) / 16
            faces = np.arange(6).reshape(2, 3)
            if clipped_area(*pair) > 0:
                with self.assertRaisesRegex(ValueError, "overlap"):
                    verify(uv, faces)
            else:
                verify(uv, faces)
            cases += 1

    def test_large_partition_and_odd_unordered_tree(self):
        uv, faces = tessellation(128, 64)
        self.assertEqual(verify(uv, faces)["coverage"], 1.0)
        uv, faces = tessellation(13, 11)
        np.random.default_rng(112).shuffle(faces)
        self.assertAlmostEqual(verify(uv, faces)["coverage"], 1.0)
        duplicate = np.vstack((faces, faces[73]))
        with self.assertRaisesRegex(ValueError, f"triangles 73 and {len(faces)} overlap"):
            verify(uv, duplicate, groups=np.arange(len(duplicate)))


if __name__ == "__main__":
    unittest.main()
