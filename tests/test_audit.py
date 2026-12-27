# SPDX-License-Identifier: MIT
"""Synthetic glTF fixtures. No Blender installation or external assets needed."""

import io
import json
import math
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

from pcf.audit import AuditError, audit, audit_files, main
from pcf.glb import _read_glb


def translation(x=0, y=0, z=0):
    return [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1]


def part(key, parent, local, world, bounds, kind="part"):
    return {
        "id": key,
        "parent": parent,
        "local": local,
        "world": world,
        "bounds": bounds,
        "kind": kind,
        "evidence": "example",
        "materials": [] if kind == "group" else ["Brass"],
    }


# One triangle with a non-cubic box, followed by three one-byte indices.
PAYLOAD = struct.pack("<9f3B", 0, 0, 0, 2, 0, 4, 0, 3, 0, 0, 1, 2)


def fixture():
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "buffers": [{"byteLength": len(PAYLOAD)}],
        "bufferViews": [
            {"buffer": 0, "byteLength": 36},
            {"buffer": 0, "byteOffset": 36, "byteLength": 3},
        ],
        "accessors": [
            {
                "type": "VEC3",
                "componentType": 5126,
                "bufferView": 0,
                "count": 3,
                "min": [0, 0, 0],
                "max": [2, 3, 4],
            },
            {"type": "SCALAR", "componentType": 5121, "bufferView": 1, "count": 3},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
        "materials": [{"name": "Brass"}],
        "nodes": [
            {"extras": {"pcf_id": "root"}, "children": [1, 2], "translation": [10, 1, -2]},
            {"name": "Tab", "extras": {"pcf_id": "A"}, "mesh": 0, "matrix": translation(-3)},
            {"name": "Tab", "extras": {"pcf_id": "B"}, "mesh": 0, "translation": [4, 0, 2]},
        ],
    }
    manifest = {
        "schema_version": 1,
        "units": "m",
        "basis": "glTF",
        "parts": [
            part(
                "root",
                None,
                translation(10, 1, -2),
                translation(10, 1, -2),
                [[7, 1, -2], [16, 4, 4]],
                "group",
            ),
            part("A", "root", translation(-3), translation(7, 1, -2), [[7, 1, -2], [9, 4, 2]]),
            part(
                "B", "root", translation(4, 0, 2), translation(14, 1, 0), [[14, 1, 0], [16, 4, 4]]
            ),
        ],
    }
    return doc, manifest


def chunk(tag, payload):
    padded = payload + (b" " if tag == b"JSON" else b"\x00") * (-len(payload) % 4)
    return struct.pack("<I4s", len(padded), tag) + padded


def glb(*chunks):
    data = b"".join(chunks)
    return struct.pack("<4sII", b"glTF", 2, 12 + len(data)) + data


def as_glb(doc):
    return glb(chunk(b"JSON", json.dumps(doc).encode()), chunk(b"BIN\x00", PAYLOAD))


