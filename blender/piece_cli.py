# SPDX-License-Identifier: GPL-3.0-or-later
"""Separate connected shells in a native part and return a coordinate edit.

Run in Blender background mode via tools/run_blender.py. See docs/pieces.md.
"""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import component_cli as component  # noqa: E402
from pcf_blend import index_parts, make_unique, pieces  # noqa: E402

TICKET = "pcf_piece_ticket"
VERSION = 1


def _require(parts, uid):
    if uid not in parts or parts[uid].type != "MESH":
        raise ValueError(f"Expected an installed mesh: {uid!r}")
    return parts[uid]


def _open(source):
    parts = component._open(source, layout=True)
    component._hierarchy(parts)
    component._check(parts, set(parts))
    return parts


def _points(obj):
    return component._values(obj.data.vertices, "co", 3, "f")


def _structure(obj):
    """The return operation may change coordinates only, in native vertex order."""
    mesh = obj.data
    h = hashlib.sha256()
    for records, field, width, code in (
        (mesh.edges, "vertices", 2, "i"),
        (mesh.edges, "use_edge_sharp", 1, "b"),
        (mesh.edges, "use_seam", 1, "b"),
        (mesh.loops, "vertex_index", 1, "i"),
        (mesh.polygons, "loop_start", 1, "i"),
        (mesh.polygons, "material_index", 1, "i"),
        (mesh.polygons, "use_smooth", 1, "b"),
    ):
        data = component._values(records, field, width, code)
        h.update(len(data).to_bytes(8, "little"))
        h.update(data)
    return len(mesh.vertices), component._materials(mesh), h.digest()


def _snapshot(parts, piece=None):
    records = component._records(parts, set(parts), set())
    if piece is not None:
        parent, mount, _ = records[piece]
        records[piece] = (parent, mount, _structure(parts[piece]))
    return records


def _ticket(digest, uid, piece, seeds):
    return dict(version=VERSION, source=digest, parent=uid, piece=piece, seeds=list(seeds))


def _read_ticket(digest, uid, piece):
    try:
        ticket = json.loads(bpy.context.scene.get(TICKET, ""))
    except (TypeError, ValueError) as exc:
        raise ValueError("Missing or invalid separation record") from exc
    if not isinstance(ticket, dict) or not isinstance(ticket.get("seeds"), list):
        raise ValueError("Invalid separation record")
    if ticket != _ticket(digest, uid, piece, ticket["seeds"]):
        raise ValueError("Source file or requested IDs do not match the separation record")
    return ticket


def _write_checked(parts, output, inputs, ticket=None):
    expected = _snapshot(parts)
    with TemporaryDirectory() as folder:
        temp = Path(folder) / "working-copy.blend"
        component._save(temp)
        loaded = _open(temp)
        if expected != _snapshot(loaded):
            raise ValueError("Part geometry, material slots or mounts changed on save")
        if ticket is not None:
            if ticket != _read_ticket(ticket["source"], ticket["parent"], ticket["piece"]):
                raise ValueError("Separation record changed on save")
        elif TICKET in bpy.context.scene:
            raise ValueError("Unexpected separation record in restored file")
        component._publish_all([(temp, output)], inputs)


def _listing_paths(source, output):
    source = component._path(source)
    output = Path(output).absolute()
    if output.suffix.lower() != ".json" or output.is_symlink() or output.exists():
        raise ValueError("Choose a new .json file")
    return source, output


def list_pieces(source, uid, output):
    source, output = _listing_paths(source, output)
    digest = component._digest(source)
    obj = _require(_open(source), uid)
    shells = pieces.describe(obj)
    listing = dict(version=VERSION, source=digest, parent=uid, shells=shells)
    data = json.dumps(listing, ensure_ascii=False, allow_nan=False, indent=2)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "listing.json"
        path.write_bytes((data + "\n").encode("utf-8"))
        component._publish_all([(path, output)], [(source, digest)])
    print(f"PCF_SHELLS {uid} {len(shells)} -> {output}")
    return listing


