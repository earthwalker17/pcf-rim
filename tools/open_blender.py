# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a local assembly with the PCF sidebar without adding script text to it."""

import argparse
import re
import subprocess
from pathlib import Path

if __package__:
    from .run_blender import executable
else:
    from run_blender import executable

PANEL = Path(__file__).resolve().parents[1] / "blender" / "pcf_panel.py"
# Match pcf_blend.assembly.ID_RE without importing Blender into the host.
PART_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}")

# Keep probes fixed. Paths, IDs and camera names travel as separate arguments.
CHECK = """
import bpy
if not getattr(bpy.types, 'PCF_PT_assembly', None) or not hasattr(bpy.ops.pcf, 'restore'):
    raise RuntimeError("PCF panel or assembly helpers unavailable")
if not hasattr(bpy.types.WindowManager, 'pcf_find_id'):
    raise RuntimeError("Missing exact ID lookup")
if any(t.filepath or t.use_module for t in bpy.data.texts):
    raise RuntimeError("Save the assembly without external or executable text blocks")
print("PCF_OPEN_OK", len(bpy.context.scene.objects), "scene objects")
"""

SELECT = """
import bpy
import sys
from contextlib import nullcontext

def viewport(context):
    if bpy.app.background or not context.window:
        return {}
    for area in context.window.screen.areas:
        if area.type != "VIEW_3D":
            continue
        view = area.spaces.active.region_3d
        if not view or view.view_perspective == "CAMERA":
            continue
        for region in area.regions:
            if region.type == "WINDOW":
                return {"area": area, "region": region}
    return {}

if len(sys.argv) < 3 or sys.argv[-2] != "--":
    raise RuntimeError("Expected a PCF ID after --")
uid = sys.argv[-1]
context = bpy.context
context.window_manager.pcf_find_id = uid
target = viewport(context)
with context.temp_override(**target) if target else nullcontext():
    status = bpy.ops.pcf.find(part_id=uid, reveal=False, frame=bool(target))
layer = context.view_layer
active = layer.objects.active
if (status != {"FINISHED"} or active is None or active.get("pcf_id") != uid
        or not active.select_get(view_layer=layer) or context.window_manager.pcf_find_id != uid):
    raise RuntimeError("Could not select the requested PCF ID: " + uid)
if bpy.app.background:
    print("PCF_SELECT_OK", uid)
"""


CAMERA = """
import bpy
import sys

if len(sys.argv) < 3 or sys.argv[-2] != "--":
    raise RuntimeError("Expected a camera object name after --")
name = sys.argv[-1]
context = bpy.context
scene = context.scene
layer = context.view_layer
matches = [obj for obj in scene.objects if obj.name == name]
if not matches:
    raise RuntimeError("No object with this exact name in the current scene: " + name)
if len(matches) != 1:
    raise RuntimeError("Ambiguous object name in the current scene: " + name)
camera = matches[0]
if camera.type != "CAMERA":
    raise RuntimeError("The named object is not a camera: " + name)
if camera.data is None or any(getattr(block, "is_missing", False) for block in (camera, camera.data)):
    raise RuntimeError("Missing camera data: " + name)
if not scene.is_editable or layer.objects.get(name) != camera or camera.hide_viewport:
    raise RuntimeError("Camera unavailable in the active scene or view layer: " + name)

space = None
if not bpy.app.background and context.window:
    for area in context.window.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            break
if space is not None:
    if not space.region_3d or not camera.visible_get(view_layer=layer, viewport=space):
        raise RuntimeError("Camera unavailable in the first 3D Viewport: " + name)
elif not camera.visible_get(view_layer=layer):
    raise RuntimeError("Camera hidden in the active view layer: " + name)

scene.camera = camera
if space is not None:
    # A viewport using Local Camera can point elsewhere even after a scene change.
    if space.camera != camera:
        space.camera = camera
    space.region_3d.view_perspective = "CAMERA"
    if space.camera != camera or space.region_3d.view_perspective != "CAMERA":
        raise RuntimeError("Could not enter Camera View for: " + name)
if scene.camera != camera:
    raise RuntimeError("Could not activate the requested scene camera: " + name)
print("PCF_CAMERA_OK", camera.name, flush=True)
"""


def command(project, *, check=False, select=None, camera=None):
    if select is not None and camera is not None:
        raise ValueError("Choose either --select or --camera")
    if select is not None and (not isinstance(select, str) or not PART_ID.fullmatch(select)):
        raise ValueError(
            "Start the PCF ID with an ASCII letter or digit. "
            "Use up to 60 ASCII letters, digits, dots, hyphens or underscores."
        )
    if camera is not None and (
        not isinstance(camera, str) or not camera.strip() or not camera.isprintable()
    ):
        raise ValueError("Use a nonblank, printable camera object name")
    project = Path(project).resolve(strict=True)
    if not project.is_file() or project.suffix.lower() != ".blend":
        raise ValueError("Choose a .blend file")
    if not PANEL.is_file():
        raise FileNotFoundError(PANEL)
    args = [executable()]
    if check:
        args.extend(["--background", "--factory-startup", "-t", "1"])
    args.extend(
        ["--disable-autoexec", str(project), "--python-exit-code", "1", "--python", str(PANEL)]
    )
    if check:
        args.extend(["--python-expr", CHECK])
    if select is not None:
        args.extend(["--python-expr", SELECT, "--", select])
    elif camera is not None:
        args.extend(["--python-expr", CAMERA, "--", camera])
    return args


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--select", metavar="PCF_ID", help="Select an exact, case-sensitive PCF ID")
    target.add_argument(
        "--camera", metavar="OBJECT_NAME", help="Activate an exact, case-sensitive camera object"
    )
    parser.add_argument("--check", action="store_true", help="Verify in a background process")
    args = parser.parse_args(argv)
    try:
        launch = command(args.project, check=args.check, select=args.select, camera=args.camera)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    try:
        subprocess.run(launch, check=True)
    except OSError as error:
        parser.exit(1, f"Could not start Blender at {launch[0]!r}: {error}\n")
    except subprocess.CalledProcessError as error:
        # Blender already reported the cause. Keep embedded probes out of diagnostics.
        parser.exit(1, f"Blender exited with code {error.returncode}.\n")


if __name__ == "__main__":
    main()
