# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with python tools/run_blender.py --threads 1 tests/blender_component_smoke.py."""

import sys
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "blender"), str(ROOT / "examples")]

import component_cli as cli  # noqa: E402
from access_cover import build  # noqa: E402
from pcf_blend import clean_scene, make_unique  # noqa: E402
from pcf_blend.assembly import flatten  # noqa: E402

ID = "lid.screw.02"
PEER = "lid.screw.01"


def _reject(output, call, message):
    try:
        call()
    except ValueError as exc:
        assert message in str(exc), exc
    else:
        raise AssertionError(f"Expected rejection containing {message!r}")
    assert not output.exists()


def _snapshot(parts):
    return {
        k: (
            obj.name,
            obj["pcf_parent"],
            tuple(obj["pcf_mount"]),
            tuple(flatten(obj.matrix_world)),
            (obj.data.name, cli._geometry(obj.data), cli._materials(obj.data))
            if obj.type == "MESH"
            else None,
        )
        for k, obj in parts.items()
    }


def _roughness(obj):
    return obj.data.materials[0].node_tree.nodes["Principled BSDF"].inputs["Roughness"]


def _revision_checks(folder, full, stale, changed):
    # Only a scene property distinguishes the two full sources. The selected
    # branch and its transforms cannot expose a change of revision by themselves.
    source = folder / "live.blend"
    edit = folder / "in-progress.blend"
    out = folder / "wrong-revision.blend"
    other = folder / "other-output.blend"
    for method, target in (("_edited", source), ("_edited", edit), ("_open", source)):
        source.write_bytes(full.read_bytes())
        edit.write_bytes(changed.read_bytes())
        original = getattr(cli, method)

        def resave(*args, **kwargs):
            result = original(*args, **kwargs)
            if method != "_open" or args[0] == source.resolve():
                target.write_bytes(stale.read_bytes())
            return result

        with patch.object(cli, method, side_effect=resave):
            _reject(out, lambda: cli.install(source, edit, ID, out), "Input changed")

    source.write_bytes(full.read_bytes())
    save = cli._save

    def change_during_extraction(path):
        save(path)
        source.write_bytes(stale.read_bytes())

    with patch.object(cli, "_save", side_effect=change_during_extraction):
        _reject(out, lambda: cli.extract(source, [(ID, out), (PEER, other)]), "Input changed")
    assert not other.exists()
    _reject(out, lambda: cli.extract(full, [(ID, out), (PEER, out / "child.blend")]), "distinct")

    # A revision change inside the copy loop rolls back the whole partition.
    source.write_bytes(full.read_bytes())
    directory = folder / "interrupted"
    files = [(full, directory / "one.blend"), (changed, directory / "two.blend")]
    copy = cli.shutil.copyfileobj

    def change_during_copy(src, dest, size):
        copy(src, dest, size)
        source.write_bytes(stale.read_bytes())

    with patch.object(cli.shutil, "copyfileobj", side_effect=change_during_copy):
        inputs = [(source, cli._digest(full))]
        _reject(directory, lambda: cli._publish_all(files, inputs, directory), "Input changed")

    # A late name collision must preserve a different writer's file.
    other.write_bytes(b"another writer")
    try:
        cli._publish_all([(changed, out), (full, other)])
    except FileExistsError:
        pass
    else:
        raise AssertionError("Expected an exclusive output collision")
    assert not out.exists() and other.read_bytes() == b"another writer"


