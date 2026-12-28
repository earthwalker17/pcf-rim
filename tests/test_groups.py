# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise every subset of a small region tree without a Blender process."""

import runpy
import sys
import unittest
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def planner():
    # Only the plain hierarchy helpers run here. Isolate the Blender imports
    # and the command's search-path change from the rest of the test suite.
    modules = {
        "bpy": SimpleNamespace(),
        "bmesh": SimpleNamespace(),
        "mathutils": SimpleNamespace(Matrix=tuple, Vector=tuple),
    }
    script = Path(__file__).resolve().parents[1] / "blender" / "component_cli.py"
    with patch.dict(sys.modules, modules), patch.object(sys, "path", sys.path.copy()):
        return runpy.run_path(str(script))["_group_plan"]


class Node(dict):
    def __init__(self, uid, parent, kind):
        super().__init__(pcf_id=uid, pcf_parent=parent["pcf_id"] if parent else "")
        self.parent = parent
        self.type = kind


class GroupPlans(unittest.TestCase):
    def test_all_selections_own_only_requested_meshes_and_keep_direct_parents(self):
        plan = planner()
        parts = {}

        def add(uid, parent=None, kind="MESH"):
            parts[uid] = Node(uid, parts.get(parent), kind)

        add("base", kind="EMPTY")
        add("seal", "base")
        add("rail", "base")
        add("clip", "rail")
        add("pin", "rail")
        add("turn", "base", "EMPTY")
        add("panel", "turn")
        add("carrier", "turn", "EMPTY")
        add("a", "carrier")
        add("b", "carrier")
        add("spacer", "carrier")
        add("other")
        # Explicit mesh ownership is independent of the planner's traversal.
        regions = {
            "a": {"a"},
            "rail": {"rail"},
            "turn": {"panel", "spacer"},
            "clip": {"clip"},
            "pin": {"pin"},
            "base": {"seal"},
            "b": {"b"},
            "other": {"other"},
        }
        for size in range(1, len(regions) + 1):
            for chosen in combinations(regions, size):
                with self.subTest(chosen=chosen):
                    if size > 1 and "other" in chosen:
                        with self.assertRaisesRegex(ValueError, "same assembly tree"):
                            plan(parts, list(regions), chosen)
                        continue
                    if size > 1 and "rail" not in chosen and {"clip", "pin"}.intersection(chosen):
                        with self.assertRaisesRegex(ValueError, "unselected mesh"):
                            plan(parts, list(regions), chosen)
                        continue
                    result = plan(parts, list(regions), chosen)
                    self.assertEqual(result, plan(parts, list(regions)[::-1], chosen[::-1]))
                    root, (branch, anchors, cuts) = result
                    meshes = set().union(*(regions[r] for r in chosen))
                    self.assertEqual({k for k in branch if parts[k].type == "MESH"}, meshes)
                    closure = set()
                    for key in meshes:
                        while key:
                            closure.add(key)
                            key = parts[key]["pcf_parent"]
                    self.assertEqual(branch | anchors, closure)
                    self.assertFalse(anchors & branch)
                    self.assertTrue(set(chosen) <= branch)
                    self.assertEqual(
                        {k for k in branch if parts[k]["pcf_parent"] not in branch}, {root}
                    )
                    if root not in chosen:
                        self.assertGreaterEqual(
                            sum(parts[k]["pcf_parent"] == root for k in branch), 2
                        )
                    self.assertEqual(
                        cuts,
                        sorted(
                            k
                            for k, o in parts.items()
                            if k not in branch and o["pcf_parent"] in branch
                        ),
                    )
