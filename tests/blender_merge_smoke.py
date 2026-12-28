# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with python tools/run_blender.py --threads 1 tests/blender_merge_smoke.py."""

import sys
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "blender"), str(ROOT / "examples")]

import component_cli as cli  # noqa: E402
import merge_edits as merging  # noqa: E402
from access_cover import build  # noqa: E402
from pcf_blend import clean_scene, make_unique  # noqa: E402
from pcf_blend.assembly import flatten  # noqa: E402

FIRST, SECOND, THIRD = "lid.screw.02", "lid.screw.05", "lid.screw.08"
PEER = "lid.screw.01"
PANEL, FRAME, SEAL = "lid.panel", "port.frame", "port.seal"


def _snapshot(parts):
    """Keep only plain values, since each open discards the current Blender database."""
    result = {}
    for key, obj in parts.items():
        mesh = obj.data if obj.type == "MESH" else None
        frame = (
            obj.name,
            obj.type,
            obj.parent["pcf_id"] if obj.parent else "",
            obj["pcf_parent"],
            tuple(obj["pcf_mount"]),
            tuple(flatten(obj.matrix_world)),
            obj["pcf_evidence"],
            obj.get("pcf_role"),
            tuple(sorted(c.name for c in obj.users_collection)),
            cli._materials(mesh) if mesh else (),
        )
        result[key] = (frame, mesh.name if mesh else None, cli._geometry(mesh) if mesh else None)
    return result


def _source(full, stale):
    scene = clean_scene()
    parts = build()
    parts["port"].rotation_euler = (0.07, -0.12, 0.19)
    bpy.context.view_layer.update()
    parts["port"]["pcf_mount"] = flatten(parts["port"].matrix_basis)
    # Exercise a mesh ancestor that becomes an empty anchor in the seal region.
    seal, frame = parts[SEAL], parts[FRAME]
    local = frame.matrix_world.inverted() @ seal.matrix_world
    seal.parent = frame
    seal.matrix_parent_inverse = Matrix.Identity(4)
    seal.matrix_basis = local
    seal["pcf_parent"] = FRAME
    seal["pcf_mount"] = flatten(seal.matrix_basis)
    note = bpy.data.texts.new("Assembly notes")
    note.write("Retain this workshop note.")
    note.use_fake_user = True
    bpy.context.view_layer.update()
    cli._save(full)
    scene["revision"] = "second"
    cli._save(stale)
    assert cli._digest(full) != cli._digest(stale)
    return _snapshot(cli._open(full))


def _edit(obj, distance, *, face=False):
    mesh = make_unique(obj).data
    assert mesh.users == 1
    before = cli._geometry(mesh)
    if distance:
        mesh.vertices[0].co.z += distance
    if face:
        assert len(mesh.materials) == 2
        mesh.polygons[0].material_index = 1 - mesh.polygons[0].material_index
    mesh.update()
    changed = cli._geometry(mesh)
    assert changed != before
    return changed


def _roughness():
    tree = bpy.data.materials["Steel"].node_tree
    return tree.nodes["Principled BSDF"].inputs["Roughness"]


def _edits(folder, source):
    single, kit = folder / "one.blend", folder / "kit"
    first, pair, seal = (folder / name for name in ("first.blend", "pair.blend", "seal.blend"))
    cli.extract(source, [(FIRST, single)])
    cli.partition(source, kit, ["port", "lid", SEAL])
    changed = {}

    parts = cli._open(kit / f"{SEAL}.blend")
    assert parts[FRAME].type == "EMPTY" and parts[FRAME][cli.ANCHOR]
    changed[SEAL] = _edit(parts[SEAL], 0.0003)
    cli._save(seal)

    parts = cli._open(single)
    changed[FIRST] = _edit(parts[FIRST], -0.001, face=True)
    _roughness().default_value = 0.93
    cli._save(first)
    parts["port"].location.y += 0.125
    bpy.context.view_layer.update()
    cli._save(folder / "moved.blend")

    parts = cli._open(kit / "lid.blend")
    assert parts[PEER].data.users == 8 and parts[FIRST].data == parts[SECOND].data
    changed[SECOND] = _edit(parts[SECOND], 0.0008)
    # A face reassignment alone is an edit, even with the same vertex positions.
    changed[THIRD] = _edit(parts[THIRD], 0, face=True)
    assert parts[PEER].data.users == 6
    _roughness().default_value = 0.81
    note = bpy.data.texts.new("Local preview")
    note.use_fake_user = True
    cli._save(pair)
    # FIRST is also present in this branch. Its separate declaration in another
    # file cannot authorise an extra local edit here.
    _edit(parts[FIRST], 0.0015)
    cli._save(folder / "overlap.blend")
    return first, pair, seal, changed


