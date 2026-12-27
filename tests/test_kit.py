# SPDX-License-Identifier: MIT
"""Reference-free round trips for the static assembly kit."""

import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pcf.audit import audit_files
from pcf.glb import AuditError, read_glb, read_manifest
from pcf.kit import join, split
from pcf.kit_io import digest, fingerprint
from tools.kit import main


def frame(x=0, y=0, z=0, rotated=False):
    xy = [0, 1, 0, 0, -1, 0, 0, 0] if rotated else [1, 0, 0, 0, 0, 1, 0, 0]
    return xy + [0, 0, 1, 0, x, y, z, 1]


def fixture():
    # Parent indices are deliberately non-monotonic. Both fasteners use one mesh.
    mounts = {
        "screw.a": ("lid", [1, 0, 0], [4, 1, 4], [[3, 1, 4], [4, 2, 4]], 1),
        "bracket": ("port", [0, 1, 0], [3, 0, 1], [[0, 0, 1], [3, 2, 1]], 0),
        "lid": ("port", [0, 0, 3], [4, 0, 4], [[3, -1, 4], [4, 2, 4]], None),
        "port": (None, [4, 0, 1], [4, 0, 1], [[0, -1, 1], [4, 2, 4]], None),
        "screw.b": ("lid", [-1, 0, 0], [4, -1, 4], [[3, -1, 4], [4, 0, 4]], 1),
    }
    nodes, parts = [], []
    for key, (parent, local, world, bounds, mesh) in mounts.items():
        node = {"extras": {"pcf_id": key, "pcf_parent": parent or ""}, "name": "Repeated label"}
        if key == "port":
            node.update(matrix=frame(*local, rotated=True), children=[1, 2])
        else:
            node["translation"] = local
        if key == "lid":
            node["children"] = [4, 0]
        if mesh is not None:
            node["mesh"] = mesh
        nodes.append(node)
        parts.append(
            {
                "id": key,
                "kind": "group" if mesh is None else "part",
                "parent": parent,
                "world": frame(*world, rotated=True),
                "local": frame(*local, rotated=key == "port"),
                "bounds": bounds,
                "evidence": "example",
                "materials": [] if mesh is None else [["Brass"], ["Enamel"]][mesh],
            }
        )
    parts[0]["contact_points"] = [[4, 1, 4]]
    parts[0]["installed_parent"] = "lid"
    parts[0]["installed_world"] = [float(n) for n in parts[0]["world"]]
    manifest = {"schema_version": 1, "units": "m", "basis": "glTF", "parts": parts[::-1]}
    payload = (
        struct.pack("<9f", 0, 0, 0, 2, 0, 0, 0, 3, 0)
        + bytes([0, 1, 2, 0])  # Three unsigned bytes, one alignment byte.
        + struct.pack("<9f", *([0, 0, 1] * 3))
        + struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    )
    vec = {"count": 3, "componentType": 5126, "type": "VEC3"}
    emission = "KHR_materials_emissive_strength"
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"name": "Cover", "nodes": [3]}],
        "extensionsUsed": [emission],
        "nodes": nodes,
        "materials": [
            {
                "name": "Enamel",
                "emissiveFactor": [0.2, 0.1, 0.0],
                "extensions": {emission: {"emissiveStrength": 2}},
            },
            {"name": "Brass"},
        ],
        "meshes": [
            {
                "primitives": [
                    {"attributes": {"POSITION": i, "NORMAL": 2}, "indices": 1, "material": m}
                ]
            }
            for i, m in [(0, 1), (3, 0)]
        ],
        "accessors": [
            dict(vec, bufferView=0, min=[0, 0, 0], max=[2, 3, 0]),
            {"bufferView": 1, "count": 3, "type": "SCALAR", "componentType": 5121},
            dict(vec, bufferView=2),
            dict(vec, bufferView=3, min=[0, 0, 0], max=[1, 1, 0]),
        ],
        "bufferViews": [
            {"buffer": 0, "byteLength": 36},
            {"buffer": 0, "byteOffset": 36, "byteLength": 3},
            {"buffer": 0, "byteOffset": 40, "byteLength": 36},
            {"buffer": 0, "byteOffset": 76, "byteLength": 36},
        ],
        "buffers": [{"byteLength": len(payload)}],
    }
    return doc, manifest, payload


