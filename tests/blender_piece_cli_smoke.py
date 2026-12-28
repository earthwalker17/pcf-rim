# SPDX-License-Identifier: GPL-3.0-or-later
"""Round-trip a washer through Edit Mode. Run via tools/run_blender.py."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bmesh
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "blender"), str(ROOT / "examples")]

import component_cli as component  # noqa: E402
import piece_cli as cli  # noqa: E402
from access_cover import build  # noqa: E402
from pcf_blend import clean_scene, pieces  # noqa: E402

ID = "lid.screw.02"
NEIGHBOUR = "lid.screw.03"
CHILD = ID + ".washer"


def reject(call, message, dest):
    try:
        call()
    except ValueError as exc:
        assert message.lower() in str(exc).lower(), exc
    else:
        raise AssertionError(f"Expected rejection for {message}")
    assert not dest.exists()


def resave_checks(full, cut, edited):
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = folder / "working.blend"
        part = folder / "part.blend"
        out = folder / "incorrect.blend"
        listing = folder / "incorrect.json"
        save = component._save
        opening = cli._open
        source.write_bytes(full.read_bytes())

        def list_changed(path):
            parts = opening(path)
            source.write_bytes(cut.read_bytes())
            return parts

        with patch.object(cli, "_open", side_effect=list_changed):
            reject(lambda: cli.list_pieces(source, ID, listing), "Input changed", listing)

        for job, changed in (("split", source), ("install", source), ("install", part)):
            source.write_bytes(full.read_bytes())
            part.write_bytes(edited.read_bytes())

            def save_changed(path):
                save(path)
                changed.write_bytes(cut.read_bytes())

            with patch.object(component, "_save", side_effect=save_changed):
                if job == "split":
                    reject(lambda: cli.split(source, ID, [0], CHILD, out), "Input changed", out)
                else:
                    reject(lambda: cli.install(source, part, ID, CHILD, out), "Input changed", out)


def check(folder):
    clean_scene()
    parts = build()
    full = folder / "installed.blend"
    component._save(full)
    digest = component._digest(full)
    listing = folder / "components.json"
    cli.main(["list", str(full), "--id", ID, "--out", str(listing)])
    data = json.loads(listing.read_text(encoding="utf-8"))
    assert (data["source"], data["parent"]) == (digest, ID)
    assert len(data["shells"]) == 3 and data["shells"][0]["seed"] == 0
    parts = cli._open(full)
    before = cli._snapshot(parts)
    original = cli._points(parts[ID])
    topology = cli._structure(parts[ID])
    indices = pieces.selected_vertices(parts[ID], [0])
    assert len(indices) == data["shells"][0]["vertices"]
    cut = folder / "washer.blend"
    returned = folder / "restored.blend"
    cli.main(["split", str(full), "--id", ID, "--piece", CHILD, "--seed", "0", "--out", str(cut)])
    edited = folder / "edited.blend"
    cli.install(full, cut, ID, CHILD, returned)
    parts = cli._open(returned)
    assert cli._snapshot(parts) == before
    assert parts[ID].data == parts[NEIGHBOUR].data
    assert cli.TICKET not in bpy.context.scene

    parts = cli._open(cut)
    obj = parts[CHILD]
    assert obj.parent == parts[ID] and obj == bpy.context.active_object
    assert obj.select_get() and len(bpy.context.selected_objects) == 1
    assert obj.matrix_world == parts[ID].matrix_world
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(obj.data)
    for v in bm.verts:
        v.co.x *= 1.02
        v.co.z *= 1.02
    bmesh.update_edit_mesh(obj.data, destructive=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    expected = original[:]
    actual = cli._points(obj)
    for offset, idx in enumerate(indices):
        expected[3 * idx : 3 * idx + 3] = actual[3 * offset : 3 * offset + 3]
    assert expected != original
    component._save(edited)

    final = folder / "merged.blend"
    cli.main(["install", str(full), str(edited), "--id", ID, "--piece", CHILD, "--out", str(final)])
    parts = cli._open(final)
    assert cli.TICKET not in bpy.context.scene and parts.keys() == before.keys()
    assert parts[NEIGHBOUR].data.users == 7 and parts[ID].data.users == 1
    assert parts[ID]["pcf_unique"] and cli._structure(parts[ID]) == topology
    assert expected == cli._points(parts[ID])
    component._compare(ID, before, cli._snapshot(parts))
    assert component._digest(full) == digest

    resave_checks(full, cut, edited)
    refused = folder / "refused.blend"
    reject(lambda: cli.install(full, cut, ID, "wrong", refused), "record", refused)
    reject(lambda: cli.install(final, cut, ID, CHILD, refused), "record", refused)
    reject(lambda: cli.install(full, final, ID, CHILD, refused), "record", refused)
    reject(lambda: cli.split(cut, ID, [0], "second", refused), "separation", refused)
    reject(lambda: cli.split(full, ID, [0, 1], CHILD, refused), "only once", refused)
    reject(lambda: cli.split(full, ID, [0], NEIGHBOUR, refused), "duplicate", refused)
    # A seam can be marked on a mesh even when it has no UV layers.
    parts = cli._open(edited)
    marked = folder / "marked.blend"
    edge = parts[CHILD].data.edges[0]
    edge.use_seam = not edge.use_seam
    parts[CHILD].data.update()
    component._save(marked)
    reject(lambda: cli.install(full, marked, ID, CHILD, refused), "topology", refused)
    for key in (ID, NEIGHBOUR, CHILD):
        parts = cli._open(edited)
        extra = folder / f"{key}.blend"
        if key == CHILD:
            face = parts[key].data.polygons[0]
            face.material_index = 1 - face.material_index
        else:
            parts[key].data.vertices[0].co.y += 0.1
        parts[key].data.update()
        component._save(extra)
        reject(lambda: cli.install(full, extra, ID, CHILD, refused), "change", refused)
    for api in (
        lambda: cli.list_pieces(full, ID, listing),
        lambda: cli.split(full, ID, [0], CHILD, cut),
        lambda: cli.install(full, edited, ID, CHILD, final),
    ):
        try:
            api()
        except ValueError as exc:
            assert "new" in str(exc), exc
        else:
            raise AssertionError("Refused to overwrite existing files")
    assert component._digest(full) == digest


with TemporaryDirectory() as tmp:
    check(Path(tmp))
print("PCF_PIECE_CLI_OK washer edited in place, original and seven neighbours verified")
