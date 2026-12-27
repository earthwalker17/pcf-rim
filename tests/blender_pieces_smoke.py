# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with python tools/run_blender.py --threads 1 tests/blender_pieces_smoke.py."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "blender"), str(ROOT / "src")]

from pcf_blend import Assembly, Geo, clean_scene, index_parts, pieces, restore_mounts  # noqa: E402
from pcf_blend.assembly import flatten  # noqa: E402
from pcf_blend.exchange import export  # noqa: E402

from pcf.audit import audit_files  # noqa: E402

IDENTITY = flatten(Matrix.Identity(4))


def _sample():
    clean_scene()
    a = Assembly({"Steel": ("526174", 0.8, 0.4), "Blue": ("21498e", 0.2, 0.5)})
    root = a.group("rack", None, (1, 3, 4))
    # The first two solids touch at a face without sharing vertex indices.
    # Interleave all vertices and faces to catch accidental sorting by seed.
    stock = Geo()
    for x, name in [(-2, "Steel"), (0, "Blue"), (3, "Steel")]:
        stock.box((x, 0, 0), (2, 2, 2), name)
    geo = Geo()
    geo.v = [stock.v[i + j * 8] for i in range(8) for j in range(3)]
    for i in range(6):
        for j in range(3):
            face = stock.f[i + j * 6]
            name = "Blue" if i == 5 and j == 2 else stock.m[i + j * 6]
            geo.face(tuple((v % 8) * 3 + j for v in face), name, smooth=i % 2 == 0)
    obj = a.part("row", "rack", geo, at=(0, 0, 0), source="bench", role="fastener", family="stock")
    a.copy("peer", "row", offset=(0, 6, 0))
    a.part("tab", "row", Geo().box((0, 0, 2), (1, 1, 1), "Steel"))
    root.rotation_euler = (0.07, -0.14, 0.21)
    a.finish()
    root["pcf_mount"] = flatten(root.matrix_basis)
    for edge in obj.data.edges:
        edge.use_edge_sharp = edge.index % 3 == 0
        edge.use_seam = edge.index % 5 == 1
    obj.data.update()
    return obj


def _shape(mesh, selected=None):
    ids = range(len(mesh.vertices)) if selected is None else selected
    remap = {i: j for j, i in enumerate(ids)}
    return (
        tuple(m.name for m in mesh.materials),
        tuple(tuple(mesh.vertices[i].co) for i in ids),
        tuple(
            (tuple(remap[v] for v in e.vertices), e.use_edge_sharp, e.use_seam)
            for e in mesh.edges
            if e.vertices[0] in remap
        ),
        tuple(
            (tuple(remap[v] for v in f.vertices), f.material_index, f.use_smooth)
            for f in mesh.polygons
            if f.vertices[0] in remap
        ),
    )


def _reject(obj, seeds, uid="removed"):
    old = obj.data
    objects, meshes = set(bpy.data.objects), set(bpy.data.meshes)
    try:
        pieces.split(obj, seeds, uid)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected an invalid split to fail")
    assert set(bpy.data.objects) == objects and set(bpy.data.meshes) == meshes
    assert obj.data == old and "pcf_unique" not in obj


def _rejections(obj):
    for bad in ([], None, "1", [True], [-1], [24], [1.5], [0, 0], [0, 3], [0, 1, 2]):
        _reject(obj, bad)
    for uid in ("", "../x", "peer", "rack"):
        _reject(obj, [0], uid)
    for field, value in (("pcf_contacts", [0.0, 0.0, 0.0]), ("pcf_weight", 3.0)):
        obj[field] = value
        _reject(obj, [0])
        del obj[field]
    modifier = obj.modifiers.new("Unsupported", "BEVEL")
    _reject(obj, [0])
    obj.modifiers.remove(modifier)
    attr = obj.data.attributes.new("Unsigned", "FLOAT", "POINT")
    _reject(obj, [0])
    obj.data.attributes.remove(attr)
    obj.location.x += 0.2
    _reject(obj, [0])
    restore_mounts()

    # Also fail after the staged meshes have been linked. The original data
    # and all its users must survive, with no new object or orphan mesh.
    old, matches = obj.data, pieces._matches
    with patch.object(pieces, "_matches", lambda a, b: obj.data == old and matches(a, b)):
        _reject(obj, [0])
    assert obj.data == index_parts()["peer"].data and old.users == 2


