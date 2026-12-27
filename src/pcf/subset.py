# SPDX-License-Identifier: MIT
"""Keep selected installed geometry in a self-contained PCF GLB and manifest."""

import hashlib
import math
import struct
from pathlib import Path

from .audit import (
    _compare,
    _local,
    _manifest,
    _mesh_info,
    _multiply,
    _transform_bounds,
    _union,
    _vector,
    audit,
)
from .glb import AuditError, read_glb, read_manifest
from .kit import TABLES, TRS, _indices, _profile, _remap
from .kit_io import aligned, binary_start, digest, outputs, require, write_glb, write_json

_FORMAT = {5121: "<B", 5123: "<H", 5125: "<I", 5126: "<3f"}


def _payload(path, start, doc, keep, *, arrays_out=None):
    """Check packed data. Hash selected views and optionally each typed array."""
    limits = {}
    for mesh in doc["meshes"]:
        for prim in mesh["primitives"]:
            if "indices" in prim:
                index = prim["indices"]
                count = doc["accessors"][prim["attributes"]["POSITION"]]["count"]
                limits[index] = min(count, limits.get(index, count))
    arrays = {a["bufferView"]: i for i, a in enumerate(doc["accessors"])}
    require(len(arrays) == len(doc["accessors"]), "expected one packed array per view")
    expected = hashlib.sha256()
    with path.open("rb") as stream:
        for i, view in enumerate(doc["bufferViews"]):
            index = arrays[i]
            acc = doc["accessors"][index]
            fmt = struct.Struct(_FORMAT[acc["componentType"]])
            scalar = index in limits
            lo, hi = [math.inf] * 3, [-math.inf] * 3
            stream.seek(start + view.get("byteOffset", 0))
            per_array = hashlib.sha256() if arrays_out is not None else None
            remaining = acc["count"]
            while remaining:
                n = min(8192, remaining)
                block = stream.read(n * fmt.size)
                require(len(block) == n * fmt.size, "truncated geometry")
                if i in keep:
                    expected.update(block)
                if per_array is not None:
                    per_array.update(block)
                values = fmt.iter_unpack(block)
                if scalar:
                    indices = [v for (v,) in values]
                    lo[0] = min(lo[0], min(indices))
                    hi[0] = max(hi[0], max(indices))
                else:
                    for point in values:
                        if not math.isfinite(point[0] + point[1] + point[2]):
                            raise AuditError(f"nonfinite coordinates in accessor {index}")
                        for j, v in enumerate(point):
                            if v < lo[j]:
                                lo[j] = v
                            if v > hi[j]:
                                hi[j] = v
                remaining -= n
            if scalar:
                limit = min(limits[index], 2 ** (8 * fmt.size) - 1)
                require(hi[0] < limit, f"invalid triangle index in accessor {index}")
            for label, actual in (("min", lo), ("max", hi)):
                if label in acc:
                    declared = _vector(acc[label], 1 if scalar else 3, f"accessor {index}.{label}")
                    if not scalar:
                        declared = fmt.unpack(fmt.pack(*declared))
                    require(
                        tuple(actual[: len(declared)]) == declared,
                        f"accessor {index} {label} disagrees with binary data",
                    )
            if per_array is not None:
                arrays_out[index] = (
                    acc["type"],
                    acc["componentType"],
                    acc["count"],
                    per_array.digest(),
                )
            padding = bytes(-view["byteLength"] % 4)
            require(stream.read(len(padding)) == padding, "invalid alignment padding")
            if i in keep:
                expected.update(padding)
    return expected.hexdigest()


def _decomposable(matrix, key):
    """A glTF local matrix must be expressible as translation, rotation and scale."""
    axes = []
    for offset in (0, 4, 8):
        column = matrix[offset : offset + 3]
        length = math.hypot(*column)
        require(math.isfinite(length) and length > 0, f"{key} has a singular transform")
        axis = tuple(x / length for x in column)
        for other in axes:
            dot = sum(a * b for a, b in zip(axis, other))
            require(abs(dot) <= 1e-6, f"{key} would require shear")
        axes.append(axis)


