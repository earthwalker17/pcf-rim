# SPDX-License-Identifier: GPL-3.0-or-later
"""Photograph the public inspection cover in an exploded studio layout.

From the checkout, with Blender 4.5 LTS available to the launcher

    python tools/run_blender.py examples/presentation.py --output build/cover.png
    python tools/run_blender.py examples/presentation.py --output build/cover.exr --samples 64
    python tools/develop.py --ev -0.65 build/cover.exr

The display bores, screw threads, surface finishes and guides live only in this
render scene. The assembly example and its interchange files stay unchanged.
"""

import argparse
import sys
from math import cos, pi, radians, sin, tau
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "blender"), str(ROOT / "examples")]
from access_cover import build  # noqa: E402
from pcf_blend import Geo, clean_scene  # noqa: E402
from pcf_blend.assembly import basic_material, srgb  # noqa: E402

FRONT = (0, -1, 0)
LID, SEAL, PULL = 1.55, 0.68, 1.04
FINISHES = {
    "Enamel": ("286785", 0.35, 0.31),
    "Frame": ("455e72", 0.78, 0.28),
    "Gasket": ("263039", 0.10, 0.52),
    "Steel": ("d1dae0", 0.89, 0.22),
    "Marking": ("ff963a", 0.33, 0.26),
    "Copper": ("ec8846", 0.78, 0.25),
    "Trim": ("829cac", 0.85, 0.32),
    "Bore": ("101d27", 0.41, 0.43),
    "Stage": ("172434", 0.10, 0.48),
    "Guide": ("ffb162", 0.10, 0.35, 1.65),
}


def finishes():
    """Modulate roughness and the microtexture at a consistent physical scale."""
    for name, spec in FINISHES.items():
        mat = bpy.data.materials.get(name) or basic_material(name, spec)
        tree = mat.node_tree
        bs = tree.nodes.get("Principled BSDF")
        bs.inputs["Base Color"].default_value = srgb(spec[0])
        bs.inputs["Metallic"].default_value = spec[1]
        bs.inputs["Roughness"].default_value = spec[2]
        if name == "Enamel":
            bs.inputs["Coat Weight"].default_value = 0.24
            bs.inputs["Coat Roughness"].default_value = 0.17
        if name in {"Guide", "Marking", "Bore", "Stage"}:
            continue
        coord = tree.nodes.new("ShaderNodeTexCoord")
        grain = tree.nodes.new("ShaderNodeTexNoise")
        grain.inputs["Scale"].default_value = 320 if name == "Enamel" else 580
        grain.inputs["Detail"].default_value = 2.0
        tree.links.new(coord.outputs["Object"], grain.inputs["Vector"])
        remap = tree.nodes.new("ShaderNodeMapRange")
        remap.inputs["To Min"].default_value = spec[2] - 0.09
        remap.inputs["To Max"].default_value = spec[2] + 0.10
        tree.links.new(grain.outputs["Fac"], remap.inputs["Value"])
        tree.links.new(remap.outputs["Result"], bs.inputs["Roughness"])
        bump = tree.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.21
        bump.inputs["Distance"].default_value = 0.00011
        tree.links.new(grain.outputs["Fac"], bump.inputs["Height"])
        tree.links.new(bump.outputs["Normal"], bs.inputs["Normal"])


def put(name, data, at=(0, 0, 0)):
    if isinstance(data, Geo):
        data = data.bake(name, bpy.data.materials.__getitem__)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = at
    return obj


def drill(parts, centres):
    """Cut all three layers with a common 40 mm clearance drill."""
    cutters = Geo()
    for x, _, z in centres:
        cutters.cyl((x, -LID - 0.12, z), (x, 0.16, z), 0.020, "Bore", 40)
    tool = put("Clearance drills", cutters)
    tool.hide_render = True
    tool.display_type = "WIRE"
    for key in ("port.frame", "port.seal", "lid.panel"):
        modifier = parts[key].modifiers.new("Clearance bores", "BOOLEAN")
        modifier.operation = "DIFFERENCE"
        modifier.solver = "EXACT"
        modifier.material_mode = "TRANSFER"
        modifier.object = tool


