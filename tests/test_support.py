# SPDX-License-Identifier: MIT
"""Static support checks on synthetic geometry in metres, glTF Y up."""

import io
import json
import math
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from pcf.glb import AuditError
from pcf.support import analyze, convex_hull, main, signed_margin


def part(key, low, high, **extras):
    matrix = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    return dict(
        id=key,
        kind="part",
        evidence="example",
        parent=None,
        local=matrix,
        world=matrix,
        materials=["Grey"],
        bounds=[low, high],
        **extras,
    )


def scene(*parts):
    return {"schema_version": 1, "units": "m", "basis": "glTF", "parts": list(parts)}


class HullTests(unittest.TestCase):
    def test_hull_removes_duplicates_and_collinear_points(self):
        hull = convex_hull([(0, 0), (0, 1), (1, 1), (0, 2), (3, 0), (0, 0), (3, 2)])
        self.assertEqual(hull, [(0, 0), (3, 0), (3, 2), (0, 2)])
        self.assertEqual(signed_margin(hull, (1, 0.75)), 0.75)
        self.assertEqual(signed_margin(hull, (3, 1)), 0)
        self.assertEqual(signed_margin(hull, (-2, 1)), -2)
        self.assertEqual(signed_margin(hull, (6, 6)), -5)

    def test_triangle_and_degeneracy(self):
        triangle = convex_hull([(0, 0), (2, 0), (0, 2)])
        self.assertEqual(signed_margin(triangle, (1, 1)), 0)
        self.assertAlmostEqual(signed_margin(triangle, (2, 2)), -math.sqrt(2))
        for points in [[], [(0, 0)], [(2, 2), (1, 1), (0, 0)]]:
            self.assertIsNone(signed_margin(convex_hull(points), (0, 0)))


class SupportTests(unittest.TestCase):
    def setUp(self):
        self.base = part("base", [-1, 0, -1], [1, 1, 1], role="sole", support_group="base")
        self.payload = part("load", [2, 1, -0.5], [4, 2, 0.5])

    def test_level_floor_and_volume_override(self):
        self.payload["weight"] = 0.5
        result = analyze(scene(self.base, self.payload))
        self.assertEqual(result["area_m2"], 4)
        self.assertEqual(result["bounds_contacts"], ["base"])
        self.assertEqual(result["weight_overrides"], 1)
        models = result["models"]
        self.assertEqual(models["equal"]["margin_m"], -0.5)
        self.assertEqual(models["volume"]["margin_m"], 0)
        self.assertAlmostEqual(models["shell"]["margin_m"], 1 - 30 / 26)
        self.assertAlmostEqual(models["weighted"]["margin_m"], 2 / 3)
        self.assertEqual(models["volume"]["projection_xz"], [1, 0])
        self.assertEqual(len(result["issues"]), 3)

    def test_exact_points_override_box_and_filter_elevated_points(self):
        self.base["contact_points"] = [
            [-1, 0, -1],
            [1, 0, -1],
            [0, 0.0007, 1],
            [-1, 0.012, 1],
            [1, 0, -1],
        ]
        result = analyze(scene(self.base))
        self.assertEqual(result["area_m2"], 2)
        self.assertEqual(result["contact_count"], 3)
        self.assertEqual(result["bounds_contacts"], [])
        self.assertFalse(result["issues"])
        self.assertNotIn("weighted", result["models"])
        self.assertAlmostEqual(result["models"]["equal"]["margin_m"], 1 / math.sqrt(5))
        tight = analyze(scene(self.base), tolerance=0.0001)
        self.assertEqual(tight["contact_count"], 2)
        self.assertIsNone(tight["models"]["equal"]["margin_m"])
        self.assertTrue(tight["issues"])

    def test_distinguishes_lifted_missing_and_grounded_groups(self):
        raised = part("front", [-1, 0.043, -1], [1, 1, 1], role="sole", support_group="raised")
        result = analyze(scene(raised, self.base), required_groups=["missing", "base"])
        self.assertEqual(result["groups"]["raised"], {"grounded": False, "gap_m": 0.043})
        self.assertEqual(result["groups"]["missing"], {"grounded": False, "gap_m": None})
        self.assertEqual(result["groups"]["base"], {"grounded": True, "gap_m": 0})
        self.assertEqual(len(result["issues"]), 2)
        raised["support_group"] = "base"
        self.assertFalse(analyze(scene(raised, self.base))["issues"])

    def test_floor_penetration_and_no_contact(self):
        self.base["bounds"][0][1] = -0.01
        self.base["contact_points"] = [[-1, 0, -1], [1, 0, -1], [0, 0, 1], [0, -0.01, 0]]
        report = analyze(scene(self.base))
        self.assertEqual(report["penetrating"], ["base"])
        self.assertEqual(report["contact_count"], 3)
        self.assertTrue(report["issues"])
        report = analyze(scene(self.payload))
        self.assertEqual(report["hull_xz"], [])
        self.assertEqual(report["sole_count"], 0)
        self.assertIsNone(report["models"]["equal"]["margin_m"])

    def test_floor_tolerance_does_not_mask_stale_unbevelled_points(self):
        self.base["contact_points"] = [[-1.009, 0, -1], [1, 0, -1], [0, 0, 1]]
        with self.assertRaisesRegex(AuditError, "outside"):
            analyze(scene(self.base), tolerance=0.01)

    def test_batches_and_empty_parents(self):
        parent = part("parent", [0] * 3, [0] * 3)
        parent.update(kind="group", materials=[])
        parent.pop("bounds")
        self.base.update(
            kind="batch",
            parent="parent",
            instances=[{"id": "fastener.01", "world": self.base["world"]}],
        )
        report = analyze(scene(parent, self.base))
        self.assertEqual(report["part_count"], 1)
        self.assertEqual(report["models"]["volume"]["center_xyz"], [0, 0.5, 0])

    def test_bad_numbers_or_malformed_inputs_fail(self):
        for key, value in (
            ("weight", -1),
            ("weight", True),
            ("weight", 0),
            ("weight", float("nan")),
            ("bounds", None),
            ("support_group", ""),
            ("contact_points", []),
            ("contact_points", [[1, 0]]),
            ("contact_points", [[3, 0, 2]]),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(AuditError):
                analyze(scene({**self.base, key: value}))
        for tolerance in (-1, float("inf"), True):
            with self.assertRaises(AuditError):
                analyze(scene(self.base), tolerance=tolerance)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.json"
            path.write_text(json.dumps(scene(self.base)), encoding="utf-8")
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([str(path), "--json"]), 0)
                self.assertEqual(json.loads(out.getvalue()), analyze(scene(self.base)))
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([str(path), "--require-group", "absent"]), 1)
                self.assertIn("absent is missing", out.getvalue())
                self.assertTrue(out.getvalue().isascii())
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main([str(path), "--json", "--tolerance", "-1"]), 1)
                self.assertIn("tolerance", json.loads(err.getvalue())["error"])
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main([str(path) + ".missing"]), 2)
                self.assertIn("FAIL", err.getvalue())


if __name__ == "__main__":
    unittest.main()
