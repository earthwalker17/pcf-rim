# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply an sRGB PNG with straight alpha to one installed PCF Paint part.

Use a clean native layout from paint_cli.py. Each target material must feed
the active surface directly from a Principled BSDF. The PNG controls a mix
of base colours, leaving surface opacity and the other inputs in place.
The result is a native Blender file with one packed copy of the PNG.
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

import component_cli as component  # noqa: E402
import paint_cli as layout  # noqa: E402
from pcf_blend.assembly import flatten  # noqa: E402


def _png(path):
    """Check the PNG header and transparency before asking Blender to decode it."""
    if path.suffix.lower() != ".png" or not path.is_file():
        raise ValueError("Choose an existing PNG overlay")
    with path.open("rb") as stream:
        header = stream.read(33)
        if len(header) != 33 or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
            raise ValueError("Invalid PNG header")
        width, height, _, colour = struct.unpack_from(">IIBB", header, 16)
        transparent = colour in (4, 6)
        while True:
            chunk = stream.read(8)
            if len(chunk) != 8 or not width or not height:
                raise ValueError("Missing PNG image data")
            length, tag = struct.unpack(">I4s", chunk)
            if tag == b"IDAT":
                break
            if tag == b"acTL":
                raise ValueError("Use a single still PNG")
            transparent |= tag == b"tRNS"
            stream.seek(length + 4, 1)
        if not transparent:
            raise ValueError("Use a PNG with an alpha channel or transparency")
    return [width, height]


def _pack(path, digest):
    # Pack the original bytes directly, so there is no external filename to
    # resolve and no colour conversion or PNG re-encoding during the copy.
    name = f"pcf-paint-{digest[:16]}.png"
    image = bpy.data.images.new(name, width=8, height=8, alpha=True)
    image.filepath_raw = "//" + name
    data = path.read_bytes()
    image.pack(data=data, data_len=len(data))
    image.source = "FILE"
    image.colorspace_settings.name = "sRGB"
    image.alpha_mode = "STRAIGHT"
    return image


def _source(socket):
    if not socket.is_linked:
        return None
    links = socket.links
    if len(links) != 1 or not links[0].is_valid or links[0].is_muted:
        raise ValueError(f"Expected a single active connection to {socket.name}")
    return links[0].from_socket


def _base(mat):
    """Resolve the live shader by its output, independent of node names."""
    if mat.use_nodes:
        outputs = [
            n for n in mat.node_tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output
        ]
        if len(outputs) == 1:
            surface = _source(outputs[0].inputs["Surface"])
            if surface and surface.node.type == "BSDF_PRINCIPLED" and not surface.node.mute:
                return surface.node.inputs["Base Color"]
    raise ValueError(f"{mat.name}: expected a direct Principled BSDF surface")


def _coating(mat, image):
    """Insert the mix on a material copy. In RGBA mode sockets 6 and 7 are A and B."""
    base = _base(mat)
    upstream = _source(base)
    tree = mat.node_tree
    x = min(n.location.x for n in tree.nodes)
    y = base.node.location.y
    uv = tree.nodes.new("ShaderNodeUVMap")
    uv.uv_map = layout.LAYER
    uv.location = x - 810, y
    texture = tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.extension = "CLIP"
    texture.location = x - 590, y
    texture.label = "Paint overlay · sRGB"
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MIX"
    mix.clamp_result = False
    mix.location = x - 240, y
    mix.label = "Original + paint"
    mix.inputs[6].default_value = base.default_value
    if upstream:
        tree.links.remove(base.links[0])
        tree.links.new(upstream, mix.inputs[6])
    tree.links.new(uv.outputs["UV"], texture.inputs["Vector"])
    tree.links.new(texture.outputs["Alpha"], mix.inputs[0])
    tree.links.new(texture.outputs["Color"], mix.inputs[7])
    tree.links.new(mix.outputs[2], base)
    tree.nodes.active = texture
    return upstream is not None


