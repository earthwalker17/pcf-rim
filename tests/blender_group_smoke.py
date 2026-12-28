# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with python tools/run_blender.py --threads 1 tests/blender_group_smoke.py."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "blender"), str(ROOT / "examples")]

import component_cli as cli  # noqa: E402
from access_cover import build  # noqa: E402
from merge_edits import merge  # noqa: E402
from pcf_blend import clean_scene, make_unique  # noqa: E402
from pcf_blend.assembly import flatten  # noqa: E402

FIRST, SECOND = "lid.screw.02", "lid.screw.05"
FRAME, SEAL = "port.frame", "port.seal"
REGIONS = ["port", "lid", FIRST]


def reject(call, reason):
    try:
        call()
    except ValueError as error:
        assert reason in str(error), error
    else:
        raise AssertionError(f"Expected rejection containing {reason!r}")


def snapshot(parts):
    """Record plain values before another open invalidates Blender references."""
    result = {}
    for key, obj in parts.items():
        mesh = obj.data if obj.type == "MESH" else None
        result[key] = (
            obj["pcf_parent"],
            tuple(obj["pcf_mount"]),
            tuple(flatten(obj.matrix_world)),
            obj.name,
            obj.type,
            cli._materials(mesh) if mesh else None,
            cli._geometry(mesh) if mesh else None,
            mesh.name if mesh else None,
        )
    return result


def reopen(path, before, digest, root, owned, anchors):
    parts = cli._open(path, layout=True)
    scene = bpy.context.scene
    assert scene[cli.FORMAT] == cli.PARTITION_VERSION
    assert scene[cli.SOURCE] == digest and scene[cli.ROOT] == root
    cuts = sorted(k for k, data in before.items() if k not in owned and data[0] in owned)
    assert cli._read_cuts(scene, digest, root, owned, anchors) == cuts
    assert cli._branch(parts, root) == (owned, anchors)
    assert set(parts) == owned | anchors and len(bpy.data.objects) == len(parts)
    assert bpy.context.view_layer.objects.active == parts[root] and parts[root].select_get()
    assert not bpy.data.libraries and not bpy.data.texts
    assert set(bpy.data.meshes) == {o.data for o in parts.values() if o.type == "MESH"}
    for key, record in snapshot(parts).items():
        assert record[:2] == before[key][:2]
        assert cli._matches(record[2], before[key][2])
        assert bool(parts[key].get(cli.ANCHOR)) == (key in anchors)
        if key in anchors:
            assert parts[key].type == "EMPTY" and parts[key].hide_select
        else:
            assert record[3:] == before[key][3:], key
    return parts


def edit(obj, delta):
    mesh = make_unique(obj).data
    assert mesh.users == 1
    mesh.vertices[0].co.y += delta
    mesh.update()
    return cli._geometry(mesh)


def returned(output, before, changed):
    parts = cli._open(output)
    after = snapshot(parts)
    assert set(after) == set(before)
    assert {key for key in before if after[key][6] != before[key][6]} == set(changed)
    for key in before:
        if key in changed:
            assert after[key][:6] == before[key][:6]
            assert after[key][6] == changed[key]
            assert parts[key].data.users == 1 and parts[key].data.library_weak_reference is None
        else:
            assert after[key] == before[key], key
    shared = {k for k in parts if k.startswith("lid.screw.")} - changed.keys()
    mesh = parts["lid.screw.01"].data
    assert mesh.users == len(shared) and all(parts[k].data == mesh for k in shared)
    assert all(parts[k].data.materials[0] == mesh.materials[0] for k in changed)
    assert bpy.data.texts["Workshop"].as_string() == "Full assembly only"


