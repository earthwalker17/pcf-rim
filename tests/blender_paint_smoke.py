# SPDX-License-Identifier: GPL-3.0-or-later
"""Run with python tools/run_blender.py --threads 1 tests/blender_paint_smoke.py."""

import hashlib
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "blender"), str(ROOT / "examples"), str(ROOT / "src")]

import component_cli as component  # noqa: E402
import paint_cli as cli  # noqa: E402
from access_cover import build  # noqa: E402
from pcf_blend import clean_scene  # noqa: E402
from pcf_blend.assembly import flatten  # noqa: E402

from pcf.audit import audit  # noqa: E402
from pcf.glb import read_glb  # noqa: E402
from pcf.uv_audit import verify  # noqa: E402

SCREWS = [f"lid.screw.{n:02}" for n in range(1, 9)]


def snapshot(parts):
    """Store plain installation, shape and link identities across file opens."""
    state = {}
    for uid, obj in parts.items():
        mesh = obj.data if obj.type == "MESH" else None
        state[uid] = (
            obj["pcf_parent"],
            tuple(obj["pcf_mount"]),
            tuple(flatten(obj.matrix_world)),
            obj.name,
            obj.hide_select,
            mesh.name if mesh else None,
            component._materials(mesh) if mesh else None,
            component._geometry(mesh) if mesh else None,
        )
    return state


def check_export(glb, report):
    manifest = glb.with_suffix(".json")
    assert report["glb_sha256"] == component._digest(glb)
    assert report["manifest_sha256"] == component._digest(manifest)
    doc = read_glb(glb)
    audit(doc, json.loads(manifest.read_bytes()))
    assert len(doc["meshes"]) == report["distinct_meshes"]
    for mesh in doc["meshes"]:
        for prim in mesh["primitives"]:
            attributes = prim["attributes"]
            assert "TEXCOORD_1" not in attributes
            accessor = doc["accessors"][attributes["TEXCOORD_0"]]
            assert accessor["type"] == "VEC2"
            assert accessor["count"] == doc["accessors"][attributes["POSITION"]]["count"]


def readback(output, before, report):
    assert report["blend_sha256"] == component._digest(output)
    parts = component._open(output, layout=True)
    assert snapshot(parts) == before
    groups = {}
    for uid, obj in sorted(parts.items()):
        if obj.type == "MESH":
            groups.setdefault(obj.data, []).append(uid)
    assert [row["ids"] for row in report["meshes"]] == list(groups.values())
    total = unique = 0
    for mesh, row in zip(groups, report["meshes"]):
        assert len(mesh.uv_layers) == 1 and mesh.uv_layers.active_index == 0
        layer = mesh.uv_layers.active
        assert layer.name == "PCF Paint" and layer.active_render
        uv = np.asarray([tuple(item.vector) for item in layer.uv], dtype="<f4")
        assert uv.shape == (len(mesh.loops), 2)
        assert hashlib.sha256(uv).hexdigest() == row["uv_sha256"]
        mesh.calc_loop_triangles()
        triangles = np.asarray([tuple(item.loops) for item in mesh.loop_triangles])
        assert row["audit"] == verify(uv, triangles)
        assert row["triangles"] == len(triangles)
        assert row["metrics"]["charts"] > 0
        total += len(triangles) * len(row["ids"])
        unique += len(triangles)
    assert report["triangles"] == total and report["unique_triangles"] == unique
    for metric in ("charts", "fallback_faces"):
        assert report[metric] == sum(row["metrics"][metric] for row in report["meshes"])
    return parts


def rejected(reason, source, output, **options):
    try:
        cli.paint(source, output, **options)
    except ValueError as error:
        assert reason in str(error), error
    else:
        raise AssertionError(f"Expected rejection containing {reason!r}")