def screw_detail():
    """One shared shank and a raised lip around the sample's six-sided socket."""
    g = Geo()
    g.lathe(
        (0, 0, 0),
        (0, 1, 0),
        [(-0.009, 0.018), (0.010, 0.018), (0.013, 0.0157), (0.101, 0.0157), (0.104, 0.0127)],
        "Trim",
        40,
    )
    g.ring((0, -0.0058, 0), FRONT, 0.0425, 0.035, 0.0011, "Copper", 48, 0.0003)
    g.ring((0, -0.030, 0), FRONT, 0.0298, 0.0176, 0.0036, "Steel", 48, 0.0008)
    g.ring((0, -0.030, 0), FRONT, 0.0205, 0.0158, 0.0041, "Trim", 6, 0.0005)
    # A continuous trapezoidal thread, with a root that meets the shank.
    loops = []
    for step in range(21 * 32 + 1):
        a = tau * step / 32
        y = 0.015 + step * 0.004 / 32
        loops.append(
            [
                (-r * cos(a), y + dy, r * sin(a))
                for r, dy in (
                    (0.0155, 0.0018),
                    (0.018, 0.00042),
                    (0.018, -0.00042),
                    (0.0155, -0.0018),
                )
            ]
        )
    return g.loft(loops, "Steel", smooth=True)


def seats(g, centres):
    guides = Geo()
    for x, y, z in centres:
        # The bronze seating faces and dark bores share the actual mount axis.
        g.ring((x, y - 0.0006, z), FRONT, 0.0425, 0.020, 0.0018, "Copper", 64, 0.0006)
        g.ring((x, y - 0.0015, z), FRONT, 0.0335, 0.023, 0.0006, "Trim", 48)
        g.ring((x, -0.0005, z), FRONT, 0.034, 0.020, 0.0015, "Trim", 48, 0.0005)
        start, end = y - PULL + 0.115, y - 0.006
        for i in range(21):
            lo = start + (end - start) * i / 21
            hi = lo + (end - start) * 0.59 / 21
            guides.cyl((x, lo, z), (x, hi, z), 0.0014, "Guide", 8)
    lines = put("Eight mount axes", guides)
    lines.visible_shadow = False
    lines.visible_glossy = False
    lines.visible_diffuse = False


def dress(g, centre):
    x, _, z = centre
    # Trim follows the reference radii of the enamel face, seal and cast frame.
    for y, ro, ri, mat in (
        (-LID - 0.043, 0.525, 0.520, "Trim"),
        (-LID - 0.043, 0.410, 0.404, "Bore"),
        (-LID - 0.055, 0.372, 0.369, "Trim"),
        (-SEAL - 0.0105, 0.525, 0.518, "Bore"),
        (-SEAL - 0.0105, 0.401, 0.396, "Copper"),
        (-0.0007, 0.593, 0.583, "Trim"),
        (-0.0007, 0.550, 0.545, "Bore"),
        (-0.0007, 0.389, 0.384, "Copper"),
    ):
        g.ring((x, y, z), FRONT, ro, ri, 0.0022, mat, 160, 0.0006)
    for i in range(96):
        a = tau * i / 96
        major = i % 12 == 0
        r = 0.554 if major else 0.570 if i % 3 else 0.564
        g.beam(
            (x + r * cos(a), -0.0008, z + r * sin(a)),
            (x + 0.579 * cos(a), -0.0008, z + 0.579 * sin(a)),
            0.009 if major else 0.0034,
            0.002,
            "Marking" if major else "Trim",
            up=FRONT,
        )
    # Grip ribs and mounting collars make the handle legible at banner scale.
    y = -LID - 0.139
    g.cyl((x - 0.154, y, z), (x + 0.154, y, z), 0.034, "Frame", 48)
    for sign in (-1, 1):
        g.ring((x + sign * 0.151, y, z), (1, 0, 0), 0.036, 0.030, 0.012, "Copper", 48, 0.002)
        g.ring((x + sign * 0.24, y + 0.080, z), FRONT, 0.043, 0.029, 0.011, "Trim", 48, 0.002)
    for i in range(-10, 11):
        g.ring((x + 0.0135 * i, y, z), (1, 0, 0), 0.035, 0.033, 0.0045, "Trim", 40, 0.0007)


def product():
    parts = build()
    finishes()
    parts["lid"].location.y -= LID
    parts["port.seal"].location.y -= SEAL
    bpy.context.view_layer.update()
    bolts = [parts[f"lid.screw.{i:02}"] for i in range(1, 9)]
    centres = [o.matrix_world.translation.copy() for o in bolts]
    drill(parts, centres)
    g = Geo()
    seats(g, centres)
    dress(g, parts["port"].matrix_world.translation)
    put("Turning, seats and grip", g)
    shank = screw_detail().bake("Thread detail", bpy.data.materials.__getitem__)
    for i, (bolt, mount) in enumerate(zip(bolts, centres), 1):
        bolt.location.y -= PULL
        put(f"Shank {i:02}", shank, mount + Vector((0, -PULL, 0)))
    bpy.context.view_layer.update()


