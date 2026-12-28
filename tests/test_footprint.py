# SPDX-License-Identifier: MIT
"""Surface centres must follow triangle geometry and each placed instance."""

import io
import json
import math
import struct
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from test_paint_pack import save

from pcf import footprint as floor

IDENTITY = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]


def matrix(x, y, z, s=(1, 1, 1)):
    value = IDENTITY.copy()
    value[12:15] = [x, y, z]
    value[0], value[5], value[10] = s
    return value


def fixture(*, shift=0, marked=True, duplicate=False):
    doc = dict(
        asset={"version": "2.0"},
        nodes=[],
        meshes=[],
        materials=[{"name": "Iron"}],
        scenes=[{"nodes": [0]}],
        accessors=[],
        bufferViews=[],
        buffers=[{}],
    )
    rows = []
    data = bytearray()

    def accessor(values, kind):
        offset = len(data)
        if kind == "VEC3":
            data.extend(
                struct.pack("<" + str(3 * len(values)) + "f", *(q for p in values for q in p))
            )
            extra = {"min": list(map(min, zip(*values))), "max": list(map(max, zip(*values)))}
        else:
            data.extend(bytes(values))
            extra = {}
        info = dict(buffer=0, byteOffset=offset, byteLength=len(data) - offset)
        data.extend(b"\0" * (-len(data) % 4))
        doc["bufferViews"].append(info)
        doc["accessors"].append(
            dict(
                bufferView=len(doc["bufferViews"]) - 1,
                componentType=5126 if kind == "VEC3" else 5121,
                type=kind,
                count=len(values),
                **extra,
            )
        )
        return len(doc["accessors"]) - 1

    def add(uid, mat, mesh=None, **kw):
        node = dict(matrix=mat, extras={"pcf_id": uid})
        if mesh is not None:
            node["mesh"] = mesh
        doc["nodes"].append(node)
        rows.append(
            dict(
                id=uid,
                kind="part" if mesh is not None else "group",
                evidence="example",
                parent="root" if mesh is not None else None,
                world=mat,
                local=mat,
                materials=["Iron"] if mesh is not None else [],
                **kw,
            )
        )

    pad = accessor([(-1, 0, -0.5), (1, 0, -0.5), (1, 0, 0.5), (-1, 0, 0.5)], "VEC3")
    indices = accessor([0, 1, 2, 0, 2, 3], "SCALAR")
    base = dict(attributes={"POSITION": pad}, indices=indices, material=0)
    wing = accessor([(0, 0, 0), (1, 0, 0), (0, 2, 0)], "VEC3")
    doc["meshes"] = [
        {"primitives": [base] * (2 if duplicate else 1)},
        {"primitives": [dict(attributes={"POSITION": wing}, material=0)]},
    ]
    add("root", IDENTITY)
    kw = {"role": "sole", "support_group": "pads"} if marked else {}
    add("a", matrix(-3, 0, 0), 0, **kw)
    add("b", matrix(3, shift, 0, (-1, 1, 1)), 0, **kw)
    add("c", matrix(0, 1, 0, (2, 3, 0.5)), 1)
    doc["nodes"][0]["children"] = [1, 2, 3]
    doc["buffers"][0]["byteLength"] = len(data)
    return doc, data, dict(schema_version=1, basis="glTF", units="m", parts=rows)


