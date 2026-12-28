# SPDX-License-Identifier: GPL-3.0-or-later
"""Merge declared local mesh edits into a fresh copy of a static assembly.

Run in a fresh background process with tools/run_blender.py. All components
must come from the same unmodified source file. The optional destination
scene supplies its own material datablocks and any surrounding environment.
"""

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
import component_cli as component  # noqa: E402
from pcf_blend.assembly import ID_RE, flatten  # noqa: E402


class _Revision(NamedTuple):
    """Plain Python records only. No Blender handles survive a file change."""

    root: str
    cuts: list
    records: dict
    layouts: dict
    sharing: set
    payloads: dict


def _requests(source, destination, requests):
    groups, ordered = {}, []
    seen = set()
    for request in requests:
        if not isinstance(request, (tuple, list)) or len(request) != 2:
            raise ValueError("Expected one component path and mesh ID per edit")
        path, uid = request
        if not isinstance(uid, str) or not ID_RE.fullmatch(uid):
            raise ValueError(f"Invalid mesh ID: {uid!r}")
        if uid in seen:
            raise ValueError(f"Duplicate mesh ID: {uid}")
        seen.add(uid)
        path = component._path(path)
        if path in (source, destination):
            raise ValueError("Use separate assembly and component files")
        groups.setdefault(path, []).append(uid)
        ordered.append(uid)
    if not ordered:
        raise ValueError("Declare at least one mesh edit")
    return groups, ordered


def _sharing(parts, keys):
    groups = {}
    for uid in keys:
        obj = parts[uid]
        if obj.type == "MESH":
            groups.setdefault(obj.data, set()).add(uid)
    return {frozenset(group) for group in groups.values() if len(group) > 1}


def _stage(path, selected, digest, folder):
    """Read one component once. Only isolated, material-free meshes cross scenes."""
    parts = component._open(path)
    scene = bpy.context.scene
    if (
        scene.get(component.FORMAT) not in (component.VERSION, component.PARTITION_VERSION)
        or scene.get(component.SOURCE) != digest
    ):
        raise ValueError("Component was not extracted from this exact source file")
    root = scene.get(component.ROOT)
    branch, anchors = component._branch(parts, root)
    cuts = component._read_cuts(scene, digest, root, branch, anchors)
    if (
        set(parts) != branch | anchors
        or len(bpy.data.objects) != len(parts)
        or any(bool(o.get(component.ANCHOR)) != (key in anchors) for key, o in parts.items())
        or any(parts[key].type != "EMPTY" for key in anchors)
    ):
        raise ValueError("Expected exactly one component and its empty anchors")
    component._check(parts, parts)
    users = Counter(obj.data for obj in parts.values() if obj.type == "MESH")
    payloads = {}
    for number, uid in enumerate(selected):
        if uid not in branch or parts[uid].type != "MESH":
            raise ValueError(f"Expected an owned mesh ID in this component: {uid}")
        mesh = parts[uid].data
        if users[mesh] != 1:
            raise ValueError(f"Make {uid} single-user before editing it")
        if mesh.validate(verbose=False, clean_customdata=False):
            raise ValueError(f"Invalid edited mesh: {uid}")
        indices = component._values(mesh.polygons, "material_index")
        if min(indices) < 0 or max(indices) >= len(mesh.materials):
            raise ValueError(f"Invalid face material on {uid}")
        payloads[uid] = folder / f"geometry-{number}.blend", indices

    # Clearing slots resets face indices. Capture the complete branch first,
    # including parts declared in an overlapping but independent component.
    records = component._records(parts, branch, anchors)
    layouts = component._layouts(parts, branch, validate=payloads)
    sharing = _sharing(parts, branch.difference(selected))
    meshes = {parts[uid].data for uid in selected}
    for mesh in meshes:
        mesh.materials.clear()
    if any(meshes.intersection(refs) for refs in bpy.data.user_map().values()):
        raise ValueError("An edited mesh carries an additional data-block reference")
    folder.mkdir()
    for uid, (staged, _) in payloads.items():
        bpy.data.libraries.write(str(staged), {parts[uid].data}, compress=False)
    return _Revision(root, cuts, records, layouts, sharing, payloads)


