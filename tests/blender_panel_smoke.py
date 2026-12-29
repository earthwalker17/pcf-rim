# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with python tools/run_blender.py --threads 1 tests/blender_panel_smoke.py."""

import math
import runpy
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "blender" / "pcf_panel.py"
sys.path[:0] = [str(ROOT / "examples"), str(ROOT / "src")]

from pcf.audit import audit_files


def activate(obj):
    view = bpy.context.view_layer
    for other in bpy.context.selected_objects:
        other.select_set(False)
    obj.select_set(True)
    view.objects.active = obj


def check_find(panel, parts, other):
    """Exact lookup works without a PCF selection or a live viewport."""
    context = bpy.context
    view = context.view_layer
    wm = context.window_manager
    uid = "lid.screw.02"
    target = parts[uid]
    neighbour = parts["lid.screw.01"]
    find = bpy.ops.pcf.find

    def rejected(query, reason, reveal=False):
        before = view.objects.active, set(context.selected_objects)
        try:
            panel["_select_match"](context, parts, query, reveal)
        except ValueError as exc:
            assert reason in str(exc), str(exc)
        else:
            raise AssertionError(f"Unexpected selection for {query!r}")
        assert before == (view.objects.active, set(context.selected_objects))

    activate(other)
    neighbour.select_set(True)
    assert find.poll() and not wm.pcf_find_reveal
    rejected("  ", "complete")
    rejected("lid.screw", "full ID")
    rejected(uid.upper(), "case")
    saved_name = target.name
    target.name = "Renamed object"
    rejected(target.name, "full ID")
    wm.pcf_find_id = "  " + uid + "  "
    assert find() == {"FINISHED"}
    assert view.objects.active == target and set(context.selected_objects) == {target}
    target.name = saved_name

    # A group is itself a valid match. A background run skips framing.
    assert find(part_id="lid", frame=True) == {"FINISHED"}
    assert view.objects.active == parts["lid"] and set(context.selected_objects) == {parts["lid"]}
    target.hide_set(True)
    neighbour.hide_set(True)
    target.hide_render = True
    rejected(uid, "Reveal Hidden Match")
    assert target.hide_get()
    wm.pcf_find_reveal = True
    assert find() == {"FINISHED"}
    wm.pcf_find_reveal = False
    assert not target.hide_get() and target.hide_render and neighbour.hide_get()
    assert view.objects.active == target and target.data == neighbour.data
    target.hide_render = False
    neighbour.hide_set(False)

    # A view-layer restriction is never lifted by per-object reveal.
    activate(other)
    target.hide_select = True
    rejected(uid, "selection", True)
    assert target.hide_select
    target.hide_select = False
    collection = view.layer_collection.children[target.users_collection[0].name]
    target.hide_set(True)
    collection.hide_viewport = True
    view.update()
    rejected(uid, "collection", True)
    assert collection.hide_viewport
    collection.hide_viewport = False
    view.update()
    assert target.hide_get()
    target.hide_set(False)
    collection.exclude = True
    view.update()
    rejected(uid, "collection", True)
    assert collection.exclude
    collection.exclude = False
    view.update()
    assert find(part_id="lid") == {"FINISHED"}
    wm.pcf_find_id = ""