class Footprint(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "assembly.glb"
        self.side = self.file.with_suffix(".json")
        self.report = self.file.with_name("report.json")

    def write(self, doc, data, side):
        save(self.file, doc, data)
        self.side.write_text(json.dumps(side), encoding="utf8")

    def read(self, **kw):
        self.write(*fixture(**kw))
        return floor.analyze(self.file)

    def test_true_area_and_projected_gap(self):
        result = self.read()
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["mesh_objects"], 3)
        self.assertEqual(result["triangles"], 5)
        self.assertEqual(result["level_vertices"], 8)
        self.assertEqual(result["area_m2"], 10)
        self.assertEqual(result["projected_area_m2"], 4)
        self.assertEqual(result["hull_area_m2"], 8)
        self.assertEqual(result["center_xyz"], [0.4, 1.8, 0])
        self.assertEqual(result["margin_m"], 0.5)
        self.assertEqual(result["patches"]["b"]["support_group"], "pads")
        self.assertEqual(result["parts"]["c"]["center_xyz"], [2 / 3, 3, 0])
        self.assertEqual(
            floor.combine(result["parts"][k] for k in ("b", "a")),
            {"area_m2": 4, "center_xyz": [0, 0, 0]},
        )

    def test_floor_gap_and_penetration(self):
        lifted = self.read(shift=0.0005)
        self.assertEqual(lifted["missing_soles"], ["b"])
        self.assertEqual(lifted["below"], [])
        self.assertAlmostEqual(lifted["margin_m"], -2.4)
        restored = floor.analyze(self.file, self.side, tolerance=0.0005)
        self.assertEqual(restored["issues"], [])
        lowered = self.read(shift=-0.002)
        self.assertEqual(lowered["below"], ["b"])
        self.assertEqual(lowered["missing_soles"], ["b"])

    def test_coincident_faces_count_towards_area_once_per_copy(self):
        measured = self.read(marked=False, duplicate=True)
        self.assertFalse(measured["issues"])
        self.assertEqual(measured["projected_area_m2"], 8)
        self.assertEqual(measured["union_area_m2"], 4)
        self.assertEqual(measured["repeated_area_m2"], 4)
        self.assertEqual(measured["overlap_pairs"], 4)
        self.assertEqual(measured["level_vertices"], 8)
        self.assertEqual(measured["area_m2"], 14)
        self.assertEqual(measured["triangles"], 9)

    def test_overlap_across_two_parts_is_flagged(self):
        doc, blob, side = fixture()
        doc["nodes"][2]["matrix"][12] = -2
        self.write(doc, blob, side)
        r = floor.analyze(self.file)
        self.assertEqual(r["overlapping_parts"], [["a", "b"]])
        self.assertEqual(r["union_area_m2"], 3)
        self.assertEqual(r["projected_area_m2"], 4)
        self.assertTrue(any("overlap" in text for text in r["issues"]))

    def test_marks_are_checked_against_geometry(self):
        doc, blob, side = fixture()
        side["parts"][1].pop("role")
        self.write(doc, blob, side)
        measured = floor.analyze(self.file)
        self.assertEqual(measured["extra_patches"], ["a"])
        self.assertEqual(measured["patches"]["a"]["area_m2"], 2)
        self.assertTrue(measured["issues"])

    def test_no_floor_and_stale_mount(self):
        doc, blob, side = fixture()
        for index in (1, 2):
            doc["nodes"][index]["matrix"][13] = 1
        self.write(doc, blob, side)
        measured = floor.analyze(self.file)
        self.assertEqual(measured["patches"], {})
        self.assertIsNone(measured["margin_m"])
        self.assertTrue(measured["issues"])
        side["parts"][1]["installed_world"] = IDENTITY
        self.write(doc, blob, side)
        with self.assertRaisesRegex(ValueError, "installed_world"):
            floor.analyze(self.file)

    def test_tilt_and_zero_area(self):
        tri = ((0, 0, 0), (0, 0, 1), (3, 4, 0))
        measure, flat = floor._surface([tri, [(1, 0, 0)] * 3], 0.001)
        for got, expected in zip(measure["center_xyz"], (1, 4 / 3, 1 / 3), strict=True):
            self.assertAlmostEqual(got, expected, places=14)
        self.assertEqual(measure["area_m2"], 2.5)
        self.assertEqual(measure["zero_area"], 1)
        self.assertEqual(flat, [])
        with self.assertRaisesRegex(ValueError, "triangle area"):
            floor._surface([[(0, 0, 0)] * 3], 0)
        with self.assertRaises(ValueError):
            floor.combine([])

    def test_malformed_inputs(self):
        for i in range(7):
            doc, blob, side = fixture()
            if i == 0:
                blob[doc["bufferViews"][1]["byteOffset"]] = 15
            if i == 1:
                doc["accessors"][0]["min"][0] = -2
            if i == 2:
                doc["meshes"][0]["primitives"][0]["mode"] = 5
            if i == 3:
                blob[:4] = struct.pack("<f", math.inf)
            if i == 4:
                doc["accessors"][1]["count"] = 4
            if i == 5:
                doc["nodes"][1]["extensions"] = {"TEST_local": {}}
            if i == 6:
                doc["nodes"][3]["matrix"][0] = 0
            self.write(doc, blob, side)
            with self.subTest(i=i), self.assertRaises(ValueError):
                floor.analyze(self.file)
        for v in (-1, math.inf, True, float("nan")):
            with self.subTest(v=v), self.assertRaises(ValueError):
                floor.analyze(self.file, tolerance=v)

    def test_cli_reports_and_preserves_existing(self):
        args = [str(self.file), "--out", str(self.report)]
        self.write(*fixture())
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            self.assertEqual(floor.main(args), 0)
            self.assertEqual(json.loads(out.getvalue())["patches"], 2)
            original = self.report.read_bytes()
            self.assertEqual(json.loads(original)["patches"]["b"]["area_m2"], 2)
            self.assertEqual(floor.main(args), 2)
            self.write(*fixture(shift=1))
            self.assertEqual(floor.main(args[:1]), 1)
            self.assertEqual(self.report.read_bytes(), original)