def _material(mat, overlay=None):
    """Compare original pins and links, bypassing only the three inserted nodes."""

    def pin(socket):
        value = getattr(socket, "default_value", None)
        if value is not None and not isinstance(value, (str, bool, float, int)):
            value = tuple(value)
        return socket.identifier, value

    skip, links, nodes = set(), [], []
    if mat.use_nodes:
        if overlay:
            mix, tex, uv = overlay
            skip = {mix, tex, uv}
            base = _base(mat)
        for n in mat.node_tree.nodes:
            if n not in skip:
                nodes.append(
                    (
                        n.name,
                        n.bl_idname,
                        n.mute,
                        tuple(map(pin, n.inputs)),
                        tuple(map(pin, n.outputs)),
                    )
                )
        for link in mat.node_tree.links:
            target = link.to_socket
            if overlay and target == mix.inputs[6]:
                target = base
            if link.from_node not in skip and target.node not in skip:
                links.append(
                    (
                        link.from_node.name,
                        link.from_socket.identifier,
                        target.node.name,
                        target.identifier,
                        link.is_muted,
                    )
                )
    return tuple(mat.diffuse_color), mat.metallic, mat.roughness, sorted(nodes), sorted(links)


def _assembly(parts, uid):
    """Keep only plain values across a file open. Hash each mesh once."""
    component._hierarchy(parts)
    objects, geometry, materials = {}, {}, {}
    for key, obj in parts.items():
        shape, sharing = None, None
        if obj.type == "MESH":
            mesh = obj.data
            if mesh not in geometry:
                digest = hashlib.sha256(component._geometry(mesh))
                digest.update(layout._read(mesh.corner_normals, "vector", 3, np.float32))
                geometry[mesh] = digest.digest(), layout._other_layers(mesh)
            shape = geometry[mesh]
            if key != uid:
                sharing = mesh.name, component._materials(mesh)
                for mat in mesh.materials:
                    if mat.name not in materials:
                        materials[mat.name] = _material(mat)
        objects[key] = (
            obj.name,
            obj.type,
            obj.hide_select,
            layout._properties(obj),
            flatten(obj.matrix_local),
            flatten(obj.matrix_world),
            shape,
            sharing,
        )
    return layout._properties(bpy.context.scene), objects, materials


def _prepare(source, staged, uid, png, digest):
    parts = component._open(source, layout=True)
    if uid not in parts or parts[uid].type != "MESH":
        raise ValueError(f"Expected a PCF mesh ID: {uid}")
    layout._inventory(parts)
    obj = parts[uid]
    mesh = obj.data
    if len(mesh.uv_layers) != 1 or mesh.uv_layers[0].name != layout.LAYER:
        raise ValueError(f"{uid}: prepare a {layout.LAYER} UV0 layer first")
    mesh.calc_loop_triangles()
    uv = layout._read(mesh.uv_layers[0].uv, "vector", 2, np.float32)
    layout.verify(uv, layout._read(mesh.loop_triangles, "loops", 3))
    before = _assembly(parts, uid)
    original = {m.name: _material(m) for m in mesh.materials}
    linked = sorted(key for key, other in parts.items() if other.data == mesh)
    image = _pack(png, digest)
    if mesh.users > 1:
        obj.data = mesh.copy()
    copies, rows = {}, []
    for i, mat in enumerate(list(obj.data.materials)):
        if mat not in copies:
            painted = mat.copy()
            painted.name = "Paint · " + mat.name
            copies[mat] = painted, _coating(painted, image)
        painted, connected = copies[mat]
        obj.data.materials[i] = painted
        rows.append({"source": mat.name, "painted": painted.name, "linked_base_color": connected})
    count = sum(other.type == "MESH" for other in parts.values())
    result = {
        "mesh_objects": count,
        "unchanged_mesh_objects": count - 1,
        "linked_ids_before": linked,
        "material_slots": len(rows),
        "materials": rows,
        "uv_sha256": layout._uv_digest(uv),
    }
    component._save(staged)
    return before, original, result


