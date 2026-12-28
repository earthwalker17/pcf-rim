# SPDX-License-Identifier: MIT
"""Split a static assembly into disjoint modules and join them without Blender."""

from pathlib import Path

from .audit import (
    _IDENTITY,
    _accessor,
    _compare,
    _manifest,
    _mesh_info,
    _multiply,
    _transform_bounds,
    _union,
    _vector,
    audit,
)
from .glb import read_glb, read_manifest
from .kit_io import (
    aligned,
    binary_start,
    check_array,
    digest,
    fingerprint,
    outputs,
    packed_format,
    require,
    style,
    validate_roots,
    view_order,
    write_glb,
    write_json,
)

TABLES = ("nodes", "meshes", "materials", "accessors", "bufferViews")
TRS = ("translation", "rotation", "scale", "matrix")
EMISSION = "KHR_materials_emissive_strength"
COUNTS = ("node_count", "part_count", "mesh_count", "material_count")


def _profile(doc, manifest):
    """Use a narrow profile so every index and every geometry range can be remapped."""
    stats = audit(doc, manifest)
    allowed = {"asset", "scene", "scenes", "buffers", "extensionsUsed", "extras", *TABLES}
    require(not doc.keys() - allowed, "unsupported top-level glTF data")
    require(set(doc.get("extensionsUsed", ())) <= {EMISSION}, "unsupported glTF extension")
    for record in [doc["asset"], *doc["scenes"], *doc["buffers"]]:
        require(not record.get("extensions"), "unsupported asset, scene or buffer extension")
    for table in TABLES:
        for record in doc[table]:
            ext = record.get("extensions", {})
            require(
                not ext or (table == "materials" and set(ext) == {EMISSION}),
                f"unsupported extension in {table}",
            )
    for material in doc["materials"]:
        pbr = material.get("pbrMetallicRoughness", {})
        require(
            not any(k.endswith("Texture") for data in (material, pbr) for k in data),
            "textured materials are outside the kit profile",
        )
    for node in doc["nodes"]:
        require("camera" not in node, "camera nodes are outside the kit profile")
    for mesh in doc["meshes"]:
        require("weights" not in mesh, "morph weights are outside the kit profile")
        for prim in mesh["primitives"]:
            attrs = prim["attributes"]
            require(
                prim.get("mode", 4) == 4
                and not prim.get("extensions")
                and not attrs.keys() - {"POSITION", "NORMAL", "TEXCOORD_0"},
                "expected uncompressed triangles with positions and optional normals and UV0",
            )
            count = doc["accessors"][attrs["POSITION"]]["count"]
            if "NORMAL" in attrs:
                normals = _accessor(doc, attrs["NORMAL"], "NORMAL")
                require(normals["count"] == count, "position and normal counts differ")
            if "indices" in prim:
                count = doc["accessors"][prim["indices"]]["count"]
            require(count % 3 == 0, "triangle count must be integral")
    for acc in doc["accessors"]:
        view = doc["bufferViews"][acc["bufferView"]]
        width = packed_format(acc).size
        require(
            acc.get("byteOffset", 0) == 0
            and view.get("byteStride", width) == width
            and view["byteLength"] == width * acc["count"],
            "expected one packed array per buffer view",
        )
    view_order(doc)
    return {k: stats[k] for k in COUNTS}


def _check_texcoords(path, start, doc):
    """Check UV values in the installed source and in each selected kit member."""
    coords = [(i, acc) for i, acc in enumerate(doc["accessors"]) if acc["type"] == "VEC2"]
    if not coords:
        return
    with path.open("rb") as stream:
        for index, acc in coords:
            view = doc["bufferViews"][acc["bufferView"]]
            stream.seek(start + view.get("byteOffset", 0))
            check_array(stream, acc, index)


