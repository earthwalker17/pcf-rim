# SPDX-License-Identifier: GPL-3.0-or-later
"""Add an independent, non-repeating UV0 layout to each selected mesh datablock.

Run in background Blender on an installed PCF file. A mesh and its linked
instances share one layout. Split shared data first if the instances need
different artwork. Other mesh datablocks may occupy the same UV square.
"""

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "blender"), str(ROOT / "src")]
import component_cli as component  # noqa: E402
from pcf_blend import exchange  # noqa: E402
from pcf_blend.assembly import flatten  # noqa: E402

from pcf.glb import read_glb  # noqa: E402
from pcf.paint_check import layout_digest  # noqa: E402
from pcf.unwrap import unwrap  # noqa: E402
from pcf.uv_audit import verify  # noqa: E402

LAYER = "PCF Paint"


def _new(path, suffix):
    path = Path(path).absolute()
    if path.suffix.lower() != suffix or path.exists() or path.is_symlink():
        raise ValueError(f"Choose a new {suffix} file: {path}")
    return path.resolve()


def _properties(block):
    """Keep plain values only. Blender invalidates RNA references on file open."""
    result = {}
    for name, value in block.items():
        if name.startswith("pcf_"):
            if hasattr(value, "to_list"):
                value = value.to_list()
            if hasattr(value, "to_dict"):
                value = value.to_dict()
            result[name] = value
    return json.dumps(result, sort_keys=True, allow_nan=False)


def _inventory(parts):
    component._hierarchy(parts)
    component._check(parts, parts)
    installed = exchange.installed_transforms(parts)
    groups, objects = {}, {}
    for uid, obj in sorted(parts.items()):
        world = flatten(obj.matrix_world)
        if not component._matches(world, flatten(installed[uid])):
            raise ValueError(f"Restore the installed position of {uid}")
        if obj.type == "MESH":
            groups.setdefault(obj.data, []).append(uid)
        objects[uid] = (
            obj.name,
            obj.type,
            obj.data.name if obj.type == "MESH" else None,
            obj.hide_select,
            _properties(obj),
            flatten(obj.matrix_local),
            world,
        )
    if not groups:
        raise ValueError("Expected PCF mesh objects")
    # Groups are ordered by the first ID, independent of Blender's object order.
    return _properties(bpy.context.scene), objects, [tuple(ids) for ids in groups.values()]


def _read(items, key, width=1, dtype=np.int32):
    data = np.empty(len(items) * width, dtype=dtype)
    items.foreach_get(key, data)
    return data.reshape(-1, width) if width > 1 else data


def _geometry(mesh):
    """Include native topology, triangulation, normals and face assignments."""
    mesh.calc_loop_triangles()
    digest = hashlib.sha256(component._geometry(mesh))
    digest.update(_read(mesh.loops, "edge_index"))
    digest.update(_read(mesh.loop_triangles, "loops", 3))
    digest.update(_read(mesh.loop_triangles, "polygon_index"))
    digest.update(_read(mesh.edges, "use_edge_sharp", dtype=np.bool_))
    digest.update(_read(mesh.polygons, "use_smooth", dtype=np.bool_))
    digest.update(_read(mesh.corner_normals, "vector", 3, np.float32))
    for mat in mesh.materials:
        digest.update(mat.name.encode("utf-8") + b"\0")
        digest.update(np.asarray([*mat.diffuse_color, mat.metallic, mat.roughness], dtype="<f4"))
    return digest.hexdigest()


def _uv_digest(uv):
    return hashlib.sha256(np.ascontiguousarray(uv, dtype="<f4")).hexdigest()


def _other_layers(mesh):
    return [
        (
            layer.name,
            layer.active,
            layer.active_render,
            _uv_digest(_read(layer.uv, "vector", 2, np.float32)),
        )
        for layer in mesh.uv_layers
    ]