def _separate(parts, ticket):
    if TICKET in bpy.context.scene:
        raise ValueError("Return the open separation before making a second one")
    obj = _require(parts, ticket["parent"])
    seeds = ticket["seeds"]
    indices = pieces.selected_vertices(obj, seeds)
    before = _points(obj)
    chosen = set(indices)
    child = pieces.split(obj, seeds, ticket["piece"])
    for item, keep in ((child, True), (obj, False)):
        coords = _points(item)
        offset = 0
        for idx in range(len(before) // 3):
            if (idx in chosen) == keep:
                if coords[offset : offset + 3] != before[3 * idx : 3 * idx + 3]:
                    raise ValueError("Native vertex order or position changed during separation")
                offset += 3
        if offset != len(coords):
            raise ValueError("Vertex count changed during separation")
    child.hide_viewport = False
    child.hide_set(False)
    for item in bpy.context.selected_objects:
        item.select_set(False)
    child.select_set(True)
    bpy.context.view_layer.objects.active = child
    bpy.context.scene[TICKET] = json.dumps(ticket, separators=(",", ":"))
    bpy.context.view_layer.update()
    return index_parts(), indices


def split(source, uid, seeds, piece, output):
    source, output = component._path(source), component._path(output, output=True)
    digest = component._digest(source)
    ticket = _ticket(digest, uid, piece, seeds)
    parts, indices = _separate(_open(source), ticket)
    _write_checked(parts, output, [(source, digest)], ticket)
    print(f"PCF_SPLIT {piece} from {uid}, {len(indices)} vertices -> {output}")
    return indices


def install(source, edit, uid, piece, output):
    source, edit = component._path(source), component._path(edit)
    output = component._path(output, output=True)
    digest = component._digest(source)
    inputs = [(source, digest), (edit, component._digest(edit))]
    edited = _open(edit)
    component._check_revisions(inputs)
    ticket = _read_ticket(digest, uid, piece)
    child = _require(edited, piece)
    pieces.describe(child)
    incoming = _points(child)
    if not all(map(math.isfinite, incoming)):
        raise ValueError("Non-finite piece coordinates")
    edited_state = _snapshot(edited, piece)

    # Reproduce the cut rather than trusting indices in the modified file.
    clean, indices = _separate(_open(source), ticket)
    component._check_revisions(inputs)
    expected = _snapshot(clean, piece)
    if edited_state.keys() != expected.keys():
        raise ValueError("Assembly membership changed")
    for key, record in expected.items():
        if record != edited_state[key]:
            raise ValueError(f"Unexpected mesh, topology, slots or mount change: {key}")
    if len(incoming) != 3 * len(indices):
        raise ValueError("Piece no longer matches the selected vertices")

    # Transfer numbers only. Do not append meshes, materials or other data from the edit.
    parts = _open(source)
    obj = _require(parts, uid)
    original = _points(obj)
    coords = original[:]
    for offset, idx in enumerate(indices):
        coords[3 * idx : 3 * idx + 3] = incoming[3 * offset : 3 * offset + 3]
    changed = coords != original
    if changed:
        if obj.data.users > 1:
            make_unique(obj)
        topology = _structure(obj)
        obj.data.vertices.foreach_set("co", coords)
        obj.data.update()
        if obj.data.validate(clean_customdata=False) or _structure(obj) != topology:
            raise ValueError("Invalid edited mesh or changed original topology")
        if _points(obj) != coords:
            raise ValueError("Coordinate transfer failed")
    component._check_revisions(inputs)
    _write_checked(parts, output, inputs)
    print(f"PCF_RETURN {piece} into {uid}, changed={changed} -> {output}")
    return changed


def main(argv):
    if not bpy.app.background:
        raise RuntimeError("Use a fresh background Blender process")
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", help="List connected shells and local bounds")
    separate = actions.add_parser("split", help="Create a temporary mounted mesh part")
    put = actions.add_parser("install", help="Restore the original object with edited vertices")
    for action in (listing, separate, put):
        action.add_argument("source", type=Path)
        action.add_argument("--id", required=True, help="Original mesh ID")
        action.add_argument("--out", type=Path, required=True)
    for action in (separate, put):
        action.add_argument("--piece", required=True, help="Temporary child ID")
    separate.add_argument("--seed", type=int, required=True, action="append")
    put.add_argument("edit", type=Path)
    args = parser.parse_args(argv)
    if args.action == "list":
        list_pieces(args.source, args.id, args.out)
    elif args.action == "split":
        split(args.source, args.id, args.seed, args.piece, args.out)
    else:
        install(args.source, args.edit, args.id, args.piece, args.out)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