def check(panel, folder):
    from access_cover import build
    from pcf_blend import clean_scene, index_parts
    from pcf_blend.exchange import export

    clean_scene()
    parts = build()
    view = bpy.context.view_layer
    ops = bpy.ops.pcf
    uid = "lid.screw.02"
    screw, linked, lid = parts[uid], parts["lid.screw.01"], parts["lid"]
    other = bpy.data.objects.new("Unrelated", None)
    bpy.context.scene.collection.objects.link(other)
    view.update()
    activate(lid)
    snapshot = {key: obj.matrix_world.copy() for key, obj in parts.items()}
    panel["register"]()
    assert index_parts() == parts and view.objects.active == lid
    assert all(obj.matrix_world == snapshot[key] for key, obj in parts.items())
    assert all("UNDO" in cls.bl_options for cls in panel["_CLASSES"][:4])
    check_find(panel, parts, other)
    assert index_parts() == parts and view.objects.active == lid
    assert all(obj.matrix_world == snapshot[key] for key, obj in parts.items())

    screw["pcf_evidence"] = "inferred"
    assert ops.visibility(action="HIDE") == {"FINISHED"}
    assert screw.hide_get() and not linked.hide_get() and not screw.hide_render
    filtered = folder / "filtered.glb"
    assert ops.export_branch(filepath=str(filtered), omit_inferred=True) == {"FINISHED"}
    assert audit_files(filtered, filtered.with_suffix(".json"))["node_count"] == 9
    assert screw.hide_get() and view.objects.active == lid
    assert ops.visibility(action="SHOW") == {"FINISHED"} and not screw.hide_get()
    assert ops.visibility(action="ISOLATE") == {"FINISHED"}
    assert not screw.hide_get() and not lid.hide_get() and parts["port.frame"].hide_get()
    assert not other.hide_get()
    other.hide_set(True)
    assert ops.visibility(action="ALL") == {"FINISHED"}
    assert all(not obj.hide_get() for obj in parts.values()) and other.hide_get()
    other.hide_set(False)
    screw["pcf_evidence"] = "example"

    # A boolean or face deletion may leave an unreferenced material slot.
    # External readers only see the materials that actually have primitives.
    plate = parts["lid.panel"]
    stale = bpy.data.materials.new("Removed finish")
    plate.data.materials.append(stale)
    manifest = export(folder / "installed.glb")
    row = next(item for item in manifest["parts"] if item["id"] == "lid.panel")
    assert stale.name not in row["materials"] and set(row["materials"]) == {
        "Enamel",
        "Marking",
        "Steel",
    }
    assert plate.data.materials[-1] == stale
    installed = folder / "installed.json"
    assert audit_files(folder / "installed.glb", installed)["node_count"] == len(parts)

    activate(screw)
    assert screw.data == linked.data and linked.data.users == 8
    assert ops.split() == {"FINISHED"}
    assert screw.data != linked.data and screw["pcf_id"] == uid
    assert not ops.split.poll() and screw.data.users == 1 and linked.data.users == 7
    screw.data.vertices[0].co.y -= 0.002
    screw.data.update()
    edited = screw.data.vertices[0].co.copy()

    # Local X points along world Y. Non-unit scale should leave the distance intact.
    lid.rotation_euler.z = math.pi / 2
    screw.scale.x = 2
    view.update()
    start = screw.matrix_world.translation.copy()
    assert ops.detach(axis="X", distance=0.125) == {"FINISHED"}
    assert screw.parent is None and screw["pcf_parent"] == "lid"
    assert (screw.matrix_world.translation - start - Vector((0, 0.125, 0))).length < 1e-5
    assert ops.restore(all_parts=False) == {"FINISHED"}
    assert screw.parent == lid and abs(lid.rotation_euler.z - math.pi / 2) < 1e-5
    assert ops.restore(all_parts=True) == {"FINISHED"}
    assert all(obj.matrix_world == snapshot[key] for key, obj in parts.items())

    activate(lid)
    assert ops.detach(axis="Y", distance=-0.25) == {"FINISHED"}
    assert lid.parent is None and screw.parent == lid
    delta = screw.matrix_world.translation - snapshot[uid].translation
    assert (delta - Vector((0, -0.25, 0))).length < 1e-5
    other.select_set(True)
    branch = folder / "lid.glb"
    assert ops.export_branch(filepath=str(branch)) == {"FINISHED"}
    report = audit_files(branch, branch.with_suffix(".json"), installed_path=installed)
    assert report["installation_checked"] == 10 and report["part_count"] == 9
    assert view.objects.active == lid and other.select_get() and lid.select_get()
    assert lid.parent is None and screw.parent == lid
    assert (screw.matrix_world.translation - snapshot[uid].translation - delta).length < 1e-5

    # A pre-existing JSON alone must also block writing the GLB.
    sentinel = folder / "occupied.json"
    sentinel.write_text("keep", encoding="utf-8")
    try:
        panel["_write_branch"](sentinel.with_suffix(".glb"), parts, "lid", False)
    except ValueError as exc:
        assert "new name" in str(exc)
    else:
        raise AssertionError("Expected a destination conflict")
    assert sentinel.read_text(encoding="utf-8") == "keep"
    assert not sentinel.with_suffix(".glb").exists()

    activate(other)
    assert ops.restore(all_parts=True) == {"FINISHED"}
    assert all(obj.matrix_world == snapshot[key] for key, obj in parts.items())
    assert screw.data.vertices[0].co == edited
    path = str(folder / "panel.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path, check_existing=False) == {"FINISHED"}
    assert bpy.ops.wm.open_mainfile(filepath=path, load_ui=False, use_scripts=False) == {"FINISHED"}
    bpy.context.view_layer.update()
    reopened = index_parts()
    assert reopened[uid].parent == reopened["lid"] and reopened[uid].data.users == 1
    assert reopened[uid].data.vertices[0].co == edited
    assert reopened["lid.screw.01"].data.users == 7
    assert all(obj.matrix_world == snapshot[key] for key, obj in reopened.items())


def main():
    if not bpy.app.background:
        raise RuntimeError("Use a fresh background Blender process for this test")
    paths = list(sys.path)
    previous_flag = sys.dont_write_bytecode
    initial = set(bpy.context.scene.objects)
    panel = runpy.run_path(str(PANEL), run_name="__main__")
    try:
        assert panel["_error"] is None, panel["_error"]
        assert set(bpy.context.scene.objects) == initial and sys.path == paths
        assert sys.dont_write_bytecode == previous_flag
        with TemporaryDirectory() as directory:
            check(panel, Path(directory))
    finally:
        panel["unregister"]()
    assert not hasattr(bpy.types, "PCF_PT_assembly")
    assert not hasattr(bpy.types.WindowManager, "pcf_find_id")
    assert not hasattr(bpy.types.WindowManager, "pcf_find_reveal")
    print("PCF_PANEL_OK: ID lookup, visibility, split, offset, restore, branch audit, reopen")


if __name__ == "__main__":
    main()
