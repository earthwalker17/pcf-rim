# SPDX-License-Identifier: MIT
"""Compare a static PCF export with its untextured, paint-ready UV copy.

Only one mesh is checked at a time. Vertex indices may change at UV seams,
so geometry is compared by oriented triangle corners within each material.
Run with Python 3.10+ and NumPy. Both GLBs need their matching JSON files.
"""

import argparse
import hashlib
import json
import math
import struct
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from .audit import _integer, _local, _matrix, _ref, _vector, audit
from .changes import _links
from .glb import AuditError, read_glb, read_manifest
from .kit import EMISSION, TABLES
from .kit_io import binary_start, digest, outputs, require
from .uv_audit import verify

_INDEX = {5121: "<u1", 5123: "<u2", 5125: "<u4"}
_ATTRIBUTES = {"POSITION", "NORMAL"}
_UV = "TEXCOORD_0"


def _check_node(uid, node, row):
    extras = node["extras"]
    require(row["kind"] in {"part", "group"}, f"{uid}: merged instances are unsupported")
    require("camera" not in node and not node.get("extensions"), f"{uid}: non-static node")
    for field in ("module", "role", "evidence", "source", "family"):
        if "pcf_" + field in extras:
            require(extras["pcf_" + field] == row.get(field, ""), f"{uid}: stale {field}")
    parent = row.get("installed_parent", row["parent"])
    local = row["local"]
    if parent is None:
        local = row.get("installed_world", local)
    elif parent != row["parent"] and "pcf_mount" in extras:
        # A detached branch has no parent frame to rebuild the original
        # local matrix. Validate its shape here and compare both copies below.
        _matrix(extras["pcf_mount"], uid + ".pcf_mount")
        extras = dict(extras)
        del extras["pcf_mount"]
    _links(row, extras, {"parent": parent, "local": local})


