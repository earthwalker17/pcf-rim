# SPDX-License-Identifier: GPL-3.0-or-later
"""Extract small installed branches or return one edited mesh to a working copy.

Run in a fresh Blender background process via tools/run_blender.py.
See docs/components.md for the file contract and editing workflow.
"""

import argparse
import hashlib
import math
import shutil
import sys
from array import array
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pcf_blend import index_parts  # noqa: E402
from pcf_blend.assembly import ID_RE, flatten, matrix  # noqa: E402
from pcf_blend.exchange import descendants  # noqa: E402

VERSION = 1
ANCHOR = "pcf_component_anchor"
ROOT = "pcf_component_root"
SOURCE = "pcf_component_sha256"
FORMAT = "pcf_component_version"


def _digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(256 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _path(value, *, output=False):
    p = Path(value).absolute()
    if p.suffix.lower() != ".blend":
        raise ValueError(f"Expected a .blend path: {p}")
    if output:
        if p.exists() or p.is_symlink():
            raise ValueError(f"Choose a new output name: {p}")
    elif not p.is_file():
        raise ValueError(f"Missing input file: {p}")
    return p.resolve()


def _open(path, *, layout=False):
    if bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=layout, use_scripts=False) != {
        "FINISHED"
    }:
        raise RuntimeError(f"Could not open {path}")
    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.view_layer.update()
    if bpy.data.libraries or any(t.use_module or t.filepath for t in bpy.data.texts):
        raise ValueError(
            "Embedded modules, external text files and linked libraries are unsupported"
        )
    if bpy.context.mode != "OBJECT":
        raise ValueError("Save in Object Mode first")
    return index_parts()


def _save(path):
    if bpy.ops.wm.save_as_mainfile(
        filepath=str(path), compress=True, check_existing=False, copy=True, relative_remap=False
    ) != {"FINISHED"}:
        raise RuntimeError(f"Could not save {path}")