def _studio(folder, source):
    target = folder / "studio.blend"
    parts = cli._open(source)
    scene = bpy.context.scene
    scene["edition"] = "inspection"
    camera = bpy.data.cameras.new("Studio lens")
    camera.lens = 58
    view = bpy.data.objects.new("Inspection camera", camera)
    scene.collection.objects.link(view)
    view.location = (2, -3, 1)
    scene.camera = view
    lamp = bpy.data.lights.new("Strip", "AREA")
    lamp.energy = 137
    light = bpy.data.objects.new("Inspection light", lamp)
    scene.collection.objects.link(light)
    light.location = (-1, -2, 3)
    tree = bpy.data.materials["Steel"].node_tree
    value = tree.nodes.new("ShaderNodeValue")
    value.name = "Studio roughness"
    value.outputs[0].default_value = 0.61
    tree.links.new(value.outputs[0], _roughness())
    # This local revision is outside the edited IDs and their parent chains.
    parts[PANEL].data.vertices[0].co.x += 0.001
    parts[PANEL].data.update()
    # Only this destination records a contact on a part receiving an edit.
    parts[FIRST]["pcf_contacts"] = list(parts[FIRST].data.vertices[0].co)
    bpy.context.view_layer.update()
    cli._save(target)

    slots = parts[FIRST].data.materials
    steel, socket = slots[0], slots[1]
    slots[0], slots[1] = socket, steel
    cli._save(folder / "wrong-slots.blend")
    slots[0], slots[1] = steel, socket
    parts[FRAME].data.vertices[0].co.z += 0.0005
    parts[FRAME].data.update()
    cli._save(folder / "wrong-ancestor.blend")
    parts = cli._open(target)
    parts[FIRST].data.vertices[0].co.z -= 0.0005
    parts[FIRST].data.update()
    cli._save(folder / "wrong-shape.blend")
    return target, _snapshot(cli._open(target))


def _verify(path, before, changes, *, studio):
    parts = cli._open(path, layout=True)
    after = _snapshot(parts)
    assert after.keys() == before.keys() and len(after) == 13
    assert {k for k in after if after[k][2] != before[k][2]} == set(changes)
    for key, record in after.items():
        if key not in changes:
            assert record == before[key], key
            continue
        assert record[0] == before[key][0] and record[2] == changes[key], key
        obj = parts[key]
        assert obj.data.users == 1 and obj.data.library_weak_reference is None
        if key == SEAL:
            assert obj.parent == parts[FRAME] and obj.parent.type == "MESH"
            assert record[1] == before[key][1]
        else:
            assert obj.get("pcf_unique") and obj.data != parts[PEER].data

    screws = {k for k in parts if k.startswith("lid.screw.")}
    shared = screws - changes.keys()
    assert len(screws) == 8 and parts[PEER].data.users == len(shared)
    assert all(parts[k].data == parts[PEER].data for k in shared)
    assert all(parts[k].data.materials[0] == bpy.data.materials["Steel"] for k in screws)
    assert {o.data for o in parts.values() if o.type == "MESH"} == set(bpy.data.meshes)
    assert not bpy.data.libraries and "Local preview" not in bpy.data.texts
    assert bpy.data.texts["Assembly notes"].as_string() == "Retain this workshop note."
    scene = bpy.context.scene
    roughness = _roughness()
    if studio:
        assert scene["edition"] == "inspection"
        assert "pcf_contacts" in parts[FIRST]
        assert scene.camera.name == "Inspection camera" and scene.camera.data.lens == 58
        light = scene.objects["Inspection light"]
        assert light.type == "LIGHT" and light.data.energy == 137
        assert len(roughness.links) == 1
        value = roughness.links[0].from_node
        assert (
            value.name == "Studio roughness" and abs(value.outputs[0].default_value - 0.61) < 1e-5
        )
    else:
        assert not roughness.is_linked and abs(roughness.default_value - 0.25) < 1e-5