def _source(parts, revisions):
    """Compare every component with the pristine assembly before replacing anything."""
    if component.ROOT in bpy.context.scene:
        raise ValueError("Expected a full source assembly")
    plans = [component._branch(parts, r.root, r.cuts) for r in revisions]
    affected = set().union(*(branch | anchors for branch, anchors in plans))
    component._check(parts, affected)
    chain = set()
    for revision, (branch, anchors) in zip(revisions, plans, strict=True):
        expected = component._records(parts, branch, anchors)
        if expected.keys() != revision.records.keys():
            raise ValueError(f"Changed branch membership: {revision.root}")
        untouched = revision.records.copy()
        for uid in revision.payloads:
            if uid not in branch:
                raise ValueError(f"Mesh outside original region: {uid}")
            component._compare(uid, {uid: expected[uid]}, {uid: revision.records[uid]})
            untouched[uid] = expected[uid]
            key = uid
            while key and key not in chain:
                chain.add(key)
                key = parts[key]["pcf_parent"]
        component._compare(None, expected, untouched)
        component._check_layouts(
            component._layouts(parts, branch), revision.layouts, revision.payloads
        )
        if revision.sharing != _sharing(parts, branch.difference(revision.payloads)):
            raise ValueError(f"Undeclared change to mesh sharing: {revision.root}")
    # A mesh ancestor that was only an empty anchor in a component must be
    # checked with its real geometry in the enhanced destination.
    return component._records(parts, chain, set())


def _check_destination(parts, expected):
    """Only the affected chain has to match. Keep destination shader dependencies local."""
    if component.ROOT in bpy.context.scene:
        raise ValueError("Expected a full destination assembly")
    missing = expected.keys() - parts.keys()
    if missing:
        raise ValueError(f"Missing destination ID: {min(missing)}")
    chain = {uid: parts[uid] for uid in expected}
    component._hierarchy(chain)
    identity = flatten(Matrix.Identity(4))
    for uid, obj in chain.items():
        # The target can use existing shader groups and coordinate references.
        # No target material or node tree is appended from another file.
        component._static(obj)
        if (
            obj.type not in {"MESH", "EMPTY"}
            or obj.constraints
            or obj.modifiers
            or obj.vertex_groups
            or obj.instance_type != "NONE"
            or obj.parent_type != "OBJECT"
            or not component._matches(flatten(obj.matrix_parent_inverse), identity)
            or not component._matches(flatten(obj.matrix_local), obj.get("pcf_mount", ()))
            or abs(obj.matrix_local.determinant()) < 1e-12
            or any(slot.link != "DATA" for slot in obj.material_slots)
        ):
            raise ValueError(f"Invalid destination shape or installation frame: {uid}")
    component._compare(None, expected, component._records(chain, set(chain), set()))


# Geometry, face slots and UV coordinates have separate checks. Selection
# and temporary viewport hiding belong to the local editing session.
_SKIP = {
    "position",
    ".edge_verts",
    ".corner_vert",
    ".corner_edge",
    "material_index",
    "sharp_face",
    "sharp_edge",
    "uv_seam",
    ".select_vert",
    ".select_edge",
    ".select_poly",
    ".hide_vert",
    ".hide_edge",
    ".hide_poly",
}
_FIELDS = {
    "BOOLEAN": ("value", 1, "b"),
    "INT": ("value", 1, "i"),
    "INT8": ("value", 1, "b"),
    "FLOAT": ("value", 1, "f"),
    "FLOAT2": ("vector", 2, "f"),
    "FLOAT_VECTOR": ("vector", 3, "f"),
    "FLOAT_COLOR": ("color", 4, "f"),
    "BYTE_COLOR": ("color", 4, "f"),
}


