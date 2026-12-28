# SPDX-License-Identifier: MIT
"""Two linked plates and one independent tab, checked without Blender."""

import hashlib
import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

import numpy as np

from pcf.paint_check import compare, layout_digest, main, verify_native


class LayoutDigest(unittest.TestCase):
    def test_joint_corner_order(self):
        a = np.array(
            [[[0, 0, 0], [1, 0, 0], [1, 1, 0]], [[0, 0, 0], [1, 1, 0], [0, 1, 0]]], dtype="f"
        )
        u = a[:, :, :2].copy()
        origin = layout_digest(a, u)
        old = a.copy()
        old[1, 0, 0] = -0.0
        self.assertEqual(origin, layout_digest(old, u))
        self.assertEqual(
            origin, layout_digest(np.roll(a[::-1], 1, axis=1), np.roll(u[::-1], 1, axis=1))
        )
        self.assertNotEqual(origin, layout_digest(a[:, ::-1], u[:, ::-1]))
        self.assertNotEqual(origin, layout_digest(a, np.roll(u, 1, axis=1)))
        self.assertNotEqual(origin, layout_digest(a, u[::-1]))
        u[0, 1, 1] += 2**-24
        self.assertNotEqual(origin, layout_digest(a, u))

    def test_invalid_corner_data(self):
        for a, u in [
            (np.zeros((1, 3, 3)), np.zeros((2, 3, 2))),
            (np.zeros((1, 3, 3)), np.full((1, 3, 2), np.nan)),
            (np.zeros((0, 3, 3)), np.zeros((0, 3, 2))),
        ]:
            with self.assertRaises(ValueError):
                layout_digest(a, u)


def frame(x):
    return [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, 0, 0, 1]


def fixture(paint):
    """Independent table order and index widths, same oriented triangles."""
    data = bytearray()
    arrays, views, offsets = [], [], {}

    def array(label, key, values):
        indices = key == "indices"
        dtype, component = ("<u4", 5125) if paint else ("<u1", 5121)
        block = np.asarray(values, dtype=dtype if indices else "<f4")
        acc = {
            "bufferView": len(views),
            "count": len(block),
            "type": "SCALAR" if indices else f"VEC{block.shape[1]}",
            "componentType": component if indices else 5126,
        }
        if key == "POSITION":
            acc.update(min=block.min(axis=0).tolist(), max=block.max(axis=0).tolist())
        data.extend(b"\0" * (-len(data) % 4))
        offsets[label, key] = len(data)
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": block.nbytes})
        data.extend(block.tobytes())
        arrays.append(acc)
        return len(arrays) - 1

    def primitive(label, material, points, faces, uv):
        norm = [-0.0 if paint else 0.0, 0, 1]
        attrs = {
            "POSITION": array(label, "POSITION", points),
            "NORMAL": array(label, "NORMAL", [norm] * len(points)),
        }
        if paint:
            attrs["TEXCOORD_0"] = array(label, "TEXCOORD_0", [[x, 1 - y] for x, y in uv])
        prim = {"attributes": attrs, "material": 1 - material if paint else material}
        if faces is not None:
            prim["indices"] = array(label, "indices", faces)
        return prim

    square = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]
    if paint:
        # Duplicate the two vertices on the diagonal. Rotate and exchange
        # the faces so raw index and corner buffers cannot match.
        square = [square[i] for i in (0, 1, 2, 0, 2, 3)]
        square[0][2] = -0.0
    face = primitive(
        "face",
        0,
        square,
        [4, 5, 3, 1, 2, 0] if paint else [0, 1, 2, 0, 2, 3],
        [(0, 0), (0.25, 0), (0.25, 0.25), (0.5, 0), (0.75, 0.25), (0.5, 0.25)],
    )
    tab = primitive(
        "tab",
        1,
        [[0, 0, 1], [1, 0, 1], [1, 1, 1]],
        None,
        [(0, 0.5), (0.25, 0.5), (0.25, 0.75)],
    )
    # Reusing the tab's UV coordinates on *another* mesh is legitimate.
    meshes = [{"primitives": [tab, face] if paint else [face, tab]}, {"primitives": [tab]}]
    materials = [{"name": "Paint"}, {"name": "Alloy"}]
    if paint:
        meshes.reverse()
        materials.reverse()
    rows, nodes = [], []
    for k, uid in enumerate(("mount", "plate.a", "plate.b", "tab")):
        parent = "mount" if k else None
        x = 2 * k
        extras = {"pcf_id": uid, "pcf_parent": parent or "", "pcf_mount": frame(x)}
        node = {"extras": extras, "translation": [x, 0, 0]}
        finishes = []
        if k:
            node["mesh"] = int((k == 3) != paint)
            finishes = ["Alloy"] if k == 3 else ["Paint", "Alloy"]
        else:
            node["children"] = [1, 2, 3]
        nodes.append(node)
        rows.append(
            {
                "id": uid,
                "kind": "part" if k else "group",
                "parent": parent,
                "world": frame(x),
                "local": frame(x),
                "installed_world": frame(x),
                "installed_parent": parent,
                "materials": finishes[::-1] if paint else finishes,
                "evidence": "example",
            }
        )
    data.extend(b"\0" * (-len(data) % 4))
    doc = {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "accessors": arrays,
        "bufferViews": views,
        "buffers": [{"byteLength": len(data)}],
    }
    side = {
        "schema_version": 1,
        "basis": "glTF",
        "units": "m",
        "parts": rows[::-1] if paint else rows,
    }
    return doc, side, data, offsets


