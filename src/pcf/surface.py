# SPDX-License-Identifier: MIT
"""Optional self-contained PBR copies of static PCF assemblies.

The original GLB remains the canonical source for lossless kits. This module
requires NumPy and Pillow only when you choose to add a finish.
"""

import copy
import hashlib
import io
import json
import math
import shutil
import struct
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from numbers import Real
from pathlib import Path

import numpy as np
from PIL import Image

from .audit import audit
from .glb import read_glb, read_manifest
from .kit import TABLES, _indices, _profile
from .kit_io import binary_start, digest, outputs, require
from .uv import coordinates

_CLEAR = "KHR_materials_clearcoat"


@dataclass(frozen=True)
class Tile:
    """One set of equally sized RGB8 fields in glTF convention.

    All bases are absolute sRGB albedos keyed by source material name.
    The linear maps are shared by all bases. In mr, G drives roughness and
    B drives metalness. Use 255 for the unused R channel. normal holds a
    tangent-space normal map. tile_m is the repeat length in mesh-local metres.
    """

    name: str
    tile_m: float
    normal: np.ndarray
    mr: np.ndarray
    bases: Mapping[str, np.ndarray]
    normal_scale: float = 1.0
    metallic_gain: float = 1.0
    roughness_gain: float = 1.0
    clearcoat: float = 0.0
    coat_roughness: float = 0.0


def _check_tile(tile):
    require(isinstance(tile, Tile), "expected a Tile")
    require(isinstance(tile.name, str) and tile.name.strip(), "empty tile name")
    for key in (
        "tile_m",
        "normal_scale",
        "metallic_gain",
        "roughness_gain",
        "clearcoat",
        "coat_roughness",
    ):
        v = getattr(tile, key)
        require(
            isinstance(v, Real) and not isinstance(v, bool) and math.isfinite(v) and v >= 0,
            "expected a nonnegative finite " + key,
        )
    require(tile.tile_m > 0, "expected a positive repeat length")
    require(
        tile.clearcoat <= 1 and tile.coat_roughness <= 1, "expected clearcoat factors in [0, 1]"
    )
    require(isinstance(tile.bases, Mapping) and len(tile.bases) > 0, "a tile needs base colours")
    for key in tile.bases:
        require(isinstance(key, str) and key.strip(), "empty finish name")
    for a in (tile.normal, tile.mr, *tile.bases.values()):
        require(
            isinstance(a, np.ndarray)
            and a.dtype == np.uint8
            and a.ndim == 3
            and a.shape[0] == a.shape[1] > 0
            and a.shape[2] == 3
            and a.shape == tile.normal.shape,
            "expected square RGB8 fields with matching dimensions",
        )
    require(np.all(tile.mr[..., 0] == 255), "expected 255 in unused red channel")


class _Input:
    """Read one dense, uncompressed buffer view at a time."""

    def __init__(self, doc, start, stream):
        self.doc = doc
        self.start = start
        self.stream = stream

    def array(self, index, vector=True):
        acc = self.doc["accessors"][index]
        view = self.doc["bufferViews"][acc["bufferView"]]
        count = acc["count"]
        if vector:
            require(
                acc["type"] == "VEC3" and acc["componentType"] == 5126, "expected float32 vectors"
            )
            dtype = "<f4"
        else:
            require(acc["type"] == "SCALAR", "expected unsigned indices")
            dtype = {5121: "<u1", 5123: "<u2", 5125: "<u4"}[acc["componentType"]]
        require(not acc.get("normalized"), "unexpected normalized attribute")
        self.stream.seek(self.start + view.get("byteOffset", 0))
        data = np.frombuffer(
            self.stream.read(view["byteLength"]), dtype=dtype, count=count * (3 if vector else 1)
        )
        return data.reshape(count, 3) if vector else data


def pad(stream):
    stream.write(b"\0" * (-stream.tell() % 4))


