# SPDX-License-Identifier: MIT
"""Reproduce the reviewed offline inspection cover from the Blender sample.

The two fingerprints refer to the public example on Blender 4.5.3 LTS.
Packaging accepts the reviewed byte streams only. A changed source or exporter
requires a new artwork review before the example in assets can be updated.
"""

import argparse
import base64
import hashlib
import json
from pathlib import Path

SAMPLE = {
    "glb": "e505b4107732dc9345cb852a45208986b3256577d83f96c7fa0bf27c4cdf8f72",
    "json": "ebb113056a8cda0910978506fdbc111c52e346729e09b92ac209e4962e004540",
}
PREFIX = """// SPDX-License-Identifier: CC-BY-NC-4.0
// Inspection cover by PCF Rim contributors. See assets/manifest.json.
// Offline data only. Reproduce with tools/pack_cover.py.
globalThis.PCFCover = """


def transport(folder):
    pair = {}
    for suffix, expected in SAMPLE.items():
        source = folder / ("installed." + suffix)
        if not source.is_file() or source.is_symlink() or source.stat().st_size > 256 * 1024:
            raise ValueError(f"Missing, linked or oversized sample input: {source}")
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"Different bytes from the reviewed sample: {source}")
        text = base64.b64encode(raw).decode("ascii")
        pair[suffix] = [text[n : n + 96] for n in range(0, len(text), 96)]
    return (PREFIX + json.dumps(pair, indent=2) + ";\n").encode("ascii")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, help="Directory produced by assembly_cli.py --sample")
    p.add_argument(
        "output", type=Path, help="New JS asset to compare with assets/inspection-cover.js"
    )
    args = p.parse_args()
    try:
        data = transport(args.folder)
        if args.output.suffix != ".js":
            p.error("Use a new .js file")
        with args.output.open("xb") as stream:
            stream.write(data)
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    print(hashlib.sha256(data).hexdigest(), args.output)


if __name__ == "__main__":
    main()