def glb(doc, payload):
    text = json.dumps(doc, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    header = struct.pack("<4sIII4s", b"glTF", 2, 28 + len(text) + len(payload), len(text), b"JSON")
    return header + text + struct.pack("<I4s", len(payload), b"BIN\0") + payload


class KitTests(unittest.TestCase):
    roots = ["screw.b", "port", "lid"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.src = self.folder / "source.glb"
        self.side = self.src.with_suffix(".json")
        self.dest = self.folder / "modules"
        self.index = self.dest / "kit.json"
        self.output = self.folder / "result.glb"
        self.out_side = self.output.with_suffix(".json")
        self.doc, self.manifest, self.payload = fixture()
        self.write_pair()

    def write_pair(self):
        self.src.write_bytes(glb(self.doc, self.payload))
        self.side.write_bytes(
            (json.dumps(self.manifest, indent=2).replace("\n", "\r\n") + "\r\n").encode()
        )

    def pack(self):
        return split(self.src, self.side, self.dest, self.roots)

    def rewrite_index(self, data):
        data.pop("integrity_sha256", None)
        data["integrity_sha256"] = fingerprint(data)
        self.index.write_text(json.dumps(data), encoding="utf-8")

    def test_disjoint_membership_origin_bounds_and_reinstall(self):
        index = self.pack()
        self.assertEqual([r["root"] for r in index["modules"]], self.roots)
        self.assertEqual([r["index"] for r in index["modules"]], [1, 2, 3])
        self.assertEqual(len(list(self.dest.iterdir())), 7)
        self.assertNotIn(str(self.folder), self.index.read_text(encoding="utf-8"))
        seen = set()
        for module in index["modules"]:
            path = self.dest / module["glb"]
            side = self.dest / module["manifest"]
            report = audit_files(path, side, installed_path=self.side)
            self.assertEqual(report["installation_checked"], module["node_count"])
            self.assertEqual(report["mesh_count"], 1)
            doc = read_glb(path)
            self.assertEqual(len(doc["materials"]), 1)
            self.assertEqual(len(doc["accessors"]), 3)
            self.assertEqual(len(doc["bufferViews"]), 3)
            self.assertEqual("extensionsUsed" in doc, module["root"] != "port")
            rows = {r["id"]: r for r in read_manifest(side)["parts"]}
            root = rows[module["root"]]
            self.assertEqual(root["world"], frame())
            self.assertEqual(root["local"], frame())
            self.assertIsNone(root["parent"])
            self.assertTrue(seen.isdisjoint(rows))
            seen.update(rows)
            if module["root"] == "lid":
                self.assertEqual(set(rows), {"lid", "screw.a"})
                self.assertEqual(rows["screw.a"]["contact_points"], [[1, 0, 0]])
                self.assertEqual(root["bounds"], [[1, 0, 0], [2, 1, 0]])
                self.assertEqual(root["installed_parent"], "port")
            if module["root"] == "screw.b":
                self.assertEqual(doc["nodes"][0]["extras"]["pcf_parent"], "lid")
        self.assertEqual(seen, {r["id"] for r in self.manifest["parts"]})

    def test_join_without_original_rebuilds_exact_files_and_shared_mesh(self):
        self.pack()
        expected = self.src.read_bytes(), self.side.read_bytes()
        self.src.unlink()
        self.side.unlink()
        report = join(self.index, self.output)
        self.assertTrue(report["glb_byte_identical"] and report["manifest_byte_identical"])
        self.assertEqual((self.output.read_bytes(), self.out_side.read_bytes()), expected)
        self.assertEqual(report["mesh_count"], 2)
        self.assertEqual(report["part_count"], 3)

    def test_local_members_drop_installation_mode_but_join_recovers_it(self):
        self.manifest["pcf_placement"] = "installed_modules"
        for row in self.manifest["parts"]:
            row.update(installed_parent=row["parent"], installed_world=row["world"])
        self.write_pair()
        self.pack()
        self.assertNotIn("pcf_placement", read_manifest(self.dest / "lid.json"))
        self.assertTrue(join(self.index, self.output)["manifest_byte_identical"])

    def test_rotation_and_no_root_transform_on_single_module(self):
        split(self.src, self.side, self.dest, ["port"])
        doc = read_glb(self.dest / "port.glb")
        self.assertNotIn("matrix", doc["nodes"][3])
        rows = read_manifest(self.dest / "port.json")["parts"]
        self.assertEqual(rows[-1]["contact_points"], [[1, 0, 3]])
        self.assertTrue(join(self.index, self.output)["glb_byte_identical"])

    def test_empty_partitions_missing_ancestors_and_unsafe_names(self):
        for roots in (
            [],
            ["port", "unknown"],
            ["lid"],
            ["port", "bracket", "lid"],
            ["port", "port"],
            ["port", "PORT"],
            ["port", "kit"],
            ["../x"],
            ["A."],
            ["A:B"],
            ["A/B"],
            ["CON"],
            ["lpt2.txt"],
        ):
            with self.subTest(roots=roots), self.assertRaises(AuditError):
                split(self.src, self.side, self.dest, roots)
            self.assertFalse(self.dest.exists())

    def test_no_overwrite_of_either_file_or_kit(self):
        self.pack()
        original = self.index.read_bytes()
        with self.assertRaises(AuditError):
            self.pack()
        self.assertEqual(original, self.index.read_bytes())
        for path in (self.output, self.out_side):
            path.write_bytes(b"keep")
            with self.assertRaises(AuditError):
                join(self.index, self.output)
            self.assertEqual(path.read_bytes(), b"keep")
            path.unlink()
            self.assertFalse(self.output.exists() or self.out_side.exists())

    def test_bad_checksum_missing_member_and_rewritten_path(self):
        data = self.pack()
        for filename in ("lid.glb", "port.json", "kit.json"):
            path = self.dest / filename
            saved = path.read_bytes()
            path.write_bytes(saved + b" ")
            if filename == "kit.json":
                path.write_bytes(saved.replace(b'"units": "m"', b'"units": "cm"'))
            with self.assertRaisesRegex(AuditError, "checksum"):
                join(self.index, self.output)
            path.write_bytes(saved)
        data["modules"][0]["glb"] = "../source.glb"
        self.rewrite_index(data)
        with self.assertRaisesRegex(AuditError, "member name"):
            join(self.index, self.output)
        data["modules"][0]["glb"] = "screw.b.glb"
        self.rewrite_index(data)
        (self.dest / "lid.glb").unlink()
        with self.assertRaisesRegex(AuditError, "missing"):
            join(self.index, self.output)
        self.assertFalse(self.output.exists() or self.out_side.exists())

    def test_geometry_digest_rejects_modified_vertex_after_member_rehash(self):
        data = self.pack()
        path = self.dest / "port.glb"
        content = bytearray(path.read_bytes())
        content[28 + struct.unpack_from("<I", content, 12)[0]] ^= 1
        path.write_bytes(content)
        data["modules"][1]["glb_sha256"] = digest(path)
        self.rewrite_index(data)
        with self.assertRaisesRegex(AuditError, "geometry"):
            join(self.index, self.output)
        self.assertFalse(self.output.exists() or self.out_side.exists())

    def test_bad_reconstruction_map(self):
        index = self.pack()
        index["modules"][0]["map"]["nodes"] = [10**12]
        self.rewrite_index(index)
        with self.assertRaisesRegex(AuditError, "incomplete"):
            join(self.index, self.output)
        self.assertFalse(self.output.exists())

    def test_unsupported_payloads_and_stale_saved_parent(self):
        for problem in ("compressed", "textured", "padding", "parent"):
            self.doc, self.manifest, self.payload = fixture()
            if problem == "compressed":
                self.doc["extensionsUsed"].append("EXT_meshopt_compression")
            if problem == "textured":
                self.doc["images"] = [{"uri": "outside.png"}]
            if problem == "padding":
                self.payload = self.payload[:39] + b"x" + self.payload[40:]
            if problem == "parent":
                self.doc["nodes"][0]["extras"]["pcf_parent"] = "elsewhere"
            self.write_pair()
            with self.subTest(problem=problem), self.assertRaises(AuditError):
                self.pack()
            self.assertFalse(self.dest.exists())

    def test_interrupted_split_rolls_back_new_files(self):
        with patch("pcf.kit.write_json", side_effect=OSError("write refused")):
            with self.assertRaises(OSError):
                self.pack()
        self.assertFalse(self.dest.exists())
        self.assertTrue(self.src.exists() and self.side.exists())

    def test_cli(self):
        pack = ["split", str(self.src), str(self.side), str(self.dest), "--roots", *self.roots]
        rebuild = ["join", str(self.index), str(self.output)]
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(main(pack), 0)
            self.assertEqual(main(rebuild), 0)
            self.assertEqual(main(rebuild), 1)
        self.assertEqual(json.loads(stdout.getvalue().splitlines()[0])["modules"], 3)
        self.assertIn("must both be new", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