def negative_cases(folder, full, component):
    refused = folder / "refused.blend"
    for regions, roots, message in (
        ([], ["port"], "at least one"),
        (REGIONS, [], "at least one"),
        (REGIONS, ["lid", "lid"], "Duplicate"),
        (["port", "Port"], ["port"], "Duplicate"),
        (["port", "../escape"], ["port"], "Unsafe"),
        (REGIONS, [SECOND], "partition roots"),
        (["lid", FIRST], ["lid"], "assembly root"),
        (["port", "unknown"], ["port"], "Unknown partition"),
        (["port", "lid", FRAME, SEAL], ["port"], "no mesh descendants"),
    ):
        reject(lambda: cli.group(full, refused, regions, roots), message)
    reject(lambda: cli.group(full, full, REGIONS, [FIRST]), "new output")
    reject(lambda: cli.group(component, refused, REGIONS, [FIRST]), "full assembly")

    # A mesh above the common root can be an anchor. It cannot act as a
    # transparent bridge between two otherwise disjoint selected regions.
    nested, separate = folder / "nested.blend", folder / "separate.blend"
    parts = cli._open(full)
    frame, seal = parts[FRAME], parts[SEAL]
    world = seal.matrix_world.copy()
    seal.parent = frame
    seal.matrix_parent_inverse = Matrix.Identity(4)
    seal.matrix_basis = frame.matrix_world.inverted() @ world
    seal["pcf_parent"] = FRAME
    seal["pcf_mount"] = flatten(seal.matrix_basis)
    bpy.context.view_layer.update()
    cli._save(nested)
    seal.parent = None
    seal.matrix_basis = world
    seal["pcf_parent"] = ""
    seal["pcf_mount"] = flatten(seal.matrix_basis)
    bpy.context.view_layer.update()
    cli._save(separate)
    regions = ["port", SEAL, FRAME]
    reject(lambda: cli.group(nested, refused, regions, ["port", SEAL]), "unselected mesh")
    reject(lambda: cli.group(separate, refused, regions, ["port", SEAL]), "same assembly tree")
    assert not refused.exists()
    before = snapshot(cli._open(nested))
    one = folder / "seal.blend"
    cli.group(nested, one, regions, [SEAL])
    reopen(one, before, cli._digest(nested), SEAL, {SEAL}, {"port", FRAME})


def check(folder):
    full = folder / "cover.blend"
    clean_scene()
    parts = build()
    parts["port"].rotation_euler = (0.035, -0.12, 0.21)
    bpy.context.view_layer.update()
    parts["port"]["pcf_mount"] = flatten(parts["port"].matrix_basis)
    note = bpy.data.texts.new("Workshop")
    note.write("Full assembly only")
    note.use_fake_user = True
    cli._save(full)
    digest = cli._digest(full)
    before = snapshot(cli._open(full))
    screws = {k for k in before if k.startswith("lid.screw.")}
    assert len(screws) == 8 and len(before) == 13

    one, adjacent, all_parts = (folder / f"{name}.blend" for name in ("one", "adjacent", "all"))
    cli.group(full, one, REGIONS, [FIRST])
    parts = reopen(one, before, digest, FIRST, {FIRST}, {"port", "lid"})
    assert parts[FIRST].data.users == 1
    cli.group(full, adjacent, REGIONS, [FIRST, "lid"])
    parts = reopen(adjacent, before, digest, "lid", {"lid", "lid.panel"} | screws, {"port"})
    assert parts[FIRST].data.users == 8
    cli.group(full, all_parts, REGIONS, reversed(REGIONS))
    reopen(all_parts, before, digest, "port", set(before), set())

    # The region containing the panel is omitted. Its empty lid mount is
    # necessary for this screw, but the panel and other screws stay behind.
    sparse, changed = folder / "group.blend", folder / "edit.blend"
    cli.main(["group", str(full), str(sparse), "--regions", *REGIONS, "--roots", "port", FIRST])
    owned = {"port", FRAME, SEAL, "lid", FIRST}
    parts = reopen(sparse, before, digest, "port", owned, set())
    first = edit(parts[FIRST], -0.002)
    cli._save(changed)
    extra = folder / "undeclared.blend"
    edit(parts[FRAME], 0.001)
    cli._save(extra)
    output = folder / "returned.blend"
    reject(lambda: cli.install(full, extra, FIRST, output), "different mesh")
    assert not output.exists()
    cli.install(full, changed, FIRST, output)
    returned(output, before, {FIRST: first})

    # A common root can itself be a connecting empty. Both selected screws
    # still share data until a single-user edit is explicitly requested.
    pair, second_edit = folder / "pair.blend", folder / "second.blend"
    cli.group(full, pair, [SECOND, *REGIONS], [SECOND, FIRST])
    parts = reopen(pair, before, digest, "lid", {"lid", FIRST, SECOND}, {"port"})
    assert parts[FIRST].data == parts[SECOND].data and parts[FIRST].data.users == 2
    second = edit(parts[SECOND], 0.001)
    assert cli._geometry(parts[FIRST].data) == before[FIRST][6]
    cli._save(second_edit)
    merged = folder / "merged.blend"
    report = merge(full, [(changed, FIRST), (second_edit, SECOND)], merged)
    assert report["component_count"] == 2 and report["edited_ids"] == [FIRST, SECOND]
    returned(merged, before, {FIRST: first, SECOND: second})
    negative_cases(folder, full, sparse)
    assert cli._digest(full) == digest
    clean_scene()


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Run the group test in a fresh background process")
    with TemporaryDirectory() as tmp:
        check(Path(tmp))
    print("PCF_GROUP_OK: connected regions, preserved sharing, installed and merged edits")