def _mesh_details(mesh, uid):
    """Describe data a whole-mesh swap could overwrite in a separate destination."""

    def digest(records, field, width=1, code="b"):
        return hashlib.sha256(component._values(records, field, width, code)).digest()

    result = {
        "smooth faces": digest(mesh.polygons, "use_smooth"),
        "sharp edges": digest(mesh.edges, "use_edge_sharp"),
        "UV seams": digest(mesh.edges, "use_seam"),
    }
    if mesh.has_custom_normals:
        result["custom normals"] = digest(mesh.corner_normals, "vector", 3, "f")
    if mesh.color_attributes:
        colors = mesh.color_attributes
        result["color roles"] = (colors.active_color_name, colors.default_color_name)
    uv = {prefix + layer.name for layer in mesh.uv_layers for prefix in ("", ".vs.", ".es.")}
    for layer in mesh.attributes:
        name = layer.name
        if name in _SKIP or name in uv:
            continue
        if name in {"custom_normal", ".custom_normal"} and mesh.has_custom_normals:
            continue  # Compared in the resolved corner frame above.
        spec = _FIELDS.get(layer.data_type)
        if spec is None:
            raise ValueError(f"Cannot compare {layer.data_type} attribute {name!r} on {uid}")
        result[f"attribute {name!r}"] = (layer.domain, layer.data_type, digest(layer.data, *spec))
    for key, value in mesh.items():
        if hasattr(value, "to_list"):
            value = value.to_list()
        elif hasattr(value, "to_dict"):
            value = value.to_dict()
        try:
            encoded = json.dumps(value, sort_keys=True, allow_nan=False).encode()
        except (TypeError, ValueError) as error:
            raise ValueError(f"Cannot compare mesh property {key!r} on {uid}") from error
        result[f"property {key!r}"] = hashlib.sha256(encoded).digest()
    return result


def _details(parts, selected):
    cache, result = {}, {}
    for uid in sorted(selected):
        mesh = parts[uid].data
        if mesh not in cache:
            cache[mesh] = _mesh_details(mesh, uid)
        result[uid] = cache[mesh]
    return result


def _check_details(before, after):
    for uid, previous in before.items():
        current = after[uid]
        for field in sorted(previous.keys() | current.keys()):
            if previous.get(field) != current.get(field):
                raise ValueError(f"Destination {field} differs from extraction source: {uid}")


def _require_layers(before, after):
    """A retopology can change values and counts. Keep the named shader inputs."""
    for uid, original in before.items():
        for field, value in original.items():
            if field.startswith("attribute "):
                if after[uid].get(field, ())[:2] != value[:2]:
                    raise ValueError(f"Missing or incompatible {field} on replacement: {uid}")
            elif field == "custom normals" or field.startswith("property "):
                if field not in after[uid]:
                    raise ValueError(f"Missing {field} on replacement: {uid}")


def _replace(obj, staged, indices, expected, shared, layout):
    uid = obj["pcf_id"]
    old, original_name = obj.data, obj.data.name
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
        raise ValueError(f"Could not append isolated geometry: {uid}")
    # A local copy drops Blender's weak pointer to the temporary library.
    new = incoming.copy()
    bpy.data.meshes.remove(incoming, do_unlink=False)
    if new.library_weak_reference is not None:
        raise ValueError(f"Temporary reference on installed mesh: {uid}")
    for material in old.materials:
        new.materials.append(material)
    new.polygons.foreach_set("material_index", indices)
    new.update()
    if tuple(new.materials) != tuple(old.materials) or component._geometry(new) != expected:
        raise ValueError(f"Geometry or materials changed in transit: {uid}")
    if component._layout(new) != layout:
        raise ValueError(f"UV layout changed in transit: {uid}")
    obj.data = new
    if old.users:
        new.name = f"{uid}.edit"
    else:
        bpy.data.meshes.remove(old, do_unlink=False)
        new.name = original_name
    if shared:
        obj["pcf_unique"] = True


def _inventory(edited):
    """Protect unrelated geometry, links, object names and the active scene context."""
    scene = bpy.context.scene
    objects, shapes = {}, {}
    for obj in scene.objects:
        uid = obj.get("pcf_id")
        data_name = obj.data.name if obj.data else None
        shape, slots = None, None
        if obj.type == "MESH":
            slots = tuple(
                slot.material.name if slot.material else None for slot in obj.material_slots
            )
            if uid in edited:
                data_name = None
            else:
                if obj.data not in shapes:
                    shapes[obj.data] = component._geometry(obj.data), component._layout(obj.data)
                shape = shapes[obj.data]
        objects[obj.name] = (
            uid,
            obj.type,
            obj.parent.name if obj.parent else None,
            data_name,
            slots,
            shape,
        )
    return (
        scene.name,
        scene.camera.name if scene.camera else None,
        scene.world.name if scene.world else None,
        objects,
    )