def _partition(manifest, roots):
    validate_roots(roots)
    rows, order = _manifest(manifest)
    owners, groups = {}, {key: [] for key in roots}
    for key in order:
        row = rows[key]
        require(row["kind"] in {"part", "group"}, "merged batches are outside the kit profile")
        require(
            row.get("installed_parent", row["parent"]) == row["parent"],
            f"{key} has a different installed parent",
        )
        _compare(row.get("installed_world", row["world"]), row["world"], key + ".installed_world")
        owner = key if key in groups else owners.get(row["parent"])
        require(owner is not None, f"include the assembly root {key!r} in --roots")
        owners[key] = owner
        groups[owner].append(key)
    for key, members in groups.items():
        require(members, f"unknown module root {key!r}")
        require(any(rows[k]["kind"] == "part" for k in members), f"module {key!r} has no mesh")
    return rows, groups


def _indices(doc, nodes, parts):
    """Take the reference closure of these nodes, retaining original index order."""
    meshes = {doc["nodes"][n]["mesh"] for n in nodes if "mesh" in doc["nodes"][n]}
    materials, arrays = set(), set()
    for i in meshes:
        for prim in doc["meshes"][i]["primitives"]:
            materials.add(prim["material"])
            arrays.update(prim["attributes"].values())
            if "indices" in prim:
                arrays.add(prim["indices"])
    views = {doc["accessors"][i]["bufferView"] for i in arrays}
    return {
        "nodes": sorted(nodes),
        "meshes": sorted(meshes),
        "materials": sorted(materials),
        "accessors": sorted(arrays),
        "bufferViews": sorted(views),
        "parts": sorted(parts),
    }


def _remap(table, row, maps):
    """The same reference rewrite works in either direction."""
    result = row.copy()
    if table == "nodes":
        if "mesh" in row:
            result["mesh"] = maps["meshes"][row["mesh"]]
        if "children" in row:
            ids = maps["nodes"]
            children = [ids[i] for i in row["children"] if i in ids]
            if children:
                result["children"] = children
            else:
                result.pop("children")
    elif table == "meshes":
        result["primitives"] = []
        for original in row["primitives"]:
            prim = original.copy()
            prim["material"] = maps["materials"][prim["material"]]
            prim["attributes"] = {k: maps["accessors"][i] for k, i in prim["attributes"].items()}
            if "indices" in prim:
                prim["indices"] = maps["accessors"][prim["indices"]]
            result["primitives"].append(prim)
    elif table == "accessors":
        result["bufferView"] = maps["bufferViews"][row["bufferView"]]
    return result


def _module_doc(doc, indices, root_index, path, start):
    maps = {t: {old: i for i, old in enumerate(indices[t])} for t in TABLES}
    out = doc.copy()
    for table in TABLES:
        out[table] = [_remap(table, doc[table][old], maps) for old in indices[table]]
    out["scenes"] = [dict(doc["scenes"][0], nodes=[maps["nodes"][root_index]])]
    if not any(m.get("extensions") for m in out["materials"]):
        out.pop("extensionsUsed", None)
    # Keep only the omitted links and root transform in the reconstruction map.
    restore = {}
    for i, old in enumerate(indices["nodes"]):
        node, original = out["nodes"][i], doc["nodes"][old]
        fields = {}
        if len(node.get("children", ())) != len(original.get("children", ())):
            fields["children"] = original["children"]
        if old == root_index:
            for key in TRS:
                if key in node:
                    fields[key] = node.pop(key)
        if fields:
            restore[str(i)] = [list(original), fields]
    sources, end = {}, 0
    for i, view in enumerate(out["bufferViews"]):
        sources[i] = (path, start + view.get("byteOffset", 0))
        view["byteOffset"] = end
        end = aligned(end + view["byteLength"])
    out["buffers"] = [dict(doc["buffers"][0], byteLength=end)]
    return out, restore, sources


def _inverse(frame):
    """Invert a column-major mount for world-space contact points."""
    rows = [list(frame[i::4]) + list(_IDENTITY[i::4]) for i in range(4)]
    for i in range(4):
        best = max(range(i, 4), key=lambda j: abs(rows[j][i]))
        rows[i], rows[best] = rows[best], rows[i]
        pivot = rows[i][i]
        require(abs(pivot) > 1e-12, "singular module mount")
        rows[i] = [x / pivot for x in rows[i]]
        for j in range(4):
            if j != i:
                rows[j] = [a - rows[j][i] * b for a, b in zip(rows[j], rows[i])]
    return [row[4:] for row in rows[:3]]


