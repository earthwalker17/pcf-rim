# SPDX-License-Identifier: MIT
"""Keep one packed UV layer through static assembly and edit checks."""

import json
import struct
import tempfile
import unittest
from pathlib import Path

from pcf.audit import audit_files
from pcf.changes import compare
from pcf.compose import assemble
from pcf.glb import AuditError, read_glb
from pcf.kit import join, split
from pcf.kit_io import binary_start, digest, fingerprint
from pcf.subset import subset

if __package__:
    from .test_kit import fixture, glb
else:
    from test_kit import fixture, glb


def mapped(meshes=(0, 1)):
    """Independent bracket and screw UVs. The two screws share one data block."""
    doc, side, data = fixture()
    for mesh in meshes:
        prim = doc["meshes"][mesh]["primitives"][0]
        prim["attributes"]["TEXCOORD_0"] = len(doc["accessors"])
        end = 0.5 if mesh else 1.0
        # Blender exports can omit the bounds on texture coordinates.
        acc = dict(type="VEC2", componentType=5126, count=3, bufferView=len(doc["bufferViews"]))
        if mesh:
            acc.update(min=[0, 0], max=[end, end])
        doc["accessors"].append(acc)
        doc["bufferViews"].append(dict(buffer=0, byteOffset=len(data), byteLength=24))
        data += struct.pack("<6f", 0, end, end, end, 0, 0)
    doc["buffers"][0]["byteLength"] = len(data)
    return doc, side, bytearray(data)


def save(path, doc, side, data):
    path.write_bytes(glb(doc, data))
    path.with_suffix(".json").write_bytes(json.dumps(side, separators=(",", ":")).encode())


def texcoords(path, uid):
    doc = read_glb(path)
    node = next(n for n in doc["nodes"] if n["extras"]["pcf_id"] == uid)
    attrs = doc["meshes"][node["mesh"]]["primitives"][0]["attributes"]
    if "TEXCOORD_0" not in attrs:
        return None
    acc = doc["accessors"][attrs["TEXCOORD_0"]]
    view = doc["bufferViews"][acc["bufferView"]]
    with path.open("rb") as stream:
        stream.seek(binary_start(path) + view.get("byteOffset", 0))
        return stream.read(view["byteLength"])