class _Writer:
    """Stream one primitive at a time and keep only the two JSON trees resident."""

    def __init__(self, source, stream):
        self.original = source
        self.stream = stream
        self.index_cache = {}
        self.repeat = {}
        self.families = set()
        self.doc = {
            k: v
            for k, v in source.doc.items()
            if k
            not in (
                "accessors",
                "bufferViews",
                "buffers",
                "materials",
                "meshes",
                "extensionsUsed",
                "asset",
            )
        }
        self.doc["asset"] = dict(source.doc["asset"])
        self.doc["asset"]["generator"] = (
            self.doc["asset"].get("generator", "Static GLB") + " + PCF Enamel 1"
        )
        if "extensionsUsed" in source.doc:
            self.doc["extensionsUsed"] = list(source.doc["extensionsUsed"])
        for key in ("accessors", "bufferViews", "materials", "meshes"):
            self.doc[key] = []
        self.copies = 0
        self.mapped = 0

    def add(self, key, data):
        items = self.doc.setdefault(key, [])
        items.append(data)
        return len(items) - 1

    def view(self, blob, target=None):
        pad(self.stream)
        view = {"buffer": 0, "byteOffset": self.stream.tell(), "byteLength": len(blob)}
        if target is not None:
            view["target"] = target
        self.stream.write(blob)
        return self.add("bufferViews", view)

    def attribute(self, name, data):
        x = np.ascontiguousarray(data, dtype="<f4")
        if not np.isfinite(x).all():
            raise ValueError("Nonfinite attribute " + name)
        record = {
            "bufferView": self.view(memoryview(x).cast("B"), 34962),
            "componentType": 5126,
            "count": len(x),
            "type": "VEC" + str(x.shape[1]),
        }
        if name == "POSITION":
            record.update(min=x.min(axis=0).tolist(), max=x.max(axis=0).tolist())
        return self.add("accessors", record)

    def indices(self, data):
        # The maximum representable index of each width is reserved by glTF.
        component, dtype = (5123, "<u2") if data.max() < 65535 else (5125, "<u4")
        binary = memoryview(np.ascontiguousarray(data, dtype=dtype)).cast("B")
        key = (component, hashlib.sha256(binary).digest())
        if key not in self.index_cache:
            self.index_cache[key] = self.add(
                "accessors",
                {
                    "bufferView": self.view(binary, 34963),
                    "componentType": component,
                    "type": "SCALAR",
                    "count": len(data),
                },
            )
        return self.index_cache[key]

    def texture(self, name, pixels):
        if pixels.dtype != np.uint8 or pixels.ndim != 3 or pixels.shape[2] != 3:
            raise ValueError("Expected RGB8 numeric field")
        with io.BytesIO() as block:
            with Image.fromarray(pixels) as image:
                image.save(block, format="PNG", compress_level=5)
            with block.getbuffer() as blob:
                view = self.view(blob)
        index = self.add("images", {"name": name, "bufferView": view, "mimeType": "image/png"})
        if "samplers" not in self.doc:
            self.add(
                "samplers", {"wrapS": 10497, "wrapT": 10497, "minFilter": 9987, "magFilter": 9729}
            )
        return self.add("textures", {"name": name, "source": index, "sampler": 0})

    def paint_family(self, tile, named):
        require(tile.name not in self.families, "duplicate tile name " + tile.name)
        self.families.add(tile.name)
        for name in tile.bases:
            require(name in named, "unknown material " + name)
            require(name not in self.repeat, "material in multiple tiles " + name)
            material = named[name]
            pbr = material.get("pbrMetallicRoughness", {})
            rgba = pbr.get("baseColorFactor", [1, 1, 1, 1])
            require(
                material.get("alphaMode", "OPAQUE") == "OPAQUE" and len(rgba) == 4 and rgba[3] == 1,
                "expected opaque material " + name,
            )
        if tile.clearcoat and _CLEAR not in self.doc.get("extensionsUsed", ()):
            self.doc.setdefault("extensionsUsed", []).append(_CLEAR)
        packed = self.texture(tile.name + ".mr", tile.mr)
        surface = self.texture(tile.name + ".normal", tile.normal)
        for name, pixels in tile.bases.items():
            self.repeat[name] = float(tile.tile_m)
            material = named[name]
            base = self.texture(name + ".base", pixels)
            pbr = material.setdefault("pbrMetallicRoughness", {})
            for k in ("metallicFactor", "roughnessFactor"):
                require(
                    type(pbr.get(k, 1)) in (float, int) and 0 <= pbr.get(k, 1) <= 1,
                    "invalid PBR factor " + k,
                )
            pbr.update(
                baseColorTexture={"index": base},
                baseColorFactor=[1, 1, 1, 1],
                metallicRoughnessTexture={"index": packed},
                metallicFactor=min(1.0, pbr.get("metallicFactor", 1) * float(tile.metallic_gain)),
                roughnessFactor=min(
                    1.0, pbr.get("roughnessFactor", 1) * float(tile.roughness_gain)
                ),
            )
            material["normalTexture"] = {"index": surface, "scale": float(tile.normal_scale)}
            if tile.clearcoat:
                material.setdefault("extensions", {})[_CLEAR] = {
                    "clearcoatFactor": float(tile.clearcoat),
                    "clearcoatRoughnessFactor": float(tile.coat_roughness),
                }

    def paint(self, tiles):
        self.doc["materials"] = copy.deepcopy(self.original.doc["materials"])
        named = {item["name"]: item for item in self.doc["materials"]}
        require(len(named) == len(self.doc["materials"]), "duplicate material name")
        for tile in tiles:
            _check_tile(tile)
            self.paint_family(tile, named)
            del tile
        require(self.repeat, "expected at least one tile")

    def primitive(self, mesh_key, item):
        reader = self.original
        attrs = item["attributes"]
        if (
            set(attrs) != {"POSITION", "NORMAL"}
            or item.get("mode", 4) != 4
            or "indices" not in item
            or "material" not in item
            or set(item) - {"attributes", "material", "indices", "mode", "extras"}
        ):
            raise ValueError("Expected plain indexed triangles")
        p, n = reader.array(attrs["POSITION"]), reader.array(attrs["NORMAL"])
        ix = reader.array(item["indices"], False)
        if (
            len(p) != len(n)
            or not len(ix)
            or len(ix) % 3
            or ix.max() >= len(p)
            or ix.max() == np.iinfo(ix.dtype).max
            or not np.isfinite(n).all()
            or np.max(np.abs(np.linalg.norm(n, axis=1) - 1)) > 5e-4
        ):
            raise ValueError("Invalid primitive in " + mesh_key)
        tile = self.repeat.get(reader.doc["materials"][item["material"]]["name"])
        extra = {}
        if tile:
            rows, uv, tangent, remap = coordinates(p, n, ix, tile_m=tile, mesh_key=mesh_key)
            if (
                len(rows) != len(uv)
                or len(rows) != len(tangent)
                or remap.min() < 0
                or not np.array_equal(rows[remap], ix)
            ):
                raise ValueError("UV seam changed a triangle in " + mesh_key)
            self.copies += len(rows) - len(p)
            self.mapped += 1
            p, n, ix = p[rows], n[rows], remap
            extra = {"TEXCOORD_0": uv, "TANGENT": tangent}
        arrays = {"POSITION": p, "NORMAL": n, **extra}
        return {
            **item,
            "attributes": {k: self.attribute(k, data) for k, data in arrays.items()},
            "indices": self.indices(ix),
        }

    def geometry(self):
        for i, mesh in enumerate(self.original.doc["meshes"]):
            if set(mesh) - {"name", "primitives", "extras"}:
                raise ValueError("Unsupported mesh data")
            key = mesh.get("name", str(i))
            self.add(
                "meshes",
                {**mesh, "primitives": [self.primitive(key, x) for x in mesh["primitives"]]},
            )

    def write(self, create, destination):
        self.doc["buffers"] = [{"byteLength": self.stream.tell()}]
        pad(self.stream)
        size = self.stream.tell()
        raw = json.dumps(self.doc, separators=(",", ":"), allow_nan=False).encode("utf8")
        raw += b" " * (-len(raw) % 4)
        total = 28 + len(raw) + size
        if len(raw) > 64 * 1024**2 or total >= 2**32:
            raise ValueError("Model too large for the local exchange profile")
        self.stream.seek(0)
        with create(destination) as out:
            out.write(struct.pack("<4sIII4s", b"glTF", 2, total, len(raw), b"JSON"))
            out.write(raw)
            out.write(struct.pack("<I4s", size, b"BIN\0"))
            shutil.copyfileobj(self.stream, out, 256 * 1024)
            if out.tell() != total:
                raise IOError("Short GLB write")
        return {
            "bytes": total,
            "seam_copies": self.copies,
            "mapped_primitives": self.mapped,
            "images": len(self.doc.get("images", [])),
            "meshes": len(self.doc["meshes"]),
        }


