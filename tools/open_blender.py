# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a local assembly with the PCF sidebar without adding script text to it."""

import argparse
import subprocess
from pathlib import Path

from run_blender import executable

PANEL = Path(__file__).resolve().parents[1] / "blender" / "pcf_panel.py"
# Keep the probe fixed. Paths are ordinary process arguments.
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


def command(project, *, check=False):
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
    return args


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--check", action="store_true", help="Verify in a background process")
    args = parser.parse_args()
    subprocess.run(command(args.project, check=args.check), check=True)


if __name__ == "__main__":
    main()
