# SPDX-License-Identifier: MIT
"""Composite a straight-alpha sRGB PNG onto one mesh ID in a PCF paint GLB.

Start with a checked, untextured GLB and its matching installation JSON.
The image uses the top-origin UV0 drawing as supplied. The output embeds
RGB8 base colours composited in linear space. Surface opacity is unchanged.
This optional tool requires NumPy and Pillow.
"""

import argparse
import hashlib
import json
import shutil
import struct
import sys
import tempfile
import zlib
from copy import deepcopy
from pathlib import Path

import numpy as np
from PIL import Image

from .audit import _vector, audit
from .glb import AuditError, read_glb, read_manifest
from .kit_io import aligned, binary_start, digest, encode, fingerprint, outputs, require, write_json
from .paint_check import _Export, _texture


def _lookup(rgb):
    """One RGB lookup table indexed by byte alpha, source channel and channel ID."""
    values = np.arange(256, dtype=np.float64) / 255
    linear = np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)
    alpha = values[:, None, None]
    mixed = (1 - alpha) * rgb + alpha * linear[None, :, None]
    encoded = np.where(mixed <= 0.0031308, 12.92 * mixed, 1.055 * mixed ** (1 / 2.4) - 0.055)
    return np.floor(255 * encoded + 0.5).astype(np.uint8)


