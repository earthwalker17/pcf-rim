# SPDX-License-Identifier: MIT
"""Offline branch and evidence filters on the synthetic inspection cover."""

import io
import json
import math
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from pcf.audit import audit_files
from pcf.glb import read_glb, read_manifest
from pcf.kit import split
from pcf.subset import subset
from tools.subset import main

if __package__:
    from .test_kit import fixture, frame, glb
else:
    from test_kit import fixture, frame, glb


def cover():
    # Complete the shared fastener's square with a second, unindexed triangle.
    # Its new material and positions are private to this mesh. Both meshes
    # still share normals and the three one-byte indices of the first face.
    doc, manifest, binary = fixture()
    binary += struct.pack("<9f", 1, 1, 0, 0, 1, 0, 1, 0, 0)
    doc["buffers"][0]["byteLength"] = len(binary)
    doc["bufferViews"].append({"buffer": 0, "byteOffset": len(binary) - 36, "byteLength": 36})
    doc["accessors"].append(dict(doc["accessors"][3], bufferView=4))
    doc["materials"].append({"name": "Insert"})
    doc["meshes"][1]["primitives"].append(
        {"attributes": {"POSITION": 4, "NORMAL": 2}, "material": 2}
    )
    for row in manifest["parts"]:
        if row["id"] in ("screw.a", "screw.b"):
            row["materials"].append("Insert")
    return doc, manifest, binary


def primitives(doc, binary, mesh):
    """Compare actual attribute and index bytes independently of table order."""

    def data(i):
        accessor = doc["accessors"][i]
        view = doc["bufferViews"][accessor["bufferView"]]
        start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        return (
            accessor["componentType"],
            accessor["count"],
            binary[start : start + view["byteLength"]],
        )

    for prim in doc["meshes"][mesh]["primitives"]:
        yield (
            doc["materials"][prim["material"]],
            {name: data(i) for name, i in prim["attributes"].items()},
            data(prim["indices"]) if "indices" in prim else None,
        )


class SubsetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.src = self.folder / "installed.glb"
        self.side = self.src.with_suffix(".json")
        self.out = self.folder / "selection.glb"
        self.json = self.out.with_suffix(".json")
        self.doc, self.manifest, self.binary = cover()
        self.rows = {r["id"]: r for r in self.manifest["parts"]}
        self.nodes = {n["extras"]["pcf_id"]: n for n in self.doc["nodes"]}
        self.write_pair()

    def write_pair(self):
        self.src.write_bytes(glb(self.doc, self.binary))
        self.side.write_text(json.dumps(self.manifest), encoding="utf-8")
        self.original = self.src.read_bytes(), self.side.read_bytes()

    def rotated_sleeve(self):
        # The root and the inferred sleeve each turn 90 degrees around Z.
        # Removing both the lid group and the sleeve mesh must rotate each
        # fastener's offset before adding the two intervening translations.
        def half_turn(x):
            return [-1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1, 0, x, 2, 5, 1]

        self.nodes["lid"]["children"] = [5]
        self.rows["lid"].update(evidence="inferred", bounds=[[2, -1, 5], [5, 2, 5]])
        self.rows["port"]["bounds"] = [[0, -1, 1], [5, 2, 5]]
        mount = frame(2, 0, 1, rotated=True)
        self.nodes["sleeve"] = {
            "extras": {"pcf_id": "sleeve", "pcf_parent": "lid"},
            "translation": [2, 0, 1],
            "rotation": [0, 0, 2**-0.5, 2**-0.5],
            "mesh": 0,
            "children": [4, 0],
        }
        self.doc["nodes"].append(self.nodes["sleeve"])
        self.rows["sleeve"] = {
            "id": "sleeve",
            "parent": "lid",
            "kind": "part",
            "evidence": "inferred",
            "local": mount,
            "world": half_turn(4),
            "materials": ["Brass"],
            "bounds": [[2, -1, 5], [4, 2, 5]],
        }
        self.manifest["parts"].append(self.rows["sleeve"])
        for key, x in (("screw.a", 3), ("screw.b", 5)):
            self.nodes[key]["extras"].update(pcf_parent="sleeve", tag="fastener")
            self.rows[key].update(
                parent="sleeve", world=half_turn(x), bounds=[[x - 1, 1, 5], [x, 2, 5]]
            )
        self.rows["screw.a"].update(
            installed_parent="sleeve", installed_world=half_turn(3), contact_points=[[3, 2, 5]]
        )
        self.nodes["screw.a"]["extras"]["pcf_mount"] = frame(1, 0, 0)
        self.write_pair()
        audit_files(self.src, self.side)

    def read_result(self, report, expected):
        self.assertEqual((self.src.read_bytes(), self.side.read_bytes()), self.original)
        check = audit_files(self.out, self.json, installed_path=self.side)
        self.assertEqual(check["installation_checked"], len(expected))
        self.assertEqual(report["node_count"], len(expected))
        self.assertEqual(report["part_count"], check["part_count"])
        rows = {r["id"]: r for r in read_manifest(self.json)["parts"]}
        self.assertEqual(set(rows), expected)
        doc = read_glb(self.out)
        raw = self.out.read_bytes()
        binary = raw[28 + struct.unpack_from("<I", raw, 12)[0] :]
        for node in doc["nodes"]:
            key = node["extras"]["pcf_id"]
            before, after = self.rows[key], rows[key]
            self.assertEqual(node["extras"], self.nodes[key]["extras"])
            self.assertEqual(after["world"], before["world"])
            self.assertEqual(after["installed_world"], before["world"])
            self.assertEqual(after["installed_parent"], before["parent"])
            self.assertEqual(after.get("contact_points"), before.get("contact_points"))
            self.assertEqual(after["evidence"], before["evidence"])
            if "mesh" in node:
                self.assertEqual(
                    list(primitives(self.doc, self.binary, self.nodes[key]["mesh"])),
                    list(primitives(doc, binary, node["mesh"])),
                )
        end = 0
        for view in sorted(doc["bufferViews"], key=lambda v: v.get("byteOffset", 0)):
            start = view.get("byteOffset", 0)
            self.assertEqual(start, (end + 3) // 4 * 4)
            self.assertEqual(binary[end:start], bytes(start - end))
            end = start + view["byteLength"]
        self.assertEqual(len(binary), (end + 3) // 4 * 4)
        self.assertEqual(binary[end:], bytes(len(binary) - end))
        return doc, rows

    def rejected(self, **options):
        with self.assertRaises((ValueError, OSError)):
            subset(self.src, self.side, self.out, **options)
        self.assertEqual(set(self.folder.iterdir()), {self.src, self.side})

    def assert_local(self, row, expected):
        # The sleeve uses a quaternion. Its quarter turn needs an irrational
        # component, so matrix composition can leave tiny rounding errors.
        for actual, target in zip(row["local"], expected, strict=True):
            self.assertAlmostEqual(actual, target, delta=1e-12)

    def test_drop_group_removes_descendants_and_unused_emissive_resources(self):
        result = subset(str(self.src), str(self.side), str(self.out), drop=["lid"])
        doc, rows = self.read_result(result, {"port", "bracket"})
        self.assertEqual(rows["port"]["bounds"], [[0, 0, 1], [3, 2, 1]])
        self.assertEqual(len(doc["meshes"]), 1)
        self.assertEqual(doc["materials"], [{"name": "Brass"}])
        self.assertNotIn("extensionsUsed", doc)
        self.assertEqual(len(doc["accessors"]), 3)
        self.assertEqual(len(doc["bufferViews"]), 3)
        self.assertEqual(doc["buffers"][0]["byteLength"], 76)

    def test_keep_shared_mesh_and_all_primitives_after_index_remapping(self):
        result = subset(self.src, self.side, self.out, drop=("bracket",))
        doc, rows = self.read_result(result, {"port", "lid", "screw.a", "screw.b"})
        self.assertEqual(rows["port"]["bounds"], rows["lid"]["bounds"])
        self.assertEqual(len(doc["meshes"]), 1)
        self.assertEqual([n["mesh"] for n in doc["nodes"] if "mesh" in n], [0, 0])
        self.assertEqual({m["name"] for m in doc["materials"]}, {"Enamel", "Insert"})
        self.assertEqual(doc["extensionsUsed"], self.doc["extensionsUsed"])
        self.assertEqual(len(doc["accessors"]), 4)
        self.assertEqual(len(doc["bufferViews"]), 4)
        self.assertEqual(doc["buffers"][0]["byteLength"], 112)

    def test_identical_but_already_separated_meshes_stay_independent(self):
        self.doc["meshes"].append(deepcopy(self.doc["meshes"][1]))
        self.nodes["screw.b"]["mesh"] = 2
        self.write_pair()
        result = subset(self.src, self.side, self.out, drop=["bracket"])
        doc, _ = self.read_result(result, {"port", "lid", "screw.a", "screw.b"})
        self.assertEqual(len(doc["meshes"]), 2)
        self.assertEqual({n["mesh"] for n in doc["nodes"] if "mesh" in n}, {0, 1})
        self.assertEqual(len(doc["bufferViews"]), 4)

    def test_promote_across_rotated_mesh_and_group(self):
        self.rotated_sleeve()
        result = subset(self.src, self.side, self.out, omit_inferred=True)
        _, rows = self.read_result(result, {"port", "bracket", "screw.a", "screw.b"})
        self.assertEqual(rows["port"]["bounds"], [[0, 0, 1], [5, 2, 5]])
        for key, y in (("screw.a", 1), ("screw.b", -1)):
            self.assertEqual(rows[key]["parent"], "port")
            self.assertEqual(rows[key]["installed_parent"], "sleeve")
            self.assert_local(rows[key], frame(2, y, 4, rotated=True))

    def test_filtering_an_installed_selection_uses_its_own_ancestor_rule(self):
        self.rotated_sleeve()
        self.manifest["pcf_placement"] = "installed_modules"
        for row in self.rows.values():
            row.update(installed_parent=row["parent"], installed_world=row["world"])
        self.write_pair()
        report = subset(self.src, self.side, self.out, omit_inferred=True)
        self.read_result(report, {"port", "bracket", "screw.a", "screw.b"})
        self.assertNotIn("pcf_placement", read_manifest(self.json))

    def test_omitted_scene_root_promotes_multiple_installed_roots(self):
        self.rotated_sleeve()
        self.rows["port"]["evidence"] = "inferred"
        self.write_pair()
        result = subset(self.src, self.side, self.out, omit_inferred=True)
        doc, rows = self.read_result(result, {"bracket", "screw.a", "screw.b"})
        self.assertEqual(len(doc["scenes"][0]["nodes"]), 3)
        for row in rows.values():
            self.assertIsNone(row["parent"])
            self.assert_local(row, row["world"])

    def test_known_mesh_is_the_nearest_retained_parent(self):
        self.rotated_sleeve()
        self.rows["sleeve"]["evidence"] = "design"
        self.write_pair()
        result = subset(self.src, self.side, self.out, omit_inferred=True)
        _, rows = self.read_result(result, {"port", "bracket", "sleeve", "screw.a", "screw.b"})
        self.assertEqual(rows["sleeve"]["parent"], "port")
        self.assert_local(rows["sleeve"], frame(2, 0, 4, rotated=True))
        for key in ("screw.a", "screw.b"):
            self.assertEqual(rows[key]["parent"], "sleeve")
            self.assertEqual(rows[key]["local"], self.rows[key]["local"])

    def test_refuse_shear_only_when_it_would_become_a_local_transform(self):
        # Scaling the lid along one axis and turning one screw by 45 degrees
        # gives a legal hierarchy. Collapsing those two frames would need shear.
        for row in self.rows.values():
            row.pop("bounds")
        self.nodes["lid"]["scale"] = [2, 1, 1]
        self.rows["lid"]["evidence"] = "inferred"
        self.rows["lid"]["local"][0] = 2
        self.rows["lid"]["world"][1] = 2
        self.rows["screw.b"]["world"][1] = 2
        self.rows["screw.b"]["world"][13] = -2
        c = math.sqrt(0.5)
        self.nodes["screw.a"]["rotation"] = [0, 0, math.sin(math.pi / 8), math.cos(math.pi / 8)]
        turned = [-c, 2 * c, 0, 0, -c, -2 * c, 0, 0, 0, 0, 1, 0, 4, 2, 4, 1]
        self.rows["screw.a"].update(
            local=[c, c, 0, 0, -c, c, 0, 0, 0, 0, 1, 0, 1, 0, 0, 1],
            world=turned,
            installed_world=turned,
            contact_points=[[4, 2, 4]],
        )
        self.write_pair()
        self.rejected(omit_inferred=True)
        result = subset(self.src, self.side, self.out, drop=["bracket"])
        self.read_result(result, {"port", "lid", "screw.a", "screw.b"})

    def test_mirrored_mount_preserves_handedness_and_shared_geometry(self):
        self.nodes["lid"]["scale"] = [-1, 1, 1]
        self.rows["lid"]["evidence"] = "inferred"
        self.rows["lid"]["local"][0] = -1
        self.rows["lid"]["world"][1] = -1
        self.rows["lid"]["bounds"] = [[3, -2, 4], [4, 1, 4]]
        self.rows["port"]["bounds"] = [[0, -2, 1], [4, 2, 4]]
        for key, y in (("screw.a", -1), ("screw.b", 1)):
            self.rows[key]["world"][1] = -1
            self.rows[key]["world"][13] = y
            self.rows[key]["bounds"] = [[3, y - 1, 4], [4, y, 4]]
        self.rows["screw.a"].update(
            installed_world=self.rows["screw.a"]["world"].copy(), contact_points=[[4, -1, 4]]
        )
        self.write_pair()
        result = subset(self.src, self.side, self.out, omit_inferred=True)
        doc, rows = self.read_result(result, {"port", "bracket", "screw.a", "screw.b"})
        self.assertEqual(len(doc["meshes"]), 2)
        for key, x in (("screw.a", -1), ("screw.b", 1)):
            expected = frame(x, 0, 3)
            expected[0] = -1
            self.assert_local(rows[key], expected)

    def test_explicit_drop_wins_over_promotion_even_with_overlapping_branches(self):
        self.rotated_sleeve()
        result = subset(
            self.src, self.side, self.out, drop=["screw.a", "sleeve"], omit_inferred=True
        )
        self.read_result(result, {"port", "bracket"})

    def test_known_empty_group_survives_without_stale_bounds(self):
        result = subset(self.src, self.side, self.out, drop=["screw.a", "screw.b"])
        doc, rows = self.read_result(result, {"port", "lid", "bracket"})
        self.assertNotIn("bounds", rows["lid"])
        self.assertEqual(rows["port"]["bounds"], rows["bracket"]["bounds"])
        self.assertFalse(any(node.get("children") == [] for node in doc["nodes"]))

    def test_invalid_or_empty_selection_leaves_no_pair(self):
        for drop in (
            (),
            ("missing",),
            ("screw.a", "screw.a"),
            ("port",),
            ("bracket", "screw.a", "screw.b"),
        ):
            with self.subTest(drop=drop):
                self.rejected(drop=drop)
        for row in self.rows.values():
            if row["kind"] == "part":
                row["evidence"] = "inferred"
        self.write_pair()
        self.rejected(omit_inferred=True)

    def test_detached_kit_module_cannot_be_mistaken_for_the_installed_source(self):
        folder = self.folder / "kit"
        split(self.src, self.side, folder, ["port", "lid"])
        source = folder / "lid.glb"
        side = source.with_suffix(".json")
        audit_files(source, side, installed_path=self.side)
        with self.assertRaises((ValueError, OSError)):
            subset(source, side, self.out, drop=["screw.b"])
        self.assertFalse(self.out.exists() or self.json.exists())

    def test_validate_entire_pair_including_the_removed_branch(self):
        for case in ("parent", "accessor", "sparse", "texture", "padding", "truncated", "batch"):
            with self.subTest(case=case):
                self.doc, self.manifest, self.binary = cover()
                if case == "parent":
                    self.doc["nodes"][0]["extras"]["pcf_parent"] = "wrong"
                elif case == "accessor":
                    self.doc["accessors"][4]["count"] = 300
                elif case == "sparse":
                    self.doc["accessors"][4]["sparse"] = {}
                elif case == "texture":
                    self.doc["images"] = [{"uri": "outside.png"}]
                elif case == "padding":
                    self.binary = self.binary[:39] + b"x" + self.binary[40:]
                elif case == "batch":
                    self.manifest["parts"][0]["kind"] = "batch"
                self.write_pair()
                if case == "truncated":
                    self.src.write_bytes(self.original[0][:-4])
                self.rejected(drop=["lid"])

    def test_bad_geometry_bytes_are_detected_even_when_the_header_is_intact(self):
        for offset, value in (
            (38, bytes([3])),  # Vertex index outside the three available vertices.
            (40, struct.pack("<f", float("nan"))),  # Invalid shared normal.
            (112, struct.pack("<f", 8)),  # Insert extends beyond its advertised bounds.
        ):
            with self.subTest(offset=offset):
                self.doc, self.manifest, self.binary = cover()
                self.binary = self.binary[:offset] + value + self.binary[offset + len(value) :]
                self.write_pair()
                self.rejected(drop=["lid"])

    def test_neither_existing_destination_may_be_replaced(self):
        for path in (self.out, self.json):
            with self.subTest(path=path.name):
                path.write_bytes(b"keep")
                with self.assertRaises((ValueError, OSError)):
                    subset(self.src, self.side, self.out, drop=["bracket"])
                self.assertEqual(path.read_bytes(), b"keep")
                self.assertEqual(set(self.folder.iterdir()), {self.src, self.side, path})
                path.unlink()

    def test_rollback_if_second_output_cannot_be_created(self):
        original = Path.open

        def fail_second(path, mode="r", *args, **kwargs):
            if path in (self.out, self.json) and "x" in mode:
                if self.out.exists() or self.json.exists():
                    raise OSError("Second output refused")
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, "open", fail_second):
            self.rejected(drop=["bracket"])
        self.assertEqual((self.src.read_bytes(), self.side.read_bytes()), self.original)

    def test_cli_repeated_drop_and_evidence_filter(self):
        self.rotated_sleeve()
        argv = [str(self.src), str(self.side), str(self.out)]
        with redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(main([*argv, "--drop", "missing"]), 1)
        self.assertTrue(errors.getvalue())
        self.assertFalse(self.out.exists() or self.json.exists())
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(
                main([*argv, "--drop", "bracket", "--drop", "screw.b", "--omit-inferred"]), 0
            )
        _, rows = self.read_result(json.loads(out.getvalue()), {"port", "screw.a"})
        self.assertEqual(rows["screw.a"]["parent"], "port")


if __name__ == "__main__":
    unittest.main()
