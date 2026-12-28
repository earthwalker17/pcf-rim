# SPDX-License-Identifier: MIT
"""Identify geometry changes in a returned PCF assembly, branch or set of kit modules.

Use standard GLBs with sibling JSON manifests. Read each packed array in
blocks, retaining its type and digest. Source and revision may use different
mesh sharing and different table indices.
"""

import argparse
import json
import struct
import sys
from pathlib import Path

from .audit import (
    _ABS_TOL,
    _IDENTITY,
    _array,
    _check_installation,
    _compare,
    _label,
    _manifest,
    _matrix,
    _multiply,
    _nodes,
    _vector,
)
from .compose import _selection
from .glb import AuditError, read_glb, read_manifest
from .kit import TABLES, _indices, _partition, _profile
from .kit_io import binary_start, digest, require
from .subset import _payload

# Custom properties keep Blender axes, even in a Y-up GLB. Mount matrices
# use column-major storage on both sides of the exchange.
_BASIS = (1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1)
_INVERSE = tuple(v for i in range(4) for v in _BASIS[i::4])
_LINKS = {"pcf_parent", "pcf_mount", "pcf_axis", "pcf_contacts", "pcf_support_group"}


def _point(matrix, point):
    return tuple(
        matrix[i + 12] + sum(matrix[i + 4 * j] * v for j, v in enumerate(point)) for i in range(3)
    )


def _gltf(raw, path):
    x, y, z = _vector(raw, 3, path)
    return x, z, -y


def _links(row, extras, installed):
    """Check Blender restore data against the matching GLB and installation."""
    key = row["id"]
    original = installed["parent"] or ""
    require(extras.get("pcf_parent", original) == original, f"stale GLB parent on {key!r}")
    if "pcf_mount" in extras:
        path = key + ".pcf_mount"
        mount = _matrix(extras["pcf_mount"], path)
        # Even the detached branch root stores its original parent-relative
        # transform. Its current local matrix may be the identity.
        _compare(_multiply(_multiply(_BASIS, mount), _INVERSE), installed["local"], path)
    if "pcf_axis" in extras:
        path = key + ".pcf_axis"
        _compare(_gltf(extras["pcf_axis"], path), _vector(row.get("axis"), 3, key + ".axis"), path)
    if "pcf_support_group" in extras:
        require(
            extras["pcf_support_group"] == _label(row.get("support_group"), key + ".support_group"),
            f"stale GLB support_group on {key!r}",
        )
    if "pcf_contacts" in extras:
        path = key + ".pcf_contacts"
        raw = _array(extras["pcf_contacts"], path, required=True)
        points = _array(row.get("contact_points"), key + ".contact_points", required=True)
        require(len(raw) == 3 * len(points), f"incorrect {path} length")
        for i, p in enumerate(points):
            local = _gltf(raw[3 * i : 3 * i + 3], path)
            _compare(_point(row["world"], local), _vector(p, 3, key + ".contact_points"), path)
    return extras.keys() & _LINKS


def _attachments(old, row, placement):
    key = row["id"]
    for field in ("axis", "contact_points", "support_group"):
        require((field in row) == (field in old), f"{key!r} changed {field} presence")
    if "axis" in old:
        path = key + ".axis"
        axis = _vector(old["axis"], 3, path)
        require(any(axis), f"empty {path}")
        _compare(_vector(row["axis"], 3, path), axis, path)
    if "support_group" in old:
        group = _label(old["support_group"], key + ".support_group")
        require(row["support_group"] == group, f"{key!r} changed support_group")
    if "contact_points" in old:
        path = key + ".contact_points"
        original = _array(old["contact_points"], path, required=True)
        current = _array(row["contact_points"], path, required=True)
        require(len(original) == len(current), f"changed {path} count")
        for a, b in zip(original, current):
            _compare(_point(placement, _vector(b, 3, path)), _vector(a, 3, path), path)


def _scope(rows, order, root):
    """Require an installed reference even when comparing only one branch."""
    require(root is None or root in rows, f"unknown branch root {root!r}")
    keep = set()
    for key in order:
        row = rows[key]
        require(row["kind"] in {"group", "part"}, f"unsupported batch {key!r}")
        require(
            row.get("installed_parent", row["parent"]) == row["parent"],
            f"reference is not installed at {key!r}",
        )
        _compare(row.get("installed_world", row["world"]), row["world"], key + ".installed_world")
        if root is None or root == key or row["parent"] in keep:
            keep.add(key)
    return keep