class _Export:
    """Keep metadata and a BIN offset. Read array ranges only on demand."""

    def __init__(self, path):
        self.path = Path(path)
        require(self.path.suffix.lower() == ".glb", "expected a .glb file")
        self.side = self.path.with_suffix(".json")
        self.doc = doc = read_glb(self.path)
        self.start = binary_start(self.path)
        manifest = read_manifest(self.side)
        stats = audit(doc, manifest)
        self.rows = {p["id"]: p for p in manifest.pop("parts")}
        self.header = manifest
        self.nodes = {node["extras"]["pcf_id"]: node for node in doc["nodes"]}
        self.users = defaultdict(list)
        for uid in sorted(self.nodes):
            node = self.nodes[uid]
            _check_node(uid, node, self.rows[uid])
            if "mesh" in node:
                self.users[node["mesh"]].append(uid)
        allowed = {"asset", "scene", "scenes", "buffers", "extras", "extensionsUsed", *TABLES}
        require(not doc.keys() - allowed, "expected an untextured static GLB")
        require(set(doc.get("extensionsUsed", ())) <= {EMISSION}, "unsupported GLB extension")
        require(len(doc["materials"]) == stats["material_count"], "unused or ambiguous materials")
        self.arrays = set()
        self.views = set()

    def groups(self, index, painted):
        mesh = self.doc["meshes"][index]
        require(not mesh.get("extensions") and "weights" not in mesh, "unsupported mesh data")
        expected = _ATTRIBUTES | {_UV} if painted else _ATTRIBUTES
        result = defaultdict(list)
        for prim in mesh["primitives"]:
            require(prim.get("mode", 4) == 4 and not prim.get("extensions"), "expected triangles")
            require(
                prim["attributes"].keys() == expected,
                f"expected attributes {sorted(expected)}",
            )
            material = self.doc["materials"][prim["material"]]
            require(
                set(material.get("extensions", ())) <= {EMISSION}
                and not any(
                    key.endswith("Texture")
                    for section in (material, material.get("pbrMetallicRoughness", {}))
                    for key in section
                ),
                "expected untextured materials",
            )
            result[material["name"]].append(prim)
        return result

    def array(self, stream, index, key):
        """Read one dense attribute, honouring byte offsets and vertex stride."""
        doc = self.doc
        acc = _ref(doc["accessors"], index, key)
        view_id = acc["bufferView"]
        view = _ref(doc["bufferViews"], view_id, key)
        self.arrays.add(index)
        self.views.add(view_id)
        require(
            "sparse" not in acc
            and not acc.get("extensions")
            and not view.get("extensions")
            and acc.get("normalized", False) is False
            and _integer(view["buffer"], key) == 0,
            f"expected an embedded dense array for {key}",
        )
        component = _integer(acc["componentType"], key)
        if key == "indices":
            require(acc["type"] == "SCALAR" and component in _INDEX, "expected unsigned indices")
            require("byteStride" not in view, "interleaved indices")
            cols, dtype = 1, np.dtype(_INDEX[component])
        else:
            cols, dtype = (2 if key == _UV else 3), np.dtype("<f4")
            require(component == 5126 and acc["type"] == f"VEC{cols}", f"invalid {key} type")
        width = cols * dtype.itemsize
        count = _integer(acc["count"], key + " count", 1)
        stride = _integer(view.get("byteStride", width), key + " stride", width)
        offset = _integer(acc.get("byteOffset", 0), key + " offset")
        start = _integer(view.get("byteOffset", 0), key + " view offset")
        size = _integer(view["byteLength"], key + " view size", 1)
        length = (count - 1) * stride + width
        require(
            stride <= 252
            and not any(v % dtype.itemsize for v in (start, stride, offset))
            and offset + length <= size
            and start + size <= doc["buffers"][0]["byteLength"],
            f"invalid {key} byte range",
        )
        stream.seek(self.start + start + offset)
        block = stream.read(length)
        require(len(block) == length, f"truncated {key} data")
        values = np.ndarray((count, cols), dtype, block, strides=(stride, dtype.itemsize))
        require(np.isfinite(values).all(), f"non-finite {key} data")
        for label, op in (("min", np.min), ("max", np.max)):
            if label in acc:
                declared = _vector(acc[label], cols, key + "." + label)
                expected = declared if cols == 1 else np.asarray(declared, dtype=dtype)
                require(np.array_equal(op(values, axis=0), expected), f"wrong {key} {label}")
        return values

    def corners(self, stream, group, texture=None):
        """Gather positions and normals in draw order for this one material."""
        blocks, vertices = [], 0
        for primitive in group:
            attrs = primitive["attributes"]
            position = self.array(stream, attrs["POSITION"], "POSITION")
            normal = self.array(stream, attrs["NORMAL"], "NORMAL")
            count = len(position)
            require(len(normal) == count, "wrong NORMAL count")
            if "indices" in primitive:
                indices = self.array(stream, primitive["indices"], "indices").reshape(-1)
                require(
                    int(indices.max()) < min(count, np.iinfo(indices.dtype).max),
                    "triangle index out of range or reserved",
                )
            else:
                indices = np.arange(count, dtype=np.int64)
            require(len(indices) % 3 == 0, "incomplete triangle")
            faces = indices.reshape(-1, 3)
            if texture is not None:
                uv = self.array(stream, attrs[_UV], _UV)
                require(len(uv) == count, "wrong TEXCOORD_0 count")
                # A very small negative V could round to 1 on conversion.
                require(uv.min() >= 0 and uv.max() <= 1, "UV coordinates outside [0, 1]")
                texture.append((uv, faces))
            vertices += count
            block = np.empty((len(faces), 3, 6), dtype="<f4")
            for start in range(0, len(faces), 16384):
                span = slice(start, start + 16384)
                block[span, :, :3] = position[faces[span]]
                block[span, :, 3:] = normal[faces[span]]
            blocks.append(block)
        return (blocks[0] if len(blocks) == 1 else np.concatenate(blocks)), vertices

    def check_usage(self):
        require(len(self.users) == len(self.doc["meshes"]), "unreferenced mesh data")
        require(len(self.arrays) == len(self.doc["accessors"]), "unused vertex or index data")
        require(len(self.views) == len(self.doc["bufferViews"]), "unused buffer views")


def _metadata(original, painted):
    require(original.header == painted.header, "changed manifest header")
    diff = original.rows.keys() ^ painted.rows.keys()
    if diff:
        raise AuditError(f"missing or added PCF ID: {min(diff)}")
    for uid, source in original.rows.items():
        result = painted.rows[uid]
        for field in source.keys() | result.keys():
            require(field in source and field in result, f"{uid}: missing or added {field}")
            a, b = source[field], result[field]
            if field == "materials":
                a, b = sorted(a), sorted(b)
            require(a == b, f"{uid}: changed manifest {field}")
        first, second = original.nodes[uid], painted.nodes[uid]
        require(first["extras"] == second["extras"], f"{uid}: changed node extras")
        require(_local(first, uid) == _local(second, uid), f"{uid}: changed transform")
    for index, users in original.users.items():
        now = painted.nodes[users[0]]["mesh"]
        actual = painted.users[now]
        if actual != users:
            other = min(set(actual) ^ set(users))
            raise AuditError(f"changed mesh sharing between {users[0]} and {other}")
        yield index, now, users


