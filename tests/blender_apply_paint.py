# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with python tools/run_blender.py --threads 1 tests/blender_apply_paint.py."""

import json
import struct
import sys
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "blender"))

import apply_paint as overlay  # noqa: E402
import component_cli as component  # noqa: E402
import paint_cli as layout  # noqa: E402
from pcf_blend import Assembly, Geo, clean_scene  # noqa: E402
from pcf_blend.assembly import flatten  # noqa: E402

TARGET = "clip.b"


def fixture(path):
    """Three linked clips, two finishes and a separate plate sharing one finish."""
    clean_scene()
    assembly = Assembly({"Paint": ("305080", 0.45, 0.31), "Grip": ("c09052", 0.12, 0.61)})
    assembly.group("mount", None, (0.0, 0.0, 0.0))
    clip = Geo().box((0, 0, 0), (0.4, 0.25, 0.12), "Paint")
    clip.box((0, 0, 0.1), (0.18, 0.2, 0.08), "Grip")
    assembly.part("clip.a", "mount", clip)
    assembly.copy(TARGET, "clip.a", offset=(0.5, 0, 0))
    assembly.copy("clip.c", "clip.a", offset=(1, 0, 0))
    assembly.part("plate", "mount", Geo().box((0.5, 0, -0.1), (1.5, 0.32, 0.08), "Paint"))
    parts = assembly.finish()
    parts["mount"].rotation_euler = (0.05, -0.1, 0.2)
    bpy.context.view_layer.update()
    parts["mount"]["pcf_mount"] = flatten(parts["mount"].matrix_basis)
    tree = assembly.materials["Paint"].node_tree
    bs = next(node for node in tree.nodes if node.type == "BSDF_PRINCIPLED")
    bs.name = "Coated surface"
    colour = tree.nodes.new("ShaderNodeRGB")
    colour.outputs[0].default_value = (0.1, 0.2, 0.35, 1.0)
    tree.links.new(colour.outputs[0], bs.inputs["Base Color"])
    roughness = tree.nodes.new("ShaderNodeValue")
    roughness.outputs[0].default_value = 0.25
    tree.links.new(roughness.outputs[0], bs.inputs["Roughness"])
    component._save(path)


def png(alpha=True, orientation=None):
    """Tiny truecolour test image with clear, translucent and opaque pixels."""

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    metadata = b""
    if orientation:
        data = b"II*\x00" + struct.pack("<IHHHII4x", 8, 1, 274, 3, 1, orientation)
        metadata = chunk(b"eXIf", data)
    pixels = [(255, 0, 0, 0), (0, 255, 0, 128), (0, 0, 255, 255)]
    row = b"\0" + b"".join(bytes(pixel if alpha else pixel[:3]) for pixel in pixels)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 3, 2, 8, 6 if alpha else 2, 0, 0, 0))
        + chunk(b"sRGB", b"\0")
        + metadata
        + chunk(b"IDAT", zlib.compress(row * 2))
        + chunk(b"IEND", b"")
    )


def snapshot(parts):
    out = {}
    for uid, obj in parts.items():
        shape = None
        if obj.type == "MESH":
            shape = component._geometry(obj.data), layout._other_layers(obj.data)
        out[uid] = obj["pcf_parent"], tuple(obj["pcf_mount"]), flatten(obj.matrix_world), shape
    return out


