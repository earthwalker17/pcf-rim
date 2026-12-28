# SPDX-License-Identifier: MIT
"""Pack a checked PCF paint GLB for local, on-demand access by paint-pack.js.

Run pcf.paint_check first to check the original geometry and UV islands. This
step uses just the resulting GLB. It needs no Blender, NumPy or web server.
"""

import argparse
import base64
import json
import stat
import struct
import sys
from array import array
from pathlib import Path

from .audit import _array, _label, _ref, _vector
from .glb import AuditError, read_glb
from .kit import EMISSION
from .kit_io import binary_start, digest, outputs, require
from .mesh_io import _ATTRS, _objects, _read

_TARGET = 1792 * 1024  # Encoded bytes. A single larger mesh gets its own file.
_END = b"]);\n"


def _json(value):
    # IDs and labels are always string values. No data becomes a property
    # name, script path or executable source fragment.
    data = json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026").encode()


def _material(item):
    name = _label(item.get("name"), "material name")
    pbr = item.get("pbrMetallicRoughness", {})
    require(
        set(item.get("extensions", {})) <= {EMISSION}
        and not any(key.endswith("Texture") for src in (item, pbr) for key in src),
        f"{name}: expected an untextured material",
    )
    rgba = _vector(pbr.get("baseColorFactor", [1, 1, 1, 1]), 4, "baseColorFactor")
    require(all(0 <= x <= 1 for x in rgba), f"{name}: invalid base colour")

    def srgb(x):
        value = 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055
        return f"{round(255 * value):02x}"

    return {"name": name, "color": "#" + "".join(map(srgb, rgba[:3]))}


def _record(stream, start, doc, key, mesh):
    """One base64 block per mesh: three float arrays, uint32 indices and uint16 slots."""
    require(not mesh.get("extensions") and "weights" not in mesh, "unsupported mesh data")
    pos, norm, uv, indices, slots = (bytearray() for _ in range(5))
    materials, lookup = [], {}
    for prim in _array(mesh["primitives"], "primitives", required=True):
        attrs = prim["attributes"]
        require(
            prim.get("mode", 4) == 4
            and not prim.get("extensions")
            and "targets" not in prim
            and attrs.keys() == _ATTRS.keys(),
            "expected uncompressed POSITION, NORMAL and TEXCOORD_0 triangles",
        )
        material = prim["material"]
        item = _ref(doc["materials"], material, "material")
        if material not in lookup:
            require(len(materials) < 65536, "too many material slots")
            lookup[material] = len(materials)
            materials.append(_material(item))
        first = len(pos) // 12
        for name, block in zip(_ATTRS, (pos, norm, uv), strict=True):
            block.extend(_read(stream, start, doc, attrs[name], name))
        require(len(pos) == len(norm) == len(uv) // 8 * 12, "inconsistent attribute counts")
        count = len(pos) // 12 - first
        if "indices" in prim:
            faces = _read(stream, start, doc, prim["indices"], "indices")
            require(max(faces) < count, "index outside primitive")
        else:
            faces = range(count)
        require(len(faces) % 3 == 0, "incomplete triangle")
        shifted = array("I", (first + i for i in faces))
        if sys.byteorder != "little":
            shifted.byteswap()
        indices.extend(shifted.tobytes())
        slots.extend(struct.pack("<H", lookup[material]) * (len(faces) // 3))
    triangles = len(slots) // 2
    head = _json([key, len(pos) // 12, triangles, materials])
    payload = base64.b64encode(b"".join((pos, norm, uv, indices, slots)))
    return head[:-1] + b',"' + payload + b'"]', triangles


def _emit(glb, accept):
    """Canonical byte stream for a fresh output or an independent verification run."""
    path = Path(glb)
    require(array("I").itemsize == 4, "expected a 32-bit unsigned integer array")
    require(path.suffix.lower() == ".glb", "expected a GLB")
    doc = read_glb(path)
    require(doc.get("buffers"), "expected embedded geometry")
    start, sha = binary_start(path), digest(path)
    try:
        entries = _objects(doc)
    except ArithmeticError as exc:
        raise AuditError("GLB transform overflow") from exc
    lengths, packs, total = [], 1, 0

    def prefix():
        return bytearray(f'globalThis.PcfPaintPack.register("{sha}",{packs},['.encode())

    def emit_pack():
        packet.extend(_END)
        accept(f"parts-{packs:04d}.js", packet)
        return len(packet)

    packet = prefix()
    with path.open("rb") as stream:
        for key, mesh in enumerate(doc["meshes"]):
            try:
                data, triangles = _record(stream, start, doc, key, mesh)
            except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as exc:
                raise AuditError(f"mesh {key}: {exc}") from exc
            if key:
                if len(packet) + 1 + len(data) + len(_END) > _TARGET:
                    total += emit_pack()
                    packs += 1
                    packet = prefix()
                else:
                    packet.extend(b",")
            packet.extend(data)
            del data
            lengths.append((triangles, packs))
    total += emit_pack()
    for row in entries:
        row["triangles"], row["pack"] = lengths[row["key"]]
    # CommonJS supplies its own module path. Browsers use currentScript.src.
    catalog = (
        f'globalThis.PcfPaintPack.catalog("{sha}",'.encode()
        + _json(entries)
        + b',typeof __filename==="string"?__filename:"");\n'
    )
    accept("catalog.js", catalog)
    return dict(
        glb_sha256=sha,
        entries=len(entries),
        meshes=len(lengths),
        triangles=sum(r["triangles"] for r in entries),
        distinct_triangles=sum(n for n, _ in lengths),
        packs=packs,
        bytes=total + len(catalog),
    )


def write(glb: Path, out: Path) -> dict:
    """Create a dedicated, new data directory under an existing parent."""
    out = Path(out)
    with outputs(out) as create:

        def save(name, data):
            with create(out / name) as dest:
                dest.write(data)

        return _emit(glb, save)


def _plain(path, expected):
    info = path.lstat()
    linked = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    require(expected(info.st_mode) and not linked, f"unexpected file type: {path.name}")
    return info.st_size


def verify(glb: Path, out: Path) -> dict:
    """Rebuild each expected byte from the GLB without executing or trusting any script."""
    out = Path(out)
    _plain(out, stat.S_ISDIR)
    remaining = {entry.name for entry in out.iterdir()}

    def check(name, data):
        require(name in remaining, f"missing {name}")
        remaining.remove(name)
        path = out / name
        require(_plain(path, stat.S_ISREG) == len(data), f"wrong size for {name}")
        with path.open("rb") as stream:
            require(stream.read(len(data) + 1) == data, f"content mismatch in {name}")

    stats = _emit(glb, check)
    if remaining:
        raise AuditError(f"unexpected file in data directory: {min(remaining)!r}")
    return stats


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("write", "verify"))
    parser.add_argument("glb", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args(argv)
    try:
        operation = write if args.command == "write" else verify
        print(json.dumps(operation(args.glb, args.out), indent=2))
    except (OSError, ValueError) as error:
        print(f"Paint pack failed: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