def _module_roots(installed, kit, roots):
    """Bind a selection to the exact installed pair without opening any module."""
    path = Path(kit)
    require(path.is_file() and not path.is_symlink(), "missing or linked kit index")
    index = read_manifest(path)
    selected = _selection(index, roots)
    source = index["source"]
    binary = Path(installed)
    require(digest(binary) == source["glb_sha256"], "kit does not match installed GLB")
    require(
        digest(binary.with_suffix(".json")) == source["manifest_sha256"],
        "kit does not match installed manifest",
    )
    return [r["root"] for r in index["modules"]], [r["root"] for r in selected]


def _mounts(rows, order, source, expected, *, modules=False):
    for label, diff in (
        ("missing", expected - rows.keys()),
        ("unexpected", rows.keys() - expected),
    ):
        if diff:
            raise AuditError(f"{label} {len(diff)} node(s), including {min(diff)!r}")
    # A kit may add installation records absent from the source. It cannot
    # drop existing ones. Derive missing defaults only from the current file.
    originals = {row["id"]: row for row in source["parts"]}
    for key, row in rows.items():
        for field in ("installed_parent", "installed_world"):
            require(field not in originals[key] or field in row, f"{key!r} missing {field}")
        row.setdefault("installed_parent", row["parent"])
        row.setdefault("installed_world", row["world"])
    worlds = {key: row["world"] for key, row in rows.items()}
    _check_installation(rows, order, worlds, source, modules=modules)
    # Use the same root convention as _check_installation. Manifest contacts
    # are in the current scene's world space, including those on descendants.
    placements = {}
    for key in order:
        row = rows[key]
        if modules:
            placements[key] = _IDENTITY
        elif row["parent"] is not None:
            placements[key] = placements[row["parent"]]
        elif all(abs(a - b) <= _ABS_TOL for a, b in zip(row["world"], _IDENTITY)):
            placements[key] = row["installed_world"]
        else:
            placements[key] = _IDENTITY
        _attachments(originals[key], row, placements[key])
    return originals


def _shape(doc, mesh, arrays):
    primitives = mesh["primitives"]
    attrs = [p["attributes"] for p in primitives]
    return {
        "positions": tuple(arrays[a["POSITION"]] for a in attrs),
        "normals": tuple(arrays.get(a.get("NORMAL")) for a in attrs),
        "indices": tuple(arrays.get(p.get("indices")) for p in primitives),
        "texcoords": tuple(arrays.get(a.get("TEXCOORD_0")) for a in attrs),
        "materials": tuple(doc["materials"][p["material"]] for p in primitives),
        "triangles": sum(
            arrays[p.get("indices", p["attributes"]["POSITION"])][2] // 3 for p in primitives
        ),
    }


def _read(filename, root=None, baseline=None, *, modules=None):
    path = Path(filename)
    require(path.suffix.lower() == ".glb", "expected a .glb path with a sibling .json")
    doc = read_glb(path)
    manifest = read_manifest(path.with_suffix(".json"))
    _profile(doc, manifest)
    rows, order = _manifest(manifest)
    used = _indices(doc, range(len(doc["nodes"])), range(len(rows)))
    require(all(len(used[t]) == len(doc[t]) for t in TABLES), "unused data in GLB")
    nodes, _ = _nodes(doc)
    if baseline is None:
        if modules is None:
            scope = _scope(rows, order, root)
        else:
            # Reconstruct the entire partition first. A separately cached child
            # does not belong to its enclosing module, even if it is absent.
            available, chosen = modules
            _, groups = _partition(manifest, available)
            scope = {key for name in chosen for key in groups[name]}
        originals = rows
    else:
        source, scope, _, prior = baseline
        if modules is not None and len(scope) < len(source["parts"]):
            require(
                manifest.get("pcf_placement") == "installed_modules",
                "partial combination requires pcf_placement='installed_modules'",
            )
        originals = _mounts(rows, order, source, scope, modules=modules is not None)
    arrays = {}
    _payload(path, binary_start(path), doc, set(), arrays_out=arrays)
    meshes, shapes, links = {}, {}, {}
    for key in sorted(scope):
        extras = nodes[key]["extras"]
        row = rows[key]
        links[key] = _links(row, extras, originals[key])
        if baseline is not None:
            altered = links[key] ^ prior[key]
            if altered:
                raise AuditError(f"{key!r} changed GLB {min(altered)} presence")
        for field in ("module", "role", "evidence", "source", "family"):
            if "pcf_" + field in extras:
                require(
                    extras["pcf_" + field] == row.get(field, ""),
                    f"stale GLB {field} on {key!r}",
                )
        if row["kind"] == "part":
            index = nodes[key]["mesh"]
            if index not in meshes:
                meshes[index] = _shape(doc, doc["meshes"][index], arrays)
            shapes[key] = meshes[index]
    require(shapes, "the selected branch has no part meshes")
    return manifest, scope, shapes, links


