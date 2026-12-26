# SPDX-License-Identifier: GPL-3.0-or-later
"""Export a static branch, keeping installation transforms in a sidecar."""

import json
from array import array
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

from .assembly import flatten, index_parts, matrix

# Blender +Z up -> glTF +Y up. Positive X is unchanged.
BASIS = Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, -1, 0, 0), (0, 0, 0, 1)))


def gltf_matrix(m):
    return flatten(BASIS @ m @ BASIS.transposed())


def box_bounds(obj):
    # Blender's bounding box describes local mesh axes before rotation.
    pts = [BASIS @ (obj.matrix_world @ Vector(c)) for c in obj.bound_box]
    return [[fn(v) for v in zip(*pts)] for fn in (min, max)]


def descendants(parts, roots):
    if not roots:
        return set(parts)
    unknown = set(roots) - parts.keys()
    if unknown:
        raise KeyError(f"Missing roots: {sorted(unknown)}")
    by_parent = {}
    for uid, o in parts.items():
        if o.parent is not None:
            by_parent.setdefault(o.parent.get("pcf_id"), []).append(uid)
    todo = list(roots)
    result = set()
    while todo:
        uid = todo.pop()
        if uid not in result:
            result.add(uid)
            todo.extend(by_parent.get(uid, []))
    return result


def installed_transforms(parts):
    """Recover original mounting frames even if the active view is exploded."""
    frames = {}
    for uid in parts:
        path = []
        node = uid
        while node and node not in frames:
            if node not in parts or node in path:
                raise ValueError(f"{uid}: missing or cyclic saved parent {node}")
            path.append(node)
            node = parts[node]["pcf_parent"]
        parent = frames[node] if node else Matrix.Identity(4)
        for name in reversed(path):
            parent = parent @ matrix(list(parts[name]["pcf_mount"]))
            frames[name] = parent
    return frames


def used_materials(obj):
    """Match glTF primitives even if a trim left unused slots on the mesh."""
    faces = obj.data.polygons
    indices = array("i", [0]) * len(faces)
    faces.foreach_get("material_index", indices)
    slots = obj.material_slots
    names = {}
    for index in sorted(set(indices)):
        if index >= len(slots) or slots[index].material is None:
            raise ValueError(f"{obj.name}: faces reference an empty material slot {index}")
        names[slots[index].material.name] = None
    if not names:
        raise ValueError(f"{obj.name}: cannot export a mesh without faces")
    return list(names)


def make_manifest(selected, installation):
    rows = []
    for uid, obj in sorted(selected.items()):
        parent = obj.parent.get("pcf_id") if obj.parent else None
        if parent and parent not in selected:
            raise ValueError(f"{uid} still depends on a non-exported parent")
        mesh = obj.type == "MESH"
        row = {
            "id": uid,
            "parent": parent,
            "kind": "part" if mesh else "group",
            "world": gltf_matrix(obj.matrix_world),
            "local": gltf_matrix(obj.matrix_local),
            "materials": used_materials(obj) if mesh else [],
            "evidence": obj["pcf_evidence"],
            "module": obj["pcf_module"],
            "role": obj["pcf_role"],
            "source": obj.get("pcf_source", ""),
            "installed_world": gltf_matrix(installation[uid]),
            "installed_parent": obj["pcf_parent"] or None,
        }
        if mesh:
            row["bounds"] = box_bounds(obj)
        if "pcf_family" in obj:
            row["family"] = obj["pcf_family"]
            row["independent"] = bool(obj.get("pcf_unique", False))
        if "pcf_axis" in obj:
            row["axis"] = list(BASIS.to_3x3() @ Vector(obj["pcf_axis"]))
        if "pcf_support_group" in obj:
            row["support_group"] = obj["pcf_support_group"]
        if "pcf_contacts" in obj:
            points = list(obj["pcf_contacts"])
            if len(points) % 3:
                raise ValueError(f"{uid}: expected triplets of contact coordinates")
            row["contact_points"] = [
                list(BASIS @ (obj.matrix_world @ Vector(points[i : i + 3])))
                for i in range(0, len(points), 3)
            ]
        if "pcf_weight" in obj:
            row["weight"] = float(obj["pcf_weight"])
        rows.append(row)
    return {"schema_version": 1, "units": "m", "basis": "glTF", "parts": rows}


def export(path, roots=None, omit_inferred=False, origin=False, parts=None, writer="blender"):
    """Filter a hierarchy, reparenting retained descendants to their nearest ancestor.

    Set origin=True to centre a single installed branch on its interface.
    The source hierarchy and selection are restored even if the exporter fails.
    """
    path = Path(path).absolute()
    if path.suffix.lower() != ".glb":
        raise ValueError("Expected a GLB destination")
    path.parent.mkdir(parents=True, exist_ok=True)
    parts = index_parts() if parts is None else parts
    keep = descendants(parts, roots)
    if omit_inferred:
        keep = {i for i in keep if parts[i]["pcf_evidence"] != "inferred"}
    if not keep or not any(parts[i].type == "MESH" for i in keep):
        raise ValueError("No exportable mesh parts")
    if origin and (not roots or len(roots) != 1 or roots[0] not in keep):
        raise ValueError("Origin export needs exactly one retained root")
    view = bpy.context.view_layer
    view.update()
    selected = {i: parts[i] for i in sorted(keep)}
    mounts = installed_transforms(parts)
    installation = {i: o.matrix_world.copy() for i, o in selected.items()}
    start = installation[roots[0]].inverted() if origin else Matrix.Identity(4)
    changes = []
    was_selected = list(bpy.context.selected_objects)
    active = view.objects.active
    try:
        for o in was_selected:
            o.select_set(False)
        for uid, o in selected.items():
            par = o.parent
            while par is not None and par.get("pcf_id") not in keep:
                par = par.parent
            if par != o.parent or (origin and par is None):
                changes.append((o, o.parent, o.matrix_parent_inverse.copy(), o.matrix_basis.copy()))
                o.parent = par
                o.matrix_parent_inverse = Matrix.Identity(4)
                if par is None:
                    o.matrix_basis = start @ installation[uid]
                else:
                    o.matrix_basis = installation[par["pcf_id"]].inverted() @ installation[uid]
            if writer == "blender":
                if not o.visible_get() or o.hide_select:
                    raise ValueError(
                        f"{uid}: display and enable selection on the source collection first"
                    )
                o.select_set(True)
        view.update()
        manifest = make_manifest(selected, mounts)
        if writer == "blender":
            # Linked data is shared. No camera, light, driver, animation or custom script is embedded.
            result = bpy.ops.export_scene.gltf(
                filepath=str(path),
                export_format="GLB",
                check_existing=False,
                use_selection=True,
                export_extras=True,
                export_yup=True,
                export_animations=False,
                export_skins=False,
                export_morph=False,
                export_lights=False,
                export_cameras=False,
                export_apply=False,
                export_materials="EXPORT",
                export_gpu_instances=False,
            )
            if result != {"FINISHED"} or not path.is_file():
                raise RuntimeError(f"glTF export unsuccessful: {result}")
        else:
            raise ValueError(f"Unknown writer: {writer}")
        path.with_suffix(".json").write_text(
            json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        return manifest
    finally:
        for o, par, inverse, basis in reversed(changes):
            o.parent = par
            o.matrix_parent_inverse = inverse
            o.matrix_basis = basis
        for o in selected.values():
            o.select_set(False)
        for o in was_selected:
            o.select_set(True)
        view.objects.active = active
        view.update()