def apply_tiles(source: Path, destination: Path, tiles: Iterable[Tile]) -> dict:
    """Project repeating material tiles into a new, self-contained GLB.

    Supply a static untextured PCF GLB with its same-stem JSON file. Every
    primitive must have indexed triangles, positions, normals and no UVs. The output
    keeps the same installation manifest, mesh references and corner order.
    Only a material named in a tile gets extra attributes. Pass a generator to
    keep just one family of images resident while writing the binary spool.
    """
    path, dest = Path(source), Path(destination)
    require(path.suffix.lower() == dest.suffix.lower() == ".glb", "expected .glb paths")
    before, after = path.with_suffix(".json"), dest.with_suffix(".json")
    if any(p.exists() or p.is_symlink() for p in (dest, after)):
        raise FileExistsError("Use a fresh output pair")
    original_hash = digest(before)
    manifest, doc = read_manifest(before), read_glb(path)
    counts = _profile(doc, manifest)
    require(
        not any("TEXCOORD_0" in p["attributes"] for m in doc["meshes"] for p in m["primitives"]),
        "source already has TEXCOORD_0. Use a copy without UVs for repeating tiles",
    )
    used = _indices(doc, range(len(doc["nodes"])), range(len(manifest["parts"])))
    require(all(len(used[t]) == len(doc[t]) for t in TABLES), "unused data in source GLB")
    require(bool(doc["meshes"]), "no meshes to receive UVs")
    del used
    dest.parent.mkdir(parents=True, exist_ok=True)
    with outputs() as create:
        with path.open("rb") as stream, tempfile.TemporaryFile(dir=dest.parent) as spool:
            writer = _Writer(_Input(doc, binary_start(path), stream), spool)
            writer.paint(tiles)
            writer.geometry()
            result = writer.write(create, dest)
        del writer, doc
        with before.open("rb") as inp, create(after) as out:
            shutil.copyfileobj(inp, out, 256 * 1024)
        require(digest(after) == original_hash, "source manifest changed while writing")
        report = audit(read_glb(dest), manifest)
        require(all(report[k] == v for k, v in counts.items()), "assembly counts changed")
    return result
