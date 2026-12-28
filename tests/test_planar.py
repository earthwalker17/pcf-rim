# SPDX-License-Identifier: MIT
"""Exact interior overlap tests for projected floor triangles."""

import random
import unittest

from pcf.planar import triangle_union


def rectangle(name, x0, z0, x1, z1):
    a, b, c, d = (x0, z0), (x1, z0), (x1, z1), (x0, z1)
    return [(name, [a, b, c]), (name, [c, a, d])]


class Coverage(unittest.TestCase):
    def test_open_edges_and_holes(self):
        border = (
            rectangle("bottom", 0, 0, 4, 1)
            + rectangle("top", 0, 3, 4, 4)
            + rectangle("left", 0, 1, 1, 3)
            + rectangle("right", 3, 1, 4, 3)
        )
        report = triangle_union(border)
        self.assertEqual(report["union_area_m2"], 12)
        self.assertEqual(report["repeated_area_m2"], 0)
        self.assertEqual(report["overlap_pairs"], 0)
        self.assertEqual(report["overlapping_parts"], [])

    def test_three_layers_and_orders(self):
        triangle = [(0, 2), (0, 0), (3, 0)]
        rows = [("a", triangle), ("b", triangle[::-1]), ("a", triangle)]
        r = triangle_union(rows, outlines=True)
        self.assertEqual(r, triangle_union(reversed(rows), outlines=True))
        self.assertEqual(r["overlap_pairs"], 3)
        self.assertEqual(r["union_area_m2"], 3)
        self.assertEqual(r["repeated_area_m2"], 6)
        self.assertEqual(r["overlapping_parts"], [["a", "b"]])
        self.assertEqual(len(r["repeated_layers"]), 2)

    def test_narrow_slice_over_long_offset(self):
        n = 900000.0
        step = 2.0**-25
        a = rectangle("first", n, n, n + 1, n + 1)
        b = rectangle("second", n + 1 - step, n, n + 2, n + 1)
        r = triangle_union(a + b)
        self.assertEqual(r["repeated_area_m2"], step)
        self.assertEqual(r["union_area_m2"], 2)
        self.assertEqual(r["overlapping_parts"], [["first", "second"]])

    def test_partial_and_nested(self):
        rows = [
            ("plate", [(0, 0), (4, 0), (0, 4)]),
            ("strip", [(1, 1), (1, 5), (5, 1)]),
            ("inside", [(1.5, 1.5), (1.8, 1.5), (1.5, 1.8)]),
        ]
        report = triangle_union(rows, outlines=True)
        self.assertEqual(report["union_area_m2"], 14)
        self.assertEqual(report["overlap_pairs"], 3)
        self.assertAlmostEqual(report["repeated_area_m2"], 2.045)
        self.assertEqual(len(report["overlapping_parts"]), 3)

    def test_rectangles_against_independent_grid(self):
        rng = random.Random(734)
        for n in range(2, 16):
            rows, ground = [], set()
            total = 0
            for i in range(n):
                left, right = sorted(rng.sample(range(-8, 10), 2))
                low, high = sorted(rng.sample(range(-6, 12), 2))
                total += (right - left) * (high - low)
                ground.update((x, y) for x in range(left, right) for y in range(low, high))
                rows.extend(rectangle(str(i), left, low, right, high))
            result = triangle_union(rows)
            self.assertEqual(result["union_area_m2"], len(ground))
            self.assertEqual(result["repeated_area_m2"], total - len(ground))

    def test_degenerate_or_missing_points(self):
        self.assertEqual(triangle_union([])["union_area_m2"], 0)
        for face in ([(0, 1)] * 3, [(1, 2), (1, 0)], [(1, 2), (0, 2), (0, float("nan"))]):
            with self.assertRaises(ValueError):
                triangle_union([("test", face)])
