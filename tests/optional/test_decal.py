# SPDX-License-Identifier: MIT
"""Small standalone paint fixtures with shared mesh and material references."""

import hashlib
import io
import json
import math
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from pcf import decal
from pcf.audit import audit_files
from pcf.glb import read_glb, read_manifest
from pcf.kit_io import binary_start, digest


def frame(x):
    return [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, 0, 0, 1]


def fixture():
    """Three clips use one mesh. A plate shares only the lower finish."""
    block, views, arrays = bytearray(), [], []

    def attribute(values, width, *, indices=False, **fields):
        # Nonzero internal padding tests byte preservation across the whole BIN.
        block.extend(b"\x7e" * (-len(block) % 4))
        raw = struct.pack(f"<{len(values)}{'B' if indices else 'f'}", *values)
        views.append({"buffer": 0, "byteLength": len(raw), "byteOffset": len(block)})
        block.extend(raw)
        arrays.append(
            {
                "bufferView": len(views) - 1,
                "componentType": 5121 if indices else 5126,
                "type": "SCALAR" if indices else f"VEC{width}",
                "count": len(values) // width,
                **fields,
            }
        )
        return len(arrays) - 1

    primitives = []
    for n in range(2):
        u = n / 2
        attributes = {
            "POSITION": attribute(
                [n, 0, 0, n + 1, 0, 0, n, 1, 0], 3, min=[n, 0, 0], max=[n + 1, 1, 0]
            ),
            "NORMAL": attribute([0, 0, 1] * 3, 3),
            "TEXCOORD_0": attribute([u, 1, u + 0.5, 1, u, 0.5], 2),
        }
        primitives.append(
            {
                "attributes": attributes,
                "material": n,
                "indices": attribute([0, 1, 2], 1, indices=True),
            }
        )
    meshes = [
        {"name": "Clip", "primitives": primitives},
        {"name": "clip.a.paint", "primitives": [primitives[0], dict(primitives[1], material=2)]},
    ]
    materials = [
        {
            "name": "Shell",
            "alphaMode": "BLEND",
            "doubleSided": True,
            "pbrMetallicRoughness": {
                "baseColorFactor": [0.24, 0.003, 0.57, 0.375],
                "metallicFactor": 0.72,
                "roughnessFactor": 0.55,
            },
            "emissiveFactor": [0.23, 0.1, 0.01],
        },
        {"name": "Cap"},
        {
            "name": "Shell.paint.clip.a",
            "pbrMetallicRoughness": {"baseColorFactor": [0.09, 0.53, 0.015, 1]},
        },
    ]
    nodes, rows = [], []
    for i, uid in enumerate(("root", "clip.a", "clip.b", "clip.c", "plate")):
        parent = "root" if i else None
        x = 3 * i if i else 1
        node = {
            "extras": {"pcf_id": uid, "pcf_parent": parent or "", "pcf_mount": frame(x)},
            "translation": [x, 0, 0],
        }
        names = []
        if parent:
            node["mesh"] = int(uid == "plate")
            names = [
                materials[p["material"]]["name"]
                for p in reversed(meshes[node["mesh"]]["primitives"])
            ]
        else:
            node["children"] = [1, 2, 3, 4]
        nodes.append(node)
        rows.append(
            {
                "id": uid,
                "parent": parent,
                "installed_parent": parent,
                "kind": "part" if parent else "group",
                "local": frame(x),
                "world": frame(3 * i + 1),
                "installed_world": frame(3 * i + 1),
                "materials": names,
                "evidence": "example",
            }
        )
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "accessors": arrays,
        "bufferViews": views,
        "buffers": [{"byteLength": len(block)}],
    }
    block.extend(b"\0" * (-len(block) % 4))
    manifest = {"schema_version": 1, "units": "m", "basis": "glTF", "parts": rows[::-1]}
    return doc, manifest, block


def colour(base, rgba):
    """Scalar sRGB reference, including the low-luminance branch."""
    result = []
    for value, byte in zip(base[:3], rgba[:3]):
        s = byte / 255
        linear = s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4
        value = value + (linear - value) * (rgba[3] / 255)
        s = 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055
        result.append(math.floor(255 * s + 0.5))
    return tuple(result)