def compare(installed, revised, *, root=None, expect=None, kit=None, roots=None):
    """Report changed mesh IDs. Optionally check the exact expected set.

    Supply the full installed source first. The revised file must include the
    whole model or exactly the named subtree, at its mount or local origin.
    Alternatively, supply a kit index and its chosen roots for a combination
    at installed coordinates. Only the index and the two GLB pairs are used.
    Invalid pairs, changed placement, attribution or finishes raise AuditError.
    An unexpected change set is a well-formed report with matches=False.
    """
    try:
        require((kit is None) == (roots is None), "supply --kit and --roots together")
        require(root is None or kit is None, "--root cannot be combined with --kit and --roots")
        modules = None if kit is None else _module_roots(installed, kit, roots)
        baseline = _read(installed, root=root, modules=modules)
        updated, members, after, _ = _read(revised, baseline=baseline, modules=modules)
        original, _, before, _ = baseline
        old = {row["id"]: row for row in original["parts"]}
        for row in updated["parts"]:
            key = row["id"]
            for field in ("kind", "role", "module", "family", "evidence", "source"):
                require(old[key].get(field) == row.get(field), f"{key!r} changed {field}")
        changed = {}
        for key, a in before.items():
            b = after[key]
            require(a["materials"] == b["materials"], f"{key!r} changed primitive materials")
            fields = [f for f in ("positions", "normals", "indices", "texcoords") if a[f] != b[f]]
            if fields:
                changed[key] = {
                    "arrays": fields,
                    "triangles_before": a["triangles"],
                    "triangles_after": b["triangles"],
                }
        result = {
            "root": root,
            "nodes": len(members),
            "parts": len(before),
            "unchanged": len(before) - len(changed),
            "changed": changed,
        }
        if modules is not None:
            _, chosen = modules
            result.update(modules=len(chosen), roots=chosen)
        if expect is not None:
            expected = [expect] if isinstance(expect, str) else list(expect)
            require(len(set(expected)) == len(expected), "duplicate expected part ID")
            for key in expected:
                require(key in before, f"expected ID {key!r} is not a mesh in scope")
            result.update(
                matches=set(expected) == changed.keys(),
                missing=sorted(set(expected) - changed.keys()),
                unexpected=sorted(changed.keys() - set(expected)),
            )
        return result
    except (
        TypeError,
        AttributeError,
        LookupError,
        OverflowError,
        RecursionError,
        struct.error,
    ) as exc:
        raise AuditError(f"invalid packed PCF pair: {exc}") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installed", help="original installed .glb")
    parser.add_argument("revised", help="new assembly, branch or module combination .glb")
    parser.add_argument("--root", help="require exactly this root and its descendants")
    parser.add_argument("--kit", help="kit.json from the installed pair, used with --roots")
    parser.add_argument(
        "--roots", action="extend", nargs="+", metavar="ID", help="installed kit modules to check"
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--expect", action="append", metavar="ID", help="one expected edit, repeatable"
    )
    action.add_argument("--unchanged", action="store_true", help="require identical geometry")
    args = parser.parse_args(argv)
    try:
        result = compare(
            args.installed,
            args.revised,
            root=args.root,
            expect=[] if args.unchanged else args.expect,
            kit=args.kit,
            roots=args.roots,
        )
    except (ValueError, OSError) as exc:
        print(f"Comparison failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result.get("matches", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