def _canonical(corners):
    """Sort complete face records, with only cyclic permutations allowed.

    Opaque byte keys retain every bit of each finite float32 except the
    sign of zero. Rotation uses all three keys to break ties at coincident
    corners. Repeated faces remain repeated in the sorted result.
    """
    corners[corners == 0] = 0
    width = corners.shape[-1] * corners.dtype.itemsize
    keys = corners.view(f"V{width}").reshape(-1, 3)
    first = np.lexsort((keys[:, [2, 0, 1]], keys[:, [1, 2, 0]], keys), axis=1)[:, 0]
    order = (first[:, None] + np.arange(3)) % 3
    rows = keys[np.arange(len(keys))[:, None], order].view(f"V{3 * width}").reshape(-1)
    rows.sort()
    return rows


def layout_digest(positions, texcoords):
    """Bind each UV to the exact glTF position at one oriented corner.

    Inputs use local, Y-up glTF coordinates, top-origin V and triangle order.
    Mesh and primitive order may vary. Cyclic permutations are allowed. This
    proves that an exported drawing fits the corresponding Blender faces.
    """
    points = np.asarray(positions, dtype="<f4")
    uv = np.asarray(texcoords, dtype="<f4")
    require(
        points.ndim == 3
        and len(points)
        and points.shape[1:] == (3, 3)
        and uv.shape == (len(points), 3, 2),
        "expected matching position and UV triangles",
    )
    require(np.isfinite(points).all() and np.isfinite(uv).all(), "non-finite corner")
    combined = np.empty((len(points), 3, 5), dtype="<f4")
    combined[:, :, :3] = points
    combined[:, :, 3:] = uv
    return hashlib.sha256(_canonical(combined)).hexdigest()


def _texture(pieces):
    """All material slots sharing this mesh must fit one Blender UV tile."""
    n = sum(len(uv) for uv, _ in pieces)
    t = sum(len(faces) for _, faces in pieces)
    coords = np.empty((n, 2), dtype=np.float64)
    indices = np.empty((t, 3), dtype=np.int64)
    first = row = 0
    for uv, faces in pieces:
        coords[first : first + len(uv)] = uv
        view = indices[row : row + len(faces)]
        view[:] = faces
        view += first
        first += len(uv)
        row += len(faces)
    coords[:, 1] = 1.0 - coords[:, 1]
    stats = verify(coords, indices)
    require(stats["triangles"] == t, "UV triangle count mismatch")
    return float(stats["coverage"]), float(stats["minimum_area"])


def _mesh(original, painted, a, b, left, right, ids):
    before, after = original.groups(left, False), painted.groups(right, True)
    require(before.keys() == after.keys(), "changed material names")
    texture, geometry = [], []
    triangles = old_vertices = new_vertices = 0
    for name, group in before.items():
        material = original.doc["materials"][group[0]["material"]]
        updated = painted.doc["materials"][after[name][0]["material"]]
        require(material == updated, f"changed material {name!r}")
        old, v1 = original.corners(a, group)
        new, v2 = painted.corners(b, after[name], texture)
        geometry.append(new[:, :, :3].copy())
        require(len(old) == len(new), f"changed triangle count on {name!r}")
        if not np.array_equal(old, new):
            require(
                np.array_equal(_canonical(old), _canonical(new)),
                f"changed positions, normals or winding on {name!r}",
            )
        triangles += len(old)
        old_vertices += v1
        new_vertices += v2
        del old, new
    coverage, minimum = _texture(texture)
    return dict(
        ids=ids,
        triangles=triangles,
        source_vertices=old_vertices,
        painted_vertices=new_vertices,
        layout_sha256=layout_digest(
            np.concatenate(geometry), np.concatenate([uv[faces] for uv, faces in texture])
        ),
        coverage=coverage,
        minimum_area=minimum,
    )


