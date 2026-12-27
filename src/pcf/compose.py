# SPDX-License-Identifier: MIT
"""Assemble selected modules of a static PCF kit at their installed positions."""

import struct
from pathlib import Path

from .audit import (
    _array,
    _compare,
    _local,
    _manifest,
    _matrix,
    _mesh_info,
    _transform_bounds,
    _union,
    _vector,
)
from .glb import AuditError, read_glb, read_manifest
from .kit import TABLES, TRS, _collect, _indices, _profile, _rebuild, _remap
from .kit_io import (
    aligned,
    binary_start,
    digest,
    fingerprint,
    outputs,
    require,
    validate_roots,
    write_glb,
    write_json,
)
from .subset import _decomposable, _payload


def _selection(index, roots):
    saved = index.pop("integrity_sha256", None)
    require(saved == fingerprint(index), "kit index checksum mismatch")
    require(
        index["format"] == "pcf.static-kit"
        and type(index["schema_version"]) is int
        and index["schema_version"] == 1
        and index["basis"] == "glTF"
        and index["units"] == "m",
        "unsupported kit format",
    )
    modules = index["modules"]
    available = [record["root"] for record in modules]
    validate_roots(available)
    requested = [roots] if isinstance(roots, str) else list(roots)
    validate_roots(requested)
    wanted = set(requested)
    unknown = wanted.difference(available)
    if unknown:
        raise AuditError(f"unknown module root {min(unknown)!r}")

    # The index alone describes the layout, even for an incomplete cache.
    # Check sparse addresses before compacting them into the output tables.
    for n, record in enumerate(modules, 1):
        require(record["index"] == n, "incorrect module order")
    for table in (*TABLES, "parts"):
        slots = set()
        for record in modules:
            entries = record["map"][table]
            require(
                isinstance(entries, list)
                and all(type(i) is int and i >= 0 for i in entries)
                and entries == sorted(set(entries)),
                f"invalid {table} map",
            )
            if table in ("nodes", "parts"):
                require(
                    len(entries) == record["node_count"] and slots.isdisjoint(entries),
                    f"overlapping or incomplete {table} map",
                )
            slots.update(entries)
        require(slots and max(slots) == len(slots) - 1, f"incomplete {table} map")
        if table == "nodes":
            require(len(slots) == index["totals"]["node_count"], "incorrect kit node count")
        if table == "bufferViews":
            require(len(slots) == len(index["source"]["offsets"]), "incorrect view count")
    return [m for m in modules if m["root"] in wanted]


def _same_view(first, second, length):
    """A shared source slot must represent identical data in both cached files."""
    with first[0].open("rb") as a, second[0].open("rb") as b:
        a.seek(first[1])
        b.seek(second[1])
        while length:
            count = min(128 * 1024, length)
            block = a.read(count)
            require(len(block) == count and block == b.read(count), "conflicting shared geometry")
            length -= count


def _group_bounds(doc, manifest, nodes):
    """Recalculate only declared group boxes, through intervening mesh parents."""
    rows, order = _manifest(manifest)
    if not any(r["kind"] == "group" and "bounds" in r for r in rows.values()):
        return
    boxes = {}
    for key in reversed(order):
        row, box = rows[key], boxes.get(key)
        if row["kind"] == "part":
            own = row.get("bounds")
            if own is None:
                local = _mesh_info(doc, nodes[key]["mesh"], key)[0]
                own = _transform_bounds(row["world"], local, key)
            box = _union(box, own)
        elif "bounds" in row:
            if box is None:
                row.pop("bounds")
            else:
                row["bounds"] = [list(v) for v in box]
        parent = row["parent"]
        boxes[parent] = _union(boxes.get(parent), box)


def _place(doc, manifest, owners):
    """Keep direct links only. Independent roots use their world matrix once."""
    nodes = {node["extras"]["pcf_id"]: node for node in doc["nodes"]}
    require(len(nodes) == len(doc["nodes"]) == len(owners), "duplicate or missing node")
    promoted = set()
    for row in manifest["parts"]:
        key, parent = row["id"], row["parent"]
        node = nodes[key]
        require(row["kind"] in {"part", "group"}, f"unexpected batch {key}")
        if key != owners[key]:
            require(owners.get(parent) == owners[key], f"broken module link for {key}")
        extra = node["extras"]
        require(extra.get("pcf_parent", parent or "") == (parent or ""), f"stale parent on {key}")
        for name in ("evidence", "module", "role", "source"):
            if name in row and "pcf_" + name in extra:
                require(extra["pcf_" + name] == row[name], f"{key} has conflicting {name}")
        world = _matrix(row["world"], key + ".world")
        require(row.setdefault("installed_parent", parent) == parent, f"wrong parent for {key}")
        mount = row.setdefault("installed_world", row["world"])
        _compare(_matrix(mount, key + ".installed_world"), world, key + ".installed_world")
        local = _local(node, key)
        _compare(local, _matrix(row["local"], key + ".local"), key + ".local")
        for point in _array(row.get("contact_points", []), key + ".contact_points"):
            _vector(point, 3, key + ".contact_points")
        if parent is not None and parent not in nodes:
            promoted.add(key)
            row.update(parent=None, local=row["world"])
            for name in TRS:
                node.pop(name, None)
            node["matrix"] = row["world"]
            local = world
        _decomposable(local, key)

    # Keep the original scene roots in their scene order. Detached roots follow
    # in source node order, independent of both the split and selection order.
    doc["scenes"][0]["nodes"].extend(i for i, key in enumerate(nodes) if key in promoted)
    _group_bounds(doc, manifest, nodes)