def _publish(staged, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with staged.open("rb") as src, path.open("xb") as dest:
        shutil.copyfileobj(src, dest, 256 * 1024)


def _matches(a, b):
    return len(a) == len(b) == 16 and all(abs(x - y) <= 0.00002 for x, y in zip(a, b))


def _branch(parts, root):
    """Require the current parent chain to agree with the stored installation."""
    if root not in parts:
        raise ValueError(f"Unknown root {root!r}")
    for uid, obj in parts.items():
        parent = parts.get(obj.get("pcf_parent"))
        if (
            not isinstance(uid, str)
            or not ID_RE.fullmatch(uid)
            or (parent is None and obj.get("pcf_parent") != "")
            or obj.parent != parent
        ):
            raise ValueError(f"Restore the saved hierarchy first: {uid}")
    branch = descendants(parts, [root])
    anchors = set()
    cursor = parts[root]["pcf_parent"]
    while cursor:
        if cursor in anchors or cursor in branch:
            raise ValueError(f"Cyclic hierarchy at {cursor}")
        anchors.add(cursor)
        cursor = parts[cursor]["pcf_parent"]
    if not any(parts[k].type == "MESH" for k in branch):
        raise ValueError(f"{root} has no mesh descendants")
    return branch, anchors


def _static(block):
    if block.library or block.override_library or block.animation_data:
        raise ValueError(f"Expected local static data: {block.name}")


def _materials(mesh):
    _static(mesh)
    if (
        mesh.shape_keys
        or not mesh.polygons
        or not mesh.materials
        or any(m is None for m in mesh.materials)
    ):
        raise ValueError(f"Expected ordinary faces and filled material slots: {mesh.name}")
    for mat in mesh.materials:
        _static(mat)
        if mat.node_tree:
            _static(mat.node_tree)
            if any(n.type == "SCRIPT" for n in mat.node_tree.nodes):
                raise ValueError(f"Script node in {mat.name}")
    return tuple(m.name for m in mesh.materials)


def _check(parts, keys):
    """Only self-contained mesh and material dependencies may enter a branch."""
    allowed = {}
    identity = flatten(Matrix.Identity(4))
    for uid in keys:
        obj = parts[uid]
        _static(obj)
        if (
            obj.type not in {"EMPTY", "MESH"}
            or obj.modifiers
            or obj.constraints
            or obj.instance_type != "NONE"
            or obj.parent_type != "OBJECT"
            or obj.vertex_groups
        ):
            raise ValueError(f"Expected a plain static mesh or empty: {uid}")
        if (
            not _matches(flatten(obj.matrix_parent_inverse), identity)
            or not _matches(flatten(obj.matrix_local), obj.get("pcf_mount", ()))
            or abs(obj.matrix_local.determinant()) < 1e-12
        ):
            raise ValueError(f"Restore the installed transform first: {uid}")
        if obj.type != "MESH":
            continue
        if any(slot.link != "DATA" for slot in obj.material_slots):
            raise ValueError(f"Object material overrides are unsupported: {uid}")
        mesh = obj.data
        if mesh not in allowed:
            _materials(mesh)
            allowed[mesh] = set(mesh.materials)
            for mat in mesh.materials:
                allowed[mat] = {mat.node_tree}
                if mat.node_tree:
                    allowed[mat.node_tree] = set()
    for dep, users in bpy.data.user_map().items():
        for user in users:
            if user in allowed and dep not in allowed[user]:
                raise ValueError(f"Unsupported dependency from {user.name} to {dep.name}")


def _props(source, dest, anchor):
    for key in source.keys():
        if anchor and key not in {
            "pcf_id",
            "pcf_parent",
            "pcf_mount",
            "pcf_axis",
            "pcf_evidence",
            "pcf_module",
        }:
            continue
        if key.startswith("pcf_") and not key.startswith("pcf_component_"):
            value = source[key]
            if hasattr(value, "to_list"):
                value = value.to_list()
            if not isinstance(value, (bool, str, int, float)) and not (
                isinstance(value, list) and all(isinstance(v, (bool, int, float)) for v in value)
            ):
                raise ValueError(f"Unsupported PCF metadata {source.name}.{key}")
            dest[key] = value


def _stage(path, parts, root, branch, anchors, digest):
    # A new scene avoids copying collections, text blocks and unrelated objects.
    # Original mesh IDs keep their sharing and exact local material datablocks.
    scene = bpy.data.scenes.new("Component")
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    scene[FORMAT], scene[ROOT], scene[SOURCE] = VERSION, root, digest
    copies = {}
    try:
        for uid in sorted(branch | anchors):
            src = parts[uid]
            mesh = src.data if uid in branch and src.type == "MESH" else None
            obj = copies[uid] = bpy.data.objects.new(uid, mesh)
            scene.collection.objects.link(obj)
            _props(src, obj, uid in anchors)
            if uid in anchors:
                obj[ANCHOR] = True
                obj["pcf_role"] = "mount"
                obj["pcf_source"] = ""
                obj.hide_select = True
            obj.empty_display_size = 0.025
            obj.rotation_mode = src.rotation_mode
        for obj in copies.values():
            obj.parent = copies.get(obj["pcf_parent"])
            obj.matrix_basis = matrix(list(obj["pcf_mount"]))
        bpy.data.libraries.write(str(path), {scene}, compress=False)
    finally:
        # The full source scene stays active. Only newly created IDs are removed.
        bpy.data.batch_remove(ids=[scene, *copies.values()])


def _frame(parts, root):
    """Fit the mesh boxes in a three-quarter orthographic view, ignoring anchors."""
    view = bpy.context.view_layer
    rotation = Vector((0.58, -1, 0.32)).to_track_quat("Z", "Y")
    inverse = rotation.inverted().to_matrix().to_4x4()
    low, high = [math.inf] * 3, [-math.inf] * 3
    for obj in parts.values():
        if obj.get(ANCHOR):
            continue
        obj.select_set(True)
        if obj.type == "MESH":
            transform = inverse @ obj.matrix_world
            for corner in obj.bound_box:
                p = transform @ Vector(corner)
                for j in range(3):
                    low[j], high[j] = min(low[j], p[j]), max(high[j], p[j])
    view.objects.active = parts[root]
    centre = rotation @ ((Vector(low) + Vector(high)) / 2)
    width, height, depth = Vector(high) - Vector(low)
    found = False
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            region = space.region_3d
            if not region:
                continue
            found = True
            aspect = max(1.65, area.width / max(1, area.height))
            span = max(width, height * aspect, 0.001)
            space.shading.type = "SOLID"
            space.shading.color_type = "MATERIAL"
            space.overlay.show_relationship_lines = False
            space.overlay.show_extras = False
            space.overlay.show_floor = False
            space.clip_start = 0.001
            space.clip_end = max(100, 10 * (depth + span))
            region.view_perspective = "ORTHO"
            region.view_rotation = rotation
            region.view_location = centre
            region.view_distance = 0.60 * span * space.lens / 36
    if not found:
        raise RuntimeError("No 3D viewport in the startup layout")


def extract(source, requests):
    """Load the full file once, then frame each isolated branch separately."""
    source = _path(source)
    jobs = [(uid, _path(out, output=True)) for uid, out in requests]
    if not jobs or len({path for _, path in jobs}) != len(jobs):
        raise ValueError("Provide distinct outputs for each root")
    digest = _digest(source)
    parts = _open(source)
    if ROOT in bpy.context.scene:
        raise ValueError("Start extraction from a full assembly")
    plans = [_branch(parts, uid) for uid, _ in jobs]
    _check(parts, set().union(*(branch | anchors for branch, anchors in plans)))
    names = {uid: obj.name for uid, obj in parts.items()}
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for i, ((uid, _), (branch, anchors)) in enumerate(zip(jobs, plans)):
            _stage(folder / f"branch-{i}.blend", parts, uid, branch, anchors, digest)
        del parts
        bpy.ops.wm.read_factory_settings(use_empty=True)
        for i, ((uid, _), (branch, anchors)) in enumerate(zip(jobs, plans)):
            parts = _open(folder / f"branch-{i}.blend")
            meshes = {o.data for o in parts.values() if o.type == "MESH"}
            if (
                set(parts) != branch | anchors
                or len(bpy.data.objects) != len(parts)
                or set(bpy.data.meshes) != meshes
                or bpy.data.texts
                or bpy.context.scene.get(SOURCE) != digest
            ):
                raise ValueError(f"Unexpected data in branch {uid}")
            for key, obj in parts.items():
                obj.name = names[key]
            _frame(parts, uid)
            _save(folder / f"ready-{i}.blend")
        for i, (uid, output) in enumerate(jobs):
            _publish(folder / f"ready-{i}.blend", output)
            print(f"PCF_EXTRACT {uid} -> {output}")


def _values(items, key, count=1, code="i"):
    data = array(code, [0]) * (len(items) * count)
    if data:
        items.foreach_get(key, data)
    return data


def _geometry(mesh):
    """Fingerprint only the editable geometry, independent of names and selection."""
    h = hashlib.sha256()
    for items, key, count, code in (
        (mesh.vertices, "co", 3, "f"),
        (mesh.edges, "vertices", 2, "i"),
        (mesh.loops, "vertex_index", 1, "i"),
        (mesh.polygons, "loop_start", 1, "i"),
        (mesh.polygons, "material_index", 1, "i"),
    ):
        values = _values(items, key, count, code)
        if key == "co" and not all(map(math.isfinite, values)):
            raise ValueError(f"Non-finite vertex coordinates: {mesh.name}")
        h.update(len(values).to_bytes(8, "little"))
        h.update(values)
    return h.digest()


def _records(parts, branch, anchors):
    cache, records = {}, {}
    for uid in branch | anchors:
        obj = parts[uid]
        shape = None
        if uid in branch and obj.type == "MESH":
            if obj.data not in cache:
                cache[obj.data] = (_materials(obj.data), _geometry(obj.data))
            shape = cache[obj.data]
        records[uid] = (obj["pcf_parent"], tuple(obj["pcf_mount"]), shape)
    return records


def _edited(path, uid, digest, staged):
    parts = _open(path)
    scene = bpy.context.scene
    if scene.get(FORMAT) != VERSION or scene.get(SOURCE) != digest:
        raise ValueError("Component was not extracted from this exact source file")
    root = scene.get(ROOT)
    branch, anchors = _branch(parts, root)
    if (
        set(parts) != branch | anchors
        or len(bpy.data.objects) != len(parts)
        or any(bool(obj.get(ANCHOR)) != (k in anchors) for k, obj in parts.items())
        or any(parts[k].type != "EMPTY" for k in anchors)
        or uid not in branch
        or parts[uid].type != "MESH"
    ):
        raise ValueError("Expected one extracted branch and a mesh ID inside it")
    _check(parts, parts)
    mesh = parts[uid].data
    if sum(o.data == mesh for o in parts.values()) != 1:
        raise ValueError(f"Make {uid} single-user before editing it")
    if mesh.validate(verbose=False, clean_customdata=False):
        raise ValueError(f"Invalid edited mesh: {uid}")
    records = _records(parts, branch, anchors)
    indices = _values(mesh.polygons, "material_index")
    if min(indices) < 0 or max(indices) >= len(mesh.materials):
        raise ValueError(f"Invalid face material on {uid}")
    # Clear materials only in this disposable session. Blender resets the face
    # indices here, so retain the index buffer separately. No append from the
    # edited scene itself is allowed.
    mesh.materials.clear()
    if any(mesh in users for users in bpy.data.user_map().values()):
        raise ValueError("Edited mesh carries an additional data-block reference")
    bpy.data.libraries.write(str(staged), {mesh}, compress=False)
    return root, records, indices


def _compare(uid, original, edited):
    if original.keys() != edited.keys():
        raise ValueError("The branch membership changed")
    for key, (parent, mount, shape) in original.items():
        other_parent, other_mount, other_shape = edited[key]
        if parent != other_parent or not _matches(mount, other_mount):
            raise ValueError(f"Changed installation frame: {key}")
        if key != uid:
            if shape != other_shape:
                raise ValueError(f"A different mesh or slot list changed: {key}")
        elif shape is None or other_shape is None or shape[0] != other_shape[0]:
            raise ValueError(f"Changed material slots or object type: {key}")
        elif shape[1] == other_shape[1]:
            raise ValueError(f"No geometry or face assignment changed on {key}")


def install(source, edit, uid, output):
    source, edit = _path(source), _path(edit)
    output = _path(output, output=True)
    if source == edit:
        raise ValueError("Choose separate source and component files")
    digest = _digest(source)
    with TemporaryDirectory() as tmp:
        staged = Path(tmp) / "geometry.blend"
        root, edited, indices = _edited(edit, uid, digest, staged)
        parts = _open(source, layout=True)
        branch, anchors = _branch(parts, root)
        _check(parts, branch | anchors)
        _compare(uid, _records(parts, branch, anchors), edited)
        obj = parts[uid]
        old, name = obj.data, obj.data.name
        with bpy.data.libraries.load(str(staged), link=False) as (available, requested):
            if (
                len(available.meshes) != 1
                or available.materials
                or available.objects
                or available.texts
            ):
                raise ValueError("Expected exactly one isolated mesh")
            requested.meshes = list(available.meshes)
        incoming = requested.meshes[0]
        if incoming is None or incoming.library or incoming.materials:
            raise ValueError("Could not load an isolated mesh")
        # Appending can leave a weak library reference to the temporary source.
        # Keep a fresh local copy so the saved file discloses no staging paths.
        new = incoming.copy()
        bpy.data.meshes.remove(incoming, do_unlink=False)
        if new.library_weak_reference is not None:
            raise ValueError("Unexpected library reference on the installed mesh")
        for mat in old.materials:
            new.materials.append(mat)
        new.polygons.foreach_set("material_index", indices)
        new.update()
        if _geometry(new) != edited[uid][2][1]:
            raise ValueError(f"Geometry changed in transit: {uid}")
        obj.data = new
        if old.users:
            new.name = f"{uid}.edit"
            obj["pcf_unique"] = True
        else:
            bpy.data.meshes.remove(old, do_unlink=False)
            new.name = name
        bpy.context.view_layer.update()
        ready = Path(tmp) / "working-copy.blend"
        _save(ready)
        _publish(ready, output)
    print(f"PCF_INSTALL {uid} -> {output} (local geometry and face assignments, source materials)")


def main(argv):
    if not bpy.app.background:
        raise RuntimeError("Use a fresh background Blender process")
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    get = commands.add_parser("extract", help="Write a new editable file per root")
    get.add_argument("source", type=Path)
    get.add_argument("--root", action="append", nargs=2, metavar=("ID", "OUTPUT"), required=True)
    put = commands.add_parser("install", help="Return one edited mesh to a new working copy")
    put.add_argument("source", type=Path)
    put.add_argument("edit", type=Path)
    put.add_argument("--id", required=True)
    put.add_argument("--out", required=True, type=Path)
    args = p.parse_args(argv)
    if args.action == "extract":
        extract(args.source, args.root)
    else:
        install(args.source, args.edit, args.id, args.out)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
