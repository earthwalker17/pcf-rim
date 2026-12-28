# SPDX-License-Identifier: MIT
"""Cross-check a static GLB against an independent assembly manifest."""

import argparse
import json
import math
import sys
from itertools import product
from os import PathLike

from .glb import AuditError, read_glb, read_manifest

_EVIDENCE = {"film", "production", "product", "inferred", "example", "design"}
_KINDS = {"group", "part", "batch"}
_IDENTITY = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
_ABS_TOL = 1e-4
_REL_TOL = 1e-6


def _object(value, path):
    if not isinstance(value, dict):
        raise AuditError(f"{path} must be an object")
    return value


def _array(value, path, *, required=False):
    if not isinstance(value, list) or (required and not value):
        expected = "a nonempty array" if required else "an array"
        raise AuditError(f"{path} must be {expected}")
    return value


def _label(value, path):
    if not isinstance(value, str) or not value.strip():
        raise AuditError(f"{path} must be a nonempty string")
    return value


def _integer(value, path, minimum=0):
    if type(value) is not int or value < minimum:
        raise AuditError(f"{path} must be an integer >= {minimum}")
    return value


def _ref(items, index, path):
    _integer(index, path)
    if index >= len(items):
        raise AuditError(f"{path} index {index} is out of range")
    return items[index]


def _vector(value, size, path):
    if not isinstance(value, list) or len(value) != size:
        raise AuditError(f"{path} must have {size} numbers")
    for v in value:
        try:
            valid = type(v) in (int, float) and math.isfinite(v)
        except OverflowError:
            valid = False
        if not valid:
            raise AuditError(f"{path} must contain finite numbers")
    return tuple(map(float, value))


def _matrix(value, path):
    m = _vector(value, 16, path)
    if m[3::4] != (0, 0, 0, 1):
        raise AuditError(f"{path} must be affine and column-major")
    return m


def _local(node, path):
    """Decode a glTF node's column-major matrix or T * R * S transform."""
    if "matrix" in node:
        if any(k in node for k in ("translation", "rotation", "scale")):
            raise AuditError(f"{path} combines matrix and TRS")
        return _matrix(node["matrix"], path + ".matrix")
    tx, ty, tz = _vector(node.get("translation", [0, 0, 0]), 3, path + ".translation")
    sx, sy, sz = _vector(node.get("scale", [1, 1, 1]), 3, path + ".scale")
    q = _vector(node.get("rotation", [0, 0, 0, 1]), 4, path + ".rotation")
    length = math.hypot(*q)
    if not math.isclose(length, 1.0, abs_tol=1e-5):
        raise AuditError(f"{path}.rotation must be a unit quaternion in xyzw order")
    x, y, z, w = (v / length for v in q)
    return (
        sx * (1 - 2 * (y * y + z * z)),
        sx * 2 * (x * y + w * z),
        sx * 2 * (x * z - w * y),
        0,
        sy * 2 * (x * y - w * z),
        sy * (1 - 2 * (x * x + z * z)),
        sy * 2 * (y * z + w * x),
        0,
        sz * 2 * (x * z + w * y),
        sz * 2 * (y * z - w * x),
        sz * (1 - 2 * (x * x + y * y)),
        0,
        tx,
        ty,
        tz,
        1,
    )


def _multiply(a, b):
    return tuple(
        sum(a[r + 4 * k] * b[c + k] for k in range(4)) for c in range(0, 16, 4) for r in range(4)
    )


def _compare(actual, expected, path):
    for i, (got, want) in enumerate(zip(actual, expected, strict=True)):
        if not math.isclose(got, want, rel_tol=_REL_TOL, abs_tol=_ABS_TOL):
            raise AuditError(f"{path}[{i}] expected {want:.9g}, got {got:.9g}")


def _bounds(value, path):
    if not isinstance(value, list) or len(value) != 2:
        raise AuditError(f"{path} must contain [min, max]")
    lo, hi = (_vector(v, 3, path) for v in value)
    if any(a > b for a, b in zip(lo, hi)):
        raise AuditError(f"{path} minimum exceeds maximum")
    return lo, hi