def compare(source, painted):
    """Check matching PCF GLB/JSON pairs and return a path-free JSON report.

    Triangle totals include instances. Vertex totals count the primitive
    attribute rows once per distinct mesh. Coverage is per mesh data-block.
    """
    try:
        original, result = _Export(source), _Export(painted)
        meshes = []
        with original.path.open("rb") as a, result.path.open("rb") as b:
            for left, right, ids in _metadata(original, result):
                try:
                    meshes.append(_mesh(original, result, a, b, left, right, ids))
                except (ValueError, TypeError, LookupError, ArithmeticError) as error:
                    raise AuditError(f"{ids[0]}: {error}") from error
        original.check_usage()
        result.check_usage()
        coverage = [m["coverage"] for m in meshes]
        return dict(
            source_sha256=digest(original.path),
            painted_sha256=digest(result.path),
            source_manifest_sha256=digest(original.side),
            painted_manifest_sha256=digest(result.side),
            nodes=len(original.rows),
            materials=len(original.doc["materials"]),
            distinct_meshes=len(meshes),
            mesh_objects=sum(len(m["ids"]) for m in meshes),
            triangles=sum(len(m["ids"]) * m["triangles"] for m in meshes),
            distinct_triangles=sum(m["triangles"] for m in meshes),
            source_vertices=sum(m["source_vertices"] for m in meshes),
            painted_vertices=sum(m["painted_vertices"] for m in meshes),
            coverage_min=min(coverage),
            coverage_mean=math.fsum(coverage) / len(coverage),
            coverage_max=max(coverage),
            minimum_area=min(m["minimum_area"] for m in meshes),
            meshes=meshes,
        )
    except (
        TypeError,
        AttributeError,
        LookupError,
        ArithmeticError,
        RecursionError,
        struct.error,
    ) as error:
        raise AuditError(f"invalid paint export: {error}") from error


def verify_native(record, report, blend=None):
    """Compare registered corner digests with the save-and-reopen Blender audit."""
    try:
        native = json.loads(Path(record).read_bytes())
        require(
            native["format"] == "pcf.paint"
            and native["schema_version"] == 1
            and native["passed"] is True
            and native["layer"] == "PCF Paint"
            and native["requested_ids"] == [],
            "expected a complete native UV0 report",
        )
        if blend is not None:
            require(native["blend_sha256"] == digest(blend), "different Blender project")
        for key, value in (
            ("glb_sha256", "painted_sha256"),
            ("manifest_sha256", "painted_manifest_sha256"),
            ("unique_triangles", "distinct_triangles"),
            ("triangles", "triangles"),
            ("mesh_objects", "mesh_objects"),
            ("distinct_meshes", "distinct_meshes"),
        ):
            require(native[key] == report[value], f"native UV0 mismatch in {key}")
        pairs = {
            tuple(sorted(row["ids"])): (row["layout_sha256"], row["triangles"])
            for row in native["meshes"]
        }
        require(
            len(pairs) == len(native["meshes"]) == report["distinct_meshes"], "native mesh count"
        )
        for row in report["meshes"]:
            ids = tuple(sorted(row["ids"]))
            require(
                pairs.get(ids) == (row["layout_sha256"], row["triangles"]),
                f"different UV0 corner mapping on {ids[0]}",
            )
    except (LookupError, TypeError, AttributeError, RecursionError) as exc:
        raise AuditError("invalid native UV0 report") from exc
    return {
        "record_sha256": digest(record),
        "blend_sha256": native["blend_sha256"] if blend is not None else None,
        "meshes": len(pairs),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, metavar="ORIGINAL.glb")
    parser.add_argument("painted", type=Path, metavar="PAINT.glb")
    parser.add_argument("--out", type=Path, metavar="NEW.json", help="write a fresh report file")
    parser.add_argument(
        "--native", type=Path, metavar="RECORD.json", help="compare native corner digests"
    )
    parser.add_argument(
        "--blend", type=Path, metavar="PAINT.blend", help="also check the native project"
    )
    args = parser.parse_args(argv)
    if args.blend and not args.native:
        parser.error("--blend requires --native")
    try:
        if args.out:
            require(args.out.suffix.lower() == ".json", "expected a .json report")
            require(not args.out.exists() and not args.out.is_symlink(), "report already exists")
        report = compare(args.source, args.painted)
        if args.native:
            report["native"] = verify_native(args.native, report, args.blend)
        text = json.dumps(report, indent=2, allow_nan=False)
        if args.out:
            with outputs() as create, create(args.out) as stream:
                stream.write((text + "\n").encode("utf-8"))
        else:
            print(text)
    except (ValueError, OSError) as error:
        print(f"Paint check failed: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