def _partition_checks(folder, full, before, digest):
    kit = folder / "kit"
    refused = folder / "refused.blend"
    for roots, message in [
        (["port", "../outside"], "Unsafe"),
        (["port", "a/b"], "Unsafe"),
        (["port", "CON.part"], "Reserved"),
        (["port", "Port"], "Duplicate"),
        (["port", "port"], "Duplicate"),
        (["port", "unknown"], "Unknown"),
        (["lid", ID], "assembly root"),
    ]:
        _reject(kit, lambda: cli.partition(full, kit, roots), message)
    assert not (folder / "outside.blend").exists()

    # Child first, mesh parent split from its child, and a group-only region.
    roots = [ID, "lid", "port", "port.seal", "port.frame"]
    cli.main(["partition", str(full), str(kit), "--roots", *roots])
    assert {p.name for p in kit.iterdir()} == {f"{k}.blend" for k in roots}
    _reject(refused, lambda: cli.partition(full, kit, roots), "new output directory")
    expected = {
        "port": ({"port"}, set(), ["lid", "port.frame"]),
        "port.frame": ({"port.frame"}, {"port"}, ["port.seal"]),
        "port.seal": ({"port.seal"}, {"port", "port.frame"}, []),
        "lid": ({k for k in before if k.startswith("lid")} - {ID}, {"port"}, [ID]),
        ID: ({ID}, {"port", "lid"}, []),
    }
    seen = set()
    for root in roots:
        group = cli._open(kit / f"{root}.blend", layout=True)
        scene = bpy.context.scene
        owned, anchors, cuts = expected[root]
        assert scene[cli.FORMAT] == cli.PARTITION_VERSION
        assert scene[cli.SOURCE] == digest and scene[cli.ROOT] == root
        assert cli._read_cuts(scene, digest, root, owned, anchors) == cuts
        assert set(group) == owned | anchors and not seen.intersection(owned)
        seen.update(owned)
        assert not bpy.data.texts and not bpy.data.libraries
        assert bpy.context.view_layer.objects.active == group[root] and group[root].select_get()
        assert set(bpy.data.meshes) == {group[k].data for k in owned if group[k].type == "MESH"}
        for key, obj in group.items():
            assert bool(obj.get(cli.ANCHOR)) == (key in anchors)
            assert obj["pcf_parent"] == before[key][1]
            assert cli._matches(flatten(obj.matrix_world), before[key][3])
            if key in anchors:
                assert obj.type == "EMPTY" and obj.hide_select
            elif obj.type == "MESH":
                assert cli._geometry(obj.data) == before[key][4][1]
                assert cli._materials(obj.data) == before[key][4][2]
        if root == "lid":
            assert group[PEER].data.users == 7
        if root == "port":
            assert len(bpy.data.meshes) == 0
            assert any(
                area.spaces.active.overlay.show_extras
                and area.spaces.active.region_3d
                and (
                    area.spaces.active.region_3d.view_location
                    - group[root].matrix_world.translation
                ).length
                < 1e-4
                for screen in bpy.data.screens
                for area in screen.areas
                if area.type == "VIEW_3D"
            )
    assert seen == set(before)

    # The frame is a mesh with a cut child. Only its geometry may return.
    key = "port.frame"
    changed = folder / "region-edit.blend"
    damaged = folder / "damaged.blend"
    missing = folder / "missing.blend"
    external = folder / "external.blend"
    output = folder / "region-return.blend"
    group = cli._open(kit / "port.frame.blend")
    group[key].data.vertices[0].co.z += 0.001
    group[key].data.update()
    geometry = cli._geometry(group[key].data)
    cli._save(changed)
    scene = bpy.context.scene
    scene[cli.CUTS] = ""
    cli._save(damaged)
    # Even a matching metadata digest cannot waive source membership checks.
    scene[cli.REGION] = cli._region_digest(digest, key, {key}, {"port"}, [])
    cli._save(missing)
    note = bpy.data.texts.load(str(ROOT / "blender" / "pcf_panel.py"))
    note.use_fake_user = True
    cli._save(external)
    _reject(refused, lambda: cli.install(full, external, key, refused), "external text")
    _reject(refused, lambda: cli.install(full, damaged, key, refused), "boundaries")
    _reject(refused, lambda: cli.install(full, missing, key, refused), "branch membership")
    _reject(refused, lambda: cli.install(full, changed, "port.seal", refused), "mesh ID")
    _reject(refused, lambda: cli.install(full, kit / "port.seal.blend", key, refused), "mesh ID")
    cli.install(full, changed, key, output)
    after = _snapshot(cli._open(output))
    assert set(after) == set(before)
    assert all(after[k] == before[k] for k in before if k != key)
    assert after[key][:4] == before[key][:4] and after[key][4][1] == geometry
    assert cli._digest(full) == digest