def failures(folder, source, painted):
    refused, glb = folder / "refused.blend", folder / "refused.glb"
    sidecar, report = glb.with_suffix(".json"), folder / "refused-report.json"
    rejected("new .blend", source, source)
    rejected("distinct from", source, refused, export=glb, report=sidecar)
    rejected("without --id", source, refused, ids=SCREWS, export=glb)
    rejected("distinct", source, refused, ids=[SCREWS[0], SCREWS[0]])
    rejected("mesh ID", source, refused, ids=["lid"])
    rejected("mesh ID", source, refused, ids=["missing"])
    rejected("existing UV", painted, refused)
    moved = folder / "moved.blend"
    parts = component._open(source)
    parts["lid"].location.y -= 0.05
    bpy.context.view_layer.update()
    component._save(moved)
    rejected("Restore the installed transform", moved, refused)
    with patch.object(cli, "verify", side_effect=ValueError("readback failure")):
        rejected("readback failure", source, refused, report=report, export=glb)
    assert not any(path.exists() for path in (refused, glb, sidecar, report))
    sidecar.write_bytes(b"keep")
    rejected("new .json", source, refused, export=glb)
    assert sidecar.read_bytes() == b"keep" and not glb.exists() and not refused.exists()


def check(folder):
    source, painted = folder / "cover.blend", folder / "painted.blend"
    glb, record = folder / "cover.glb", folder / "report.json"
    clean_scene()
    parts = build()
    parts["port"].rotation_euler = (0.035, -0.12, 0.21)
    bpy.context.view_layer.update()
    parts["port"]["pcf_mount"] = flatten(parts["port"].matrix_basis)
    component._save(source)
    digest = component._digest(source)
    before = snapshot(component._open(source))
    plain = folder / "source.glb"
    cli.exchange.export(plain, parts=component._open(source))
    cli.main([str(source), str(painted), "--export", str(glb), "--report", str(record)])
    report = json.loads(record.read_bytes())
    assert report["format"] == "pcf.paint" and report["schema_version"] == 1
    assert report["passed"] and report["layer"] == "PCF Paint"
    assert report["source_sha256"] == digest and not report["requested_ids"]
    assert report["distinct_meshes"] == 4 and report["mesh_objects"] == 11
    assert folder.name not in str(report)
    check_export(glb, report)
    from pcf.paint_check import compare

    mapped_check = compare(plain, glb)

    def layouts(record):
        return {tuple(sorted(row["ids"])): row["layout_sha256"] for row in record["meshes"]}

    assert layouts(mapped_check) == layouts(report)
    readback(painted, before, report)

    partial, second = folder / "partial.blend", folder / "second.blend"
    result = cli.paint(source, partial, ids=[SCREWS[1]])
    assert result["requested_ids"] == [SCREWS[1]] and result["meshes"][0]["ids"] == SCREWS
    assert result["distinct_meshes"] == 1 and result["mesh_objects"] == 8
    assert result["triangles"] == result["unique_triangles"] * 8
    assert result["glb_sha256"] is None and result["manifest_sha256"] is None
    parts = component._open(partial)
    assert snapshot(parts) == before
    for uid, obj in parts.items():
        if obj.type == "MESH":
            assert len(obj.data.uv_layers) == int(uid in SCREWS)
    cli.paint(partial, second, ids=["lid.panel", "port.frame"])
    parts = component._open(second)
    assert snapshot(parts) == before and not parts["port.seal"].data.uv_layers
    assert parts["lid.panel"].data.uv_layers and parts["port.frame"].data.uv_layers
    uv = parts[SCREWS[0]].data.uv_layers.active.uv
    values = np.asarray([tuple(item.vector) for item in uv], dtype="<f4")
    assert hashlib.sha256(values).hexdigest() == result["meshes"][0]["uv_sha256"]

    # An extracted component retains its original, non-selectable mounting anchor.
    unit, mapped, model = folder / "unit.blend", folder / "mapped.blend", folder / "unit.glb"
    component.extract(source, [("lid", unit)])
    initial = snapshot(component._open(unit, layout=True))
    result = cli.paint(unit, mapped, export=model)
    assert result["distinct_meshes"] == 2 and result["mesh_objects"] == 9
    check_export(model, result)
    parts = readback(mapped, initial, result)
    assert parts["port"].hide_select and parts["port"][component.ANCHOR]
    assert bpy.context.scene[component.ROOT] == "lid"
    assert bpy.context.scene[component.SOURCE] == digest

    failures(folder, source, painted)
    assert component._digest(source) == digest
    assert component._digest(painted) == report["blend_sha256"]
    assert all(
        not mesh.uv_layers
        for mesh in {o.data for o in component._open(source).values() if o.type == "MESH"}
    )
    clean_scene()


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Run the paint test in a fresh background process")
    with TemporaryDirectory() as tmp:
        check(Path(tmp))
    print("PCF_PAINT_SMOKE_OK: installed geometry, linked layouts, readback and UV0 export")