def _install(parts, revisions, chain, selected):
    before = _inventory(selected)
    shared = {uid for uid in selected if parts[uid].data.users > 1}
    for revision in revisions:
        for uid, (staged, indices) in revision.payloads.items():
            shape = revision.records[uid][2]
            _replace(
                parts[uid], staged, indices, shape[1], uid in shared, revision.layouts.get(uid, ())
            )
            parent, mount, _ = chain[uid]
            chain[uid] = parent, mount, shape
    bpy.context.view_layer.update()
    return before


def _verify(ready, before, chain, selected, layouts, details=None):
    parts = component._open(ready)
    _check_destination(parts, chain)
    if _inventory(selected) != before:
        raise ValueError("Unrelated geometry, names, links or scene context changed")
    if component._layouts(parts, selected) != layouts:
        raise ValueError("An installed UV layout changed on reopening")
    if details is not None and _details(parts, selected) != details:
        raise ValueError("Installed mesh attributes changed on reopening")
    users = Counter(o.data for o in bpy.data.objects if o.type == "MESH")
    for uid in selected:
        mesh = parts[uid].data
        if users[mesh] != 1 or mesh.library_weak_reference is not None:
            raise ValueError(f"Expected one independent local mesh: {uid}")
    return sum(obj.type == "MESH" for obj in parts.values())


def merge(source, requests, output, *, onto=None):
    """Install a list of (component file, mesh ID) edits into one new .blend.

    Every changed mesh must be declared in its own component. Different files
    may contain the same unedited neighbours. An optional enhanced scene must
    match the source geometry, slot names and placements on each edited chain.
    Existing UV layouts and mesh attributes on the edited destination objects
    must match the extraction source before the incoming meshes replace them.
    """
    if not bpy.app.background:
        raise RuntimeError("Use a fresh background Blender process")
    source = component._path(source)
    output = component._path(output, output=True)
    destination = source if onto is None else component._path(onto)
    groups, ordered = _requests(source, destination, requests)
    selected = set(ordered)
    paths = dict.fromkeys([source, destination, *groups])
    inputs = {path: component._digest(path) for path in paths}
    digest = inputs[source]
    with TemporaryDirectory(prefix="pcf-merge-") as tmp:
        folder = Path(tmp)
        revisions = [
            _stage(path, ids, digest, folder / f"component-{i}")
            for i, (path, ids) in enumerate(groups.items())
        ]
        component._check_revisions(inputs.items())
        parts = component._open(source, layout=source == destination)
        component._check_revisions([(source, digest)])
        chain = _source(parts, revisions)
        if destination != source:
            templates = component._layouts(parts, selected)
            details = _details(parts, selected)
            del parts
            bpy.ops.wm.read_factory_settings(use_empty=True)
            parts = component._open(destination, layout=True)
            component._check_revisions([(destination, inputs[destination])])
            _check_destination(parts, chain)
            # Compare the two unedited installations. The revision can have a
            # different loop count, so copying destination UVs by index is unsafe.
            for uid, layout in component._layouts(parts, selected).items():
                if templates.get(uid) != layout:
                    raise ValueError(f"Destination UV layout differs from extraction source: {uid}")
            _check_details(details, _details(parts, selected))
        layouts = {
            uid: revision.layouts[uid]
            for revision in revisions
            for uid in revision.payloads
            if uid in revision.layouts
        }
        contacts = [uid for uid in selected if "pcf_contacts" in parts[uid]]
        before = _install(parts, revisions, chain, selected)
        installed = None
        if destination != source:
            installed = _details(parts, selected)
            _require_layers(details, installed)
        del parts, revisions
        ready = folder / "working-copy.blend"
        component._save(ready)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        count = _verify(ready, before, chain, selected, layouts, installed)
        component._publish_all([(ready, output)], inputs.items())
    component._warn_contacts(contacts)
    return {
        "edited_ids": ordered,
        "edit_count": len(ordered),
        "component_count": len(groups),
        "part_count": count,
        "onto": onto is not None,
    }


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="original installed assembly")
    parser.add_argument(
        "--edit",
        action="append",
        required=True,
        nargs=2,
        metavar=("COMPONENT", "ID"),
        help="declare one changed mesh in an extracted branch or partition (repeatable)",
    )
    parser.add_argument("--out", required=True, type=Path, help="new working copy")
    parser.add_argument("--onto", type=Path, help="compatible destination scene")
    args = parser.parse_args(argv)
    report = merge(args.source, args.edit, args.out, onto=args.onto)
    print("PCF_MERGE", json.dumps(report))
    return report


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
