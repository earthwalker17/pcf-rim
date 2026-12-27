# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect and separate edge-connected pieces of a static PCF mesh in Object Mode.

Seeds are vertex indices in the current mesh. Work in its local coordinates,
including when a part has a rotated parent or shares data with other objects.
"""

import math
from array import array

import bpy
from mathutils import Matrix

from .assembly import ID_RE, VALID_EVIDENCE, flatten, index_parts

_IDENTITY = flatten(Matrix.Identity(4))
_ATTRIBUTES = {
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
_CONTACT = {"contacts", "contact_points", "support_group", "weight"}


def _static(block):
    if block.library or block.override_library or block.animation_data:
        raise ValueError(f"Expected static local data: {block.name}")


def _plain(obj):
    if not isinstance(obj, bpy.types.Object) or obj.type != "MESH":
        raise ValueError("Expected a PCF mesh object")
    mesh = obj.data
    _static(obj)
    _static(mesh)
    if bpy.context.mode != "OBJECT" or obj.mode != "OBJECT" or mesh.is_editmode:
        raise ValueError("Switch to Object Mode before reading vertex indices")
    key = obj.get("pcf_id")
    if (
        not isinstance(key, str)
        or not ID_RE.fullmatch(key)
        or obj.get("pcf_evidence") not in VALID_EVIDENCE
        or not all(isinstance(obj.get(k), str) for k in ("pcf_module", "pcf_role"))
        or not isinstance(obj.get("pcf_source", ""), str)
    ):
        raise ValueError("Expected a PCF ID, evidence, role, module and source")
    if (
        obj.modifiers
        or obj.constraints
        or obj.vertex_groups
        or obj.instance_type != "NONE"
        or obj.rigid_body
        or obj.rigid_body_constraint
        or mesh.shape_keys
        or mesh.uv_layers
        or mesh.has_custom_normals
    ):
        raise ValueError(f"{key}: expected an ordinary static mesh without UVs or custom normals")
    if obj["pcf_role"] == "sole" or any(
        name.removeprefix("pcf_") in _CONTACT for block in (obj, mesh) for name in block.keys()
    ):
        raise ValueError(f"{key}: cannot redistribute contact or weight records")
    for attr in mesh.attributes:
        if attr.name not in _ATTRIBUTES:
            raise ValueError(f"{key}: unsupported mesh attribute {attr.name!r}")
    if not mesh.polygons or not mesh.materials or any(s.link != "DATA" for s in obj.material_slots):
        raise ValueError(f"{key}: expected faces with mesh material slots")
    for mat in mesh.materials:
        if mat is None:
            raise ValueError(f"{key}: empty material slot")
        _static(mat)
        if mat.node_tree:
            _static(mat.node_tree)
    return mesh


def _components(obj):
    """Union only real mesh edges. Coincident coordinates do not join pieces."""
    mesh = _plain(obj)
    labels = array("i", range(len(mesh.vertices)))

    def find(i):
        while i != labels[i]:
            labels[i] = labels[labels[i]]
            i = labels[i]
        return i

    for edge in mesh.edges:
        a, b = edge.vertices
        if not (0 <= a < len(labels) and 0 <= b < len(labels)) or a == b or edge.is_loose:
            raise ValueError("Loose or invalid mesh edge")
        a, b = find(a), find(b)
        labels[max(a, b)] = min(a, b)
    for i, vertex in enumerate(mesh.vertices):
        if vertex.groups or not all(map(math.isfinite, vertex.co)):
            raise ValueError("Expected finite unweighted vertices")
        labels[i] = find(i)
    used = bytearray(len(labels))
    for face in mesh.polygons:
        if face.loop_total < 3 or not 0 <= face.material_index < len(mesh.materials):
            raise ValueError("Invalid polygon or face material index")
        seed = None
        for i in face.vertices:
            if not 0 <= i < len(labels) or (seed is not None and labels[i] != seed):
                raise ValueError("Inconsistent mesh connectivity")
            seed = labels[i]
            used[i] = 1
    if not all(used):
        raise ValueError("Loose vertices are unsupported")
    return labels


def describe(obj):
    """List components by their first vertex, with local bounds and used materials."""
    labels = _components(obj)
    mesh = obj.data
    rows = {}
    for i, seed in enumerate(labels):
        point = mesh.vertices[i].co
        if i == seed:
            rows[seed] = {
                "seed": seed,
                "vertices": 0,
                "faces": 0,
                "materials": set(),
                "bounds": [list(point), list(point)],
            }
        row = rows[seed]
        row["vertices"] += 1
        lo, hi = row["bounds"]
        for j, value in enumerate(point):
            lo[j], hi[j] = min(lo[j], value), max(hi[j], value)
    for face in mesh.polygons:
        row = rows[labels[face.vertices[0]]]
        row["faces"] += 1
        row["materials"].add(face.material_index)
    for row in rows.values():
        names = (mesh.materials[i].name for i in sorted(row["materials"]))
        row["materials"] = list(dict.fromkeys(names))
        row["bounds"] = [tuple(p) for p in row["bounds"]]
    return list(rows.values())


def selected_vertices(obj, seeds):
    """Return original vertex indices, in mesh order, for distinct seeded pieces."""
    if not isinstance(seeds, (list, tuple)) or not seeds:
        raise ValueError("Supply at least one vertex index")
    labels = _components(obj)
    chosen = set()
    for i in seeds:
        if type(i) is not int or not 0 <= i < len(labels):
            raise ValueError(f"Invalid vertex seed: {i!r}")
        if labels[i] in chosen:
            raise ValueError("Select each connected piece only once")
        chosen.add(labels[i])
    return [i for i, label in enumerate(labels) if label in chosen]


def _indices(count, selected):
    result = array("i", [-1]) * count
    for i, original in enumerate(selected):
        result[original] = i
    return result


def _flags(source, target, indices, fields):
    for field in fields:
        values = [getattr(source[i], field) for i in indices]
        if field in {"select", "use_smooth"} or any(values):
            target.foreach_set(field, values)


def _fill(mesh, source, vertices):
    # Fill explicit loops and edges in source order. Regenerating the edges from
    # polygons can reorder them and associate a sharp flag with the wrong corner.
    vmap = _indices(len(source.vertices), vertices)
    edges = array("i", (e.index for e in source.edges if vmap[e.vertices[0]] >= 0))
    emap = _indices(len(source.edges), edges)
    faces = array("i", (p.index for p in source.polygons if vmap[p.vertices[0]] >= 0))
    starts, corners, sides = array("i"), array("i"), array("i")
    for i in faces:
        starts.append(len(corners))
        for j in source.polygons[i].loop_indices:
            loop = source.loops[j]
            corners.append(vmap[loop.vertex_index])
            sides.append(emap[loop.edge_index])
    if not faces or -1 in sides or -1 in corners:
        raise ValueError("Incomplete mesh piece")
    mesh.clear_geometry()
    mesh.vertices.add(len(vertices))
    mesh.edges.add(len(edges))
    mesh.loops.add(len(corners))
    mesh.polygons.add(len(faces))
    mesh.vertices.foreach_set(
        "co", array("f", (x for i in vertices for x in source.vertices[i].co))
    )
    endpoints = array("i", (vmap[v] for i in edges for v in source.edges[i].vertices))
    mesh.edges.foreach_set("vertices", endpoints)
    mesh.loops.foreach_set("vertex_index", corners)
    mesh.loops.foreach_set("edge_index", sides)
    mesh.polygons.foreach_set("loop_start", starts)
    mesh.polygons.foreach_set(
        "material_index", array("i", (source.polygons[i].material_index for i in faces))
    )
    _flags(source.vertices, mesh.vertices, vertices, ("select", "hide"))
    _flags(
        source.edges,
        mesh.edges,
        edges,
        ("select", "hide", "use_edge_sharp", "use_seam", "use_freestyle_mark"),
    )
    _flags(
        source.polygons,
        mesh.polygons,
        faces,
        ("select", "hide", "use_smooth", "use_freestyle_mark"),
    )
    mesh.update()
    if mesh.validate(verbose=False, clean_customdata=False):
        raise ValueError("Invalid mesh piece")


def _matches(a, b):
    try:
        return len(b) == 16 and all(abs(x - y) <= 2e-5 for x, y in zip(flatten(a), b))
    except TypeError:
        return False


def _installation(obj, uid):
    parts = index_parts()
    if (
        not isinstance(uid, str)
        or not ID_RE.fullmatch(uid)
        or uid in parts
        or bpy.data.objects.get(uid)
    ):
        raise ValueError(f"Invalid or duplicate new PCF ID: {uid!r}")
    if len(obj.users_scene) != 1 or not obj.users_collection:
        raise ValueError("Expected one source scene")
    if any(c.library or c.override_library for c in obj.users_collection):
        raise ValueError("Cannot link the new object to a library collection")
    if any(child.parent_type != "OBJECT" for child in obj.children):
        raise ValueError("The source has a child attached to geometry")
    cursor = obj
    while cursor:
        _static(cursor)
        key, parent = cursor.get("pcf_id"), cursor.get("pcf_parent")
        if (
            parts.get(key) != cursor
            or not isinstance(parent, str)
            or (parent and parent not in parts)
            or cursor.parent != parts.get(parent)
            or cursor.parent_type != "OBJECT"
            or cursor.constraints
            or not _matches(cursor.matrix_parent_inverse, _IDENTITY)
            or not _matches(cursor.matrix_local, cursor.get("pcf_mount", ()))
            or abs(cursor.matrix_local.determinant()) < 1e-12
        ):
            raise ValueError(f"Restore the installed frame first: {key}")
        cursor = cursor.parent


def split(obj, seeds, uid):
    """Separate seeded pieces into one identity-mounted child, retaining the other pieces.

    Both results keep the full original slot table. Refresh any cached part index
    and query fresh seeds before splitting one of the resulting meshes again.
    """
    chosen = selected_vertices(obj, seeds)
    source = obj.data
    if len(chosen) == len(source.vertices):
        raise ValueError("Leave at least one piece in the original mesh")
    bpy.context.view_layer.update()
    _installation(obj, uid)
    mask = bytearray(len(source.vertices))
    for i in chosen:
        mask[i] = 1
    remaining = array("i", (i for i, take in enumerate(mask) if not take))
    previous = obj.get("pcf_unique")
    child = None
    staged = []
    try:
        # Never edit a shared data-block. Prepare and validate both meshes
        # before changing the source object or linking a new object.
        for name, indices in ((obj["pcf_id"] + ".edit", remaining), (uid, chosen)):
            mesh = source.copy()
            staged.append(mesh)
            mesh.name = name
            mesh.use_fake_user = False
            _fill(mesh, source, indices)
        child = bpy.data.objects.new(uid, staged[1])
        child.parent = obj
        child.matrix_parent_inverse = Matrix.Identity(4)
        child.matrix_basis = Matrix.Identity(4)
        child["pcf_id"] = uid
        child["pcf_parent"] = obj["pcf_id"]
        child["pcf_mount"] = _IDENTITY
        for key in ("pcf_module", "pcf_evidence", "pcf_role", "pcf_source"):
            child[key] = obj.get(key, "")
        child["pcf_unique"] = True
        child.hide_render = obj.hide_render
        child.hide_viewport = obj.hide_viewport
        child.hide_select = obj.hide_select
        for collection in obj.users_collection:
            collection.objects.link(child)
        obj.data = staged[0]
        obj["pcf_unique"] = True
        bpy.context.view_layer.update()
        if not _matches(child.matrix_world, flatten(obj.matrix_world)):
            raise ValueError("New piece moved from its source frame")
    except BaseException:
        if obj.data != source:
            obj.data = source
        if previous is not None:
            obj["pcf_unique"] = previous
        elif "pcf_unique" in obj:
            del obj["pcf_unique"]
        if child is not None:
            bpy.data.objects.remove(child, do_unlink=True)
        for mesh in staged:
            bpy.data.meshes.remove(mesh, do_unlink=False)
        bpy.context.view_layer.update()
        raise
    if not source.users:
        bpy.data.meshes.remove(source, do_unlink=False)
    return child
