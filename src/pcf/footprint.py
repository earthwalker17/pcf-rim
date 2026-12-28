# SPDX-License-Identifier: MIT
"""Project a static assembly's triangle surface centre onto its floor contacts."""

import argparse
import json
import math
import struct
import sys
from pathlib import Path

from .audit import _compare, _label, _vector, audit
from .glb import AuditError, read_glb, read_manifest
from .kit_io import binary_start, digest, outputs, require, write_json
from .mesh_io import _objects, _read
from .planar import triangle_union
from .support import _nonnegative, _turn, convex_hull, signed_margin

_VEC = struct.Struct("<3f")
_TOL = 0.0001


def _primitive(stream, start, doc, prim, world):
    require(
        prim.get("mode", 4) == 4 and not prim.get("extensions"),
        "expected uncompressed triangles",
    )
    index = prim["attributes"]["POSITION"]
    data = _read(stream, start, doc, index, "POSITION")
    # Check binary positions, including unused rows. Accessor extrema in
    # Blender exports can be shorter decimal strings than the stored floats.
    points = list(_VEC.iter_unpack(data))
    for op in (min, max):
        bound = tuple(op(p[k] for p in points) for k in range(3))
        name = op.__name__
        declared = _vector(doc["accessors"][index][name], 3, name)
        require(bound == _VEC.unpack(_VEC.pack(*declared)), f"POSITION {name} differs from data")
    indices = (
        _read(stream, start, doc, prim["indices"], "indices")
        if "indices" in prim
        else range(len(points))
    )
    require(len(indices) % 3 == 0 and max(indices) < len(points), "invalid triangle indices")
    a, b, c, _, d, e, f, _, g, h, i, _, tx, ty, tz, _ = world
    # All three vertices must be in world space before computing area.
    # Multiplying local areas by a single scale fails under anisotropic scale.
    xyz = [
        (a * x + d * y + g * z + tx, b * x + e * y + h * z + ty, c * x + f * y + i * z + tz)
        for x, y, z in points
    ]
    require(all(math.isfinite(x) for p in xyz for x in p), "world coordinate overflow")
    cursor = iter(indices)
    for first, second, last in zip(cursor, cursor, cursor, strict=True):
        yield xyz[first], xyz[second], xyz[last]


def _surface(triangles, tol):
    # Keep terms only for one placed mesh. Use compensated sums on each
    # coordinate to make the result insensitive to primitive and face order.
    areas, sx, sy, sz = [], [], [], []
    lowest = math.inf
    flat = []
    degenerate = 0
    for (x, y, z), (bx, by, bz), (cx, cy, cz) in triangles:
        lowest = min(lowest, y, by, cy)
        ux, uy, uz = bx - x, by - y, bz - z
        vx, vy, vz = cx - x, cy - y, cz - z
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        weight = math.hypot(nx, ny, nz) * 0.5
        if weight == 0:
            degenerate += 1
            continue
        areas.append(weight)
        sx.append(weight * (x + bx + cx) / 3)
        sy.append(weight * (y + by + cy) / 3)
        sz.append(weight * (z + bz + cz) / 3)
        if ny and max(abs(y), abs(by), abs(cy)) <= tol:
            flat.append([[x, z], [bx, bz], [cx, cz]])
    total = math.fsum(areas)
    require(total > 0 and math.isfinite(total), "no finite triangle area")
    center = [math.fsum(terms) / total for terms in (sx, sy, sz)]
    require(all(map(math.isfinite, center)), "surface centre overflow")
    return dict(
        triangles=len(areas) + degenerate,
        zero_area=degenerate,
        area_m2=total,
        center_xyz=center,
        lowest_y_m=lowest,
    ), flat


def combine(rows):
    """Combine any non-empty subset of the report's surface records."""
    parts = list(rows)
    require(parts, "choose at least one surface")
    weights = [_nonnegative(row["area_m2"], "area_m2") for row in parts]
    centers = [_vector(row["center_xyz"], 3, "center_xyz") for row in parts]
    total = math.fsum(weights)
    require(total > 0 and math.isfinite(total), "expected positive surface area")
    center = [
        math.fsum(a * p for a, p in zip(weights, coords, strict=True)) / total
        for coords in zip(*centers)
    ]
    require(all(map(math.isfinite, center)), "surface centre overflow")
    return {"area_m2": total, "center_xyz": center}