def _relative_manifest(doc, manifest, members, rows, part_indices):
    """Recalculate all boxes in module axes, including clipped group boxes."""
    root = members[0]
    frames, boxes, mesh_boxes = {}, {}, {}
    nodes = {node["extras"]["pcf_id"]: node for node in doc["nodes"]}
    for key in members:
        row = rows[key]
        frame = _IDENTITY if key == root else _multiply(frames[row["parent"]], row["local"])
        frames[key] = frame
        if "mesh" in nodes[key]:
            idx = nodes[key]["mesh"]
            if idx not in mesh_boxes:
                mesh_boxes[idx] = _mesh_info(doc, idx, key)[0]
            boxes[key] = _transform_bounds(frame, mesh_boxes[idx], key)
    subtrees = {}
    for key in reversed(members):
        parent = rows[key]["parent"]
        box = _union(boxes.get(key), subtrees.get(key))
        subtrees[parent] = _union(subtrees.get(parent), box)

    restore, converted, inverse = {}, [], None
    for i in part_indices:
        original = manifest["parts"][i]
        row = original.copy()
        key = row["id"]
        row.setdefault("installed_parent", row["parent"])
        row.setdefault("installed_world", row["world"])
        row["world"] = list(frames[key])
        prior = {}
        # Numeric comparison alone misses signed zero and integer-to-float changes.
        if repr(original["world"]) != repr(row["installed_world"]):
            prior["world"] = original["world"]
        if key == root:
            prior["local"] = row["local"]
            row.update(parent=None, local=list(_IDENTITY))
        if "bounds" in row:
            prior["bounds"] = row["bounds"]
            box = boxes.get(key, subtrees.get(key))
            if box is not None:
                row["bounds"] = [list(p) for p in box]
            else:
                row.pop("bounds")
        if "contact_points" in row:
            inverse = inverse or _inverse(rows[root]["world"])
            prior["contact_points"] = row["contact_points"]
            points = [_vector(p, 3, "contact point") + (1,) for p in row["contact_points"]]
            row["contact_points"] = [
                [sum(x * y for x, y in zip(axis, p)) for axis in inverse] for p in points
            ]
        if prior or row.keys() != original.keys():
            restore[key] = [list(original) if row.keys() != original.keys() else None, prior]
        converted.append(row)
    local = dict(manifest, parts=converted)
    # The source can be an installed selection. This file has a local origin.
    local.pop("pcf_placement", None)
    return local, restore


def _source_data(path, side, doc, manifest, start):
    with path.open("rb") as stream:
        for offset, _, count in view_order(doc):
            if count % 4:
                stream.seek(start + offset + count)
                require(stream.read(-count % 4) == bytes(-count % 4), "nonzero BIN padding")
    return {
        "glb_sha256": digest(path),
        "manifest_sha256": digest(side),
        "bin_sha256": digest(path, start),
        "scene_data_sha256": fingerprint(doc),
        "manifest_data_sha256": fingerprint(manifest),
        "glb_style": style(path, start),
        "manifest_style": style(side),
        "scene": {key: [] if key in TABLES else value for key, value in doc.items()},
        "manifest": dict(manifest, parts=[]),
        "offsets": [view.get("byteOffset") for view in doc["bufferViews"]],
    }


