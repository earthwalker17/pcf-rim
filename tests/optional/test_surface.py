# SPDX-License-Identifier: MIT
"""Read back a tiled pair of folded clips and an unpainted insert."""

import io
import json
import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from pcf.audit import audit_files
from pcf.glb import read_glb
from pcf.surface import Tile, apply_tiles

COAT = "KHR_materials_clearcoat"
EMISSION = "KHR_materials_emissive_strength"


def fixture():
    """Two installed clips share one mesh. Their return flanges need a UV seam."""
    data, views, accessors = bytearray(), [], []

    def array(values, kind):
        indices = kind == "indices"
        a = np.asarray(values, dtype="<u2" if indices else "<f4")
        data.extend(b"\0" * (-len(data) % 4))
        acc = {
            "type": "SCALAR" if indices else "VEC3",
            "componentType": 5123 if indices else 5126,
            "count": len(a),
            "bufferView": len(views),
        }
        if kind == "POSITION":
            acc.update(min=a.min(axis=0).tolist(), max=a.max(axis=0).tolist())
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": a.nbytes})
        data.extend(a.tobytes())
        accessors.append(acc)
        return len(accessors) - 1

    def primitive(material, points, normals, faces):
        return {
            "attributes": {
                "POSITION": array(points, "POSITION"),
                "NORMAL": array(normals, "NORMAL"),
            },
            "material": material,
            "indices": array(faces, "indices"),
        }

    up, back = [0, 0, 1], [0, -1, 0]
    fold = [0, -(0.5**0.5), 0.5**0.5]
    plate = primitive(
        0,
        [
            [0, 0, 0],
            [0.04, 0, 0],
            [0.04, 0.03, 0],
            [0, 0.03, 0],
            [0.04, 0.03, 0.02],
            [0, 0.03, 0.02],
        ],
        [up, up, fold, fold, back, back],
        [0, 1, 2, 0, 2, 3, 3, 2, 5, 5, 2, 4],
    )
    tab = primitive(1, [[0, 0, 0], [0.02, -0.01, 0], [0.04, 0, 0]], [up] * 3, [0, 1, 2])
    insert = primitive(2, [[0, 0, 0], [0.01, 0, 0], [0, 0.01, 0]], [up] * 3, [0, 1, 2])
    materials = [
        {
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorFactor": [0.1, 0.25, 0.4, 1],
                "metallicFactor": 0.8,
                "roughnessFactor": 0.6,
            },
        }
        for name in ("Plate.Top", "Tab", "Insert")
    ]
    materials[-1].update(
        emissiveFactor=[0.2, 0.3, 0.1], extensions={EMISSION: {"emissiveStrength": 2}}
    )
    nodes, parts = [], []
    for name, mesh, x in (
        ("clips", None, 0.1),
        ("clip.a", 0, 0),
        ("clip.b", 0, 0.08),
        ("pin", 1, 0.06),
    ):
        parent = "clips" if mesh is not None else None
        extras = {"pcf_id": name, "pcf_parent": parent or ""}
        node = {"name": name, "extras": extras, "translation": [x, 0, 0]}
        if mesh is None:
            node["children"] = [1, 2, 3]
        else:
            node["mesh"] = mesh
        nodes.append(node)
        local = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, 0, 0, 1]
        world = local.copy()
        if parent:
            world[12] += 0.1
        parts.append(
            {
                "id": name,
                "parent": parent,
                "installed_parent": parent,
                "local": local,
                "world": world,
                "installed_world": world,
                "kind": "part" if parent else "group",
                "evidence": "example",
                "materials": {None: [], 0: ["Plate.Top", "Tab"], 1: ["Insert"]}[mesh],
            }
        )
    manifest = {"schema_version": 1, "units": "m", "basis": "glTF", "parts": parts}
    doc = {
        "asset": {"version": "2.0", "generator": "Synthetic clip fixture"},
        "extensionsUsed": [EMISSION],
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "materials": materials,
        "accessors": accessors,
        "meshes": [
            {"name": "Clip", "primitives": [plate, tab]},
            {"name": "Pin", "primitives": [insert]},
        ],
        "buffers": [{"byteLength": len(data)}],
        "bufferViews": views,
    }
    data.extend(b"\0" * (-len(data) % 4))
    raw = json.dumps(doc).encode()
    raw += b" " * (-len(raw) % 4)
    header = struct.pack("<4sIII4s", b"glTF", 2, 28 + len(raw) + len(data), len(raw), b"JSON")
    glb = header + raw + struct.pack("<I4s", len(data), b"BIN\0") + data
    return glb, (json.dumps(manifest, indent=2) + "\r\n").encode()