def _overlay(mat, original):
    base = _base(mat)
    output = _source(base)
    if not output or output.node.type != "MIX":
        raise ValueError(f"{mat.name}: missing paint mix")
    mix = output.node
    colour = _source(mix.inputs[7])
    if not colour or colour.node.type != "TEX_IMAGE":
        raise ValueError(f"{mat.name}: missing overlay texture")
    tex = colour.node
    vector = _source(tex.inputs["Vector"])
    if not vector or vector.node.type != "UVMAP":
        raise ValueError(f"{mat.name}: missing UV map")
    uv = vector.node
    if (
        any(n.mute for n in (mix, tex, uv))
        or uv.uv_map != layout.LAYER
        or vector != uv.outputs["UV"]
        or tex.extension != "CLIP"
        or colour != tex.outputs["Color"]
        or _source(mix.inputs[0]) != tex.outputs["Alpha"]
        or mix.data_type != "RGBA"
        or mix.blend_type != "MIX"
        or mix.clamp_result
        or output != mix.outputs[2]
        or tuple(mix.inputs[6].default_value) != tuple(base.default_value)
        or _material(mat, (mix, tex, uv)) != original
    ):
        raise ValueError(f"{mat.name}: changed shader or incorrect alpha mix")
    return tex.image


def _reopen(staged, uid, before, original, result):
    parts = component._open(staged, layout=True)
    if _assembly(parts, uid) != before:
        raise ValueError("Geometry, UVs, installation or an unrelated material changed")
    mesh = parts[uid].data
    rows = result["materials"]
    if mesh.users != 1 or component._materials(mesh) != tuple(r["painted"] for r in rows):
        raise ValueError("Painted mesh is shared or its material slots changed")
    images = {_overlay(mat, original[row["source"]]) for mat, row in zip(mesh.materials, rows)}
    if len(images) != 1 or None in images:
        raise ValueError("Expected one common paint image")
    image = images.pop()
    if (
        not image.packed_file
        or image.source != "FILE"
        or image.colorspace_settings.name != "sRGB"
        or image.alpha_mode != "STRAIGHT"
        or list(image.size) != result["image_size"]
        or not image.has_data
    ):
        raise ValueError("Unable to reopen the packed sRGB overlay")
    result["packed_sha256"] = hashlib.sha256(image.packed_file.data).hexdigest()
    if result["packed_sha256"] != result["image_sha256"]:
        raise ValueError("Packed PNG bytes differ from the input")


def apply(source, output, *, uid, image, report=None):
    """Apply one overlay in a new file and check it before publishing."""
    if not bpy.app.background:
        raise RuntimeError("Run in a fresh background Blender process")
    source = component._path(source)
    output = layout._new(output, ".blend")
    if report is not None:
        report = layout._new(report, ".json")
    png = Path(image).resolve()
    size = _png(png)
    src_hash, image_hash = component._digest(source), component._digest(png)
    with TemporaryDirectory(prefix="pcf-overlay-") as tmp:
        staged = Path(tmp) / "overlay.blend"
        before, original, result = _prepare(source, staged, uid, png, image_hash)
        result.update(
            format="pcf.apply_paint",
            schema_version=1,
            id=uid,
            layer=layout.LAYER,
            source_sha256=src_hash,
            image_sha256=image_hash,
            image_size=size,
        )
        _reopen(staged, uid, before, original, result)
        if component._digest(source) != src_hash or component._digest(png) != image_hash:
            raise ValueError("Source or PNG changed during processing")
        result.update(passed=True, blend_sha256=component._digest(staged))
        files = [(staged, output)]
        if report is not None:
            record = Path(tmp) / "report.json"
            record.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf8")
            files.append((record, report))
        layout._publish(files)
    return result


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, help="New .blend file")
    parser.add_argument("--id", required=True, dest="uid", help="One complete PCF mesh ID")
    parser.add_argument("--image", required=True, type=Path, help="sRGB overlay PNG with alpha")
    parser.add_argument("--report", type=Path, help="New JSON readback report")
    result = apply(**vars(parser.parse_args(argv)))
    print("PCF_APPLY_PAINT_OK", json.dumps(result))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