def _select(doc, manifest, drop, omit_inferred):
    rows, order = _manifest(manifest)
    nodes = {node["extras"]["pcf_id"]: node for node in doc["nodes"]}
    removed = set()
    for key in drop:
        require(isinstance(key, str) and key in rows, f"unknown --drop ID {key!r}")
        require(key not in removed, f"duplicate --drop ID {key!r}")
        removed.add(key)
    require(removed or omit_inferred, "specify --drop or --omit-inferred")
    kept, skipped = {}, {}
    for key in order:
        row, node = rows[key], nodes[key]
        parent = row["parent"]
        require(row["kind"] != "batch", "merged batches are outside the kit profile")
        require(row.get("installed_parent", parent) == parent, f"{key} is not installed")
        _compare(row.get("installed_world", row["world"]), row["world"], key + ".installed_world")
        extra = node["extras"]
        require(extra.get("pcf_parent", parent or "") == (parent or ""), f"stale parent on {key}")
        for name in ("evidence", "module", "role", "source"):
            if name in row and "pcf_" + name in extra:
                require(extra["pcf_" + name] == row[name], f"{key} has conflicting {name}")
        local = _local(node, key)
        _decomposable(local, key)
        if key in removed or parent in removed:
            removed.add(key)
            continue

        # Accumulate only the omitted local chain. This does not need a world
        # matrix inverse, and an unchanged node keeps its original TRS encoding.
        target = parent
        if parent in skipped:
            target, prefix = skipped[parent]
            local = _multiply(prefix, local)
        if omit_inferred and row["evidence"] == "inferred":
            skipped[key] = target, local
            continue
        item = row.copy()
        item.setdefault("installed_parent", parent)
        item.setdefault("installed_world", row["world"])
        if target != parent:
            _decomposable(local, key)
            item.update(parent=target, local=list(local))
        kept[key] = item

    require(kept, "selection has no retained nodes")
    require(any(r["kind"] == "part" for r in kept.values()), "selection has no geometry")
    # Part bounds describe just that mesh. For existing group bounds, propagate
    # every descendant's box even when an intermediate parent has its own mesh.
    if any(r["kind"] == "group" and "bounds" in r for r in kept.values()):
        boxes = {}
        for key in reversed(kept):
            row = kept[key]
            box = boxes.get(key)
            if row["kind"] == "part":
                own = row.get("bounds")
                if own is None:
                    local_box = _mesh_info(doc, nodes[key]["mesh"], key)[0]
                    own = _transform_bounds(row["world"], local_box, key)
                box = _union(box, own)
            elif "bounds" in row:
                if box is None:
                    row.pop("bounds")
                else:
                    row["bounds"] = [list(v) for v in box]
            parent = row["parent"]
            boxes[parent] = _union(boxes.get(parent), box)
    return kept


def _rewrite(doc, manifest, kept, path, start):
    keys = [node["extras"]["pcf_id"] for node in doc["nodes"]]
    node_ids = [i for i, key in enumerate(keys) if key in kept]
    part_ids = [i for i, r in enumerate(manifest["parts"]) if r["id"] in kept]
    selected = _indices(doc, node_ids, part_ids)
    maps = {t: {old: i for i, old in enumerate(selected[t])} for t in TABLES}
    out = doc.copy()
    for table in TABLES:
        out[table] = [_remap(table, doc[table][old], maps) for old in selected[table]]
    if not any(m.get("extensions") for m in out["materials"]):
        out.pop("extensionsUsed", None)

    # Preserve sibling order, including children promoted from a removed slot.
    # The PCF extras still describe the original mounts, as in a native export.
    stack = list(reversed(doc["scenes"][0]["nodes"]))
    children = {}
    while stack:
        old = stack.pop()
        stack.extend(reversed(doc["nodes"][old].get("children", ())))
        if old in maps["nodes"]:
            parent = kept[keys[old]]["parent"]
            children.setdefault(parent, []).append(maps["nodes"][old])
    out["scenes"] = [dict(doc["scenes"][0], nodes=children[None])]
    for node in out["nodes"]:
        key = node["extras"]["pcf_id"]
        row = kept[key]
        node.pop("children", None)
        if key in children:
            node["children"] = children[key]
        if row["parent"] != row["installed_parent"]:
            for field in TRS:
                node.pop(field, None)
            node["matrix"] = row["local"]

    ranges, end = {}, 0
    for i, view in enumerate(out["bufferViews"]):
        ranges[i] = path, start + view.get("byteOffset", 0)
        view["byteOffset"] = end
        end = aligned(end + view["byteLength"])
    out["buffers"] = [dict(doc["buffers"][0], byteLength=end)]
    result = dict(manifest, parts=[kept[manifest["parts"][i]["id"]] for i in part_ids])
    # A filtered tree has its own ancestor rules for skipped inferred mounts.
    result.pop("pcf_placement", None)
    expected = _payload(path, start, doc, maps["bufferViews"])
    return out, result, ranges, expected


def subset(glb, sidecar, output, *, drop=(), omit_inferred=False):
    """Filter an installed PCF pair, writing a new .glb and its sibling .json.

    Each dropped ID removes its entire branch. Omitting inferred nodes preserves
    known descendants and their world frames. Return the reopened audit report.
    """
    path, side, binary = Path(glb), Path(sidecar), Path(output)
    require(binary.suffix.lower() == ".glb", "expected a .glb destination")
    metadata = binary.with_suffix(".json")
    require(
        all(not p.exists() and not p.is_symlink() for p in (binary, metadata)),
        "the GLB and manifest destinations must both be new",
    )
    require(type(omit_inferred) is bool, "omit_inferred must be a boolean")
    if isinstance(drop, str):
        drop = (drop,)
    try:
        doc, manifest = read_glb(path), read_manifest(side)
        _profile(doc, manifest)
        used = _indices(doc, range(len(doc["nodes"])), range(len(manifest["parts"])))
        require(all(len(used[t]) == len(doc[t]) for t in TABLES), "unused data in source GLB")
        kept = _select(doc, manifest, drop, omit_inferred)
        out, subset_manifest, ranges, expected = _rewrite(
            doc, manifest, kept, path, binary_start(path)
        )
        del doc, kept, used
    except (
        TypeError,
        AttributeError,
        LookupError,
        ArithmeticError,
        RecursionError,
        struct.error,
    ) as exc:
        raise AuditError(f"invalid PCF source: {exc}") from exc
    with outputs() as create:
        write_glb(create, binary, out, ranges)
        write_json(create, metadata, subset_manifest)
        del out, subset_manifest, ranges
        report = audit(read_glb(binary), read_manifest(metadata), installed=manifest)
        require(digest(binary, binary_start(binary)) == expected, "written geometry differs")
    return report