def split(glb, sidecar, outdir, roots):
    """Write one local-origin GLB and manifest per root. Return the ordered kit index."""
    path, side, out = Path(glb), Path(sidecar), Path(outdir)
    require(not out.exists() and not out.is_symlink(), "kit directory already exists")
    doc, manifest = read_glb(path), read_manifest(side)
    totals = _profile(doc, manifest)
    rows, groups = _partition(manifest, list(roots))
    nodes = {n["extras"]["pcf_id"]: i for i, n in enumerate(doc["nodes"])}
    parts = {r["id"]: i for i, r in enumerate(manifest["parts"])}
    for key, i in nodes.items():
        extras = doc["nodes"][i]["extras"]
        if "pcf_parent" in extras:
            require(extras["pcf_parent"] == (rows[key]["parent"] or ""), f"stale parent on {key}")
    used = _indices(doc, nodes.values(), parts.values())
    require(all(len(used[k]) == len(doc[k]) for k in TABLES), "unused GLB data outside modules")
    start = binary_start(path)
    _check_texcoords(path, start, doc)
    index = {
        "format": "pcf.static-kit",
        "schema_version": 1,
        "basis": "glTF",
        "units": "m",
        "source": _source_data(path, side, doc, manifest, start),
        "totals": totals,
        "modules": [],
    }
    with outputs(out) as create:
        for number, (root, members) in enumerate(groups.items(), 1):
            mapping = _indices(doc, [nodes[k] for k in members], [parts[k] for k in members])
            local, links, sources = _module_doc(doc, mapping, nodes[root], path, start)
            subset, prior = _relative_manifest(local, manifest, members, rows, mapping["parts"])
            binary, metadata = out / (root + ".glb"), out / (root + ".json")
            write_glb(create, binary, local, sources)
            write_json(create, metadata, subset)
            report = audit(read_glb(binary), read_manifest(metadata), installed=manifest)
            index["modules"].append(
                {
                    "index": number,
                    "root": root,
                    "glb": binary.name,
                    "manifest": metadata.name,
                    "glb_sha256": digest(binary),
                    "manifest_sha256": digest(metadata),
                    "installed_parent": rows[root]["parent"],
                    "installed_world": rows[root]["world"],
                    **{k: report[k] for k in COUNTS},
                    "map": mapping,
                    "restore_links": links,
                    "restore_parts": prior,
                }
            )
        # The index is the completion marker, so publish it after every module passes.
        index["integrity_sha256"] = fingerprint(index)
        write_json(create, out / "kit.json", index)
    return index


def _member(folder, record, label, suffix):
    # Always derive the path from a validated ID. Never follow a path in JSON.
    name = record["root"] + suffix
    path = folder / name
    require(record[label] == name, f"invalid member name for {name}")
    require(
        path.is_file() and path.resolve() == path and not path.is_symlink(),
        f"missing or nonlocal {name}",
    )
    require(digest(path) == record[label + "_sha256"], f"checksum mismatch for {name}")
    return path


def _restore_row(row, record):
    result = dict(row, parent=row["installed_parent"], world=row["installed_world"])
    patch = record["restore_parts"].get(row["id"])
    if patch:
        keys, prior = patch
        require(
            not prior.keys() - {"local", "world", "bounds", "contact_points"},
            "unexpected manifest patch",
        )
        result.update(prior)
        if keys is not None:
            result = {k: result[k] for k in keys}
    return result


