# SPDX-License-Identifier: GPL-3.0-or-later
"""Extract branches, partition or group regions, or return a mesh to a working copy.

Run in a fresh Blender background process via tools/run_blender.py.
See docs/components.md for the file contract and editing workflow.
"""

import argparse
import hashlib
import math
import os
import shutil
import sys
from array import array
from contextlib import ExitStack, suppress
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector

_HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(_HERE), str(_HERE.parent / "src")]
from pcf_blend import index_parts  # noqa: E402
from pcf_blend.assembly import ID_RE, flatten, matrix  # noqa: E402
from pcf_blend.exchange import descendants  # noqa: E402

VERSION = 1
PARTITION_VERSION = 2
ANCHOR = "pcf_component_anchor"
ROOT = "pcf_component_root"
SOURCE = "pcf_component_sha256"
FORMAT = "pcf_component_version"
CUTS = "pcf_component_cuts"
REGION = "pcf_component_region_sha256"


def _digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(256 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _check_revisions(inputs):
    """A matching branch alone cannot identify the revision of a full assembly."""
    for path, expected in inputs:
        if _digest(path) != expected:
            raise ValueError(f"Input changed during the component operation: {path}")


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


def _discard(path, created):
    # Another writer may have replaced a path since our exclusive creation.
    with suppress(FileNotFoundError):
        if os.path.samestat(path.lstat(), created):
            if path.is_dir():
                path.rmdir()
            else:
                path.unlink()


def _publish_all(files, inputs=(), folder=None):
    """Check the input revisions on both sides of a potentially long batch copy."""
    _check_revisions(inputs)
    with ExitStack() as rollback:
        if folder is not None:
            folder.mkdir(parents=True, exist_ok=False)
            rollback.callback(_discard, folder, folder.lstat())
        for staged, path in files:
            path.parent.mkdir(parents=True, exist_ok=True)
            with staged.open("rb") as src, path.open("xb") as dest:
                rollback.callback(_discard, path, os.fstat(dest.fileno()))
                shutil.copyfileobj(src, dest, 256 * 1024)
        _check_revisions(inputs)
        rollback.pop_all()


def _publish(staged, path):
    _publish_all([(staged, path)])


def _matches(a, b):
    return len(a) == len(b) == 16 and all(abs(x - y) <= 0.00002 for x, y in zip(a, b))


def _hierarchy(parts):
    """Require the current parent chain to agree with the stored installation."""
    children = {}
    for uid, obj in parts.items():
        parent = obj.get("pcf_parent")
        if (
            not isinstance(uid, str)
            or not ID_RE.fullmatch(uid)
            or not isinstance(parent, str)
            or (parent and parent not in parts)
            or obj.parent != parts.get(parent)
        ):
            raise ValueError(f"Restore the saved hierarchy first: {uid}")
        children.setdefault(parent, []).append(uid)
    return children


def _anchors(parts, root, branch):
    anchors = set()
    cursor = parts[root]["pcf_parent"]
    while cursor:
        if cursor in anchors or cursor in branch:
            raise ValueError(f"Cyclic hierarchy at {cursor}")
        anchors.add(cursor)
        cursor = parts[cursor]["pcf_parent"]
    return anchors


def _branch(parts, root, cuts=()):
    if not isinstance(root, str) or root not in parts:
        raise ValueError(f"Unknown root {root!r}")
    _hierarchy(parts)
    branch = descendants(parts, [root])
    anchors = _anchors(parts, root, branch)
    if cuts:
        if root in cuts or not set(cuts) < branch:
            raise ValueError("A cut lies outside the original branch")
        branch -= descendants(parts, cuts)
        if any(parts[k]["pcf_parent"] not in branch for k in cuts):
            raise ValueError("Expected immediate region boundaries")
    if not any(parts[k].type == "MESH" for k in branch):
        raise ValueError(f"{root} has no mesh descendants")
    return branch, anchors


def _root_names(roots):
    """PCF IDs become portable file stems only for the partition command."""
    seen = set()
    for key in roots:
        if not isinstance(key, str) or not ID_RE.fullmatch(key) or key.endswith("."):
            raise ValueError(f"Unsafe partition filename for {key!r}")
        device = key.partition(".")[0].upper()
        if device in {"CON", "PRN", "AUX", "NUL"} or (
            len(device) == 4 and device[:3] in {"COM", "LPT"} and device[3].isdigit()
        ):
            raise ValueError(f"Reserved partition filename for {key!r}")
        if key.casefold() in seen:
            raise ValueError(f"Duplicate partition filename for {key!r}")
        seen.add(key.casefold())
    if not seen:
        raise ValueError("Provide at least one partition root")


def _partition(parts, roots):
    """Walk from each top-level mount, changing owners at designated roots."""
    children = _hierarchy(parts)
    top = children.get("", [])
    missing = set(top) - set(roots)
    unknown = set(roots) - parts.keys()
    if unknown:
        raise ValueError(f"Unknown partition roots: {sorted(unknown)}")
    if missing:
        raise ValueError(f"Include every assembly root: {sorted(missing)}")
    regions = {key: set() for key in roots}
    cuts = {key: [] for key in roots}
    todo = [(key, None) for key in top]
    while todo:
        key, owner = todo.pop()
        if key in regions:
            if owner is not None:
                cuts[owner].append(key)
            owner = key
        regions[owner].add(key)
        todo.extend((child, owner) for child in children.get(key, ()))
    if sum(map(len, regions.values())) != len(parts):
        raise ValueError("Cyclic or disconnected assembly hierarchy")
    return [(regions[key], _anchors(parts, key, regions[key]), sorted(cuts[key])) for key in roots]


def _group_plan(parts, regions, roots):
    """Connect the selected regions using only the empty mounts between them."""
    plans = dict(zip(regions, _partition(parts, regions), strict=True))
    root = roots[0]
    common = plans[root][1] | {root}
    branch = set()
    for key in roots:
        owned, ancestors, _ = plans[key]
        branch.update(owned)
        common.intersection_update(ancestors | {key})
    if not common:
        raise ValueError("Selected regions must belong to the same assembly tree")
    while root not in common:
        root = parts[root]["pcf_parent"]

    # Higher parents become ordinary empty anchors. The common root and
    # intermediate mounts are part of the returned branch itself.
    for key in roots:
        while key != root:
            key = parts[key]["pcf_parent"]
            if key not in branch and parts[key].type != "EMPTY":
                raise ValueError(f"Cannot include unselected mesh {key!r} as a connecting mount")
            branch.add(key)
    cuts = sorted(k for k, obj in parts.items() if k not in branch and obj["pcf_parent"] in branch)
    restored, anchors = _branch(parts, root, cuts)
    if restored != branch:
        raise ValueError("Selected regions cannot be restored from these boundaries")
    return root, (branch, anchors, cuts)


def _region_digest(digest, root, branch, anchors, cuts):
    # Separators cannot occur in a PCF ID. This catches accidental edits to
    # the stored boundary or object IDs, not deliberate forgery.
    values = [digest, root, ",".join(sorted(branch)), ",".join(sorted(anchors)), ",".join(cuts)]
    return hashlib.sha256("|".join(values).encode("ascii")).hexdigest()


def _read_cuts(scene, digest, root, branch, anchors):
    if scene[FORMAT] == VERSION:
        if CUTS in scene or REGION in scene:
            raise ValueError("Unexpected region metadata in a regular extraction")
        return []
    raw = scene.get(CUTS)
    if not isinstance(raw, str):
        raise ValueError("Missing partition boundaries")
    cuts = raw.split(",") if raw else []
    if (
        cuts != sorted(set(cuts))
        or any(not ID_RE.fullmatch(k) or k in branch or k in anchors for k in cuts)
        or scene.get(REGION) != _region_digest(digest, root, branch, anchors, cuts)
    ):
        raise ValueError("Changed partition membership or boundaries")
    return cuts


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


def _stage(path, parts, root, branch, anchors, digest, cuts=None):
    # A new scene avoids copying collections, text blocks and unrelated objects.
    # Original mesh IDs keep their sharing and exact local material datablocks.
    scene = bpy.data.scenes.new("Component")
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    scene[FORMAT], scene[ROOT], scene[SOURCE] = VERSION, root, digest
    if cuts is not None:
        scene[FORMAT] = PARTITION_VERSION
        scene[CUTS] = ",".join(cuts)
        scene[REGION] = _region_digest(digest, root, branch, anchors, cuts)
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
    """Fit owned mesh boxes, or the mount origins of a group-only region."""
    view = bpy.context.view_layer
    has_mesh = any(obj.type == "MESH" for obj in parts.values())
    rotation = Vector((0.58, -1, 0.32)).to_track_quat("Z", "Y")
    inverse = rotation.inverted().to_matrix().to_4x4()
    low, high = [math.inf] * 3, [-math.inf] * 3
    for obj in parts.values():
        if obj.get(ANCHOR):
            if not has_mesh:
                obj.hide_set(True)
            continue
        obj.select_set(True)
        if has_mesh and obj.type != "MESH":
            continue
        transform = inverse @ obj.matrix_world
        for corner in obj.bound_box if has_mesh else [(0, 0, 0)]:
            p = transform @ Vector(corner)
            for j in range(3):
                low[j], high[j] = min(low[j], p[j]), max(high[j], p[j])
    view.objects.active = parts[root]
    centre = rotation @ ((Vector(low) + Vector(high)) / 2)
    width, height, depth = Vector(high) - Vector(low)
    if not has_mesh:
        size = max(0.025, max(width, height, depth) * 0.05)
        for obj in parts.values():
            if not obj.get(ANCHOR):
                obj.empty_display_size = size
        width += 4 * size
        height += 4 * size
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
            space.overlay.show_extras = not has_mesh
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
    jobs = [(uid, _path(out, output=True)) for uid, out in requests]
    paths = {path for _, path in jobs}
    if not jobs or len(paths) != len(jobs) or any(paths.intersection(p.parents) for p in paths):
        raise ValueError("Provide distinct outputs for each root")
    _write_components(_path(source), jobs)


def partition(source, output, roots):
    """Write non-overlapping regions and their positioning anchors in user order."""
    roots = list(roots)
    _root_names(roots)
    folder = Path(output).absolute()
    if folder.exists() or folder.is_symlink():
        raise ValueError(f"Choose a new output directory: {folder}")
    folder = folder.resolve()
    jobs = [(uid, folder / f"{uid}.blend") for uid in roots]
    _write_components(_path(source), jobs, folder)


def group(source, output, regions, roots):
    """Write one editable component from selected roots of a complete partition."""
    try:
        regions = [regions] if isinstance(regions, str) else list(regions)
        roots = [roots] if isinstance(roots, str) else list(roots)
    except TypeError as exc:
        raise ValueError("Expected partition and selection ID lists") from exc
    _root_names(regions)
    _root_names(roots)
    unknown = set(roots) - set(regions)
    if unknown:
        raise ValueError(f"Selected IDs must be partition roots: {sorted(unknown)}")
    destination = _path(output, output=True)
    _write_components(_path(source), selection=(destination, regions, roots))


def _write_components(source, jobs=(), folder=None, *, selection=None):
    digest = _digest(source)
    inputs = [(source, digest)]
    parts = _open(source)
    _check_revisions(inputs)
    if ROOT in bpy.context.scene:
        raise ValueError("Start extraction from a full assembly")
    if selection is not None:
        destination, regions, roots = selection
        root, plan = _group_plan(parts, regions, roots)
        jobs, plans = [(root, destination)], [plan]
        action = "PCF_GROUP"
    elif folder is None:
        plans = [(*_branch(parts, uid), None) for uid, _ in jobs]
        action = "PCF_EXTRACT"
    else:
        plans = _partition(parts, [uid for uid, _ in jobs])
        action = "PCF_PARTITION"
    _check(
        parts, {key for branch, anchors, _ in plans for group in (branch, anchors) for key in group}
    )
    names = {uid: obj.name for uid, obj in parts.items()}
    with TemporaryDirectory() as tmp:
        staging = Path(tmp)
        for i, ((uid, _), (branch, anchors, cuts)) in enumerate(zip(jobs, plans)):
            _stage(staging / f"branch-{i}.blend", parts, uid, branch, anchors, digest, cuts)
        del parts
        bpy.ops.wm.read_factory_settings(use_empty=True)
        for i, ((uid, _), (branch, anchors, cuts)) in enumerate(zip(jobs, plans)):
            parts = _open(staging / f"branch-{i}.blend")
            meshes = {o.data for o in parts.values() if o.type == "MESH"}
            scene = bpy.context.scene
            if (
                set(parts) != branch | anchors
                or len(bpy.data.objects) != len(parts)
                or set(bpy.data.meshes) != meshes
                or bpy.data.texts
                or scene.get(SOURCE) != digest
                or scene.get(ROOT) != uid
                or scene.get(FORMAT) != (VERSION if cuts is None else PARTITION_VERSION)
                or _read_cuts(scene, digest, uid, branch, anchors) != (cuts or [])
                or any(bool(o.get(ANCHOR)) != (k in anchors) for k, o in parts.items())
                or any(parts[k].type != "EMPTY" for k in anchors)
            ):
                raise ValueError(f"Unexpected data in branch {uid}")
            for key, obj in parts.items():
                obj.name = names[key]
            _frame(parts, uid)
            _save(staging / f"ready-{i}.blend")
        files = [(staging / f"ready-{i}.blend", output) for i, (_, output) in enumerate(jobs)]
        _publish_all(files, inputs, folder)
        for uid, output in jobs:
            print(f"{action} {uid} -> {output}")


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


def _layout(mesh, *, validate=False):
    """Bind UVs to their actual face corners without counting them as geometry edits."""
    if not mesh.uv_layers:
        return ()
    mesh.calc_loop_triangles()
    triangles = _values(mesh.loop_triangles, "loops", 3)
    topology = hashlib.sha256(_values(mesh.loops, "vertex_index"))
    topology.update(triangles)
    topology.update(_values(mesh.loop_triangles, "polygon_index"))
    layers = []
    for layer in mesh.uv_layers:
        values = _values(layer.uv, "vector", 2, "f")
        if len(values) != 2 * len(mesh.loops):
            raise ValueError(f"Incomplete UV layer on {mesh.name}: {layer.name}")
        if validate and layer.name == "PCF Paint":
            # A topology edit may legitimately add or reorder corners. Audit the
            # edited triangulation, never apply a list of UVs by old loop index.
            import numpy as np

            from pcf.uv_audit import verify

            if len(mesh.uv_layers) != 1 or not layer.active or not layer.active_render:
                raise ValueError(f"Expected a single active PCF Paint UV0 on {mesh.name}")
            try:
                verify(
                    np.frombuffer(values, dtype=np.float32).reshape(-1, 2),
                    np.frombuffer(triangles, dtype=np.int32).reshape(-1, 3),
                )
            except ValueError as error:
                raise ValueError(f"Invalid PCF Paint UV0 on {mesh.name}: {error}") from error
        signature = topology.copy()
        signature.update(values)
        layers.append((layer.name, layer.active, layer.active_render, signature.digest()))
    return tuple(layers)


def _layouts(parts, keys, *, validate=()):
    """Keep only small, plain fingerprints. Declared edits are already single-user."""
    cache, layouts = {}, {}
    for uid in keys:
        obj = parts[uid]
        if obj.type == "MESH" and obj.data.uv_layers:
            if obj.data not in cache:
                cache[obj.data] = _layout(obj.data, validate=uid in validate)
            layouts[uid] = cache[obj.data]
    return layouts


def _check_layouts(before, after, selected):
    """Allow a revised mapping alongside a declared geometry edit, never a lost layer."""
    for uid in before.keys() | after.keys():
        old, new = before.get(uid, ()), after.get(uid, ())
        if uid not in selected:
            if old != new:
                raise ValueError(f"Undeclared UV change on {uid}")
        elif [layer[0] for layer in new[: len(old)]] != [layer[0] for layer in old]:
            raise ValueError(f"Missing, renamed or reordered UV layer on {uid}")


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
    if scene.get(FORMAT) not in (VERSION, PARTITION_VERSION) or scene.get(SOURCE) != digest:
        raise ValueError("Component was not extracted from this exact source file")
    root = scene.get(ROOT)
    branch, anchors = _branch(parts, root)
    cuts = _read_cuts(scene, digest, root, branch, anchors)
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
    layouts = _layouts(parts, branch, validate={uid})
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
    return root, cuts, records, indices, layouts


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


def _warn_contacts(ids):
    if ids:
        print(
            "PCF_WARNING Existing contact points may be stale for "
            + ", ".join(sorted(ids))
            + ". Check the exported GLB and JSON with python -m pcf.footprint.",
            file=sys.stderr,
        )


def install(source, edit, uid, output):
    source, edit = _path(source), _path(edit)
    output = _path(output, output=True)
    if source == edit:
        raise ValueError("Choose separate source and component files")
    digest = _digest(source)
    inputs = [(source, digest), (edit, _digest(edit))]
    with TemporaryDirectory() as tmp:
        staged = Path(tmp) / "geometry.blend"
        root, cuts, edited, indices, layouts = _edited(edit, uid, digest, staged)
        _check_revisions(inputs)
        parts = _open(source, layout=True)
        _check_revisions(inputs)
        branch, anchors = _branch(parts, root, cuts)
        _check(parts, branch | anchors)
        _compare(uid, _records(parts, branch, anchors), edited)
        _check_layouts(_layouts(parts, branch), layouts, {uid})
        obj = parts[uid]
        contacts = [uid] if "pcf_contacts" in obj else []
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
        if _layout(new) != layouts.get(uid, ()):
            raise ValueError(f"UV layout changed in transit: {uid}")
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
        if layouts:
            del parts
            bpy.ops.wm.read_factory_settings(use_empty=True)
            restored = _open(ready)
            _compare(None, edited, _records(restored, branch, anchors))
            if _layouts(restored, branch) != layouts:
                raise ValueError(f"UV layout changed on reopening: {uid}")
        _publish_all([(ready, output)], inputs)
    _warn_contacts(contacts)
    print(f"PCF_INSTALL {uid} -> {output} (local geometry and face assignments, source materials)")


def main(argv):
    if not bpy.app.background:
        raise RuntimeError("Use a fresh background Blender process")
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    get = commands.add_parser("extract", help="Write a new editable file per root")
    get.add_argument("source", type=Path)
    get.add_argument("--root", action="append", nargs=2, metavar=("ID", "OUTPUT"), required=True)
    split = commands.add_parser("partition", help="Divide all PCF IDs among disjoint regions")
    split.add_argument("source", type=Path)
    split.add_argument("output", type=Path, metavar="OUTDIR")
    split.add_argument("--roots", nargs="+", metavar="ID", required=True)
    combine = commands.add_parser("group", help="Write selected regions to one editable component")
    combine.add_argument("source", type=Path)
    combine.add_argument("output", type=Path)
    combine.add_argument(
        "--regions",
        action="extend",
        nargs="+",
        metavar="ID",
        required=True,
        help="All partition roots",
    )
    combine.add_argument(
        "--roots",
        action="extend",
        nargs="+",
        metavar="ID",
        required=True,
        help="Selected region IDs",
    )
    put = commands.add_parser("install", help="Return one edited mesh to a new working copy")
    put.add_argument("source", type=Path)
    put.add_argument("edit", type=Path)
    put.add_argument("--id", required=True)
    put.add_argument("--out", required=True, type=Path)
    args = p.parse_args(argv)
    if args.action == "extract":
        extract(args.source, args.root)
    elif args.action == "partition":
        partition(args.source, args.output, args.roots)
    elif args.action == "group":
        group(args.source, args.output, args.regions, args.roots)
    else:
        install(args.source, args.edit, args.id, args.out)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