def save(path, doc, side, binary):
    text = json.dumps(doc).encode("utf-8")
    text += b" " * (-len(text) % 4)
    header = struct.pack("<4sIII4s", b"glTF", 2, 28 + len(text) + len(binary), len(text), b"JSON")
    path.write_bytes(header + text + struct.pack("<I4s", len(binary), b"BIN\0") + binary)
    path.with_suffix(".json").write_text(json.dumps(side), encoding="utf-8")


class PaintChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "source.glb"
        self.paint = self.source.with_name("paint.glb")
        save(self.source, *fixture(False)[:3])
        save(self.paint, *fixture(True)[:3])

    def test_native_checks_the_full_corner_correspondence(self):
        report = compare(self.source, self.paint)
        blend = self.paint.with_suffix(".blend")
        blend.write_bytes(b"project")
        record = self.paint.with_name("native.json")
        native = dict(
            format="pcf.paint",
            schema_version=1,
            passed=True,
            layer="PCF Paint",
            requested_ids=[],
            blend_sha256=hashlib.sha256(blend.read_bytes()).hexdigest(),
            glb_sha256=report["painted_sha256"],
            manifest_sha256=report["painted_manifest_sha256"],
            triangles=7,
            unique_triangles=4,
            mesh_objects=3,
            distinct_meshes=2,
            meshes=deepcopy(report["meshes"])[::-1],
        )
        record.write_text(json.dumps(native))
        self.assertEqual(verify_native(record, report, blend)["meshes"], 2)
        out = record.with_name("proof.json")
        self.assertEqual(
            main(
                [
                    str(self.source),
                    str(self.paint),
                    "--native",
                    str(record),
                    "--blend",
                    str(blend),
                    "--out",
                    str(out),
                ]
            ),
            0,
        )
        self.assertEqual(json.loads(out.read_bytes())["native"]["meshes"], 2)
        blend.write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "different Blender"):
            verify_native(record, report, blend)
        native["meshes"][0]["layout_sha256"] = "f" * 64
        record.write_text(json.dumps(native))
        with self.assertRaisesRegex(ValueError, "different UV0"):
            verify_native(record, report)
        record.write_text("[]")
        with self.assertRaises(ValueError):
            verify_native(record, report)

    def test_per_mesh_domains_reordered_faces_seams_and_signed_zero(self):
        inputs = [
            self.source,
            self.paint,
            self.source.with_suffix(".json"),
            self.paint.with_suffix(".json"),
        ]
        original = [file.read_bytes() for file in inputs]
        report = compare(str(self.source), self.paint)
        self.assertEqual(original, [file.read_bytes() for file in inputs])
        self.assertNotIn(self.source.name, json.dumps(report, allow_nan=False))
        self.assertEqual(report["source_sha256"], hashlib.sha256(original[0]).hexdigest())
        self.assertEqual(report["painted_sha256"], hashlib.sha256(original[1]).hexdigest())
        self.assertEqual(report["distinct_meshes"], 2)
        self.assertEqual(report["mesh_objects"], 3)
        self.assertEqual(report["triangles"], 7)
        self.assertEqual(report["distinct_triangles"], 4)
        self.assertEqual(report["source_vertices"], 10)
        self.assertEqual(report["painted_vertices"], 12)
        self.assertEqual(report["coverage_min"], 1 / 32)
        self.assertEqual(report["coverage_max"], 3 / 32)
        self.assertEqual(report["coverage_mean"], 2 / 32)
        self.assertEqual(report["minimum_area"], 1 / 32)
        self.assertEqual(report["meshes"][0]["ids"], ["plate.a", "plate.b"])

    def test_interleaved_uv_with_accessor_offset(self):
        doc, side, binary, at = fixture(True)
        attrs = doc["meshes"][1]["primitives"][1]["attributes"]
        acc = doc["accessors"][attrs["TEXCOORD_0"]]
        view = doc["bufferViews"][acc["bufferView"]]
        start = at["face", "TEXCOORD_0"]
        count = acc["count"]
        end = start + 8 * count
        binary[start:end] = b"".join(b"\0" * 4 + binary[i : i + 8] for i in range(start, end, 8))
        for other in doc["bufferViews"]:
            if other["byteOffset"] >= end:
                other["byteOffset"] += 4 * count
        doc["buffers"][0]["byteLength"] = len(binary)
        acc["byteOffset"] = 4
        view.update(byteStride=12, byteLength=12 * count)
        save(self.paint, doc, side, binary)
        self.assertEqual(compare(self.source, self.paint)["coverage_max"], 3 / 32)

    def test_cross_material_overlap_and_flipped_uv_fail(self):
        for reason, uv in (
            ("overlap", [0, 1, 0.25, 1, 0.25, 0.75]),
            ("reversed", [0, 0.5, 0.25, 0.25, 0.25, 0.5]),
            ("outside", [-0.125, 0.5, 0.25, 0.5, 0.25, 0.25]),
            ("tiny negative V", [0, 0.5, 0.25, 0.5, 0.25, -1e-20]),
        ):
            with self.subTest(reason=reason):
                doc, side, binary, at = fixture(True)
                struct.pack_into("<6f", binary, at["tab", "TEXCOORD_0"], *uv)
                save(self.paint, doc, side, binary)
                with self.assertRaisesRegex(ValueError, "plate.a.*UV"):
                    compare(self.source, self.paint)

    def test_one_corner_and_index_corruption_identifies_part(self):
        for key, offset, fmt, value in (
            ("POSITION", 9, "<f", [1e-8]),
            ("NORMAL", 3, "<3f", [0, 1, 0]),
            ("NORMAL", 5, "<f", [float("nan")]),
            ("indices", 0, "<3I", [4, 3, 5]),
            ("indices", 0, "<3I", [1, 2, 0]),
            ("indices", 3, "<I", [6]),
        ):
            with self.subTest(key=key, value=value):
                doc, side, binary, at = fixture(True)
                struct.pack_into(fmt, binary, at["face", key] + 4 * offset, *value)
                save(self.paint, doc, side, binary)
                with self.assertRaisesRegex(ValueError, "plate.a"):
                    compare(self.source, self.paint)

    def test_instance_split_or_changed_placement_and_material(self):
        for problem in ("split", "transform", "parent", "material", "swap", "source", "axis"):
            with self.subTest(problem=problem):
                doc, side, binary, _ = fixture(True)
                node = doc["nodes"][1]
                row = next(p for p in side["parts"] if p["id"] == "plate.a")
                if problem == "split":
                    doc["meshes"].append(deepcopy(doc["meshes"][1]))
                    node["mesh"] = 2
                elif problem == "transform":
                    node["translation"][0] = 7
                    node["extras"]["pcf_mount"] = frame(7)
                    row.update(local=frame(7), world=frame(7), installed_world=frame(7))
                elif problem == "parent":
                    row["installed_parent"] = "plate.b"
                elif problem == "material":
                    doc["materials"][1]["doubleSided"] = True
                elif problem == "swap":
                    p, q = doc["meshes"][1]["primitives"]
                    doc["meshes"][1]["primitives"] = [dict(p, material=1), dict(q, material=0)]
                elif problem == "source":
                    row["source"] = "new"
                else:
                    node["extras"]["pcf_axis"] = [0, 1, 0]
                save(self.paint, doc, side, binary)
                with self.assertRaisesRegex(ValueError, "plate.a"):
                    compare(self.source, self.paint)

    def test_independent_copies_must_stay_independent(self):
        doc, side, binary, _ = fixture(False)
        doc["meshes"].append(deepcopy(doc["meshes"][0]))
        doc["nodes"][2]["mesh"] = 2
        save(self.source, doc, side, binary)
        with self.assertRaisesRegex(ValueError, "sharing.*plate.a.*plate.b"):
            compare(self.source, self.paint)

    def test_origin_export_keeps_mounts_and_converts_contact_axes(self):
        for stale in (False, True):
            for paint, path in ((False, self.source), (True, self.paint)):
                doc, side, binary, _ = fixture(paint)
                rows = {p["id"]: p for p in side["parts"]}
                # The local assembly is centred at zero. Its original
                # installation was 12 m further along X.
                for row in rows.values():
                    row["installed_world"][12] += 12
                doc["nodes"][0]["extras"]["pcf_mount"] = frame(12)
                extras = doc["nodes"][1]["extras"]
                extras.update(pcf_contacts=[0, 1, 0], pcf_axis=[0, 0, 1])
                rows["plate.a"].update(axis=[0, 1, 0], contact_points=[[14 if stale else 2, 0, -1]])
                save(path, doc, side, binary)
            if stale:
                # Both files contain the same error. Comparing the manifests
                # to each other alone would miss it.
                with self.assertRaisesRegex(ValueError, "plate.a.*pcf_contacts"):
                    compare(self.source, self.paint)
            else:
                self.assertEqual(compare(self.source, self.paint)["nodes"], 4)

    def test_invalid_profile_or_uv_layout(self):
        for problem in ("missing", "second", "short", "sparse", "index", "bounds", "image"):
            with self.subTest(problem=problem):
                doc, side, binary, _ = fixture(True)
                prim = doc["meshes"][1]["primitives"][1]
                attrs = prim["attributes"]
                uv = doc["accessors"][attrs["TEXCOORD_0"]]
                if problem == "missing":
                    del attrs["TEXCOORD_0"]
                elif problem == "second":
                    attrs["TEXCOORD_1"] = attrs["TEXCOORD_0"]
                elif problem == "short":
                    uv["count"] -= 1
                elif problem == "sparse":
                    uv["sparse"] = {}
                elif problem == "index":
                    doc["accessors"][prim["indices"]]["count"] = 3
                elif problem == "bounds":
                    doc["accessors"][attrs["POSITION"]]["max"][1] = 4
                else:
                    doc["images"] = [{"uri": "missing.png"}]
                save(self.paint, doc, side, binary)
                with self.assertRaises(ValueError):
                    compare(self.source, self.paint)

    def test_cli_exclusive_report_or_stdout(self):
        args = [str(self.source), str(self.paint)]
        output = self.source.with_name("metrics.json")
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(main(args), 0)
            self.assertEqual(main([*args, "--out", str(output)]), 0)
            raw = output.read_bytes()
            self.assertEqual(json.loads(raw), json.loads(stdout.getvalue()))
            self.assertNotIn(str(self.source.parent).encode(), raw)
            self.assertEqual(main([*args, "--out", str(output)]), 2)
            self.assertEqual(raw, output.read_bytes())
            self.assertEqual(main([*args[::-1], "--out", str(output.with_name("bad.json"))]), 2)
            self.assertFalse(output.with_name("bad.json").exists())
        self.assertIn("already exists", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