class ContainerTests(unittest.TestCase):
    def test_skip_binary_and_unknown_chunks(self):
        doc, _ = fixture()
        js = chunk(b"JSON", json.dumps(doc).encode())
        data = glb(js, chunk(b"BIN\x00", PAYLOAD), chunk(b"TEST", b"ignored"))
        binary_start = 12 + len(js) + 8

        class GuardedStream(io.BytesIO):
            def read(self, n=-1):
                before = self.tell()
                if n < 0 or (before < binary_start + 40 and before + n > binary_start):
                    raise AssertionError("attempted to read binary payload")
                return super().read(n)

        self.assertEqual(_read_glb(GuardedStream(data)), doc)

    def test_malformed_containers(self):
        doc, _ = fixture()
        good = as_glb(doc)
        js = chunk(b"JSON", json.dumps(doc).encode())
        binary = chunk(b"BIN\x00", PAYLOAD)
        cases = [
            (b"glTF", "truncated GLB header"),
            (b"oops" + good[4:], "2.0 header"),
            (b"glTF\x01" + good[5:], "2.0 header"),
            (good[:-1], "declares"),
            (good + b"X", "declares"),
            (glb(), "missing GLB JSON"),
            (glb(binary, js), "first GLB"),
            (glb(js, js), "duplicate JSON"),
            (glb(js, binary, binary), "second GLB"),
            (glb(js), "BIN length"),
            (glb(js, chunk(b"BIN\x00", PAYLOAD + b"xx")), "BIN length"),
            (glb(js, chunk(b"BIN\x00", PAYLOAD[:-4])), "BIN length"),
            (glb(b"abc"), "chunk header"),
            (glb(struct.pack("<I4s", 3, b"JSON") + b"abc"), "length"),
            (glb(struct.pack("<I4s", 16, b"JSON") + b"{}  "), "length"),
        ]
        for data, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(AuditError, reason):
                _read_glb(io.BytesIO(data))

    def test_reject_bad_json_including_unused_fields(self):
        for raw in (
            b"\xff",
            b"[]",
            b"null",
            b"{",
            b'{"a":0,"a":1}',
            b'{"a":NaN}',
            b'{"a":Infinity}',
            b'{"a":1e309}',
            b'{"buffers":[{"uri":"test.bin"}]}',
        ):
            with self.subTest(raw=raw), self.assertRaises(AuditError):
                _read_glb(io.BytesIO(glb(chunk(b"JSON", raw))))

    def test_file_io_and_cli_status(self):
        doc, manifest = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            model, meta = Path(tmp) / "sample.glb", Path(tmp) / "parts.json"
            model.write_bytes(as_glb(doc))
            meta.write_text(json.dumps(manifest), encoding="utf-8")
            args = [str(model), str(meta)]
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(args + ["--json"]), 0)
                self.assertEqual(json.loads(out.getvalue()), audit_files(model, meta))
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(args), 0)
                self.assertIn("9 x 3 x 6 m", out.getvalue())
            full = Path(tmp) / "installed.json"
            full.write_text(json.dumps(manifest), encoding="utf-8")
            for row in manifest["parts"]:
                row.update(installed_parent=row["parent"], installed_world=row["world"])
            meta.write_text(json.dumps(manifest), encoding="utf-8")
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(args + ["--installed", str(full), "--json"]), 0)
                self.assertEqual(json.loads(out.getvalue())["installation_checked"], 3)
            meta.write_text('{"x":0,"x":1}', encoding="utf-8")
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main(args + ["--json"]), 1)
                self.assertIn("duplicate JSON key", json.loads(err.getvalue())["error"])
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main([str(model), str(meta) + ".missing"]), 2)
                self.assertIn("FAIL", err.getvalue())


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.doc, self.manifest = fixture()
        self.nodes = self.doc["nodes"]
        self.rows = self.manifest["parts"]

    def check(self):
        return audit(self.doc, self.manifest)

    def reject(self, pattern):
        with self.assertRaisesRegex(AuditError, pattern):
            self.check()

    def test_counts_bounds_and_identity(self):
        self.rows.reverse()
        self.manifest["extension"] = {"version": 1}
        self.nodes[2].pop("name")
        report = self.check()
        self.assertEqual(report["node_count"], 3)
        self.assertEqual(report["group_count"], 1)
        self.assertEqual(report["part_count"], 2)
        self.assertEqual(report["mesh_count"], 1)
        self.assertEqual(report["material_count"], 1)
        self.assertEqual(report["bounds_checked"], 3)
        self.assertEqual(report["dimensions"], [9, 3, 6])
        self.assertEqual(report["bounds"], [[7, 1, -2], [16, 4, 4]])

    def test_rotated_parent_and_negative_nonuniform_scale(self):
        half = math.sqrt(0.5)
        self.nodes[0].update(children=[1], rotation=[0, 0, half, half])
        self.nodes.pop()
        self.nodes[1].pop("matrix")
        self.nodes[1].update(translation=[-3, 0, 0], scale=[-2, 3, 1])
        self.rows.pop()
        root = [0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 10, 1, -2, 1]
        self.rows[0].update(local=root, world=root)
        self.rows[0].pop("bounds")
        self.rows[1].update(
            local=[-2, 0, 0, 0, 0, 3, 0, 0, 0, 0, 1, 0, -3, 0, 0, 1],
            world=[0, -2, 0, 0, -3, 0, 0, 0, 0, 0, 1, 0, 10, -2, -2, 1],
            bounds=[[1, -6, -2], [10, -2, 2]],
        )
        self.assertEqual(self.check()["bounds_checked"], 1)

    def test_world_box_includes_all_eight_corners(self):
        c = math.sqrt(0.5)
        m = [c, c, 0, 0, -c, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        self.nodes[:] = [{"extras": {"pcf_id": "A"}, "mesh": 0, "matrix": m}]
        self.rows[:] = [part("A", None, m, m, [[-3 * c, 0, 0], [2 * c, 5 * c, 4]])]
        self.assertAlmostEqual(self.check()["dimensions"][0], 5 * c)

    def test_descendants_under_a_mesh_are_counted_once(self):
        self.nodes[0]["children"] = [1]
        self.nodes[1]["children"] = [2]
        self.nodes[2]["translation"] = [7, 0, 2]
        self.rows[2].update(parent="A", local=translation(7, 0, 2))
        self.assertEqual(self.check()["dimensions"], [9, 3, 6])

    def test_independent_roots_and_optional_bounds(self):
        for i in (1, 2):
            self.rows[i]["parent"] = None
            self.rows[i]["world"] = self.rows[i]["local"]
            self.rows[i].pop("bounds")
        self.nodes.pop(0)
        self.rows.pop(0)
        self.doc["scenes"] = [{"nodes": [0, 1]}]
        report = self.check()
        self.assertEqual(report["bounds_checked"], 0)
        self.assertEqual(report["bounds"], [[-3, 0, 0], [6, 3, 6]])

    def test_deep_graph_avoids_recursion(self):
        depth = 1200
        self.nodes[:] = [{"extras": {"pcf_id": str(i)}, "children": [i + 1]} for i in range(depth)]
        self.rows[:] = [
            part(
                str(i),
                str(i - 1) if i else None,
                translation(),
                translation(),
                [[0, 0, 0], [2, 3, 4]],
                "group",
            )
            for i in range(depth)
        ]
        self.nodes.append({"extras": {"pcf_id": "tip"}, "mesh": 0})
        self.rows.append(
            part("tip", str(depth - 1), translation(), translation(), [[0, 0, 0], [2, 3, 4]])
        )
        self.assertEqual(self.check()["node_count"], depth + 1)

    def test_batch_copy_identity(self):
        copy = {"id": "pin.01", "world": translation(7, 1, -2)}
        self.rows[1].update(kind="batch", instances=[copy])
        report = self.check()
        self.assertEqual((report["batch_count"], report["instance_count"]), (1, 1))
        copy["id"] = "B"
        self.reject("duplicate ID")
        copy.update(id="new", world=[1])
        self.reject("16 numbers")
        self.rows[1]["kind"] = "part"
        self.reject("only a batch")

    def test_floating_point_tolerance_and_independent_matrices(self):
        self.rows[1]["world"][12] += 1e-5
        self.check()
        self.rows[1]["world"][12] += 1e-2
        self.reject(r"A\.world\[12\]")
        self.rows[1]["world"][12] = 7
        self.rows[1]["local"][12] += 1
        self.reject(r"A\.local\[12\]")

    def test_reinstall_detached_part_at_rotated_mount(self):
        full = deepcopy(self.manifest)
        frame = [0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 10, 1, -2, 1]
        full["parts"][0].update(local=frame, world=frame)
        for row, point in zip(full["parts"][1:], ([10, -2, -2], [10, 5, 0])):
            row["world"] = frame[:12] + point + [1]
        for row, original in zip(self.rows, full["parts"]):
            row.update(installed_parent=original["parent"], installed_world=original["world"])
            row.pop("bounds")
        self.nodes[0].pop("translation")
        self.rows[0].update(local=translation(), world=translation())
        for row in self.rows[1:]:
            row["world"] = row["local"]
        result = audit(self.doc, self.manifest, installed=full)
        self.assertEqual(result["installation_checked"], 3)
        # A bad export and its own matching manifest can agree with each other.
        # The original installation independently catches this shift.
        self.nodes[1]["matrix"][12] += 0.5
        self.rows[1]["local"][12] += 0.5
        self.check()
        with self.assertRaisesRegex(AuditError, "reinstalled_world"):
            audit(self.doc, self.manifest, installed=full)

    def test_reinstall_one_child_needs_external_parent_and_original_frame(self):
        full = deepcopy(self.manifest)
        self.nodes[:] = [{"mesh": 0, "extras": {"pcf_id": "A"}}]
        self.rows[:] = [part("A", None, translation(), translation(), [[0, 0, 0], [2, 3, 4]])]
        row = self.rows[0]
        with self.assertRaisesRegex(AuditError, "installed_parent"):
            audit(self.doc, self.manifest, installed=full)
        row.update(installed_parent="root", installed_world=translation(8, 1, -2))
        with self.assertRaisesRegex(AuditError, "installed_world"):
            audit(self.doc, self.manifest, installed=full)
        row["installed_world"][12] = 7
        self.assertEqual(audit(self.doc, self.manifest, installed=full)["installation_checked"], 1)
        full["parts"][1]["world"][12] = 8
        with self.assertRaisesRegex(AuditError, "installed A.world"):
            audit(self.doc, self.manifest, installed=full)

    def filtered_installation(self, depth=1):
        """Insert omitted mounts between root and A without moving A in world space."""
        full = deepcopy(self.manifest)
        installed = full["parts"]
        parent = "root"
        for i in range(depth):
            key = f"gap.{i}"
            group = part(key, parent, translation(1), translation(11 + i, 1, -2), None, "group")
            group.pop("bounds")
            group["evidence"] = "inferred"
            installed.append(group)
            parent = key
        installed[1].update(parent=parent, local=translation(-3 - depth))
        for row, original in zip(self.rows, installed):
            row.update(installed_parent=original["parent"], installed_world=original["world"])
        return full

    def test_reinstall_omitted_inferred_parent(self):
        full = self.filtered_installation()
        self.assertEqual(audit(self.doc, self.manifest, installed=full)["installation_checked"], 3)
        # The exported hierarchy is flattened, but the installation record is not.
        self.rows[1]["installed_parent"] = "root"
        with self.assertRaisesRegex(AuditError, "installed_parent"):
            audit(self.doc, self.manifest, installed=full)

    def test_reinstall_deep_filtered_chain_at_origin(self):
        full = self.filtered_installation(1200)
        full["parts"].reverse()
        self.nodes[0].pop("translation")
        self.rows[0]["local"] = translation()
        for row in self.rows:
            row["world"] = row["local"]
            row.pop("bounds")
        self.assertEqual(audit(self.doc, self.manifest, installed=full)["installation_checked"], 3)
        # Omitted mounts still have to be internally consistent in the source.
        full["parts"][0]["local"][12] += 0.1
        with self.assertRaisesRegex(AuditError, r"installed gap\.1199\.world"):
            audit(self.doc, self.manifest, installed=full)

    def test_reinstall_independent_branches_without_shared_ancestors(self):
        full = self.filtered_installation(2)
        self.doc["scenes"][0]["nodes"] = [0, 1]
        self.nodes.pop(0)
        self.rows.pop(0)
        for node, row in zip(self.nodes, self.rows):
            node.pop("translation", None)
            node["matrix"] = translation()
            row.update(parent=None, local=translation(), world=translation())
            row.pop("bounds")
        self.assertEqual(audit(self.doc, self.manifest, installed=full)["installation_checked"], 2)

    def place_a_under_b(self):
        # Reparent in both files while preserving A's world pose.
        self.nodes[0]["children"] = [2]
        self.nodes[2]["children"] = [1]
        self.nodes[1]["matrix"] = translation(-7, 0, -2)
        self.rows[1].update(parent="B", local=translation(-7, 0, -2))
        self.check()

    def test_reinstall_retained_inferred_parent_and_reject_wrong_parent(self):
        self.rows[0]["evidence"] = "inferred"
        full = self.filtered_installation(0)
        self.assertEqual(audit(self.doc, self.manifest, installed=full)["installation_checked"], 3)
        self.place_a_under_b()
        with self.assertRaisesRegex(AuditError, "should have parent 'root'"):
            audit(self.doc, self.manifest, installed=full)

    def test_reinstall_cannot_skip_nearest_retained_ancestor(self):
        full = self.filtered_installation()
        # Source hierarchy is root -> B -> gap.0 -> A. Filtering just gap.0
        # must put A under B even though root is also a retained ancestor.
        full["parts"][-1].update(parent="B", local=translation(-3, 0, -2))
        with self.assertRaisesRegex(AuditError, "should have parent 'B'"):
            audit(self.doc, self.manifest, installed=full)
        self.place_a_under_b()
        self.assertEqual(audit(self.doc, self.manifest, installed=full)["installation_checked"], 3)

    def test_filtered_parent_must_be_nearest_and_only_skip_inferred(self):
        full = self.filtered_installation(2)
        full["parts"][-2]["evidence"] = "product"
        with self.assertRaisesRegex(AuditError, "should have parent"):
            audit(self.doc, self.manifest, installed=full)
        full["parts"][-2]["evidence"] = "inferred"
        self.nodes[0]["children"] = [2]
        self.doc["scenes"][0]["nodes"] = [0, 1]
        self.nodes[1]["matrix"] = translation(7, 1, -2)
        self.rows[1].update(parent=None, local=translation(7, 1, -2))
        self.rows[0].pop("bounds")
        self.check()
        with self.assertRaisesRegex(AuditError, "should have parent 'root'"):
            audit(self.doc, self.manifest, installed=full)

    def test_installed_modules_keep_separate_roots_across_inferred_gap(self):
        full = self.filtered_installation(2)
        self.manifest["pcf_placement"] = "installed_modules"
        self.reject("should have parent None")
        self.nodes[0]["children"] = [2]
        self.doc["scenes"][0]["nodes"] = [0, 1]
        self.nodes[1]["matrix"] = translation(7, 1, -2)
        self.rows[1].update(parent=None, local=translation(7, 1, -2))
        self.rows[0].pop("bounds")
        self.assertEqual(audit(self.doc, self.manifest, installed=full)["installation_checked"], 3)
        self.rows[1]["installed_parent"] = "absent"
        self.check()
        with self.assertRaisesRegex(AuditError, "installed_parent"):
            audit(self.doc, self.manifest, installed=full)

    def test_module_mode_rejects_recentring_and_lost_markers(self):
        full = self.filtered_installation(0)
        self.manifest["pcf_placement"] = "installed_modules"
        self.rows[0].pop("installed_parent")
        self.reject("installed_parent")
        self.rows[0]["installed_parent"] = None
        self.nodes[0].pop("translation")
        self.rows[0]["local"] = translation()
        for row in self.rows:
            row["world"] = row["local"]
            row.pop("bounds")
        self.reject("installed_world")
        self.manifest["pcf_placement"] = "local_module"
        self.reject("pcf_placement")
        self.manifest.pop("pcf_placement")
        self.assertEqual(audit(self.doc, self.manifest, installed=full)["installation_checked"], 3)

    def test_module_mode_keeps_all_retained_direct_mounts(self):
        self.filtered_installation(0)
        self.manifest["pcf_placement"] = "installed_modules"
        self.check()
        self.manifest.pop("pcf_placement")
        self.place_a_under_b()
        self.manifest["pcf_placement"] = "installed_modules"
        self.reject("should have parent 'root'")

    def test_manifest_contract(self):
        for prop, invalid in (
            ("schema_version", True),
            ("schema_version", 2),
            ("units", "cm"),
            ("basis", "Blender"),
            ("parts", []),
            ("parts", [None]),
        ):
            with self.subTest(prop=prop), self.assertRaises(AuditError):
                audit(self.doc, {**self.manifest, prop: invalid})
        for prop in ("id", "kind", "local", "world", "parent", "materials", "evidence"):
            bad = deepcopy(self.manifest)
            del bad["parts"][1][prop]
            with self.subTest(prop=prop), self.assertRaises(AuditError):
                audit(self.doc, bad)
        for prop, invalid in (
            ("id", " "),
            ("id", "B"),
            ("id", "absent"),
            ("evidence", "unknown"),
            ("kind", {}),
            ("parent", "absent"),
            ("parent", "B"),
            ("materials", [""]),
            ("materials", ["Brass", "Brass"]),
            ("materials", ["Nickel"]),
            ("bounds", [[0, 0, 0], [0, 0, 0]]),
            ("bounds", [[0, 1, 0], [0, 0, 0]]),
            ("world", translation(float("nan"))),
            ("world", translation(10**400)),
            ("local", translation(True)),
            ("local", translation()[:-1] + [0]),
        ):
            bad = deepcopy(self.manifest)
            bad["parts"][1][prop] = invalid
            with self.subTest(prop=prop, invalid=invalid), self.assertRaises(AuditError):
                audit(self.doc, bad)

    def test_cycles_and_missing_identity(self):
        self.rows[0]["parent"] = "A"
        self.reject("manifest parent cycle")
        self.rows[0]["parent"] = None
        self.nodes[1]["children"] = [0]
        self.reject("GLB parent cycle")
        self.nodes[1]["children"] = [2]
        self.reject("multiple or repeated")
        self.nodes[1].pop("children")
        self.nodes[1]["extras"] = {"pcf_id": "B"}
        self.reject("duplicate GLB")
        self.nodes[1]["extras"] = {}
        self.reject("pcf_id")

    def test_node_and_scene_contract(self):
        for fields in (
            {"mesh": True},
            {"mesh": -1},
            {"mesh": 4},
            {"mesh": None},
            {"children": [False]},
            {"children": [-1]},
            {"skin": 0},
            {"extensions": {"EXT_mesh_gpu_instancing": {}}},
            {"translation": [0, 0, 0]},
            {"matrix": ["1"] * 16},
        ):
            bad = deepcopy(self.doc)
            bad["nodes"][1].update(fields)
            with self.subTest(fields=fields), self.assertRaises(AuditError):
                audit(bad, self.manifest)
        for roots in ([], [0, 0], [0, 2], [2], [0, 20]):
            with self.subTest(roots=roots), self.assertRaises(AuditError):
                audit({**self.doc, "scenes": [{"nodes": roots}]}, self.manifest)
        self.nodes[2]["rotation"] = [1, 1, 0, 0]
        self.reject("unit quaternion")
        self.nodes[2].pop("rotation")
        self.nodes[0]["mesh"] = 0
        self.reject("groups")

    def test_interleaved_buffer_and_multiple_primitive_materials(self):
        self.doc["buffers"][0]["byteLength"] = 48
        self.doc["bufferViews"][0].update(byteStride=16, byteLength=44)
        self.doc["bufferViews"][1].update(byteOffset=44)
        self.doc["materials"].append({"name": "Copper"})
        primitives = self.doc["meshes"][0]["primitives"]
        primitives.append({**primitives[0], "material": 1})
        for row in self.rows[1:]:
            row["materials"] = ["Copper", "Brass"]
        self.assertEqual(self.check()["material_count"], 2)
        self.doc["materials"][1].pop("name")
        self.reject("material.name")

    def test_invalid_mesh_metadata(self):
        for table, fields in (
            ("accessors", {"count": 0}),
            ("accessors", {"count": 4}),
            ("accessors", {"min": None}),
            ("accessors", {"type": "VEC2"}),
            ("accessors", {"max": [-1, 3, 4]}),
            ("accessors", {"componentType": 5122}),
            ("accessors", {"bufferView": -1}),
            ("bufferViews", {"byteOffset": 1}),
            ("bufferViews", {"byteLength": 50}),
            ("bufferViews", {"byteStride": 13}),
            ("bufferViews", {"buffer": False}),
            ("meshes", {"primitives": []}),
            ("meshes", {"primitives": [{"attributes": {}}]}),
        ):
            bad = deepcopy(self.doc)
            bad[table][0].update(fields)
            with self.subTest(table=table, fields=fields), self.assertRaises(AuditError):
                audit(bad, self.manifest)

    def test_schema_resolves_local_definitions(self):
        path = Path(__file__).resolve().parents[1] / "schemas" / "assembly.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(set(schema["required"]), set(self.manifest))
        defs = schema["$defs"]
        self.assertEqual(set(defs["part"]["required"]), set(self.rows[0]) - {"bounds"})
        self.assertEqual(defs["matrix"]["maxItems"], len(translation()))
        self.assertIn("example", defs["part"]["properties"]["evidence"]["enum"])


if __name__ == "__main__":
    unittest.main()