def check(folder):
    obj = _sample()
    report = pieces.describe(obj)
    assert [p["seed"] for p in report] == [0, 1, 2]
    assert all((p["vertices"], p["faces"]) == (8, 6) for p in report)
    assert [p["materials"] for p in report] == [["Steel"], ["Blue"], ["Steel", "Blue"]]
    assert report[0]["bounds"] == [(-3, -1, -1), (-1, 1, 1)]
    assert report[2]["bounds"] == [(2, -1, -1), (4, 1, 1)]
    old = obj.data
    before = _shape(old)
    _rejections(obj)
    selected = pieces.selected_vertices(obj, [11, 3])
    assert selected == [v for v in range(24) if v % 3 != 1]
    keep = _shape(old, range(1, 24, 3))
    take = _shape(old, selected)
    parts = index_parts()
    frames = {k: tuple(flatten(o.matrix_world)) for k, o in parts.items()}
    mount = tuple(obj["pcf_mount"])
    new = pieces.split(obj, [11, 3], "pair")
    assert new.parent == obj and parts["tab"].parent == obj
    assert tuple(obj["pcf_mount"]) == mount and obj["pcf_family"] == "stock"
    assert new["pcf_id"] == "pair" and new["pcf_parent"] == "row"
    assert list(new["pcf_mount"]) == flatten(new.matrix_basis) == IDENTITY
    assert all(abs(a - b) < 2e-5 for a, b in zip(flatten(new.matrix_local), IDENTITY))
    assert flatten(new.matrix_world) == flatten(obj.matrix_world)
    assert new["pcf_unique"] and obj["pcf_unique"]
    for field in ("pcf_module", "pcf_evidence", "pcf_role", "pcf_source"):
        assert new[field] == obj[field]
    assert tuple(new.users_collection) == tuple(obj.users_collection)
    assert len({new.data, obj.data, old}) == 3
    assert tuple(new.data.materials) == tuple(obj.data.materials) == tuple(old.materials)
    assert parts["peer"].data == old and _shape(old) == before
    assert _shape(obj.data) == keep and _shape(new.data) == take
    assert all(tuple(flatten(o.matrix_world)) == frames[k] for k, o in parts.items())

    path = folder / "split.blend"
    assert bpy.ops.wm.save_as_mainfile(filepath=str(path)) == {"FINISHED"}
    assert bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False) == {
        "FINISHED"
    }
    parts = index_parts()
    restore_mounts(parts)
    assert _shape(parts["pair"].data) == take and _shape(parts["row"].data) == keep
    assert _shape(parts["peer"].data) == before
    assert parts["pair"].parent == parts["tab"].parent == parts["row"]
    full = folder / "full.glb"
    manifest = export(full)
    rows = {r["id"]: r for r in manifest["parts"]}
    assert rows["row"]["materials"] == ["Blue"]
    assert rows["pair"]["materials"] == ["Steel", "Blue"]
    assert rows["pair"]["installed_parent"] == "row"
    assert rows["pair"]["installed_world"] == rows["row"]["installed_world"]
    assert audit_files(full, full.with_suffix(".json"))["part_count"] == 4
    single = folder / "pair.glb"
    export(single, roots=["pair"], origin=True)
    verified = audit_files(
        single, single.with_suffix(".json"), installed_path=full.with_suffix(".json")
    )
    assert verified["part_count"] == 1

    # A second split uses the new index space and releases its unshared source.
    count = len(bpy.data.meshes)
    piece = pieces.split(parts["pair"], [1], "last")
    assert piece.parent == parts["pair"] and len(bpy.data.meshes) == count + 1
    assert len(pieces.describe(piece)) == len(pieces.describe(parts["pair"])) == 1
    parts["peer"].data.uv_layers.new()
    _reject(parts["peer"], [0])
    clean_scene()


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Use a fresh background Blender process")
    with TemporaryDirectory() as folder:
        check(Path(folder))
    print("PCF_PIECES_OK: connected pieces, stable indexing, shared data and reinstallation")