def check(folder):
    from assembly_cli import sample

    # A previously edited assembly or even a late manifest must survive
    # another --sample invocation without any partial regeneration.
    for filename in ("access-cover.blend", "reassembled.json", "lid.glb"):
        base = folder / ("previous-" + filename)
        base.mkdir()
        kept = base / filename
        kept.write_bytes(b"previous working copy")
        _reject(base / "detached.blend", lambda: sample(base), "fresh sample directory")
        assert list(base.iterdir()) == [kept]
        assert kept.read_bytes() == b"previous working copy"

    full = folder / "full.blend"
    stale = folder / "other.blend"
    dependent = folder / "dependent.blend"
    lid = folder / "lid.blend"
    single = folder / "single.blend"
    seal = folder / "seal.blend"
    changed = folder / "edited.blend"
    moved = folder / "moved.blend"
    extra = folder / "extra.blend"
    out = folder / "working.blend"
    failed = folder / "refused.blend"

    scene = clean_scene()
    parts = build()
    # Exercise a rotated installation and a mesh ancestor above the seal.
    parts["port"].rotation_euler = (0.035, -0.12, 0.21)
    bpy.context.view_layer.update()
    parts["port"]["pcf_mount"] = flatten(parts["port"].matrix_basis)
    gasket, frame = parts["port.seal"], parts["port.frame"]
    gasket["pcf_contacts"] = [0.0, 0.0, 0.0]
    local = frame.matrix_world.inverted() @ gasket.matrix_world
    gasket.parent = frame
    gasket.matrix_parent_inverse = Matrix.Identity(4)
    gasket.matrix_basis = local
    gasket["pcf_parent"] = "port.frame"
    gasket["pcf_mount"] = flatten(gasket.matrix_basis)
    note = bpy.data.texts.new("Assembly notes")
    note.write("A plain workshop note.")
    note.use_fake_user = True
    other = bpy.data.objects.new("Unrelated reference", frame.data.copy())
    scene.collection.objects.link(other)
    bpy.context.view_layer.update()
    cli._save(full)
    scene["other_revision"] = True
    cli._save(stale)
    nodes = parts[ID].data.materials[0].node_tree.nodes
    nodes.new("ShaderNodeTexCoord").object = other
    cli._save(dependent)
    digest = cli._digest(full)
    assert digest != cli._digest(stale)
    before = _snapshot(cli._open(full))

    _reject(failed, lambda: cli.extract(full, [("lid", failed), (ID, failed)]), "distinct")
    _reject(failed, lambda: cli.extract(dependent, [(ID, failed)]), "dependency")
    cli.main(
        [
            "extract",
            str(full),
            "--root",
            "lid",
            str(lid),
            "--root",
            ID,
            str(single),
            "--root",
            "port.seal",
            str(seal),
        ]
    )
    one = cli._open(single, layout=True)
    assert set(one) == {"port", "lid", ID}
    assert one[ID].data.users == 1 and len(bpy.data.meshes) == 1
    assert not bpy.data.texts and not bpy.data.libraries
    assert bpy.context.view_layer.objects.active == one[ID] and one[ID].select_get()
    midpoint = sum((Vector(p) for p in one[ID].bound_box), Vector((0, 0, 0))) / 8
    centre = one[ID].matrix_world @ midpoint
    views = [
        area.spaces.active.region_3d
        for screen in bpy.data.screens
        for area in screen.areas
        if area.type == "VIEW_3D"
    ]
    assert any(
        v
        and v.view_perspective == "ORTHO"
        and (v.view_location - centre).length < 1e-4
        and 0 < v.view_distance < 1
        for v in views
    )

    group = cli._open(seal)
    assert set(group) == {"port", "port.frame", "port.seal"}
    assert group["port.frame"].type == "EMPTY" and group["port.frame"][cli.ANCHOR]
    assert group["port.seal"].parent == group["port.frame"]
    assert len(bpy.data.meshes) == 1 and set(bpy.data.materials.keys()) == {"Gasket"}
    assert cli._matches(flatten(group["port.seal"].matrix_world), before["port.seal"][3])
    gasket = group["port.seal"].data
    gasket.vertices[0].co.y += 0.0005
    gasket.update()
    seal_edit, seal_copy = folder / "gasket-edit.blend", folder / "gasket-copy.blend"
    cli._save(seal_edit)
    with redirect_stderr(StringIO()) as messages:
        cli.install(full, seal_edit, "port.seal", seal_copy)
    assert "port.seal" in messages.getvalue() and "pcf.footprint" in messages.getvalue()
    restored = cli._open(seal_copy)
    assert tuple(restored["port.seal"]["pcf_contacts"]) == (0.0, 0.0, 0.0)
    assert restored["port.seal"].data.library_weak_reference is None
    assert all("geometry.blend" not in path for path in bpy.utils.blend_paths())
    assert restored["port.seal"].data.name == before["port.seal"][4][0]
    assert restored["port.frame"].type == "MESH"

    _reject(failed, lambda: cli.install(full, lid, ID, failed), "single-user")
    group = cli._open(lid)
    assert len(group) == 11 and len(bpy.data.meshes) == 2
    assert group[ID].data == group[PEER].data and group[ID].data.users == 8
    assert "port.frame" not in group and "port.seal" not in group
    assert cli._materials(group[ID].data) == before[ID][4][2]
    roughness = _roughness(group[ID]).default_value
    assert abs(roughness - 0.25) < 1e-5
    screw = make_unique(group[ID])
    screw.data.vertices[0].co.y -= 0.002
    screw.data.polygons[0].material_index = 1
    screw.data.update()
    geometry = cli._geometry(screw.data)
    # The source shader must survive a local preview change.
    _roughness(screw).default_value = 0.87
    cli._save(changed)
    group["port"].location.z += 0.125
    cli._save(moved)
    group = cli._open(changed)
    group["lid.panel"].data.vertices[0].co.x -= 0.002
    group["lid.panel"].data.update()
    cli._save(extra)
    _reject(failed, lambda: cli.install(stale, changed, ID, failed), "exact source")
    _reject(failed, lambda: cli.install(full, moved, ID, failed), "installed transform")
    _reject(failed, lambda: cli.install(full, extra, ID, failed), "different mesh")
    _reject(failed, lambda: cli.install(full, single, ID, failed), "No geometry")
    _revision_checks(folder, full, stale, changed)
    with redirect_stderr(StringIO()) as messages:
        cli.main(["install", str(full), str(changed), "--id", ID, "--out", str(out)])
    assert "pcf.footprint" not in messages.getvalue()
    final = cli._open(out, layout=True)
    assert final[ID].data.library_weak_reference is None
    assert all("geometry.blend" not in path for path in bpy.utils.blend_paths())
    after = _snapshot(final)
    assert set(before) == set(after)
    assert all(before[k] == after[k] for k in before if k != ID)
    assert before[ID][:4] == after[ID][:4]
    assert cli._geometry(final[ID].data) == geometry
    assert final[ID].data.users == 1 and final[PEER].data.users == 7
    assert final[ID].data.materials[0] == final[PEER].data.materials[0]
    assert abs(_roughness(final[ID]).default_value - roughness) < 1e-5
    assert "Unrelated reference" in bpy.data.objects
    assert bpy.data.texts["Assembly notes"].as_string() == "A plain workshop note."
    assert cli._digest(full) == digest
    _reject(failed, lambda: cli.install(full, changed, ID, full), "new output")
    _partition_checks(folder, full, before, digest)
    clean_scene()


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Run the component test in a fresh background process")
    with TemporaryDirectory() as tmp:
        check(Path(tmp))
    print("PCF_COMPONENT_OK: branch sharing, partition coverage, layout and mesh-only return")