def view_bytes(doc, glb, index):
    view = doc["bufferViews"][index]
    start = 28 + struct.unpack_from("<I", glb, 12)[0] + view.get("byteOffset", 0)
    return glb[start : start + view["byteLength"]]


def array(doc, glb, index):
    acc = doc["accessors"][index]
    data = view_bytes(doc, glb, acc["bufferView"])
    dtype = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[acc["componentType"]]
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    values = np.frombuffer(
        data, dtype=dtype, offset=acc.get("byteOffset", 0), count=width * acc["count"]
    )
    return values.reshape(-1, width) if width > 1 else values


class SurfaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.src, self.out = self.folder / "clip.a.glb", self.folder / "surface.glb"
        self.side, self.result = self.src.with_suffix(".json"), self.out.with_suffix(".json")
        self.glb, self.manifest = fixture()
        self.src.write_bytes(self.glb)
        self.side.write_bytes(self.manifest)
        self.top = np.arange(8 * 8 * 3, dtype=np.uint8).reshape(8, 8, 3)
        self.tab = self.top[::-1].copy()
        self.mr = np.full_like(self.top, (255, 185, 94))
        self.normal = np.full_like(self.top, (128, 128, 255))
        for a in (self.top, self.tab, self.mr, self.normal):
            a.flags.writeable = False

    def tile(self, **options):
        config = dict(
            name="brush",
            tile_m=0.06,
            mr=self.mr,
            normal=self.normal,
            bases={"Plate.Top": self.top, "Tab": self.tab},
        )
        config.update(options)
        return Tile(**config)

    def check_images(self, doc, raw, expected):
        self.assertEqual(len(doc["images"]), len(expected))
        self.assertEqual(len(doc["textures"]), len(expected))
        self.assertEqual(len(doc["samplers"]), 1)
        sampler = doc["samplers"][0]
        for wrap in ("wrapS", "wrapT"):
            self.assertEqual(sampler.get(wrap, 10497), 10497)
        views = set()
        for texture in doc["textures"]:
            self.assertEqual(texture["sampler"], 0)
            image = doc["images"][texture["source"]]
            self.assertEqual(texture["name"], image["name"])
            self.assertNotIn("uri", image)
            self.assertEqual(image["mimeType"], "image/png")
            views.add(image["bufferView"])
            data = view_bytes(doc, raw, image["bufferView"])
            with Image.open(io.BytesIO(data)) as pixels:
                self.assertEqual((pixels.format, pixels.mode), ("PNG", "RGB"))
                np.testing.assert_array_equal(np.asarray(pixels), expected.pop(image["name"]))
        self.assertFalse(expected)
        self.assertEqual(len(views), len(doc["images"]))

    def check_geometry(self, before, after, data, tile_m):
        self.assertEqual(before["nodes"], after["nodes"])
        self.assertEqual(before["scenes"], after["scenes"])
        for a, b in zip(before["meshes"], after["meshes"], strict=True):
            self.assertEqual(a["name"], b["name"])
            for x, y in zip(a["primitives"], b["primitives"], strict=True):
                self.assertEqual(x["material"], y["material"])
                i = array(before, self.glb, x["indices"])
                j = array(after, data, y["indices"])
                attrs = y["attributes"]
                values = {k: array(after, data, idx) for k, idx in attrs.items()}
                for key in ("POSITION", "NORMAL"):
                    old = array(before, self.glb, x["attributes"][key])
                    self.assertEqual(old[i].tobytes(), values[key][j].tobytes())
                if y["material"] == 2:
                    self.assertEqual(set(attrs), {"POSITION", "NORMAL"})
                    np.testing.assert_array_equal(i, j)
                    continue
                uv, t = values["TEXCOORD_0"], values["TANGENT"]
                xyz, normals = values["POSITION"], values["NORMAL"]
                self.assertEqual(uv.shape, (len(xyz), 2))
                self.assertTrue(np.isfinite(uv).all())
                # Each face is axis-aligned, so projection retains every edge length.
                edges = j.reshape(-1, 3)
                other = edges[:, [1, 2, 0]]
                np.testing.assert_allclose(
                    np.linalg.norm(uv[edges] - uv[other], axis=2) * tile_m,
                    np.linalg.norm(xyz[edges] - xyz[other], axis=2),
                    atol=1e-7,
                )
                self.assertEqual(t.shape, (len(xyz), 4))
                np.testing.assert_allclose(np.linalg.norm(t[:, :3], axis=1), 1, atol=1e-6)
                np.testing.assert_allclose((t[:, :3] * normals).sum(axis=1), 0, atol=1e-6)
                np.testing.assert_array_equal(abs(t[:, 3]), 1)

    def test_shared_mesh_and_embedded_maps(self):
        source = read_glb(self.src)
        audit = audit_files(self.src, self.side, installed_path=self.side)
        tile = self.tile(
            normal_scale=0.3,
            metallic_gain=1.5,
            roughness_gain=0.5,
            clearcoat=0.35,
            coat_roughness=0.25,
        )
        report = apply_tiles(self.src, self.out, iter([tile]))
        data, doc = self.out.read_bytes(), read_glb(self.out)
        for key, value in dict(
            bytes=len(data), seam_copies=2, mapped_primitives=2, images=4, meshes=2
        ).items():
            self.assertEqual(report[key], value)
        self.assertEqual(audit, audit_files(self.out, self.result, installed_path=self.side))
        self.assertEqual(self.result.read_bytes(), self.manifest)
        self.assertEqual((self.src.read_bytes(), self.side.read_bytes()), (self.glb, self.manifest))
        self.check_geometry(source, doc, data, tile.tile_m)
        self.check_images(
            doc,
            data,
            {
                "Plate.Top.base": self.top,
                "Tab.base": self.tab,
                "brush.mr": self.mr,
                "brush.normal": self.normal,
            },
        )
        self.assertEqual(doc["materials"][2], source["materials"][2])
        self.assertCountEqual(doc["extensionsUsed"], (COAT, EMISSION))
        for index, name in enumerate(("Plate.Top", "Tab")):
            mat = doc["materials"][index]
            self.assertEqual(mat["name"], name)
            pbr = mat["pbrMetallicRoughness"]
            self.assertEqual(pbr["baseColorFactor"], [1, 1, 1, 1])
            self.assertAlmostEqual(pbr["metallicFactor"], 1)
            self.assertAlmostEqual(pbr["roughnessFactor"], 0.3)
            self.assertAlmostEqual(mat["normalTexture"]["scale"], 0.3)
            self.assertEqual(
                mat["extensions"][COAT], {"clearcoatFactor": 0.35, "clearcoatRoughnessFactor": 0.25}
            )
            for info, label in (
                (pbr["baseColorTexture"], name + ".base"),
                (pbr["metallicRoughnessTexture"], "brush.mr"),
                (mat["normalTexture"], "brush.normal"),
            ):
                self.assertEqual(doc["textures"][info["index"]]["name"], label)
                self.assertEqual(info.get("texCoord", 0), 0)

    def test_separate_families_and_defaults(self):
        first = self.tile(bases={"Plate.Top": self.top})
        second = self.tile(name="satin", bases={"Tab": self.tab})
        apply_tiles(self.src, self.out, [first, second])
        doc = read_glb(self.out)
        self.assertEqual(doc["extensionsUsed"], [EMISSION])
        self.check_images(
            doc,
            self.out.read_bytes(),
            {
                "Plate.Top.base": self.top,
                "Tab.base": self.tab,
                "brush.mr": self.mr,
                "brush.normal": self.normal,
                "satin.mr": self.mr,
                "satin.normal": self.normal,
            },
        )
        for mat, family in zip(doc["materials"][:2], ("brush", "satin"), strict=True):
            pbr = mat["pbrMetallicRoughness"]
            normal = mat["normalTexture"]
            self.assertEqual((pbr["metallicFactor"], pbr["roughnessFactor"]), (0.8, 0.6))
            self.assertEqual(normal.get("scale", 1), 1)
            for item, suffix in ((pbr["metallicRoughnessTexture"], ".mr"), (normal, ".normal")):
                self.assertEqual(doc["textures"][item["index"]]["name"], family + suffix)

    def reject(self, *specs):
        with self.assertRaises(ValueError):
            apply_tiles(self.src, self.out, [self.tile(**spec) for spec in specs])
        self.assertEqual(set(self.folder.iterdir()), {self.src, self.side})
        self.assertEqual((self.src.read_bytes(), self.side.read_bytes()), (self.glb, self.manifest))

    def test_unique_names_and_exact_material_assignments(self):
        self.reject()
        self.reject({"bases": {}})
        self.reject({"bases": {"plate.top": self.top}})
        self.reject({"name": ""})
        self.reject({"bases": {"Tab": self.tab}}, {"bases": {"Plate.Top": self.top}})
        self.reject({}, {"name": "other", "bases": {"Tab": self.tab}})

    def test_invalid_scalars(self):
        for key in (
            "tile_m",
            "normal_scale",
            "metallic_gain",
            "roughness_gain",
            "clearcoat",
            "coat_roughness",
        ):
            for value in (-1, np.nan, np.inf, True):
                with self.subTest(key=key, value=value):
                    self.reject({key: value})
        self.reject({"tile_m": 0})
        self.reject({"clearcoat": 1.1})
        self.reject({"coat_roughness": 1.1})

    def test_invalid_arrays(self):
        for image in (
            self.top[:, :, :2],
            self.top[1:],
            self.top[:4, :4],
            self.top.astype(np.float32),
            np.empty((0, 0, 3), np.uint8),
            np.zeros((8, 8), np.uint8),
        ):
            with self.subTest(shape=image.shape, dtype=image.dtype):
                self.reject({"normal": image})
                self.reject({"bases": {"Tab": image}})
        bad = self.mr.copy()
        bad[3, 5, 0] = 0
        self.reject({"mr": bad})

    def test_bad_index_in_last_unpainted_mesh(self):
        # The metadata still passes the assembly audit. Only reading the final
        # index reveals that the insert references a nonexistent fourth vertex.
        doc = read_glb(self.src)
        last = doc["meshes"][-1]["primitives"][0]["indices"]
        view = doc["bufferViews"][doc["accessors"][last]["bufferView"]]
        data = bytearray(self.glb)
        start = 28 + struct.unpack_from("<I", data, 12)[0] + view["byteOffset"]
        struct.pack_into("<H", data, start + 4, 3)
        self.glb = bytes(data)
        self.src.write_bytes(self.glb)
        audit_files(self.src, self.side)
        self.reject({})

    def test_interrupted_tile_iterator_leaves_no_output(self):
        def interrupted():
            yield self.tile()
            raise RuntimeError("supplier interrupted")

        with self.assertRaisesRegex(RuntimeError, "supplier interrupted"):
            apply_tiles(self.src, self.out, interrupted())
        self.assertEqual(set(self.folder.iterdir()), {self.src, self.side})

    def test_existing_source_and_destination_files_survive(self):
        with self.assertRaises((ValueError, OSError)):
            apply_tiles(self.src, self.src, [self.tile()])
        for path in (self.result, self.out):
            with self.subTest(existing=path.name):
                path.write_bytes(b"previous")
                with self.assertRaises((ValueError, OSError)):
                    apply_tiles(self.src, self.out, [self.tile()])
                self.assertEqual(path.read_bytes(), b"previous")
                self.assertEqual(set(self.folder.iterdir()), {self.src, self.side, path})
                path.unlink()
        self.assertEqual((self.src.read_bytes(), self.side.read_bytes()), (self.glb, self.manifest))


if __name__ == "__main__":
    unittest.main()