def _collect(folder, record, source, tables, sources):
    root = record["root"]
    path = _member(folder, record, "glb", ".glb")
    side = _member(folder, record, "manifest", ".json")
    doc, manifest = read_glb(path), read_manifest(side)
    start = binary_start(path)
    stats = _profile(doc, manifest)
    _check_texcoords(path, start, doc)
    require(all(record[k] == stats[k] for k in COUNTS), f"wrong counts for {root}")
    rows = manifest["parts"]
    require(
        [row["id"] for row in rows if row["parent"] is None] == [root], f"wrong root for {root}"
    )
    mount = next(r for r in rows if r["id"] == root)
    _compare(mount["world"], _IDENTITY, root + " origin")
    _compare(mount["installed_world"], _vector(record["installed_world"], 16, root), root)
    require(mount["installed_parent"] == record["installed_parent"], f"wrong parent for {root}")
    maps = {}
    for table in tables:
        ids = record["map"][table]
        require(
            isinstance(ids, list)
            and len(ids) == len(rows if table == "parts" else doc[table])
            and all(type(i) is int and i >= 0 for i in ids)
            and ids == sorted(set(ids)),
            f"invalid {table} map for {root}",
        )
        maps[table] = dict(enumerate(ids))
    for table, output in tables.items():
        for i, old in maps[table].items():
            if table == "parts":
                value = _restore_row(rows[i], record)
            else:
                value = _remap(table, doc[table][i], maps)
            if table == "nodes":
                patch = record["restore_links"].get(str(i))
                if patch:
                    keys, data = patch
                    require(not data.keys() - {*TRS, "children"}, "unexpected node patch")
                    value.update(data)
                    value = {k: value[k] for k in keys}
            elif table == "bufferViews":
                sources.setdefault(old, (path, start + value["byteOffset"]))
                offset = source["offsets"][old]
                if offset is None:
                    value.pop("byteOffset")
                else:
                    value["byteOffset"] = offset
            if old in output:
                require(
                    table not in {"nodes", "parts"} and output[old] == value,
                    f"inconsistent or duplicated {table} entry {old}",
                )
            else:
                output[old] = value
    return {row["id"] for row in rows}


def _rebuild(index, folder):
    source, modules = index["source"], index["modules"]
    roots = [m["root"] for m in modules]
    validate_roots(roots)
    tables = {t: {} for t in (*TABLES, "parts")}
    sources, members = {}, {}
    for number, record in enumerate(modules, 1):
        require(record["index"] == number, "incorrect module order")
        members[record["root"]] = _collect(folder, record, source, tables, sources)
    doc, manifest = source["scene"].copy(), source["manifest"].copy()
    for table, values in tables.items():
        require(values.keys() == set(range(len(values))), f"incomplete {table} map")
        target = manifest if table == "parts" else doc
        target[table] = [values[i] for i in range(len(values))]
        values.clear()
    require(fingerprint(doc) == source["scene_data_sha256"], "reassembled scene metadata differs")
    require(fingerprint(manifest) == source["manifest_data_sha256"], "reassembled manifest differs")
    require(_profile(doc, manifest) == index["totals"], "reassembled totals differ")
    _, groups = _partition(manifest, roots)
    require(all(members[k] == set(groups[k]) for k in roots), "wrong module membership")
    return doc, manifest, sources


def join(kit, output):
    """Rebuild a static GLB and manifest solely from an intact kit."""
    path, binary = Path(kit), Path(output)
    require(path.is_file() and not path.is_symlink(), "missing or linked kit index")
    require(binary.suffix.lower() == ".glb", "expected a .glb destination")
    metadata = binary.with_suffix(".json")
    require(
        all(not p.exists() and not p.is_symlink() for p in (binary, metadata)),
        "the GLB and manifest destinations must both be new",
    )
    index = read_manifest(path)
    saved = index.pop("integrity_sha256", None)
    require(saved == fingerprint(index), "kit index checksum mismatch")
    require(
        index["format"] == "pcf.static-kit"
        and index["schema_version"] == 1
        and index["basis"] == "glTF"
        and index["units"] == "m",
        "unsupported kit format",
    )
    doc, manifest, sources = _rebuild(index, path.resolve().parent)
    source = index["source"]
    with outputs() as create:
        write_glb(create, binary, doc, sources, source["glb_style"])
        write_json(create, metadata, manifest, source["manifest_style"])
        del doc, manifest, sources
        check = audit(read_glb(binary), read_manifest(metadata))
        require(all(check[k] == index["totals"][k] for k in COUNTS), "written totals differ")
        require(
            digest(binary, binary_start(binary)) == source["bin_sha256"],
            "reassembled geometry differs",
        )
        glb_hash, manifest_hash = digest(binary), digest(metadata)
    return {
        "modules": len(index["modules"]),
        **index["totals"],
        "glb_sha256": glb_hash,
        "manifest_sha256": manifest_hash,
        "glb_byte_identical": glb_hash == source["glb_sha256"],
        "manifest_byte_identical": manifest_hash == source["manifest_sha256"],
    }