def _reject(source, edits, output, *, onto=None):
    previous = cli._digest(output) if output.is_file() else None
    try:
        merging.merge(source, edits, output, onto=onto)
    except ValueError as exc:
        assert str(exc).strip()
    else:
        raise AssertionError(f"Accepted invalid merge for {output.name}")
    if previous is None:
        assert not output.exists()
    else:
        assert cli._digest(output) == previous


def _paint_checks(folder, source, plain_edit):
    """Protect an installed drawing while permitting intentional topology and UV edits."""
    from paint_cli import paint

    case = TestCase()
    base, target, shifted = (folder / f"uv-{n}.blend" for n in ("base", "target", "shifted"))
    refused = folder / "uv-refused.blend"
    paint(source, base, ids=[FIRST])
    # A geometry-only component from the edition without UV0 used to silently
    # strip PCF Paint from this installation, even though all slot names match.
    with case.assertRaisesRegex(ValueError, "Destination UV"):
        merging.merge(source, [(plain_edit, FIRST)], refused, onto=base)
    parts = cli._open(base)
    template = cli._layout(parts[FIRST].data)
    assert template[0][0] == "PCF Paint"
    _roughness().default_value = 0.5
    cli._save(target)
    # The same geometry and named layer with a different valid drawing.
    for corner in parts[FIRST].data.uv_layers[0].uv:
        corner.vector = tuple(x * 0.5 for x in corner.vector)
    cli._save(shifted)

    pair, edit = folder / "uv-pair.blend", folder / "uv-edit.blend"
    cli.group(base, pair, ["port", FIRST, SECOND], [FIRST, SECOND])
    parts = cli._open(pair)
    original = parts[FIRST].data
    assert original == parts[SECOND].data
    original.calc_loop_triangles()
    # Give each triangle its own corners, preserving its original material.
    mesh = bpy.data.meshes.new("Triangulated")
    mesh.from_pydata(
        [tuple(v.co) for v in original.vertices],
        [],
        [tuple(t.vertices) for t in original.loop_triangles],
    )
    assert len(mesh.loops) > len(original.loops)
    for slot in original.materials:
        mesh.materials.append(slot)
    layer = mesh.uv_layers.new(name="PCF Paint", do_init=False)
    layer.active_render = True
    for poly, triangle in zip(mesh.polygons, original.loop_triangles, strict=True):
        poly.material_index = triangle.material_index
        for dst, src in zip(poly.loop_indices, triangle.loops, strict=True):
            p = original.uv_layers[0].uv[src].vector
            layer.uv[dst].vector = tuple(0.25 + x * 0.5 for x in p)
    mesh.update()
    parts[FIRST].data = mesh
    updated = cli._layout(mesh, validate=True)
    assert updated != template
    cli._save(edit)
    collapsed, missing = folder / "uv-flat.blend", folder / "uv-missing.blend"
    layer.uv[0].vector = tuple(layer.uv[1].vector)
    cli._save(collapsed)
    mesh.uv_layers.remove(layer)
    cli._save(missing)

    with case.assertRaisesRegex(ValueError, "Destination UV"):
        merging.merge(base, [(edit, FIRST)], refused, onto=shifted)
    with case.assertRaisesRegex(ValueError, "Invalid PCF Paint UV0"):
        merging.merge(base, [(collapsed, FIRST)], refused)
    with case.assertRaisesRegex(ValueError, "Missing.*UV"):
        merging.merge(base, [(missing, FIRST)], refused)
    with case.assertRaisesRegex(ValueError, "Missing.*UV"):
        cli.install(base, missing, FIRST, refused)
    assert not refused.exists()

    direct, studio = folder / "uv-direct.blend", folder / "uv-studio.blend"
    cli.install(base, edit, FIRST, direct)
    merging.merge(base, [(edit, FIRST)], studio, onto=target)
    for output in (direct, studio):
        parts = cli._open(output)
        assert cli._layout(parts[FIRST].data) == updated
        assert cli._layout(parts[SECOND].data) == template
        assert parts[SECOND].data == parts[PEER].data and parts[PEER].data.users == 7
        if output == studio:
            assert _roughness().default_value == 0.5


