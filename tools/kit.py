# SPDX-License-Identifier: MIT
"""Split a static PCF GLB and reassemble all or selected modules without Blender."""

import argparse
import json
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pcf.compose import assemble  # noqa: E402
from pcf.kit import join, split  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    pack = commands.add_parser("split", help="write disjoint modules into a new directory")
    pack.add_argument("glb", type=Path)
    pack.add_argument("manifest", type=Path)
    pack.add_argument("outdir", type=Path)
    pack.add_argument("--roots", nargs="+", required=True, help="ordered IDs including scene roots")
    build = commands.add_parser("join", help="restore a new GLB and JSON from a complete kit")
    build.add_argument("index", type=Path)
    build.add_argument("output", type=Path)
    selected = commands.add_parser(
        "assemble",
        usage="%(prog)s index output.glb --roots ROOT_ID [ROOT_ID ...]",
        help="place selected kit modules at their installed positions",
    )
    selected.add_argument("index", type=Path, help="path to kit.json")
    selected.add_argument("output", type=Path, help="new .glb path and matching .json sidecar")
    selected.add_argument(
        "--roots",
        metavar="ROOT_ID",
        nargs="+",
        action="extend",
        required=True,
        help="exact module IDs from the index, each listed once",
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "split":
            index = split(args.glb, args.manifest, args.outdir, args.roots)
            report = {"modules": len(index["modules"]), **index["totals"]}
        elif args.command == "join":
            report = join(args.index, args.output)
        else:
            report = assemble(args.index, args.output, args.roots)
    except OSError as error:
        print(f"I/O error: {error}", file=sys.stderr)
        return 2
    except (
        ValueError,
        TypeError,
        LookupError,
        ArithmeticError,
        RecursionError,
        struct.error,
    ) as error:
        print(f"Invalid kit or assembly: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