class UVKit(unittest.TestCase):
    roots = ["screw.b", "port", "lid"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.source = folder / "original.glb"
        self.side = self.source.with_suffix(".json")
        self.kit = folder / "kit"
        self.index = self.kit / "kit.json"
        self.result = folder / "result.glb"
        save(self.source, *mapped())

    def pack(self):
        return split(self.source, self.side, self.kit, self.roots)

    def test_installed_local_and_full_round_trip(self):
        self.pack()
        self.assertEqual(
            texcoords(self.kit / "screw.b.glb", "screw.b"),
            texcoords(self.source, "screw.b"),
        )
        check = compare(self.source, self.kit / "screw.b.glb", root="screw.b", expect=[])
        self.assertTrue(check["matches"])
        report = join(self.index, self.result)
        self.assertTrue(report["glb_byte_identical"] and report["manifest_byte_identical"])
        assembled = self.result.with_name("complete.glb")
        assemble(self.index, assembled, list(reversed(self.roots)))
        for dest in (self.result, assembled):
            self.assertEqual(dest.read_bytes(), self.source.read_bytes())
            self.assertEqual(dest.with_suffix(".json").read_bytes(), self.side.read_bytes())
            self.assertTrue(compare(self.source, dest, expect=[])["matches"])

    def test_partial_assembly_with_shared_coordinates(self):
        self.pack()
        roots = ["lid", "screw.b"]
        assemble(self.index, self.result, roots)
        report = audit_files(
            self.result, self.result.with_suffix(".json"), installed_path=self.side
        )
        self.assertEqual((report["mesh_count"], report["part_count"]), (1, 2))
        check = compare(self.source, self.result, kit=self.index, roots=roots, expect=[])
        self.assertTrue(check["matches"])
        self.assertEqual(texcoords(self.result, "screw.a"), texcoords(self.source, "screw.b"))
        self.assertEqual(len(read_glb(self.result)["accessors"]), 4)

    def test_subset_drops_only_unreferenced_uv_data(self):
        subset(self.source, self.side, self.result, drop=["lid"])
        self.assertEqual(texcoords(self.source, "bracket"), texcoords(self.result, "bracket"))
        self.assertEqual(len(read_glb(self.result)["accessors"]), 4)
        # UV is optional on each primitive. Generic tools also allow tiling
        # outside the unit square, independently of single-tile paint checks.
        doc, side, data = mapped([0])
        struct.pack_into("<f", data, len(data) - 24, -1.5)
        save(self.source, doc, side, data)
        self.pack()
        join(self.index, self.result.with_name("mixed.glb"))
        cropped = self.result.with_name("screws.glb")
        subset(self.source, self.side, cropped, drop=["bracket"])
        self.assertIsNone(texcoords(cropped, "screw.a"))
        self.assertEqual(len(read_glb(cropped)["accessors"]), 3)

    def test_uv_change_loss_and_addition_are_reported_per_owner(self):
        doc, side, data = mapped()
        struct.pack_into("<f", data, len(data) - 24, 0.125)
        save(self.result, doc, side, data)
        edited = compare(self.source, self.result)
        save(self.result, *mapped([0]))
        removed = compare(self.source, self.result)
        added = compare(self.result, self.source)
        for report in (edited, removed, added):
            self.assertEqual(report["unchanged"], 1)
            self.assertEqual(set(report["changed"]), {"screw.a", "screw.b"})
            for row in report["changed"].values():
                self.assertEqual(
                    row, dict(arrays=["texcoords"], triangles_before=1, triangles_after=1)
                )
        save(self.result, *mapped([1]))
        self.assertTrue(compare(self.source, self.result, expect="bracket")["matches"])

    def test_uv_edits_do_not_hide_index_or_normal_edits(self):
        doc, side, data = mapped([0])
        data[36:39] = bytes([0, 2, 1])
        struct.pack_into("<f", data, 48, -1)
        save(self.result, doc, side, data)
        changed = compare(self.source, self.result)["changed"]
        self.assertEqual(changed["bracket"]["arrays"], ["normals", "indices"])
        self.assertEqual(changed["screw.a"]["arrays"], ["normals", "indices", "texcoords"])

    def test_uv_slot_is_tracked_per_primitive(self):
        doc, side, data = mapped()
        primitives = doc["meshes"][0]["primitives"]
        plain = {"attributes": {"POSITION": 0, "NORMAL": 2}, "material": 1}
        primitives.append(plain)
        save(self.source, doc, side, data)
        self.pack()
        join(self.index, self.result)
        self.assertEqual(self.source.read_bytes(), self.result.read_bytes())
        # Move the same UV accessor between primitives of the same mesh.
        plain["attributes"]["TEXCOORD_0"] = primitives[0]["attributes"].pop("TEXCOORD_0")
        moved = self.source.with_name("moved.glb")
        save(moved, doc, side, data)
        changes = compare(self.source, moved, expect="bracket")
        self.assertTrue(changes["matches"])
        self.assertEqual(changes["changed"]["bracket"]["arrays"], ["texcoords"])

    def test_invalid_layouts_and_texture_references(self):
        for case in (
            "type",
            "component",
            "normalised",
            "count",
            "stride",
            "sparse",
            "additional",
            "texture",
            "extension",
            "index",
        ):
            with self.subTest(case=case):
                doc, side, data = mapped()
                acc = doc["accessors"][-1]
                attrs = doc["meshes"][1]["primitives"][0]["attributes"]
                if case == "type":
                    acc["type"] = "VEC3"
                elif case == "component":
                    acc["componentType"] = 5123
                elif case == "normalised":
                    acc["normalized"] = True
                elif case == "count":
                    acc["count"] = 2
                elif case == "stride":
                    doc["bufferViews"][-1]["byteStride"] = 6
                elif case == "sparse":
                    acc["sparse"] = {}
                elif case == "additional":
                    attrs["TEXCOORD_1"] = attrs["TEXCOORD_0"]
                elif case == "texture":
                    doc["materials"][0]["normalTexture"] = {"index": 0}
                elif case == "extension":
                    acc["extensions"] = {"CUSTOM_encoded": {}}
                else:
                    attrs["TEXCOORD_0"] = len(doc["accessors"])
                save(self.source, doc, side, data)
                if case == "additional":
                    # The general metadata audit is not the packed kit profile.
                    audit_files(self.source, self.side)
                with self.assertRaises(AuditError):
                    self.pack()
                self.assertFalse(self.kit.exists())

    def test_binary_checks_are_not_limited_to_selected_parts(self):
        for problem in ("nan", "infinity", "min", "max", "without bounds"):
            with self.subTest(problem=problem):
                doc, side, data = mapped()
                if problem in ("min", "max"):
                    doc["accessors"][-1][problem] = [0.25, 0.5]
                elif problem == "without bounds":
                    struct.pack_into("<f", data, len(data) - 48, float("-inf"))
                else:
                    struct.pack_into("<f", data, len(data) - 4, float(problem))
                save(self.source, doc, side, data)
                with self.assertRaisesRegex(AuditError, "accessor"):
                    self.pack()
                with self.assertRaisesRegex(AuditError, "accessor"):
                    subset(self.source, self.side, self.result, drop=["lid"])
                with self.assertRaisesRegex(AuditError, "accessor"):
                    compare(self.source, self.source)
                self.assertFalse(self.result.exists() or self.kit.exists())

    def test_rehashed_member_cannot_smuggle_nonfinite_uvs(self):
        index = self.pack()
        member = self.kit / "screw.b.glb"
        content = bytearray(member.read_bytes())
        struct.pack_into("<f", content, len(content) - 4, float("nan"))
        member.write_bytes(content)
        index["modules"][0]["glb_sha256"] = digest(member)
        del index["integrity_sha256"]
        index["integrity_sha256"] = fingerprint(index)
        self.index.write_text(json.dumps(index), encoding="utf-8")
        with self.assertRaisesRegex(AuditError, "nonfinite"):
            join(self.index, self.result)
        with self.assertRaisesRegex(AuditError, "nonfinite"):
            assemble(self.index, self.result, ["screw.b"])
        self.assertFalse(self.result.exists() or self.result.with_suffix(".json").exists())


if __name__ == "__main__":
    unittest.main()
