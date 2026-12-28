# SPDX-License-Identifier: GPL-3.0-or-later
"""Static mounting and exchange commands. Run with blender -b -P ... -- ..."""

import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "blender"), str(ROOT / "examples")]
from pcf_blend import clean_scene, index_parts, make_unique, restore_mounts
from pcf_blend.exchange import export


def check_outputs(project, exchange):
    """Reject conflicts for the whole operation before opening an input."""
    outputs = []
    if project:
        if project.suffix.lower() != ".blend":
            raise ValueError("Expected a .blend destination")
        outputs.append(project)
    if exchange:
        if exchange.suffix.lower() != ".glb":
            raise ValueError("Expected a GLB destination")
        outputs.extend((exchange, exchange.with_suffix(".json")))
    paths = set()
    for path in outputs:
        real = path.parent.resolve() / path.name
        # Also check the resolved name when a not-yet-created parent is
        # followed by '..'. Creating directories can expose an existing file.
        if path.is_symlink() or path.exists() or real.exists() or real.is_symlink():
            raise ValueError(f"Choose a new output name: {path}")
        if any(not p.is_dir() and (p.is_symlink() or p.exists()) for p in path.parents):
            raise ValueError(f"Parent is not a folder: {path}")
        if any(real == p or real in p.parents or p in real.parents for p in paths):
            raise ValueError(f"Conflicting output paths: {path}")
        paths.add(real)


def save(path):
    path = Path(path).absolute()
    if path.suffix.lower() != ".blend":
        raise ValueError("Expected a .blend path")
    path.parent.mkdir(parents=True, exist_ok=True)
    if bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, check_existing=False) != {
        "FINISHED"
    }:
        raise RuntimeError("Failed saving assembly")


def sample(folder):
    from access_cover import build

    dest = Path(folder).absolute()
    # Extracted components refer to the original file digest. A fresh Blender
    # save can invalidate that link even when every vertex stays in place.
    names = ["access-cover.blend", "detached.blend", "reassembled.blend"]
    names.extend(
        stem + suffix
        for stem in ("installed", "screw", "lid", "reassembled")
        for suffix in (".glb", ".json")
    )
    for name in names:
        output = dest / name
        if output.exists() or output.is_symlink():
            raise ValueError(f"Choose a fresh sample directory. Found {output}")
    clean_scene()
    items = build()
    save(dest / "access-cover.blend")
    export(dest / "installed.glb")
    ref = items["lid.screw.01"].data
    idx = "lid.screw.02"
    initial = items[idx].matrix_world.copy()
    mark = make_unique(items[idx])
    mark.location.y -= 0.42
    bpy.context.view_layer.update()
    assert mark.data != ref and ref.users == 7
    # Alter the socket head's geometry in the detached mesh, not its transform.
    for v in mark.data.vertices:
        if v.co.y < -0.01:
            v.co.y *= 1.45
    mark.data.update()
    save(dest / "detached.blend")
    restore_mounts(items)
    assert (items[idx].matrix_world.translation - initial.translation).length < 1e-6
    export(dest / "screw.glb", roots=[idx], origin=True)
    export(dest / "lid.glb", roots=["lid"], origin=True)
    export(dest / "reassembled.glb")
    save(dest / "reassembled.blend")
    if bpy.ops.wm.open_mainfile(
        filepath=str(dest / "reassembled.blend"), load_ui=False, use_scripts=False
    ) != {"FINISHED"}:
        raise RuntimeError("Failed reopening sample")
    parts = index_parts()
    bolts = [o for o in parts.values() if o["pcf_role"] == "fastener"]
    assert len(bolts) == 8
    assert parts[idx].data.users == 1 and parts["lid.screw.01"].data.users == 7
    assert (parts[idx].matrix_world.translation - initial.translation).length < 1e-6
    assert min(v.co.y for v in parts[idx].data.vertices) < min(
        v.co.y for v in parts["lid.screw.01"].data.vertices
    )
    print("PCF_SAMPLE_OK: 8 screws / 1 edited / 7 linked / mounts restored after reopening")


def main(argv):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sample", type=Path, metavar="OUTPUT_DIR")
    p.add_argument("--open", type=Path, metavar="BLEND")
    p.add_argument("--list", action="store_true")
    p.add_argument(
        "--restore", action="store_true", help="Return all components to their saved mounts"
    )
    p.add_argument("--unique", action="append", default=[], metavar="ID")
    p.add_argument("--offset", nargs=4, action="append", default=[], metavar=("ID", "X", "Y", "Z"))
    p.add_argument("--save", type=Path, metavar="NEW_BLEND")
    p.add_argument("--export", type=Path, metavar="GLB")
    p.add_argument("--root", action="append", metavar="ID")
    p.add_argument("--origin", action="store_true")
    p.add_argument("--omit-inferred", action="store_true")
    args = p.parse_args(argv)
    if args.sample:
        if len(argv) != 2:
            p.error("Run --sample OUTPUT_DIR on its own")
        sample(args.sample)
        return
    if not args.open:
        p.error("Choose --sample or --open")
    if not args.open.is_file():
        p.error(f"Missing input file: {args.open}")
    try:
        check_outputs(args.save, args.export)
    except (ValueError, OSError, RuntimeError) as exc:
        p.error(str(exc))
    if (args.restore or args.unique or args.offset) and not (args.save or args.export):
        p.error("Choose --save or --export to keep edits")
    result = bpy.ops.wm.open_mainfile(
        filepath=str(args.open.resolve()), load_ui=False, use_scripts=False
    )
    if result != {"FINISHED"}:
        raise RuntimeError(f"Could not open {args.open}")
    bpy.context.preferences.filepaths.save_version = 0
    parts = index_parts()
    if not parts:
        raise ValueError("No PCF parts in input file")
    if args.list:
        for uid, o in sorted(parts.items()):
            print(uid, o["pcf_parent"] or "-", o["pcf_evidence"], o["pcf_role"], sep="\t")
    if args.restore:
        restore_mounts(parts)
    for uid in args.unique:
        make_unique(parts[uid])
    for uid, x, y, z in args.offset:
        parts[uid].location += Vector((float(x), float(y), float(z)))
    bpy.context.view_layer.update()
    if args.save:
        save(args.save)
    if args.export:
        export(args.export, args.root, args.omit_inferred, args.origin, parts)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