def _paint(mesh, ids, geometry):
    """Write only face-corner data, without operator context or a mode change."""
    triangles = _read(mesh.loop_triangles, "loops", 3)
    result = unwrap(
        _read(mesh.vertices, "co", 3, np.float32).astype(np.float64),
        _read(mesh.loops, "vertex_index"),
        triangles,
        _read(mesh.loop_triangles, "polygon_index"),
    )
    uv = np.ascontiguousarray(result.uv, dtype=np.float32)
    if uv.shape != (len(mesh.loops), 2) or not np.isfinite(uv).all():
        raise ValueError("Invalid face-corner coordinates")
    if result.chart.shape != (len(triangles),) or result.chart.dtype.kind not in "iu":
        raise ValueError("Expected one island ID per triangle")
    layer = mesh.uv_layers.new(name=LAYER, do_init=False)
    if layer is None or layer.name != LAYER:
        raise ValueError("Could not create UV0")
    layer.uv.foreach_set("vector", uv.ravel())
    mesh.uv_layers.active_index = 0
    layer.active_render = True
    mesh.update()
    return {
        "ids": list(ids),
        "vertices": len(mesh.vertices),
        "loops": len(mesh.loops),
        "triangles": len(triangles),
        "geometry_sha256": geometry,
        "uv_sha256": _uv_digest(uv),
        "metrics": result.metrics,
    }


def _progress(action, index, total):
    if index % 100 == 0 or index == total:
        print("PCF_PAINT", action, index, "/", total, flush=True)


def _prepare(source, staged, requested):
    parts = component._open(source, layout=True)
    before = _inventory(parts)
    for uid in requested:
        if uid not in parts or parts[uid].type != "MESH":
            raise ValueError(f"Expected a PCF mesh ID: {uid}")
    groups = before[2]
    selected = {ids for ids in groups if not requested or requested.intersection(ids)}
    targets = {parts[ids[0]].data for ids in selected}
    for obj in bpy.data.objects:
        if obj.type == "MESH" and obj.data in targets and parts.get(obj.get("pcf_id")) != obj:
            raise ValueError(f"Mesh also used outside the indexed assembly: {obj.data.name}")
    for mesh in targets:
        if mesh.uv_layers or LAYER in mesh.attributes:
            raise ValueError(
                f"Expected a mesh without existing UV layers or {LAYER!r}: {mesh.name}"
            )

    shapes, untouched, rows = {}, {}, {}
    for ids in groups:
        mesh = parts[ids[0]].data
        shapes[ids] = _geometry(mesh)
        if ids in selected:
            try:
                rows[ids] = _paint(mesh, ids, shapes[ids])
            except ValueError as exc:
                raise ValueError(f"{ids[0]}: {exc}") from exc
            _progress("unwrap", len(rows), len(selected))
        else:
            untouched[ids] = _other_layers(mesh)
    component._save(staged)
    return before, shapes, untouched, rows


def _audit(mesh, row):
    if len(mesh.uv_layers) != 1:
        raise ValueError("Expected exactly one UV map")
    layer = mesh.uv_layers[0]
    if layer.name != LAYER or not layer.active or not layer.active_render:
        raise ValueError("Missing active paint UV0")
    uv = _read(layer.uv, "vector", 2, np.float32)
    if len(uv) != len(mesh.loops) or _uv_digest(uv) != row["uv_sha256"]:
        raise ValueError("UV coordinates changed on reopening")
    triangles = _read(mesh.loop_triangles, "loops", 3)
    row["audit"] = verify(uv, triangles)
    positions = _read(mesh.vertices, "co", 3, np.float32)[:, [0, 2, 1]]
    positions[:, 2] *= -1
    uv[:, 1] = 1.0 - uv[:, 1]
    indices = _read(mesh.loops, "vertex_index")
    row["layout_sha256"] = layout_digest(positions[indices[triangles]], uv[triangles])
    if row["audit"]["triangles"] != row["triangles"]:
        raise ValueError("UV audit triangle count differs")


def _reopen(staged, before, shapes, untouched, rows):
    parts = component._open(staged, layout=True)
    if _inventory(parts) != before:
        raise ValueError("Assembly IDs, mounting frames, records or mesh sharing changed")
    count = 0
    for ids in before[2]:
        mesh = parts[ids[0]].data
        if _geometry(mesh) != shapes[ids]:
            raise ValueError(f"{ids[0]}: geometry, normals or materials changed")
        if ids in rows:
            try:
                _audit(mesh, rows[ids])
            except ValueError as exc:
                raise ValueError(f"{ids[0]}: {exc}") from exc
            count += 1
            _progress("readback", count, len(rows))
        elif _other_layers(mesh) != untouched[ids]:
            raise ValueError(f"{ids[0]}: an unselected UV layer changed")
    return parts


