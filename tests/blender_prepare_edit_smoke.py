# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with python tools/run_blender.py --threads 1 tests/blender_prepare_edit_smoke.py."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "blender"), str(ROOT / "examples")]

import component_cli as cli  # noqa: E402
import merge_edits as merge  # noqa: E402
import prepare_edit as edit  # noqa: E402
from access_cover import build  # noqa: E402
from pcf_blend import clean_scene  # noqa: E402

PART, OTHER = "lid.screw.02", "lid.screw.01"


def studio(path):
    scene = clean_scene()
    parts = build()
    mesh = parts[PART].data
    layer = mesh.uv_layers.new(name="Mapping")
    layer.data[0].uv = (0.38, 0.12)
    mesh.edges[0].use_seam = True
    mesh.edges[1].use_edge_sharp = True
    mesh.attributes.new("Scuff", "FLOAT", "POINT").data[0].value = 0.73
    mesh["paint_set"] = 4
    tree = bpy.data.materials["Steel"].node_tree
    group = tree.nodes.new("ShaderNodeGroup")
    group.node_tree = bpy.data.node_groups.new("Finish", "ShaderNodeTree")
    group.node_tree.nodes.new("ShaderNodeTexCoord").object = parts["port"]
    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Lens"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    note = bpy.data.texts.new("Lighting notes")
    note.use_fake_user = True
    bpy.context.view_layer.update()
    cli._save(path)


def check(folder):
    paths = [folder / (key + ".blend") for key in ("scene", "parts", "branch", "return", "done")]
    src, plain, single, changed, out = paths
    rejected = folder / "refused.blend"
    studio(src)
    sha = cli._digest(src)
    expect = TestCase().assertRaises
    with expect(ValueError):
        cli.extract(src, [(PART, rejected)])
    assert not rejected.exists()
    details = edit.prepare(src, plain)
    assert details["source_sha256"] == sha and details["objects"] == 11
    before = cli._digest(plain)
    with expect(ValueError):
        edit.prepare(src, plain)
    parts = cli._open(plain)
    assert len(parts) == 13 and not bpy.data.texts and not bpy.data.cameras
    assert not bpy.data.node_groups and not bpy.data.materials["Steel"].node_tree
    assert bpy.context.scene[edit.ORIGIN] == sha
    assert parts[PART].data.users == 8
    original = cli._geometry(parts[PART].data)
    assert parts[PART].data == parts[OTHER].data
    cli.extract(plain, [(PART, single)])
    with expect(ValueError):
        edit.prepare(single, rejected)
    obj = cli._open(single)[PART]
    obj.data.vertices[0].co.z += 0.0001
    obj.data.update()
    expected = cli._geometry(obj.data)
    cli._save(changed)
    merge.merge(plain, [(changed, PART)], out, onto=src)
    parts = cli._open(out)
    assert original != expected and expected == cli._geometry(parts[PART].data)
    assert original == cli._geometry(parts[OTHER].data) and parts[OTHER].data.users == 7
    assert parts[PART].data.attributes["Scuff"].data[0].value > 0.72
    assert parts[PART].data.edges[0].use_seam and parts[PART].data.edges[1].use_edge_sharp
    assert parts[PART].data["paint_set"] == 4 and parts[PART].data.uv_layers["Mapping"]
    assert bpy.data.node_groups["Finish"].nodes[0].object == parts["port"]
    assert bpy.context.scene.camera.name == "Camera" and bpy.data.texts["Lighting notes"]
    assert before == cli._digest(plain) and sha == cli._digest(src)
    parts[OTHER].location.z += 1
    bpy.context.view_layer.update()
    moved = folder / "moved.blend"
    cli._save(moved)
    with expect(ValueError):
        edit.prepare(moved, rejected)
    assert not rejected.exists()
    clean_scene()


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Use the background launcher")
    with TemporaryDirectory() as tmp:
        check(Path(tmp))
    print("PCF_PREPARE_OK editing source, linked meshes and installed shader groups")