def _detail_checks(folder, source, plain_edit):
    """Protect the target's surface data separately from geometry and UVs."""
    case = TestCase()
    parts = cli._open(source)
    mesh = make_unique(parts[FIRST]).data
    baseline = merging._details(parts, {FIRST})
    geometry = cli._geometry(mesh)
    for collection, flag, label in (
        ("polygons", "use_smooth", "smooth faces"),
        ("edges", "use_edge_sharp", "sharp edges"),
        ("edges", "use_seam", "UV seams"),
    ):
        item = getattr(mesh, collection)[0]
        old = getattr(item, flag)
        setattr(item, flag, not old)
        mesh.update()
        assert cli._geometry(mesh) == geometry
        with case.assertRaisesRegex(ValueError, label):
            merging._check_details(baseline, merging._details(parts, {FIRST}))
        setattr(getattr(mesh, collection)[0], flag, old)
        mesh.update()
        assert merging._details(parts, {FIRST}) == baseline

    base, target, wrong = (folder / f"detail-{n}.blend" for n in ("base", "target", "wrong"))
    single, edited, out, refused = (
        folder / f"detail-{n}.blend" for n in ("single", "edit", "result", "refused")
    )
    layer = mesh.attributes.new("Wear", "FLOAT", "POINT")
    layer.data[0].value = 0.25
    paint = mesh.color_attributes.new(name="Finish", type="BYTE_COLOR", domain="CORNER")
    paint.data[0].color = (0.12, 0.22, 0.33, 1.0)
    mesh.update()
    installed = merging._details(parts, {FIRST})
    cli._save(base)
    _roughness().default_value = 0.5
    cli._save(target)
    mesh.attributes["Wear"].data[0].value = 0.75
    with case.assertRaisesRegex(ValueError, "Wear"):
        merging._check_details(installed, merging._details(parts, {FIRST}))
    mesh.attributes["Wear"].data[0].value = 0.25
    mesh.color_attributes["Finish"].data[0].color = (0.8, 0.4, 0.2, 1.0)
    cli._save(wrong)
    mesh.normals_split_custom_set([(0.0, 0.0, 1.0)] * len(mesh.loops))
    mesh.update()
    assert "custom normals" in merging._details(parts, {FIRST})[FIRST]

    with case.assertRaisesRegex(ValueError, "Destination .*lid.screw.02"):
        merging.merge(source, [(plain_edit, FIRST)], refused, onto=target)
    cli.extract(base, [(FIRST, single)])
    parts = cli._open(single)
    _edit(parts[FIRST], 0.001)
    cli._save(edited)
    stripped = folder / "detail-stripped.blend"
    incoming = parts[FIRST].data
    incoming.attributes.remove(incoming.attributes["Wear"])
    cli._save(stripped)
    with case.assertRaisesRegex(ValueError, "Finish"):
        merging.merge(base, [(edited, FIRST)], refused, onto=wrong)
    with case.assertRaisesRegex(ValueError, "Wear"):
        merging.merge(base, [(stripped, FIRST)], refused, onto=target)
    assert not refused.exists()
    merging.merge(base, [(edited, FIRST)], out, onto=target)
    parts = cli._open(out)
    assert merging._details(parts, {FIRST}) == installed
    assert _roughness().default_value == 0.5