def _png(image, colour, path):
    """Stream one RGB8 PNG in short strips without another full-size image."""
    table = _lookup(colour)
    width, height = image.size
    step = max(1, 65536 // width)
    compressor = zlib.compressobj(5)
    with path.open("xb") as stream:

        def chunk(tag, block):
            stream.write(struct.pack(">I", len(block)) + tag)
            stream.write(block)
            stream.write(struct.pack(">I", zlib.crc32(block, zlib.crc32(tag))))

        stream.write(b"\x89PNG\r\n\x1a\n")
        chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        for top in range(0, height, step):
            bottom = min(height, top + step)
            with image.crop((0, top, width, bottom)) as strip:
                pixels = np.asarray(strip)
                rows = np.empty((bottom - top, 1 + width * 3), dtype=np.uint8)
                for channel in range(3):
                    rows[:, 1 + channel :: 3] = table[pixels[..., 3], pixels[..., channel], channel]
                # PNG Sub filter, one RGB pixel to the left, modulo 256.
                rows[:, 0] = 1
                rows[:, 4:] = rows[:, 4:] - rows[:, 1:-3]
                block = compressor.compress(rows)
                if block:
                    chunk(b"IDAT", block)
        chunk(b"IDAT", compressor.flush())
        chunk(b"IEND", b"")


def _open_image(path):
    require(path.suffix.lower() == ".png", "expected an sRGB PNG")
    with Image.open(path, formats=["PNG"]) as image:
        require(not image.is_animated, "expected a single still PNG")
        require(
            "A" in image.getbands() or "transparency" in image.info,
            "expected an alpha channel or PNG transparency",
        )
        image.load()
        return image if image.mode == "RGBA" else image.convert("RGBA")


def _inspect(data, uid):
    """Read one mesh at a time. All slots on the target must share one UV tile."""
    require(uid in data.nodes and "mesh" in data.nodes[uid], f"expected a mesh ID: {uid}")
    target = data.nodes[uid]["mesh"]
    with data.path.open("rb") as stream:
        for index in range(len(data.doc["meshes"])):
            pieces = []
            for group in data.groups(index, True).values():
                data.corners(stream, group, pieces)
            if index == target:
                _texture(pieces)
                triangles = sum(len(faces) for _, faces in pieces)
    data.check_usage()
    return triangles


def _name(stem, used):
    candidate = stem
    count = 1
    while candidate in used:
        count += 1
        candidate = f"{stem}.{count}"
    used.add(candidate)
    return candidate


def _isolate(data, uid):
    """Copy references only where another node still needs the old finish."""
    doc = data.doc
    meshes, materials = doc["meshes"], doc["materials"]
    node = data.nodes[uid]
    index = node["mesh"]
    linked = data.users[index]
    if len(linked) > 1:
        node["mesh"] = len(meshes)
        copy = deepcopy(meshes[index])
        copy["name"] = _name(f"{uid}.paint", {m.get("name") for m in meshes})
        meshes.append(copy)
    target = meshes[node["mesh"]]
    shared = {p["material"] for mesh in meshes if mesh is not target for p in mesh["primitives"]}
    names = {mat["name"] for mat in materials}
    renamed, mapping = {}, {}
    for prim in target["primitives"]:
        old = prim["material"]
        if old not in mapping:
            original = materials[old]["name"]
            mapping[old] = old
            if old in shared:
                mapping[old] = len(materials)
                copy = deepcopy(materials[old])
                copy["name"] = _name(f"{original}.paint.{uid}", names)
                materials.append(copy)
            renamed[original] = materials[mapping[old]]["name"]
        prim["material"] = mapping[old]
    row = data.rows[uid]
    row["materials"] = [renamed[name] for name in row["materials"]]
    return mapping


def _paint(doc, mapping, image, folder, size):
    """Each distinct material keeps its own factors. Identical PNGs can share a texture."""
    doc["images"], doc["textures"] = [], []
    # LINEAR at both scales, no mipmap chain. CLAMP_TO_EDGE on both axes.
    doc["samplers"] = [{"magFilter": 9729, "minFilter": 9729, "wrapS": 33071, "wrapT": 33071}]
    paths, rows, colours, hashes = [], [], {}, {}
    for old, new in mapping.items():
        mat = doc["materials"][new]
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        rgba = pbr.get("baseColorFactor", [1, 1, 1, 1])
        values = _vector(rgba, 4, "baseColorFactor")
        require(all(0 <= v <= 1 for v in values), "baseColorFactor outside [0, 1]")
        rgb = values[:3]
        if rgb not in colours:
            path = folder / f"{new}.png"
            _png(image, rgb, path)
            sha = digest(path)
            if sha not in hashes:
                texture = hashes[sha] = len(paths)
                paths.append(path)
                offset = aligned(size)
                length = path.stat().st_size
                size = offset + length
                view = len(doc["bufferViews"])
                doc["bufferViews"].append({"buffer": 0, "byteOffset": offset, "byteLength": length})
                doc["images"].append({"bufferView": view, "mimeType": "image/png"})
                doc["textures"].append({"sampler": 0, "source": texture})
            colours[rgb] = hashes[sha], sha
        texture, sha = colours[rgb]
        pbr["baseColorFactor"] = [1, 1, 1, rgba[3]]
        pbr["baseColorTexture"] = {"index": texture, "texCoord": 0}
        rows.append(
            {
                "source": doc["materials"][old]["name"],
                "painted": mat["name"],
                "copied": old != new,
                "base_color_factor": rgba,
                "texture": texture,
                "png_sha256": sha,
            }
        )
    doc["buffers"][0]["byteLength"] = size
    return paths, rows


def _write(create, path, data, paths):
    """Retain the entire original BIN chunk, including inter-array and tail padding."""
    header = encode(data.doc, (-1, True, False, False))
    size = aligned(data.doc["buffers"][0]["byteLength"])
    total = 28 + aligned(len(header)) + size
    require(len(header) <= 64 * 1024**2 and total < 2**32, "output exceeds GLB limits")
    with create(path) as dest:
        dest.write(struct.pack("<4sIII4s", b"glTF", 2, total, aligned(len(header)), b"JSON"))
        dest.write(header)
        dest.write(b" " * (-len(header) % 4))
        dest.write(struct.pack("<I4s", size, b"BIN\0"))
        with data.path.open("rb") as src:
            src.seek(data.start)
            shutil.copyfileobj(src, dest, 128 * 1024)
        for png in paths:
            with png.open("rb") as src:
                shutil.copyfileobj(src, dest, 128 * 1024)
            dest.write(b"\0" * (-dest.tell() % 4))
        require(dest.tell() == total, "wrong output size")
    return hashlib.sha256(header).hexdigest()


def _build(create, source, dest, uid, image, folder, result):
    data = _Export(source)
    triangles = _inspect(data, uid)
    users = data.users[data.nodes[uid]["mesh"]]
    mapping = _isolate(data, uid)
    length = source.stat().st_size - data.start
    with _open_image(image) as overlay:
        paths, rows = _paint(data.doc, mapping, overlay, folder, length)
        result["image_size"] = list(overlay.size)
    for path in paths:
        with Image.open(path, formats=["PNG"]) as check:
            require(check.mode == "RGB" and list(check.size) == result["image_size"], "bad RGB map")
            check.load()
    result.update(
        geometry_bytes=length,
        geometry_sha256=digest(source, data.start),
        target_triangles=triangles,
        linked_ids_before=users,
        copied_mesh=len(users) > 1,
        copied_materials=sum(row["copied"] for row in rows),
        images=len(paths),
        materials=rows,
    )
    expected = _write(create, dest, data, paths)
    side = dest.with_suffix(".json")
    if result["copied_materials"]:
        write_json(create, side, {**data.header, "parts": list(data.rows.values())})
    else:
        with data.side.open("rb") as stream, create(side) as out:
            shutil.copyfileobj(stream, out, 128 * 1024)
    return expected


def _hash_span(stream, length):
    digest = hashlib.sha256()
    while length:
        block = stream.read(min(128 * 1024, length))
        require(block, "truncated binary payload")
        digest.update(block)
        length -= len(block)
    return digest.hexdigest()


def _readback(source, output, expected, result):
    doc = read_glb(output)
    require(fingerprint(doc) == expected, "output GLB metadata changed")
    manifest = read_manifest(source.with_suffix(".json"))
    names = {r["source"]: r["painted"] for r in result["materials"]}
    for row in manifest["parts"]:
        if row["id"] == result["id"]:
            row["materials"] = [names[name] for name in row["materials"]]
    require(manifest == read_manifest(output.with_suffix(".json")), "incorrect sidecar")
    stats = audit(doc, manifest)
    start = binary_start(output)
    with output.open("rb") as stream:
        stream.seek(start)
        require(
            _hash_span(stream, result["geometry_bytes"]) == result["geometry_sha256"],
            "source geometry bytes changed",
        )
        hashes = []
        for image in doc["images"]:
            view = doc["bufferViews"][image["bufferView"]]
            stream.seek(start + view["byteOffset"])
            hashes.append(_hash_span(stream, view["byteLength"]))
    for row in result["materials"]:
        require(hashes[row["texture"]] == row["png_sha256"], "embedded PNG bytes changed")
    result.update(
        audit=stats,
        mesh_objects=stats["part_count"],
        unchanged_mesh_objects=stats["part_count"] - 1,
        glb_sha256=digest(output),
        manifest_sha256=digest(output.with_suffix(".json")),
        passed=True,
    )


def apply(source, output, *, uid, image, report=None):
    """Write a fresh GLB/JSON pair and optionally a separate readback report."""
    source, output, image = Path(source), Path(output), Path(image)
    require(source.suffix.lower() == output.suffix.lower() == ".glb", "expected .glb paths")
    require(isinstance(uid, str) and uid, "expected one PCF mesh ID")
    destinations = [output, output.with_suffix(".json")]
    if report is not None:
        report = Path(report)
        require(report.suffix.lower() == ".json", "expected a .json report")
        require(report.resolve() != destinations[1].resolve(), "report conflicts with the sidecar")
        destinations.append(report)
    for path in destinations:
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Choose a new output file: {path}")
    inputs = {"source": source, "source_manifest": source.with_suffix(".json"), "image": image}
    result = {"format": "pcf.decal", "schema_version": 1, "id": uid}
    for key, path in inputs.items():
        result[key + "_sha256"] = digest(path)
    for path in destinations:
        path.parent.mkdir(parents=True, exist_ok=True)
    with outputs() as create:
        try:
            with tempfile.TemporaryDirectory(prefix="pcf-decal-", dir=output.parent) as tmp:
                expected = _build(create, source, output, uid, image, Path(tmp), result)
            _readback(source, output, expected, result)
        except (
            TypeError,
            AttributeError,
            LookupError,
            ArithmeticError,
            struct.error,
            Image.DecompressionBombError,
        ) as exc:
            raise AuditError(f"invalid paint input: {exc}") from exc
        for key, path in inputs.items():
            require(digest(path) == result[key + "_sha256"], f"{key} changed during processing")
        if report is not None:
            write_json(create, report, result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, metavar="SOURCE.glb")
    parser.add_argument("output", type=Path, metavar="NEW.glb")
    parser.add_argument("--id", dest="uid", required=True, metavar="PART_ID")
    parser.add_argument("--image", type=Path, required=True, metavar="USER.png")
    parser.add_argument("--report", type=Path, metavar="FRESH.json")
    args = parser.parse_args(argv)
    try:
        result = apply(**vars(args))
        if not args.report:
            print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError) as exc:
        print(f"Decal failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