def check_shaders(parts, data):
    original, painted = parts["clip.a"].data, parts[TARGET].data
    assert original == parts["clip.c"].data and original.users == 2
    assert painted != original and painted.users == 1
    assert len(original.materials) == len(painted.materials) == 2
    assert parts["plate"].data.materials[0] == bpy.data.materials["Paint"]
    assert set(original.materials) == {bpy.data.materials[k] for k in ("Paint", "Grip")}
    images = set()
    for base, clone in zip(original.materials, painted.materials):
        assert base != clone and clone.node_tree != base.node_tree
        assert not any(n.type == "TEX_IMAGE" for n in base.node_tree.nodes)
        original_bs = next(n for n in base.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bs = clone.node_tree.nodes[original_bs.name]
        mix = bs.inputs["Base Color"].links[0].from_node
        assert mix.type == "MIX" and mix.data_type == "RGBA" and mix.blend_type == "MIX"
        assert mix.inputs[7].links[0].from_socket.name == "Color"
        image_node = mix.inputs[7].links[0].from_node
        assert mix.inputs[0].links[0].from_socket == image_node.outputs["Alpha"]
        assert image_node.inputs["Vector"].links[0].from_node.uv_map == "PCF Paint"
        images.add(image_node.image)
        assert not bs.inputs["Alpha"].is_linked and bs.inputs["Alpha"].default_value == 1
        for name in ("Metallic", "Roughness", "Emission Strength"):
            assert bs.inputs[name].default_value == original_bs.inputs[name].default_value
        if base.name == "Paint":
            assert mix.inputs[6].links[0].from_node.type == "RGB"
            assert bs.inputs["Roughness"].links[0].from_socket.default_value == 0.25
        else:
            assert not mix.inputs[6].is_linked
            assert tuple(mix.inputs[6].default_value) == tuple(
                original_bs.inputs["Base Color"].default_value
            )
    assert len(images) == 1
    image = images.pop()
    assert image.packed_file.data == data and image.filepath.startswith("//")
    assert image.colorspace_settings.name == "sRGB" and image.alpha_mode == "STRAIGHT"
    assert list(image.size) == [3, 2]
    assert [round(image.pixels[i] * 255) for i in (3, 7, 11)] == [0, 128, 255]


def rejected(reason, source, output, image, uid=TARGET, **options):
    try:
        overlay.apply(source, output, uid=uid, image=image, **options)
    except ValueError as exc:
        assert reason in str(exc), exc
    else:
        raise AssertionError(f"Expected rejection containing {reason!r}")


def check(folder):
    raw, source = folder / "clips.blend", folder / "layout.blend"
    output, report = folder / "new.blend", folder / "new.json"
    art = folder / "user-art.png"
    fixture(raw)
    layout.paint(raw, source)
    initial = snapshot(component._open(source))
    data = png()
    art.write_bytes(data)
    digest, image_hash = component._digest(source), component._digest(art)
    overlay.main(
        [str(source), str(output), "--id", TARGET, "--image", str(art), "--report", str(report)]
    )
    result = json.loads(report.read_bytes())
    assert result["passed"] and result["id"] == TARGET
    assert result["source_sha256"] == digest and result["blend_sha256"] == component._digest(output)
    assert result["image_sha256"] == result["packed_sha256"] == image_hash
    assert result["linked_ids_before"] == ["clip.a", TARGET, "clip.c"]
    assert result["mesh_objects"] == 4 and result["unchanged_mesh_objects"] == 3
    assert result["material_slots"] == 2 and result["image_size"] == [3, 2]
    assert {r["source"]: r["linked_base_color"] for r in result["materials"]} == {
        "Grip": False,
        "Paint": True,
    }
    assert folder.name not in str(result) and art.name not in str(result)
    assert art.read_bytes() == data

    # The original file is unavailable on the second open.
    moved = art.rename(folder / "elsewhere.png")
    parts = component._open(output, layout=True)
    assert snapshot(parts) == initial
    check_shaders(parts, data)
    fresh = folder / "another.blend"
    result = overlay.apply(source, fresh, uid="plate", image=moved)
    assert result["linked_ids_before"] == ["plate"] and result["material_slots"] == 1
    parts = component._open(fresh)
    assert parts["clip.a"].data == parts[TARGET].data == parts["clip.c"].data
    assert parts["plate"].data.materials[0] != bpy.data.materials["Paint"]
    assert snapshot(parts) == initial

    # Pixel coordinates, including the left/right alpha pattern, refer to
    # stored scanlines. A metadata transform must not move paint on the mesh.
    oriented = folder / "oriented.blend"
    tagged = png(orientation=6)
    art.write_bytes(tagged)
    overlay.apply(source, oriented, uid=TARGET, image=art)
    check_shaders(component._open(oriented, layout=True), tagged)

    refused, log = folder / "refused.blend", folder / "refused.json"
    rejected("new .blend", source, source, moved)
    rejected("new .blend", source, output, moved)
    rejected("new .json", source, refused, moved, report=report)
    rejected("mesh ID", source, refused, moved, uid="mount")
    rejected("mesh ID", source, refused, moved, uid="missing")
    rejected("UV0", raw, refused, moved)
    art.write_bytes(png(alpha=False))
    rejected("alpha channel", source, refused, art)
    art.write_bytes(b"invalid")
    rejected("PNG header", source, refused, art)
    with patch.object(overlay, "_reopen", side_effect=ValueError("readback failure")):
        rejected("readback failure", source, refused, moved, report=log)
    assert not refused.exists() and not log.exists()
    assert component._digest(source) == digest and component._digest(moved) == image_hash
    clean_scene()


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Run in a fresh background Blender process")
    with TemporaryDirectory() as tmp:
        check(Path(tmp))
    print("PCF_APPLY_PAINT_SMOKE_OK: isolated overlays, alpha mix, original links and packed PNG")