def _resave_checks(source, stale, edit, destination):
    """A separate studio or the component can change after staging a good edit."""
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        root, studio, branch = [folder / (s + ".blend") for s in ("root", "onto", "branch")]
        output = folder / "incorrect.blend"
        verify = merging._verify
        for changed in (root, studio, branch):
            for original, copy in ((source, root), (edit, branch), (destination, studio)):
                copy.write_bytes(original.read_bytes())

            def resave(*args):
                count = verify(*args)
                changed.write_bytes(stale.read_bytes())
                return count

            with patch.object(merging, "_verify", side_effect=resave):
                with TestCase().assertRaisesRegex(ValueError, "Input changed"):
                    merging.merge(root, [(branch, FIRST)], output, onto=studio)
            assert not output.exists()


def check(folder):
    source, stale = folder / "source.blend", folder / "revision.blend"
    before = _source(source, stale)
    first, pair, seal, shapes = _edits(folder, source)
    target, studio = _studio(folder, source)
    assert studio[PANEL][2] != before[PANEL][2]
    inputs = {p: cli._digest(p) for p in folder.rglob("*.blend")}

    # Merge two independently edited components, including a partition region.
    plain = folder / "assembled.blend"
    report = merging.merge(source, [(first, FIRST), (seal, SEAL)], plain)
    assert report["edited_ids"] == [FIRST, SEAL] and not report["onto"]
    assert report["edit_count"] == report["component_count"] == 2 and report["part_count"] == 11
    _verify(plain, before, {k: shapes[k] for k in (FIRST, SEAL)}, studio=False)

    # Interleave two requests from one branch with a nested, overlapping input.
    result = folder / "inspection.blend"
    argv = [str(source)]
    for path, uid in ((pair, SECOND), (first, FIRST), (pair, THIRD)):
        argv.extend(["--edit", str(path), uid])
    with redirect_stderr(StringIO()) as messages:
        report = merging.main([*argv, "--out", str(result), "--onto", str(target)])
    warning = messages.getvalue()
    assert FIRST in warning and SECOND not in warning and "pcf.footprint" in warning
    assert report["edited_ids"] == [SECOND, FIRST, THIRD] and report["onto"]
    assert report["edit_count"] == 3 and report["component_count"] == 2
    assert report["part_count"] == 11
    _verify(result, studio, {k: shapes[k] for k in (FIRST, SECOND, THIRD)}, studio=True)

    refused = folder / "refused.blend"
    one = [(first, FIRST)]
    _reject(source, [], refused)
    _reject(source, one + one, refused)
    _reject(source, one, plain)
    _reject(stale, one, refused)
    _reject(source, [(folder / "one.blend", FIRST)], refused)
    _reject(source, [(folder / "kit" / "lid.blend", SECOND)], refused)
    _reject(source, [(pair, SECOND)], refused)
    _reject(source, [(seal, SEAL), (folder / "moved.blend", FIRST)], refused)
    overlap = folder / "overlap.blend"
    _reject(source, [*one, (overlap, SECOND), (overlap, THIRD)], refused)
    _reject(source, one, refused, onto=folder / "wrong-slots.blend")
    _reject(source, one, refused, onto=folder / "wrong-shape.blend")
    _reject(source, [(seal, SEAL)], refused, onto=folder / "wrong-ancestor.blend")
    assert all(cli._digest(p) == checksum for p, checksum in inputs.items())
    assert set(folder.rglob("*.blend")) == set(inputs) | {plain, result}
    _resave_checks(source, stale, first, target)
    _paint_checks(folder, source, first)
    _detail_checks(folder, source, first)
    clean_scene()


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Use a fresh background Blender process")
    with TemporaryDirectory() as tmp:
        check(Path(tmp))
    print("PCF_MERGE_OK: independent edits, overlapping branches and studio transfer")