def _partial(folder, source, selected):
    tables = {t: {} for t in (*TABLES, "parts")}
    ranges, owners = {}, {}
    for record in selected:
        current = {}
        ids = _collect(folder, record, source, tables, current)
        require(ids.isdisjoint(owners), "overlapping module membership")
        owners.update(dict.fromkeys(ids, record["root"]))
        for slot, location in current.items():
            if slot in ranges:
                _same_view(ranges[slot], location, tables["bufferViews"][slot]["byteLength"])
            else:
                ranges[slot] = location

    # _collect has restored the original indices, installed coordinates,
    # contacts and cross-module links. Prune references before repacking.
    maps = {t: {old: i for i, old in enumerate(sorted(tables[t]))} for t in TABLES}
    doc = source["scene"].copy()
    for table in TABLES:
        doc[table] = [_remap(table, tables[table][i], maps) for i in maps[table]]
    roots = maps["nodes"]
    scene = doc["scenes"][0]
    doc["scenes"] = [dict(scene, nodes=[roots[i] for i in scene["nodes"] if i in roots])]
    if not any(m.get("extensions") for m in doc["materials"]):
        doc.pop("extensionsUsed", None)
    parts = [tables["parts"][i] for i in sorted(tables["parts"])]
    manifest = dict(source["manifest"], parts=parts, pcf_placement="installed_modules")
    _place(doc, manifest, owners)
    sources, end = {}, 0
    for old, i in maps["bufferViews"].items():
        sources[i] = ranges[old]
        view = doc["bufferViews"][i]
        view["byteOffset"] = end
        end = aligned(end + view["byteLength"])
    doc["buffers"] = [dict(doc["buffers"][0], byteLength=end)]
    return doc, manifest, sources


def _triangles(doc):
    counts = []
    for mesh in doc["meshes"]:
        counts.append(
            sum(
                doc["accessors"][prim.get("indices", prim["attributes"]["POSITION"])]["count"] // 3
                for prim in mesh["primitives"]
            )
        )
    return sum(counts[n["mesh"]] for n in doc["nodes"] if "mesh" in n)


def assemble(kit, output, roots):
    """Write a new GLB and JSON pair using only the requested kit members.

    Each missing direct parent starts a separate installed branch. Selecting
    all roots restores the complete pair with the same checks as kit.join.
    Counts include each placed mesh and its triangles, including instances.
    """
    path, binary = Path(kit), Path(output)
    require(path.is_file() and not path.is_symlink(), "missing or linked kit index")
    require(binary.suffix.lower() == ".glb", "expected a .glb destination")
    metadata = binary.with_suffix(".json")
    require(
        all(not p.exists() and not p.is_symlink() for p in (binary, metadata)),
        "the GLB and manifest destinations must both be new",
    )
    try:
        index = read_manifest(path)
        selected = _selection(index, roots)
        source, folder = index["source"], path.resolve().parent
        complete = len(selected) == len(index["modules"])
        if complete:
            doc, manifest, sources = _rebuild(index, folder)
        else:
            doc, manifest, sources = _partial(folder, source, selected)
        with outputs() as create:
            write_glb(create, binary, doc, sources, source["glb_style"])
            write_json(create, metadata, manifest, source["manifest_style"])
            del doc, manifest, sources
            result = read_glb(binary)
            stats = _profile(result, read_manifest(metadata))
            if complete:
                require(stats == index["totals"], "written totals differ")
                require(
                    digest(binary, binary_start(binary)) == source["bin_sha256"],
                    "reassembled geometry differs",
                )
            else:
                used = _indices(result, range(len(result["nodes"])), ())
                require(all(len(used[t]) == len(result[t]) for t in TABLES), "unused GLB data")
                _payload(binary, binary_start(binary), result, ())
            return {
                "modules": len(selected),
                "nodes": stats["node_count"],
                "meshes": stats["part_count"],
                "triangles": _triangles(result),
                "glb_sha256": digest(binary),
                "manifest_sha256": digest(metadata),
            }
    except (
        TypeError,
        AttributeError,
        LookupError,
        ArithmeticError,
        RecursionError,
        struct.error,
    ) as exc:
        raise AuditError(f"invalid kit or module: {exc}") from exc
