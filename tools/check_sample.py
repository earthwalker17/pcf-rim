# SPDX-License-Identifier: MIT
"""Verify the four generated sample GLBs without a running Blender process."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pcf.audit import audit_files


def main(folder):
    by_name = {}
    for stem in ("installed", "lid", "screw", "reassembled"):
        manifest = folder / (stem + ".json")
        info = audit_files(folder / (stem + ".glb"), manifest)
        print(stem, json.dumps(info, sort_keys=True))
        by_name[stem] = {
            r["id"]: r for r in json.loads(manifest.read_text(encoding="utf-8"))["parts"]
        }
    before, after = by_name["installed"], by_name["reassembled"]
    if before.keys() != after.keys() or len(after) != 13:
        raise ValueError("Components were lost or duplicated")
    if any(r["world"] != after[uid]["world"] for uid, r in before.items()):
        raise ValueError("A mounting transform changed")
    changed = [k for k in before if before[k].get("bounds") != after[k].get("bounds")]
    if changed != ["lid.screw.02"]:
        raise ValueError("Expected only the second screw to change shape")
    if len(by_name["lid"]) != 10 or list(by_name["screw"]) != changed:
        raise ValueError("Incorrect branch membership")
    if by_name["screw"][changed[0]]["installed_world"] != after[changed[0]]["world"]:
        raise ValueError("The separated screw lost its installation transform")
    print("Verified: one edited screw, seven unchanged, every mounting transform preserved.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    main(p.parse_args().folder)