def camera(scene, aspect):
    # The oblique view separates the eight projected guide heights. A slight
    # roll keeps the upright edges vertical and raises the assembly to the right.
    beta, tilt = radians(49), radians(11.25)
    direction = Vector((sin(beta) * cos(tilt), -cos(beta), sin(beta) * sin(tilt)))
    rotation = direction.to_track_quat("Z", "Y").to_matrix()
    across, up, normal = rotation.transposed()
    points = [
        o.matrix_world @ v.co
        for o in scene.objects
        if o.type == "MESH" and not o.hide_render
        for v in o.data.vertices
    ]
    limits = []
    for axis in (across, up, normal):
        values = [axis.dot(p) for p in points]
        limits.append((min(values), max(values)))
    target = rotation @ Vector([(a + b) / 2 for a, b in limits])
    width, height = (b - a for a, b in limits[:2])
    data = bpy.data.cameras.new("Inspection camera")
    data.type = "ORTHO"
    data.sensor_fit = "HORIZONTAL"
    data.ortho_scale = max(width / 0.91, height * aspect / 0.865)
    scene.camera = put(data.name, data, target + 6 * direction)
    scene.camera.rotation_euler = rotation.to_euler()
    return target, direction


def studio(scene, target, direction):
    behind = Vector((-direction.x, -direction.y, 0)).normalized()
    right = Vector((behind.y, -behind.x, 0))
    centre = Vector((target.x, target.y, 0.009))
    profile = [(-6.0, 0.0), (1.85, 0.0)]
    for i in range(1, 41):
        a = pi * i / 80
        profile.append((1.85 + 1.4 * sin(a), 1.4 * (1 - cos(a))))
    profile.append((3.25, 5.0))
    vertices = [
        centre + d * behind + u * right + Vector((0, 0, h)) for d, h in profile for u in (-6.0, 6.0)
    ]
    mesh = bpy.data.meshes.new("Blue seamless")
    faces = [(j, j + 1, j + 3, j + 2) for j in range(0, len(vertices) - 2, 2)]
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(bpy.data.materials["Stage"])
    for face in mesh.polygons:
        face.use_smooth = True
    mesh.update()
    put(mesh.name, mesh)
    scene.world = bpy.data.worlds.new("Soft ambient")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = srgb("435975")
    bg.inputs["Strength"].default_value = 0.46

    def strip(name, offset, size, power, colour, aim):
        lamp = bpy.data.lights.new(name, "AREA")
        lamp.shape = "RECTANGLE"
        lamp.size, lamp.size_y = size
        lamp.energy = power
        lamp.color = colour
        obj = put(name, lamp, target + Vector(offset))
        axis = target + Vector(aim) - obj.location
        obj.rotation_euler = axis.to_track_quat("-Z", "Y").to_euler()

    strip("Key", (-1.3, -1.8, 2.4), (3.2, 1.8), 290, (0.90, 0.96, 1), (0, -0.4, 0))
    strip("Face", (-2.2, -1.9, 0.58), (0.65, 1.92), 44, (1, 0.87, 0.74), (0, -0.3, 0))
    strip("Edge", (1.7, 0.94, 1.7), (0.42, 3.0), 210, (0.49, 0.76, 1), (0, 0.42, 0))
    strip("Copper", (-0.65, 2.23, 0.76), (0.46, 1.72), 105, (1, 0.44, 0.19), (0, 1, 0))
    strip("Fasteners", (0.8, -2.5, 1.25), (0.95, 1.45), 85, (0.62, 0.83, 1), (0, -1.2, 0))


def render(args):
    scene = clean_scene()
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = args.samples
    scene.cycles.seed = 73
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 5
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 3
    scene.cycles.use_auto_tile = True
    scene.cycles.tile_size = 256
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = args.ev
    product()
    studio(scene, *camera(scene, args.width / args.height))
    path = args.output.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(path)
    fmt = scene.render.image_settings
    if path.suffix.lower() == ".exr":
        fmt.file_format = "OPEN_EXR_MULTILAYER"
        fmt.color_depth = "16"
        fmt.exr_codec = "ZIP"
        layer = scene.view_layers[0]
        layer.use_pass_z = True
        layer.cycles.denoising_store_passes = True
    else:
        fmt.file_format = "PNG"
        fmt.color_mode = "RGB"
        fmt.color_depth = "8"
    if bpy.ops.render.render(write_still=True) != {"FINISHED"} or not path.is_file():
        raise RuntimeError("Could not write the presentation render")


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="PNG or multilayer EXR")
    parser.add_argument("--width", type=int, default=1800)
    parser.add_argument("--height", type=int, default=810)
    parser.add_argument("--samples", type=int, default=96)
    parser.add_argument("--ev", type=float, default=-0.65, help="Exposure in stops for PNG")
    args = parser.parse_args(argv)
    if args.output.suffix.lower() not in {".png", ".exr"}:
        parser.error("Choose a .png or .exr output path")
    if min(args.width, args.height) < 4 or args.samples < 1:
        parser.error("Choose dimensions of at least four pixels and a positive sample count")
    render(args)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
