# SPDX-License-Identifier: GPL-3.0-or-later
"""Make a verified editing source from a local PCF studio scene.

Keep its geometry and simple viewport colours. Use this file as the
extraction source and merge the edits back with merge_edits.py --onto.
"""

import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import component_cli as component  # noqa: E402
import merge_edits as merge  # noqa: E402

ORIGIN = "pcf_edit_source_sha256"


def _neutralize(parts):
    """Leave shader dependencies in the input. Never save the input session."""
    meshes = {obj.data for obj in parts.values() if obj.type == "MESH"}
    if not meshes:
        raise ValueError("Expected an installed assembly with meshes")
    mapped = {}
    for mesh in meshes:
        component._materials(mesh)
        for i, material in enumerate(list(mesh.materials)):
            if material not in mapped:
                name = material.name
                material.name = "__pcf_original__"
                if material.name == name:
                    material.name = "__pcf_discard__"
                plain = bpy.data.materials.new(name)
                if plain.name != name:
                    raise ValueError(f"Could not retain material name {name}")
                plain.diffuse_color = material.diffuse_color
                plain.roughness = material.roughness
                plain.metallic = material.metallic
                mapped[material] = plain
            mesh.materials[i] = mapped[material]
    return len(mapped)


def _record(parts):
    names = {}
    for uid, obj in parts.items():
        if obj.get(component.ANCHOR):
            raise ValueError("An empty component anchor is not an installed part")
        names[uid] = obj.name
    keys = set(parts)
    meshes = {uid for uid in keys if parts[uid].type == "MESH"}
    return {
        "names": names,
        "frames": component._records(parts, keys, set()),
        "sharing": merge._sharing(parts, keys),
        "uv": component._layouts(parts, keys),
        "details": merge._details(parts, meshes),
        "colours": {
            mat.name: (tuple(mat.diffuse_color), mat.roughness, mat.metallic)
            for mesh in {parts[uid].data for uid in meshes}
            for mat in mesh.materials
        },
    }


def _verify(path, before, digest):
    parts = component._open(path)
    scene = bpy.context.scene
    if (
        scene.get(ORIGIN) != digest
        or component.ROOT in scene
        or len(bpy.data.scenes) != 1
        or set(bpy.data.objects) != set(parts.values())
        or bpy.data.texts
        or bpy.data.node_groups
        or bpy.data.cameras
        or bpy.data.lights
        or any(m.node_tree for m in bpy.data.materials)
    ):
        raise ValueError("Unexpected data in the editing source")
    component._hierarchy(parts)
    component._check(parts, parts)
    after = _record(parts)
    component._compare(None, before["frames"], after["frames"])
    component._check_layouts(before["uv"], after["uv"], ())
    merge._check_details(before["details"], after["details"])
    for key in ("names", "sharing", "colours"):
        if after[key] != before[key]:
            raise ValueError(f"Changed {key} in the editing source")


def prepare(source, output):
    if not bpy.app.background:
        raise RuntimeError("Use the background launcher in a new process")
    src = component._path(source)
    target = component._path(output, output=True)
    digest = component._digest(src)
    parts = component._open(src)
    inputs = [(src, digest)]
    component._check_revisions(inputs)
    if component.ROOT in bpy.context.scene:
        raise ValueError("Use a full installed assembly, not an extracted component")
    children = component._hierarchy(parts)
    if not children.get(""):
        raise ValueError("Missing assembly root")
    first = min(children[""])
    # Count and hash before substitution. Check the actual ID dependencies
    # with the same allow-list as extraction once the nodes are out of scope.
    before = _record(parts)
    materials = _neutralize(parts)
    component._check(parts, parts)
    with TemporaryDirectory() as tmp:
        stage = Path(tmp) / "parts.blend"
        ready = Path(tmp) / "source.blend"
        component._stage(stage, parts, first, set(parts), set(), digest)
        del parts
        bpy.ops.wm.read_factory_settings(use_empty=True)
        copies = component._open(stage)
        scene = bpy.context.scene
        for key in (component.FORMAT, component.ROOT, component.SOURCE):
            del scene[key]
        scene.name = "PCF  |  Editing source"
        scene[ORIGIN] = digest
        for uid, obj in copies.items():
            obj.name = before["names"][uid]
        component._frame(copies, first)
        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        copies[first].select_set(True)
        component._save(ready)
        del copies, scene
        _verify(ready, before, digest)
        component._publish_all([(ready, target)], inputs)
    return dict(
        nodes=len(before["frames"]),
        objects=len(before["details"]),
        materials=materials,
        source_sha256=digest,
    )


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Installed PCF studio scene")
    parser.add_argument("output", type=Path, help="New .blend for component extraction")
    args = parser.parse_args(argv)
    print("PCF_EDIT_SOURCE", prepare(args.source, args.output))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
