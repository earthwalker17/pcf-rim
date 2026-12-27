# SPDX-License-Identifier: MIT
"""Installed combinations from a synthetic kit with shared, rotated fasteners."""

import json
import math
import struct
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from pcf.audit import audit
from pcf.compose import assemble
from pcf.glb import AuditError, read_glb, read_manifest
from pcf.kit import join, split
from pcf.kit_io import binary_start, digest, fingerprint

if __package__:
    from .test_kit import frame, glb
    from .test_subset import cover, primitives
else:
    from test_kit import frame, glb
    from test_subset import cover, primitives


class ComposeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.src = self.base / "source.glb"
        self.side = self.src.with_suffix(".json")
        self.cache = self.base / "cache"
        self.kit = self.cache / "kit.json"
        self.out = self.base / "assembly.glb"
        self.json = self.out.with_suffix(".json")
        self.doc, self.manifest, self.payload = cover()
        self.rows = {row["id"]: row for row in self.manifest["parts"]}
        self.nodes = {node["extras"]["pcf_id"]: node for node in self.doc["nodes"]}
        self.manifest["anchors"] = {"origin": [4, 0, 1]}
        self.rows["screw.b"].update(
            contact_points=[[3.75, -0.75, 4]],
            anchors={"axis": [0, 1, 0]},
            support_group="fixture",
            weight=0.15,
            role="fastener",
        )
        self.nodes["screw.b"]["extras"].update(pcf_role="fastener", batch_number="02")

    def pack(self, *roots):
        self.src.write_bytes(glb(self.doc, self.payload))
        self.side.write_bytes((json.dumps(self.manifest, indent=2) + "\n").encode())
        return split(self.src, self.side, self.cache, roots or ("screw.b", "port", "lid"))

    def revise(self, index):
        index.pop("integrity_sha256", None)
        index["integrity_sha256"] = fingerprint(index)
        self.kit.write_text(json.dumps(index), encoding="utf-8")

    def check(self, roots, expected, triangles):
        summary = assemble(self.kit, self.out, roots)
        self.assertEqual(json.loads(json.dumps(summary, allow_nan=False)), summary)
        doc, manifest = read_glb(self.out), read_manifest(self.json)
        self.assertEqual(manifest["pcf_placement"], "installed_modules")
        self.assertEqual(manifest["anchors"], self.manifest["anchors"])
        stats = audit(doc, manifest, installed=self.manifest)
        self.assertEqual(stats["installation_checked"], len(expected))
        self.assertEqual(summary["modules"], len(roots))
        self.assertEqual(summary["triangles"], triangles)
        self.assertEqual(summary["nodes"], len(expected))
        self.assertEqual(summary["meshes"], stats["part_count"])
        self.assertEqual(summary["glb_sha256"], digest(self.out))
        self.assertEqual(summary["manifest_sha256"], digest(self.json))

        rows = {row["id"]: row for row in manifest["parts"]}
        nodes = {node["extras"]["pcf_id"]: node for node in doc["nodes"]}
        self.assertEqual(list(rows), [k for k in self.rows if k in expected])
        self.assertEqual(list(nodes), [k for k in self.nodes if k in expected])
        payload = self.out.read_bytes()[binary_start(self.out) :]
        for key, row in rows.items():
            old, node, original = self.rows[key], nodes[key], self.nodes[key]
            self.assertEqual(node["extras"], original["extras"])
            self.assertEqual(row["world"], old["world"])
            self.assertEqual(row["installed_world"], old["world"])
            self.assertEqual(row["installed_parent"], old["parent"])
            for field in ("evidence", "anchors", "support_group", "weight", "contact_points"):
                self.assertEqual(row.get(field), old.get(field))
            if old["parent"] in expected:
                self.assertEqual(row["parent"], old["parent"])
                self.assertEqual(row["local"], old["local"])
            else:
                self.assertIsNone(row["parent"])
                self.assertEqual(row["local"], row["world"])
            if "mesh" in node:
                self.assertEqual(
                    list(primitives(doc, payload, node["mesh"])),
                    list(primitives(self.doc, self.payload, original["mesh"])),
                )
        return doc, nodes, rows

    def rejected(self, roots, message=None):
        with self.assertRaisesRegex(AuditError, message or "."):
            assemble(self.kit, self.out, roots)
        self.assertFalse(self.out.exists() or self.json.exists())

    def test_adjacent_modules_rejoin_without_source_or_other_cache_members(self):
        self.pack()
        for path in (self.src, self.side, self.cache / "port.glb", self.cache / "port.json"):
            path.unlink()
        expected = {"lid", "screw.a", "screw.b"}
        doc, nodes, rows = self.check(["lid", "screw.b"], expected, 4)
        self.assertEqual(doc["scenes"][0]["nodes"], [1])
        self.assertEqual(nodes["lid"]["children"], [2, 0])
        self.assertEqual(rows["lid"]["bounds"], self.rows["lid"]["bounds"])
        self.assertEqual(nodes["screw.a"]["mesh"], nodes["screw.b"]["mesh"])
        self.assertEqual(len(doc["meshes"]), 1)
        self.assertEqual(len(doc["materials"]), 2)
        self.assertEqual(len(doc["accessors"]), 4)
        self.assertEqual(len(doc["bufferViews"]), 4)
        self.assertEqual(doc["extensionsUsed"], self.doc["extensionsUsed"])
        other = self.base / "other.glb"
        assemble(self.kit, other, ("screw.b", "lid"))
        self.assertEqual(other.read_bytes(), self.out.read_bytes())
        self.assertEqual(other.with_suffix(".json").read_bytes(), self.json.read_bytes())

    def test_omitted_direct_parent_leaves_two_roots_and_shrinks_group(self):
        self.pack()
        expected = {"port", "bracket", "screw.b"}
        doc, nodes, rows = self.check(["screw.b", "port"], expected, 3)
        self.assertEqual(doc["scenes"][0]["nodes"], [1, 2])
        self.assertEqual(nodes["port"]["children"], [0])
        self.assertEqual(rows["port"]["bounds"], self.rows["bracket"]["bounds"])
        self.assertEqual(nodes["screw.b"]["matrix"], frame(4, -1, 4, rotated=True))
        self.assertNotIn("translation", nodes["screw.b"])
        a, b = (mesh["primitives"][0] for mesh in doc["meshes"])
        self.assertEqual(a["indices"], b["indices"])
        self.assertEqual(a["attributes"]["NORMAL"], b["attributes"]["NORMAL"])

    def test_missing_inferred_module_still_breaks_the_direct_link(self):
        self.rows["lid"]["evidence"] = "inferred"
        self.pack()
        _, _, rows = self.check(["port", "screw.b"], {"port", "bracket", "screw.b"}, 3)
        self.assertIsNone(rows["screw.b"]["parent"])
        self.assertEqual(rows["screw.b"]["installed_parent"], "lid")

    def test_nested_modules_below_a_gap_do_not_apply_the_mount_twice(self):
        # The seat shares its parent's mesh. Its local half turn follows the
        # quarter turn of the installed assembly, even when the lid is absent.
        self.nodes["screw.b"]["children"] = [5]
        self.nodes["seat"] = {
            "extras": {"pcf_id": "seat", "pcf_parent": "screw.b"},
            "translation": [0.5, 0.25, 0.125],
            "rotation": [0, 0, 1, 0],
            "mesh": 1,
        }
        self.rows["seat"] = {
            "id": "seat",
            "parent": "screw.b",
            "kind": "part",
            "evidence": "example",
            "materials": ["Enamel", "Insert"],
            "local": [-1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1, 0, 0.5, 0.25, 0.125, 1],
            "world": [0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 3.75, -0.5, 4.125, 1],
            "contact_points": [[3.75, -1.5, 4.125]],
        }
        self.doc["nodes"].append(self.nodes["seat"])
        self.manifest["parts"].append(self.rows["seat"])
        for key in ("lid", "port", "bracket"):
            self.rows[key].pop("bounds")
        self.pack("seat", "lid", "port", "screw.b")
        ids = {"port", "bracket", "seat", "screw.b"}
        _, nodes, rows = self.check(["seat", "screw.b", "port"], ids, 5)
        self.assertEqual(nodes["seat"], self.nodes["seat"])
        self.assertIsNone(rows["screw.b"]["parent"])
        self.assertEqual(rows["seat"]["parent"], "screw.b")

    def test_single_module_uses_installed_frame_and_drops_unreferenced_data(self):
        self.pack()
        doc, _, rows = self.check(["port"], {"port", "bracket"}, 1)
        self.assertEqual(rows["port"]["local"], frame(4, 0, 1, rotated=True))
        self.assertNotIn("extensionsUsed", doc)
        self.assertEqual([m["name"] for m in doc["materials"]], ["Brass"])
        self.assertEqual(len(doc["accessors"]), 3)
        self.assertEqual(len(doc["bufferViews"]), 3)
        self.assertEqual(doc["buffers"][0]["byteLength"], 76)

    def test_bounds_reach_through_a_mesh_parent(self):
        self.nodes["lid"]["mesh"] = 1
        self.rows["screw.b"].pop("bounds")
        self.rows["lid"].update(
            kind="part", materials=["Enamel", "Insert"], bounds=[[3, 0, 4], [4, 1, 4]]
        )
        self.pack("port", "lid", "screw.a")
        _, _, rows = self.check(["port", "lid"], {"port", "bracket", "lid", "screw.b"}, 5)
        self.assertEqual(rows["lid"]["bounds"], [[3, 0, 4], [4, 1, 4]])
        self.assertEqual(rows["port"]["bounds"], [[0, -1, 1], [4, 2, 4]])

    def test_multiple_original_scene_roots_and_an_empty_retained_mount(self):
        self.nodes["port"]["children"][1] = 5
        self.nodes["lid"]["extras"]["pcf_parent"] = "pivot"
        self.rows["lid"]["parent"] = "pivot"
        self.nodes["pivot"] = {"extras": {"pcf_id": "pivot", "pcf_parent": "port"}, "children": [2]}
        self.rows["pivot"] = dict(
            self.rows["port"],
            id="pivot",
            local=frame(),
            parent="port",
            bounds=self.rows["lid"]["bounds"],
        )
        self.nodes["spare"] = {"extras": {"pcf_id": "spare"}, "mesh": 0}
        self.rows["spare"] = dict(
            self.rows["bracket"],
            id="spare",
            parent=None,
            local=frame(),
            world=frame(),
            bounds=[[0, 0, 0], [2, 3, 0]],
        )
        self.doc["nodes"].extend([self.nodes["pivot"], self.nodes["spare"]])
        self.manifest["parts"].extend([self.rows["pivot"], self.rows["spare"]])
        self.doc["scenes"][0]["nodes"] = [6, 3]
        self.pack("lid", "port", "spare")
        doc, nodes, rows = self.check(["port", "spare"], {"port", "bracket", "spare", "pivot"}, 2)
        self.assertEqual(doc["scenes"][0]["nodes"], [3, 1])
        self.assertNotIn("bounds", rows["pivot"])
        self.assertNotIn("children", nodes["pivot"])

    def scale_lid(self, factor):
        self.nodes["lid"]["scale"] = [factor, 1, 1]
        self.rows["lid"]["local"][0] = factor
        for row in self.rows.values():
            row.pop("bounds")
            if row["id"] in ("screw.a", "screw.b", "lid"):
                row["world"][1] = factor
                row["world"][13] *= factor
        self.rows["screw.a"].pop("installed_world")

    def test_mirrored_world_matrix_and_first_class_mesh_root(self):
        self.scale_lid(-1)
        self.pack()
        _, nodes, _ = self.check(["screw.b"], {"screw.b"}, 2)
        self.assertEqual(nodes["screw.b"]["matrix"][1], -1)

    def test_promotion_that_would_require_shear_is_rejected(self):
        self.scale_lid(2)
        c = math.sqrt(0.5)
        self.nodes["screw.b"]["rotation"] = [0, 0, math.sin(math.pi / 8), math.cos(math.pi / 8)]
        self.rows["screw.b"].update(
            local=[c, c, 0, 0, -c, c, 0, 0, 0, 0, 1, 0, -1, 0, 0, 1],
            world=[-c, 2 * c, 0, 0, -c, -2 * c, 0, 0, 0, 0, 1, 0, 4, -2, 4, 1],
        )
        self.pack()
        self.rejected(["screw.b"], "shear")
        self.check(["lid", "screw.b"], {"lid", "screw.a", "screw.b"}, 4)

    def test_complete_combination_matches_join_including_source_formatting(self):
        self.pack()
        other = self.base / "joined.glb"
        join(self.kit, other)
        stats = assemble(self.kit, self.out, ["port", "lid", "screw.b"])
        self.assertEqual(
            (stats["modules"], stats["nodes"], stats["meshes"], stats["triangles"]), (3, 5, 3, 5)
        )
        self.assertEqual(self.out.read_bytes(), other.read_bytes())
        self.assertEqual(self.json.read_bytes(), other.with_suffix(".json").read_bytes())
        self.assertNotIn("pcf_placement", read_manifest(self.json))

    def test_unknown_duplicate_unsafe_and_empty_requests_are_refused_before_reading(self):
        self.pack()
        (self.cache / "port.glb").unlink()
        for roots in (
            [],
            None,
            [""],
            ["screw.a"],
            ["lid", "LID"],
            ["lid", "lid"],
            ["../port"],
            ["CON"],
        ):
            with self.subTest(roots=roots):
                self.rejected(roots)
        self.rejected(["port", "unknown"], "unknown module")
        self.rejected(["port"], "missing")

    def test_checksums_and_index_derived_paths(self):
        index = self.pack()
        for file in ("port.glb", "port.json", "kit.json"):
            path = self.cache / file
            data = path.read_bytes()
            path.write_bytes(
                data.replace(b'"units": "m"', b'"units": "cm"')
                if file == "kit.json"
                else data + b" "
            )
            with self.subTest(file=file):
                self.rejected(["port"], "checksum")
            path.write_bytes(data)
        bad = deepcopy(index)
        bad["modules"][1]["glb"] = "../source.glb"
        self.revise(bad)
        self.rejected(["port"], "member name")
        index["modules"][1]["map"]["nodes"][-1] = 10**12
        self.revise(index)
        self.rejected(["port"], "map")

    def test_shared_bytes_must_agree_even_after_rehash(self):
        index = self.pack()
        path = self.cache / "screw.b.glb"
        blob = bytearray(path.read_bytes())
        doc = read_glb(path)
        normal = doc["meshes"][0]["primitives"][0]["attributes"]["NORMAL"]
        view = doc["bufferViews"][doc["accessors"][normal]["bufferView"]]
        struct.pack_into("<3f", blob, binary_start(path) + view["byteOffset"], 0, 1, 0)
        path.write_bytes(blob)
        index["modules"][0]["glb_sha256"] = digest(path)
        self.revise(index)
        self.rejected(["screw.b", "lid"], "shared geometry")

    def test_invalid_triangle_after_rehash_rolls_back_both_files(self):
        index = self.pack()
        path = self.cache / "port.glb"
        blob = bytearray(path.read_bytes())
        blob[binary_start(path) + 36] = 9
        path.write_bytes(blob)
        index["modules"][1]["glb_sha256"] = digest(path)
        self.revise(index)
        self.rejected(["port"], "invalid triangle index")

    def test_exclusive_output_and_interrupted_write(self):
        self.pack()
        for path in (self.out, self.json):
            path.write_bytes(b"keep")
            with self.assertRaisesRegex(AuditError, "both be new"):
                assemble(self.kit, self.out, ["port"])
            self.assertEqual(path.read_bytes(), b"keep")
            path.unlink()
            self.assertFalse(self.out.exists() or self.json.exists())
        with self.assertRaises(AuditError):
            assemble(self.kit, self.base / "bad.bin", ["port"])
        with patch("pcf.compose.write_json", side_effect=OSError("write refused")):
            with self.assertRaises(OSError):
                assemble(self.kit, self.out, ["port"])
        self.assertFalse(self.out.exists() or self.json.exists())


if __name__ == "__main__":
    unittest.main()