def _export(parts, path):
    # Extracted components deliberately lock empty anchors against selection.
    # Unlock those anchors in memory only, after the native file has been saved.
    locked = [
        obj
        for obj in parts.values()
        if obj.type == "EMPTY" and obj.get(component.ANCHOR) and obj.hide_select
    ]
    try:
        for obj in locked:
            obj.hide_select = False
        exchange.export(path, parts=parts)
    finally:
        for obj in locked:
            obj.hide_select = True
    meshes = read_glb(path)["meshes"]
    if not meshes or any(
        "TEXCOORD_0" not in primitive["attributes"]
        for mesh in meshes
        for primitive in mesh["primitives"]
    ):
        raise ValueError("Exported geometry lacks TEXCOORD_0")


def _publish(files):
    """Never replace existing files, including the generated JSON sidecar."""
    created = []
    try:
        for staged, dest in files:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with staged.open("rb") as src, dest.open("xb") as out:
                created.append(dest)
                shutil.copyfileobj(src, out, 256 * 1024)
    except BaseException:
        for dest in reversed(created):
            dest.unlink(missing_ok=True)
        raise


def paint(source, output, *, ids=None, export=None, report=None):
    """Write a new installed file. A selection may include several users of one mesh."""
    if not bpy.app.background:
        raise RuntimeError("Use a fresh background Blender process")
    source = component._path(source)
    output = _new(output, ".blend")
    selected = [ids] if isinstance(ids, str) else list(ids) if ids is not None else []
    if ids is not None and (not selected or len(selected) != len(set(selected))):
        raise ValueError("Choose one or more distinct mesh IDs")
    if export is not None:
        if selected:
            raise ValueError("Use --export only with a complete layout, without --id")
        export = _new(export, ".glb")
        sidecar = _new(export.with_suffix(".json"), ".json")
    if report is not None:
        report = _new(report, ".json")
        if export is not None and report == sidecar:
            raise ValueError("Choose a report path distinct from the GLB sidecar")
    digest = component._digest(source)
    with TemporaryDirectory(prefix="pcf-paint-") as tmp:
        folder = Path(tmp)
        staged = folder / "paint.blend"
        before, shapes, untouched, rows = _prepare(source, staged, set(selected))
        parts = _reopen(staged, before, shapes, untouched, rows)
        data = list(rows.values())
        summary = {
            "format": "pcf.paint",
            "schema_version": 1,
            "passed": True,
            "layer": LAYER,
            "source_sha256": digest,
            "blend_sha256": component._digest(staged),
            "glb_sha256": None,
            "manifest_sha256": None,
            "requested_ids": sorted(selected),
            "distinct_meshes": len(data),
            "mesh_objects": sum(len(r["ids"]) for r in data),
            "triangles": sum(len(r["ids"]) * r["triangles"] for r in data),
            "unique_triangles": sum(r["triangles"] for r in data),
            "charts": sum(r["metrics"]["charts"] for r in data),
            "fallback_faces": sum(r["metrics"]["fallback_faces"] for r in data),
            "meshes": data,
        }
        files = [(staged, output)]
        if export is not None:
            glb, manifest = folder / "paint.glb", folder / "paint.json"
            _export(parts, glb)
            summary["glb_sha256"] = component._digest(glb)
            summary["manifest_sha256"] = component._digest(manifest)
            files.extend(((glb, export), (manifest, sidecar)))
        if report is not None:
            record = folder / "report.json"
            record.write_text(
                json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf8"
            )
            files.append((record, report))
        if component._digest(source) != digest:
            raise ValueError("Source file changed during processing")
        _publish(files)
    return summary


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, help="New .blend copy of the full input scene")
    parser.add_argument("--export", type=Path, help="New GLB and adjacent JSON for a complete run")
    parser.add_argument("--report", type=Path, help="New JSON report, separate from the sidecar")
    parser.add_argument(
        "--id",
        dest="ids",
        nargs="+",
        action="extend",
        metavar="ID",
        help="Map only these meshes and every linked instance. Excludes --export.",
    )
    args = parser.parse_args(argv)
    result = paint(args.source, args.output, ids=args.ids, export=args.export, report=args.report)
    print("PCF_PAINT_OK", json.dumps({k: v for k, v in result.items() if k != "meshes"}))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