def _union(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return tuple(tuple(map(op, x, y)) for op, x, y in zip((min, max), a, b))


def _transform_bounds(m, box, path):
    # Rotating just the minimum and maximum misses extrema on other corners.
    corners = [
        tuple(m[i] * x + m[i + 4] * y + m[i + 8] * z + m[i + 12] for i in range(3))
        for x, y, z in product(*zip(*box))
    ]
    if not all(math.isfinite(v) for corner in corners for v in corner):
        raise AuditError(f"{path} world bounds overflowed")
    return tuple(map(min, zip(*corners))), tuple(map(max, zip(*corners)))


def _order(parents, path):
    """Return parents before children without depending on Python recursion."""
    children = {}
    for key, parent in parents.items():
        if parent is not None and parent not in parents:
            raise AuditError(f"{path} {key!r} missing parent {parent!r}")
        children.setdefault(parent, []).append(key)
    order = list(children.get(None, ()))
    for key in order:
        order.extend(children.get(key, ()))
    if len(order) != len(parents):
        unseen = set(parents).difference(order)
        raise AuditError(f"{path} parent cycle affects {min(unseen)!r}")
    return order


def _manifest(doc):
    _object(doc, "manifest")
    if _integer(doc.get("schema_version"), "schema_version") != 1:
        raise AuditError("expected schema_version 1")
    if doc.get("units") != "m" or doc.get("basis") != "glTF":
        raise AuditError("expected units 'm' and basis 'glTF' (Y up)")
    if "pcf_placement" in doc and doc["pcf_placement"] != "installed_modules":
        raise AuditError("unknown pcf_placement mode")
    parts, parents = {}, {}
    seen = set()
    for i, row in enumerate(_array(doc.get("parts"), "parts", required=True)):
        path = f"parts[{i}]"
        key = _label(_object(row, path).get("id"), path + ".id")
        if key in seen:
            raise AuditError(f"duplicate ID {key!r}")
        seen.add(key)
        if "parent" not in row:
            raise AuditError(f"{key!r} missing parent field")
        if row["parent"] is not None:
            _label(row["parent"], f"{key!r}.parent")
        if row.get("installed_parent") is not None:
            _label(row["installed_parent"], f"{key!r}.installed_parent")
        if "installed_world" in row:
            _matrix(row["installed_world"], f"{key!r}.installed_world")
        if _label(row.get("kind"), f"{key!r}.kind") not in _KINDS:
            raise AuditError(f"{key!r} has unknown kind")
        if _label(row.get("evidence"), f"{key!r}.evidence") not in _EVIDENCE:
            raise AuditError(f"{key!r} has unknown evidence")
        copies = _array(row.get("instances", []), f"{key!r}.instances")
        if copies and row["kind"] != "batch":
            raise AuditError(f"{key!r} only a batch may contain instances")
        for j, copy in enumerate(copies):
            where = f"{key!r}.instances[{j}]"
            ident = _label(_object(copy, where).get("id"), where + ".id")
            if ident in seen:
                raise AuditError(f"duplicate ID {ident!r}")
            seen.add(ident)
            _matrix(copy.get("world"), where + ".world")
        parts[key] = row
        parents[key] = row["parent"]
    return parts, _order(parents, "manifest")


def _nodes(doc):
    _object(doc, "GLB JSON")
    if _object(doc.get("asset"), "asset").get("version") != "2.0":
        raise AuditError("expected asset.version '2.0'")
    if doc.get("animations") or doc.get("skins"):
        raise AuditError("expected a static assembly without animations or skins")
    scenes = _array(doc.get("scenes"), "scenes", required=True)
    if len(scenes) != 1 or _integer(doc.get("scene", 0), "scene") != 0:
        raise AuditError("expected one GLB scene")
    nodes = _array(doc.get("nodes"), "nodes", required=True)
    keys, by_id = [], {}
    for i, node in enumerate(nodes):
        path = f"nodes[{i}]"
        extras = _object(_object(node, path).get("extras"), path + ".extras")
        key = _label(extras.get("pcf_id"), path + ".extras.pcf_id")
        if key in by_id:
            raise AuditError(f"duplicate GLB pcf_id {key!r}")
        extensions = _object(node.get("extensions", {}), path + ".extensions")
        if "EXT_mesh_gpu_instancing" in extensions or "skin" in node or "weights" in node:
            raise AuditError(f"{key!r} has unsupported instances, skin or morph weights")
        keys.append(key)
        by_id[key] = node

    parents = dict.fromkeys(keys)
    for key, node in by_id.items():
        path = f"{key!r}.children"
        for index in _array(node.get("children", []), path):
            child = _ref(keys, index, path)
            if parents[child] is not None:
                raise AuditError(f"{child!r} has multiple or repeated parents")
            parents[child] = key
    _order(parents, "GLB")
    roots = _array(_object(scenes[0], "scenes[0]").get("nodes"), "scenes[0].nodes")
    named_roots = [_ref(keys, i, "scene root") for i in roots]
    if len(set(named_roots)) != len(roots) or set(named_roots) != {
        k for k, p in parents.items() if p is None
    }:
        raise AuditError("scene roots must cover the entire GLB hierarchy exactly once")
    return by_id, parents


def _accessor(doc, index, path, *, position=True, components=3):
    """Check byte ranges from metadata only, including interleaved positions."""
    accessors = _array(doc.get("accessors"), "accessors")
    acc = _object(_ref(accessors, index, path), path)
    if "sparse" in acc or acc.get("normalized", False) is not False:
        raise AuditError(f"{path} must be dense and unnormalized")
    component = _integer(acc.get("componentType"), path + ".componentType")
    if position:
        if acc.get("type") != f"VEC{components}" or component != 5126:
            raise AuditError(f"{path} must be FLOAT VEC{components}")
        width = 4 * components
    else:
        if acc.get("type") != "SCALAR" or component not in (5121, 5123, 5125):
            raise AuditError(f"{path} must be an unsigned SCALAR")
        width = {5121: 1, 5123: 2, 5125: 4}[component]
    count = _integer(acc.get("count"), path + ".count", 1)
    views = _array(doc.get("bufferViews"), "bufferViews")
    view = _object(_ref(views, acc.get("bufferView"), path + ".bufferView"), path)
    buffers = _array(doc.get("buffers"), "buffers")
    buf = _object(_ref(buffers, view.get("buffer"), path + ".buffer"), path)
    size = _integer(buf.get("byteLength"), "buffer.byteLength", 1)
    start = _integer(view.get("byteOffset", 0), "bufferView.byteOffset")
    length = _integer(view.get("byteLength"), "bufferView.byteLength", 1)
    offset = _integer(acc.get("byteOffset", 0), path + ".byteOffset")
    stride = _integer(view.get("byteStride", width), "bufferView.byteStride", width)
    align = 4 if position else width
    if offset % align or start % align or stride % align or stride > 252:
        raise AuditError(f"{path} invalid alignment or stride")
    if not position and "byteStride" in view:
        raise AuditError(f"{path} indices cannot be interleaved")
    if start + length > size or offset + (count - 1) * stride + width > length:
        raise AuditError(f"{path} exceeds the declared buffer or bufferView")
    return acc


def _mesh_info(doc, index, key):
    meshes = _array(doc.get("meshes"), "meshes")
    mesh = _object(_ref(meshes, index, key + ".mesh"), "mesh")
    materials = _array(doc.get("materials"), "materials")
    box, names = None, set()
    for j, prim in enumerate(_array(mesh.get("primitives"), "primitives", required=True)):
        path = f"{key}.primitives[{j}]"
        _object(prim, path)
        if "targets" in prim:
            raise AuditError(f"{path} morph targets are outside the static profile")
        attrs = _object(prim.get("attributes"), path + ".attributes")
        pos = _accessor(doc, attrs.get("POSITION"), path + ".POSITION")
        if "TEXCOORD_0" in attrs:
            uv = _accessor(doc, attrs["TEXCOORD_0"], path + ".TEXCOORD_0", components=2)
            if uv["count"] != pos["count"]:
                raise AuditError(f"{path} TEXCOORD_0 count differs from POSITION")
        if "indices" in prim:
            _accessor(doc, prim["indices"], path + ".indices", position=False)
        box = _union(box, _bounds([pos.get("min"), pos.get("max")], path + ".POSITION"))
        mat = _ref(materials, prim.get("material"), path + ".material")
        names.add(_label(_object(mat, path + ".material").get("name"), path + ".material.name"))
    return box, names


def _check_placement(parts, worlds):
    """Disjoint modules keep their absolute frames even if an entire mount is missing."""
    for key, row in parts.items():
        if "installed_parent" not in row:
            raise AuditError(f"{key} is missing installed_parent")
        original = row["installed_parent"]
        parent = original if original in parts else None
        if row["parent"] != parent:
            raise AuditError(f"{key!r} installed module should have parent {parent!r}")
        mount = _matrix(row.get("installed_world"), f"{key}.installed_world")
        _compare(worlds[key], mount, key + ".installed_world")


def _check_installation(parts, order, worlds, installed, *, modules=False):
    """Restore an isolated subtree at its original mount and check every node."""
    source, source_order = _manifest(installed)
    source_worlds = {}
    retained = {}
    for key in source_order:
        row = source[key]
        local = _matrix(row.get("local"), f"installed {key}.local")
        world = _matrix(row.get("world"), f"installed {key}.world")
        parent = source_worlds.get(row["parent"], _IDENTITY)
        _compare(_multiply(parent, local), world, f"installed {key}.world")
        source_worlds[key] = world
        # Only omitted inferred nodes pass their retained ancestor down.
        # Other omitted mounts mark the boundary of an independent branch.
        if key in parts:
            retained[key] = key
        elif not modules and row["evidence"] == "inferred":
            retained[key] = retained.get(row["parent"])

    mounts = {}
    for key in order:
        if key not in source:
            raise AuditError(f"installed manifest missing ID {key!r}")
        row = parts[key]
        original = source[key]["parent"]
        if "installed_parent" not in row or row["installed_parent"] != original:
            raise AuditError(f"{key}.installed_parent should be {original!r}")
        parent = retained.get(original)
        if row["parent"] != parent:
            raise AuditError(f"{key!r} exported subtree should have parent {parent!r}")
        target = source_worlds[key]
        mount = _matrix(row.get("installed_world"), f"{key}.installed_world")
        _compare(mount, target, key + ".installed_world")
        if modules:
            # An installed root never moves, even if it coincides with the origin.
            _compare(worlds[key], target, key + ".reinstalled_world")
            continue
        if parent is not None:
            mounts[key] = mounts[parent]
        elif all(abs(v - w) <= _ABS_TOL for v, w in zip(worlds[key], _IDENTITY)):
            mounts[key] = mount
        else:
            # Full assemblies may preserve their original world coordinates.
            mounts[key] = _IDENTITY
        _compare(_multiply(mounts[key], worlds[key]), target, key + ".reinstalled_world")


def audit(doc: dict, manifest: dict, *, installed: dict | None = None) -> dict:
    """Compare two decoded documents. Use audit_files to check the container too."""
    parts, order = _manifest(manifest)
    nodes, parents = _nodes(doc)
    for side, missing in (
        ("GLB", parts.keys() - nodes.keys()),
        ("manifest", nodes.keys() - parts.keys()),
    ):
        if missing:
            raise AuditError(f"{side} missing {len(missing)} ID(s), including {min(missing)!r}")

    worlds, meshes, boxes = {}, {}, {}
    materials = set()
    for key in order:
        row, node = parts[key], nodes[key]
        parent = parents[key]
        if row["parent"] != parent:
            raise AuditError(f"{key!r} parent mismatch, GLB has {parent!r}")
        local = _local(node, key)
        world = _multiply(worlds.get(parent, _IDENTITY), local)
        for field, actual in (("local", local), ("world", world)):
            path = f"{key}.{field}"
            _compare(actual, _matrix(row.get(field), path), path)
        worlds[key] = world

        names = _array(row.get("materials"), key + ".materials")
        expected = {_label(name, key + ".materials") for name in names}
        if len(expected) != len(names):
            raise AuditError(f"{key!r} duplicate material name")
        index = node.get("mesh")
        if row["kind"] == "group":
            if index is not None or names:
                raise AuditError(f"{key!r} groups cannot have a mesh or materials")
            continue
        _integer(index, key + ".mesh")
        if index not in meshes:
            meshes[index] = _mesh_info(doc, index, key)
        local_box, actual = meshes[index]
        if expected != actual:
            raise AuditError(f"{key!r} materials expected {sorted(expected)}, got {sorted(actual)}")
        materials.update(actual)
        boxes[key] = _transform_bounds(world, local_box, key)

    modules = manifest.get("pcf_placement") == "installed_modules"
    if modules:
        _check_placement(parts, worlds)
    if installed is not None:
        _check_installation(parts, order, worlds, installed, modules=modules)

    # A part's declared box covers its own mesh. Groups cover their subtrees.
    subtrees = {}
    for key in reversed(order):
        box = boxes.get(key, subtrees.get(key))
        if "bounds" in parts[key]:
            path = key + ".bounds"
            expected = _bounds(parts[key]["bounds"], path)
            if box is None:
                raise AuditError(f"{path} has no geometry")
            _compare(box[0], expected[0], path + ".min")
            _compare(box[1], expected[1], path + ".max")
        parent = parents[key]
        subtrees[parent] = _union(subtrees.get(parent), _union(subtrees.get(key), box))
    overall = subtrees.get(None)
    if overall is None:
        raise AuditError("assembly contains no geometry")
    dimensions = [hi - lo for lo, hi in zip(*overall)]
    if not all(math.isfinite(v) for v in dimensions):
        raise AuditError("assembly dimensions overflowed")
    return {
        "node_count": len(nodes),
        "mesh_count": len(meshes),
        "part_count": len(boxes),
        "group_count": len(nodes) - len(boxes),
        "batch_count": sum(row["kind"] == "batch" for row in parts.values()),
        "instance_count": sum(len(row.get("instances", ())) for row in parts.values()),
        "material_count": len(materials),
        "bounds_checked": sum("bounds" in row for row in parts.values()),
        "installation_checked": len(parts) if installed is not None else 0,
        "bounds": [list(v) for v in overall],
        "dimensions": dimensions,
        "units": "m",
        "basis": "glTF",
    }


def audit_files(
    glb_path: str | PathLike,
    manifest_path: str | PathLike,
    *,
    installed_path: str | PathLike | None = None,
) -> dict:
    """Return the report or raise AuditError for bad inputs and OSError for I/O."""
    return audit(
        read_glb(glb_path),
        read_manifest(manifest_path),
        installed=read_manifest(installed_path) if installed_path is not None else None,
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb", help="binary glTF 2.0 file")
    parser.add_argument("manifest", help="version 1 assembly manifest")
    parser.add_argument(
        "--installed",
        metavar="FULL_MANIFEST",
        help="compare every mounting frame to the full installed assembly",
    )
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    try:
        report = audit_files(args.glb, args.manifest, installed_path=args.installed)
    except (AuditError, OSError) as exc:
        message = json.dumps({"error": str(exc)}) if args.json else f"FAIL  {exc}"
        print(message, file=sys.stderr)
        return 1 if isinstance(exc, AuditError) else 2
    if args.json:
        print(json.dumps(report, sort_keys=True, allow_nan=False))
    else:
        size = " x ".join(f"{v:.6g}" for v in report["dimensions"])
        print(
            f"PASS  {report['node_count']} nodes, {report['part_count']} parts, "
            f"{report['mesh_count']} meshes, {report['material_count']} materials"
        )
        print(f"World AABB size (X, Y, Z)  {size} m  [glTF, Y up]")
        print(f"Manifest bounds checked on {report['bounds_checked']} nodes")
        if args.installed is not None:
            print(f"Installation checked on {report['installation_checked']} nodes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