def _inspect(glb, side, tolerance):
    glb_hash, side_hash = digest(glb), digest(side)
    doc, manifest = read_glb(glb), read_manifest(side)
    audit(doc, manifest)
    entries = _objects(doc)
    start = binary_start(glb)
    items = {r["id"]: r for r in manifest["parts"]}
    claimed = {key for key, row in items.items() if row.get("role") == "sole"}
    records, patches = {}, {}
    below = []
    with glb.open("rb") as stream:
        for entry in entries:
            uid, world = entry["id"], entry["world"]
            row = items[uid]
            if "installed_world" in row:
                _compare(world, row["installed_world"], uid + ".installed_world")
            mesh = doc["meshes"][entry["key"]]
            require(not mesh.get("extensions") and "weights" not in mesh, "unsupported mesh data")
            pieces = (
                tri
                for prim in mesh["primitives"]
                for tri in _primitive(stream, start, doc, prim, world)
            )
            try:
                measure, flat = _surface(pieces, tolerance)
            except ValueError as exc:
                raise AuditError(f"{uid}: {exc}") from exc
            if measure["lowest_y_m"] < -tolerance:
                below.append(uid)
            records[uid] = measure
            if flat:
                area = math.fsum(abs(_turn(*tri)) * 0.5 for tri in flat)
                require(math.isfinite(area) and area > 0, f"{uid}: invalid projected area")
                group = _label(row.get("support_group", uid), uid + ".support_group")
                patches[uid] = {"support_group": group, "area_m2": area, "faces_xz": flat}
    summary = combine(records.values())
    x, _, z = summary["center_xyz"]
    points = {tuple(p) for part in patches.values() for face in part["faces_xz"] for p in face}
    hull = convex_hull(points)
    plane = math.fsum(_turn(hull[0], hull[i - 1], hull[i]) * 0.5 for i in range(2, len(hull)))
    extent = math.fsum(row["area_m2"] for row in patches.values())
    coverage = triangle_union(
        (key, face) for key, patch in patches.items() for face in patch["faces_xz"]
    )
    require(
        math.isclose(
            extent,
            coverage["union_area_m2"] + coverage["repeated_area_m2"],
            rel_tol=1e-11,
            abs_tol=1e-14,
        ),
        "Projected area disagrees with triangle coverage",
    )
    margin = signed_margin(hull, (x, z))
    require(
        math.isfinite(plane)
        and math.isfinite(extent)
        and (margin is None or math.isfinite(margin)),
        "floor measurement overflow",
    )
    missed = sorted(claimed - patches.keys())
    extra = sorted(patches.keys() - claimed) if claimed else []
    issues = []
    if below:
        issues.append("Geometry extends below the floor")
    if coverage["overlapping_parts"]:
        issues.append("Floor faces from different parts overlap")
    if missed:
        issues.append("A marked sole has no level surface")
    if extra:
        issues.append("A part outside the marked soles has a level surface")
    if not plane or margin is None:
        issues.append("No support polygon")
    elif margin <= 0:
        issues.append("Surface projection is on or outside the boundary")
    require(glb_hash == digest(glb) and side_hash == digest(side), "input changed during readback")
    return dict(
        format="pcf.footprint",
        schema_version=1,
        basis="glTF",
        units="m",
        glb_sha256=glb_hash,
        manifest_sha256=side_hash,
        tolerance_m=tolerance,
        ground_y=0,
        projection_xz=[x, z],
        hull_xz=[list(p) for p in hull],
        hull_area_m2=plane,
        margin_m=margin,
        mesh_objects=len(records),
        triangles=sum(r["triangles"] for r in records.values()),
        zero_area=sum(r["zero_area"] for r in records.values()),
        parts=records,
        patches=patches,
        level_vertices=len(points),
        projected_area_m2=extent,
        below=below,
        missing_soles=missed,
        extra_patches=extra,
        issues=issues,
        assumptions=[
            "World triangle area weights the centre. This includes hidden and coincident surfaces.",
            "All three vertex heights must be within tolerance. Point and line contacts are excluded.",
            "Projected areas include repeats. Union area counts each location once. The hull spans gaps.",
            "Static visual estimate only. No measured mass, forces or dynamic stability.",
        ],
        **summary,
        **coverage,
    )


def analyze(glb, manifest=None, *, tolerance=_TOL):
    """Measure installed geometry from an untextured PCF pair, one mesh at a time."""
    path = Path(glb)
    side = Path(manifest) if manifest is not None else path.with_suffix(".json")
    try:
        return _inspect(path, side, _nonnegative(tolerance, "tolerance"))
    except (
        TypeError,
        AttributeError,
        LookupError,
        ArithmeticError,
        RecursionError,
        struct.error,
    ) as exc:
        raise AuditError(f"invalid floor geometry: {exc}") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb", type=Path)
    parser.add_argument("--manifest", type=Path, help="Defaults to the adjacent .json")
    parser.add_argument(
        "--out", type=Path, help="Write the full measured geometry to a new JSON file"
    )
    parser.add_argument("--tolerance", type=float, default=_TOL, help="Floor height tolerance in m")
    args = parser.parse_args(argv)
    try:
        if args.out:
            require(args.out.suffix.lower() == ".json", "expected a .json output name")
            if args.out.exists() or args.out.is_symlink():
                raise FileExistsError(f"Choose a new output: {args.out}")
        result = analyze(args.glb, args.manifest, tolerance=args.tolerance)
        if args.out:
            args.out.parent.mkdir(exist_ok=True, parents=True)
            with outputs() as create:
                write_json(create, args.out, result)
        short = {k: v for k, v in result.items() if k not in ("parts", "hull_xz", "patches")}
        short["patches"] = len(result["patches"])
        print(json.dumps(short, indent=2, allow_nan=False))
        return int(bool(result["issues"]))
    except (OSError, ValueError) as error:
        print(f"Footprint check failed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
