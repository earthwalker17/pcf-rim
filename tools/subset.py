# SPDX-License-Identifier: MIT
"""Filter an installed static PCF GLB and JSON sidecar without Blender."""

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pcf.subset import subset  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb", type=Path, help="installed source GLB")
    parser.add_argument("manifest", type=Path, help="matching installation JSON")
    parser.add_argument("output", type=Path, help="new .glb filename, also writes a sibling .json")
    parser.add_argument(
        "--drop",
        action="append",
        default=[],
        metavar="ID",
        help="remove this exact ID and all its descendants (repeatable)",
    )
    parser.add_argument(
        "--omit-inferred",
        action="store_true",
        help="omit inferred nodes while preserving the mounting positions of other parts",
    )
    args = parser.parse_args(argv)
    try:
        report = subset(
            args.glb, args.manifest, args.output, drop=args.drop, omit_inferred=args.omit_inferred
        )
    except OSError as error:
        print(f"I/O error: {error}", file=sys.stderr)
        return 2
    except ValueError as error:
        print(f"Invalid assembly or selection: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