class Decal(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.source = self.folder / "layout.glb"
        self.out = self.folder / "decal.glb"
        self.side = self.out.with_suffix(".json")
        self.report = self.folder / "readback.json"
        self.art = self.folder / "overlay.png"
        self.pixels = [(3, 180, 240, 0), (0, 0, 0, 128), (235, 97, 9, 255), (119, 39, 10, 37)]
        with Image.new("RGBA", (2, 2)) as image:
            image.putdata(self.pixels)
            image.save(self.art)
        self.doc, self.manifest, self.block = fixture()
        self.save()

    def save(self):
        text = json.dumps(self.doc).encode()
        text += b" " * (-len(text) % 4)
        header = struct.pack(
            "<4sIII4s", b"glTF", 2, 28 + len(text) + len(self.block), len(text), b"JSON"
        )
        self.source.write_bytes(
            header + text + struct.pack("<I4s", len(self.block), b"BIN\0") + self.block
        )
        self.source.with_suffix(".json").write_text(json.dumps(self.manifest), encoding="utf8")

    def apply(self, uid="clip.a", **options):
        return decal.apply(self.source, self.out, uid=uid, image=self.art, **options)

    def test_scanlines_match_uvs_despite_exif_orientation(self):
        with Image.new("RGBA", (2, 2)) as image:
            image.putdata(self.pixels)
            meta = Image.Exif()
            meta[274] = 6
            image.save(self.art, exif=meta)
        with decal._open_image(self.art) as result:
            for k, pixel in enumerate(self.pixels):
                self.assertEqual(result.getpixel((k % 2, k // 2)), pixel)

    def test_one_linked_mesh_multi_material_linear_alpha_and_readback(self):
        original = {p: digest(p) for p in self.folder.iterdir()}
        result = self.apply(report=self.report)
        self.assertEqual(original, {p: digest(p) for p in original})
        self.assertEqual(result, read_manifest(self.report))
        self.assertNotIn(self.folder.name, json.dumps(result))
        self.assertEqual(result["source_sha256"], original[self.source])
        self.assertEqual(result["glb_sha256"], digest(self.out))
        self.assertEqual(result["manifest_sha256"], digest(self.side))
        self.assertEqual(result["audit"], audit_files(self.out, self.side))
        self.assertEqual(result["linked_ids_before"], ["clip.a", "clip.b", "clip.c"])
        self.assertEqual(result["copied_materials"], 2)
        self.assertTrue(result["copied_mesh"])
        self.assertEqual(result["target_triangles"], 2)
        doc = read_glb(self.out)
        self.assertEqual(doc["accessors"], self.doc["accessors"])
        self.assertEqual(doc["bufferViews"][:-2], self.doc["bufferViews"])
        payload = self.out.read_bytes()[binary_start(self.out) :]
        self.assertEqual(payload[: len(self.block)], self.block)
        self.assertEqual(result["geometry_sha256"], hashlib.sha256(self.block).hexdigest())
        self.assertEqual(doc["nodes"][1], dict(self.doc["nodes"][1], mesh=2))
        self.assertEqual(doc["nodes"][2:], self.doc["nodes"][2:])
        self.assertEqual(doc["meshes"][:2], self.doc["meshes"])
        self.assertEqual(doc["materials"][:3], self.doc["materials"])
        self.assertEqual(len({m["name"] for m in doc["materials"]}), 5)
        self.assertEqual(len({m["name"] for m in doc["meshes"]}), 3)
        self.assertEqual(
            doc["samplers"],
            [{"magFilter": 9729, "minFilter": 9729, "wrapS": 33071, "wrapT": 33071}],
        )
        names = []
        for i, primitive in enumerate(doc["meshes"][2]["primitives"]):
            self.assertEqual(
                primitive, dict(self.doc["meshes"][0]["primitives"][i], material=i + 3)
            )
            new = doc["materials"][primitive["material"]]
            names.append(new["name"])
            old = self.doc["materials"][i]
            pbr = old.get("pbrMetallicRoughness", {})
            base = pbr.get("baseColorFactor", [1, 1, 1, 1])
            expected = dict(
                pbr,
                baseColorFactor=[1, 1, 1, base[3]],
                baseColorTexture={"index": i, "texCoord": 0},
            )
            self.assertEqual(new, dict(old, name=new["name"], pbrMetallicRoughness=expected))
            self.assertEqual(doc["textures"][i], {"source": i, "sampler": 0})
            image = doc["images"][i]
            self.assertNotIn("uri", image)
            view = doc["bufferViews"][image["bufferView"]]
            offset = view["byteOffset"]
            self.assertEqual(offset % 4, 0)
            binary = payload[offset : offset + view["byteLength"]]
            self.assertEqual(
                result["materials"][i]["png_sha256"], hashlib.sha256(binary).hexdigest()
            )
            with Image.open(io.BytesIO(binary)) as picture:
                self.assertEqual(
                    (picture.format, picture.mode, picture.size), ("PNG", "RGB", (2, 2))
                )
                self.assertEqual(
                    [picture.getpixel((x, y)) for y in range(2) for x in range(2)],
                    [colour(base, pixel) for pixel in self.pixels],
                )
        next(row for row in self.manifest["parts"] if row["id"] == "clip.a")["materials"] = names[
            ::-1
        ]
        self.assertEqual(read_manifest(self.side), self.manifest)

    def test_separate_mesh_copies_only_the_shared_finish(self):
        result = self.apply("plate")
        self.assertFalse(result["copied_mesh"])
        self.assertEqual(result["copied_materials"], 1)
        doc = read_glb(self.out)
        self.assertEqual(doc["nodes"], self.doc["nodes"])
        self.assertEqual(doc["meshes"][0], self.doc["meshes"][0])
        self.assertEqual(doc["materials"][:2], self.doc["materials"][:2])
        self.assertEqual([p["material"] for p in doc["meshes"][1]["primitives"]], [3, 2])

    def test_repeated_private_slot_keeps_manifest_bytes(self):
        self.doc["meshes"][1]["primitives"][0] = dict(
            self.doc["meshes"][1]["primitives"][0], material=2
        )
        self.manifest["parts"][0]["materials"] = ["Shell.paint.clip.a"]
        self.save()
        result = self.apply("plate")
        self.assertEqual(result["copied_materials"], 0)
        self.assertEqual(result["images"], 1)
        self.assertEqual(self.side.read_bytes(), self.source.with_suffix(".json").read_bytes())
        self.assertEqual(read_glb(self.out)["meshes"], self.doc["meshes"])

    def test_same_rgb_output_reuses_image_across_strips(self):
        with Image.new("RGBA", (257, 260), (234, 89, 1, 255)) as image:
            image.putpixel((256, 259), (1, 2, 3, 255))
            image.save(self.art)
        result = self.apply()
        self.assertEqual(result["images"], 1)
        doc = read_glb(self.out)
        self.assertEqual(len(doc["textures"]), 1)
        view = doc["bufferViews"][-1]
        start = binary_start(self.out) + view["byteOffset"]
        binary = self.out.read_bytes()[start : start + view["byteLength"]]
        with Image.open(io.BytesIO(binary)) as result:
            self.assertEqual(result.getpixel((0, 0)), (234, 89, 1))
            self.assertEqual(result.getpixel((256, 259)), (1, 2, 3))

    def test_exclusive_outputs(self):
        with self.assertRaises(ValueError):
            self.apply(report=self.side)
        for path in (self.side, self.out, self.report):
            with self.subTest(path=path):
                path.write_bytes(b"keep")
                with self.assertRaises(FileExistsError):
                    self.apply(report=self.report)
                self.assertEqual(path.read_bytes(), b"keep")
                path.unlink()
                self.assertFalse(self.out.exists() or self.side.exists() or self.report.exists())

    def test_missing_or_nonmesh_id_and_incompatible_art(self):
        for uid in ("", "root", "absent"):
            with self.assertRaises(ValueError):
                self.apply(uid)
        with Image.new("RGB", (2, 2)) as image:
            image.save(self.art)
        with self.assertRaisesRegex(ValueError, "alpha"):
            self.apply()
        self.assertFalse(self.out.exists())

    def test_reject_incompatible_models(self):
        for case in ("overlap", "missing", "external", "factor", "stale"):
            with self.subTest(case=case):
                self.doc, self.manifest, self.block = fixture()
                a, b = self.doc["meshes"][0]["primitives"]
                if case == "overlap":
                    b["attributes"]["TEXCOORD_0"] = a["attributes"]["TEXCOORD_0"]
                if case == "missing":
                    del a["attributes"]["TEXCOORD_0"]
                if case == "external":
                    self.doc["images"] = [{"uri": "other.png"}]
                if case == "factor":
                    self.doc["materials"][0]["pbrMetallicRoughness"]["baseColorFactor"][1] = 2
                if case == "stale":
                    self.manifest["parts"][0]["world"][12] += 1
                self.save()
                with self.assertRaises(ValueError):
                    self.apply()
                self.assertFalse(self.out.exists() or self.side.exists())

    def test_readback_detects_tampering_and_removes_new_files(self):
        reader = decal._readback
        for offset in (0, len(self.block)):

            def corrupt(source, output, *args):
                with output.open("r+b") as stream:
                    stream.seek(binary_start(output) + offset)
                    stream.write(b"\xfe")
                reader(source, output, *args)

            with patch.object(decal, "_readback", new=corrupt):
                with self.assertRaisesRegex(ValueError, "bytes changed"):
                    self.apply(report=self.report)
            self.assertFalse(self.out.exists() or self.side.exists() or self.report.exists())

    def test_cli(self):
        args = [str(self.source), str(self.out), "--id", "clip.b", "--image", str(self.art)]
        with redirect_stdout(io.StringIO()) as log:
            self.assertEqual(decal.main(args), 0)
        self.assertEqual(json.loads(log.getvalue())["id"], "clip.b")
        with redirect_stderr(io.StringIO()) as log:
            self.assertEqual(decal.main(args), 2)
        self.assertIn("new output", log.getvalue())


if __name__ == "__main__":
    unittest.main()
