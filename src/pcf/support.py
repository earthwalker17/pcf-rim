# SPDX-License-Identifier: MIT
"""Compare static centre projections with a ground-contact polygon."""

import argparse
import json
import math
import sys

from .audit import _array, _bounds, _label, _manifest, _vector
from .glb import AuditError, read_manifest


def _turn(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def convex_hull(points):
    """Return the counterclockwise XZ hull without a repeated endpoint."""
    points = sorted(set(map(tuple, points)))
    if len(points) <= 1:
        return points

    def chain(sequence):
        result = []
        for p in sequence:
            while len(result) >= 2 and _turn(result[-2], result[-1], p) <= 0:
                result.pop()
            result.append(p)
        return result[:-1]

    return chain(points) + chain(reversed(points))


def signed_margin(hull, point):
    """Signed distance to the nearest boundary segment, including corners."""
    if len(hull) < 3:
        return None
    inside = True
    distance = math.inf
    a = hull[-1]
    for b in hull:
        side = _turn(a, b, point)
        inside &= side >= 0
        u, v = b[0] - a[0], b[1] - a[1]
        x, z = point[0] - a[0], point[1] - a[1]
        length = math.hypot(u, v)
        t = (u * x + v * z) / length
        if t < 0:
            d = math.hypot(x, z)
        elif t > length:
            d = math.hypot(x - u, z - v)
        else:
            d = abs(side) / length
        distance = min(distance, d)
        a = b
    return distance if inside else -distance


def _nonnegative(value, path):
    (number,) = _vector([value], 1, path)
    if number < 0:
        raise AuditError(f"{path} must be non-negative")
    return number


def _sole_points(row, lo, hi):
    if "contact_points" not in row:
        return [(x, lo[1], z) for x in (lo[0], hi[0]) for z in (lo[2], hi[2])]
    path = row["id"] + ".contact_points"
    points = []
    for raw in _array(row["contact_points"], path, required=True):
        point = _vector(raw, 3, path)
        # Floor tolerance must not mask stale contact data after a mesh edit.
        if any(v < a - 1e-4 or v > b + 1e-4 for v, a, b in zip(point, lo, hi)):
            raise AuditError(f"{path} lies outside the part's world bounds")
        points.append(point)
    return points


def analyze(manifest, *, tolerance=0.001, required_groups=()):
    """Check a level floor at Y = 0. All weights are proxies for comparison."""
    tolerance = _nonnegative(tolerance, "tolerance")
    parts, _ = _manifest(manifest)
    contacts, fallbacks, penetrating = set(), [], []
    groups = {name: [] for name in required_groups}
    totals = {k: [0.0, 0.0, 0.0, 0.0] for k in ("equal", "volume", "shell", "weighted")}
    count = soles = overrides = 0
    for key, row in parts.items():
        if row["kind"] == "group":
            continue
        lo, hi = _bounds(row.get("bounds"), key + ".bounds")
        center = [(a + b) * 0.5 for a, b in zip(lo, hi)]
        x, y, z = (b - a for a, b in zip(lo, hi))
        volume = x * y * z
        weights = {
            "equal": 1.0,
            "volume": volume,
            "shell": 2 * (x * y + y * z + z * x),
            "weighted": _nonnegative(row.get("weight", volume), key + ".weight"),
        }
        for name, w in weights.items():
            total = totals[name]
            total[0] += w
            for i, c in enumerate(center, 1):
                total[i] += w * c
        count += 1
        overrides += "weight" in row
        if row.get("role") != "sole":
            continue
        soles += 1
        if "contact_points" not in row:
            fallbacks.append(key)
        points = _sole_points(row, lo, hi)
        if any(y < -tolerance for _, y, _ in points):
            penetrating.append(key)
        if "support_group" in row:
            group = _label(row["support_group"], key + ".support_group")
            groups.setdefault(group, []).extend(y for _, y, _ in points)
        contacts.update((x, z) for x, y, z in points if abs(y) <= tolerance)

    hull = convex_hull(contacts)
    area = sum(_turn(hull[0], hull[i - 1], hull[i]) for i in range(2, len(hull))) / 2
    if not math.isfinite(area):
        raise AuditError("support area overflowed")
    issues, group_report = [], {}
    if area <= 0:
        issues.append("Need at least three non-collinear ground contacts")
    if penetrating:
        issues.append("Sole points extend below the floor")
    for name, heights in sorted(groups.items()):
        grounded = any(abs(h) <= tolerance for h in heights)
        gap = max(0.0, min(heights)) if heights else None
        group_report[name] = {"grounded": grounded, "gap_m": gap}
        if not grounded:
            issues.append(f"{name} has no ground contact" if heights else f"{name} is missing")

    if not overrides:
        del totals["weighted"]
    models = {}
    for name, (weight, sx, sy, sz) in totals.items():
        if not all(map(math.isfinite, (weight, sx, sy, sz))):
            raise AuditError(f"{name} centre calculation overflowed")
        if weight <= 0:
            raise AuditError(f"{name} has zero total weight")
        center = [sx / weight, sy / weight, sz / weight]
        projection = [center[0], center[2]]
        margin = signed_margin(hull, projection)
        if margin is not None and margin <= 0:
            issues.append(f"{name} projection is on or outside the support boundary")
        models[name] = {"center_xyz": center, "projection_xz": projection, "margin_m": margin}
    return {
        "basis": "glTF",
        "units": "m",
        "ground_y": 0,
        "tolerance_m": tolerance,
        "part_count": count,
        "sole_count": soles,
        "contact_count": len(contacts),
        "bounds_contacts": sorted(fallbacks),
        "penetrating": sorted(penetrating),
        "groups": group_report,
        "hull_xz": [list(p) for p in hull],
        "area_m2": area,
        "weight_overrides": overrides,
        "models": models,
        "issues": issues,
        "assumptions": [
            "Level floor, Y up. Only sole contacts within tolerance contribute.",
            "One centre per part or batch at its world bounding-box midpoint.",
            "Weights use equal counts, box volume or box surface area.",
            "Explicit relative weights override volume in the weighted model only.",
            "Static geometric proxies only. No physical stability guarantee.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", help="version 1 assembly JSON with world bounds")
    parser.add_argument("--tolerance", type=float, default=0.001, help="floor tolerance in metres")
    parser.add_argument(
        "--require-group",
        action="append",
        default=[],
        metavar="NAME",
        help="also flag a missing support group, repeat for each group",
    )
    parser.add_argument("--json", action="store_true", help="print the complete report as JSON")
    args = parser.parse_args(argv)
    try:
        report = analyze(
            read_manifest(args.manifest),
            tolerance=args.tolerance,
            required_groups=args.require_group,
        )
    except (AuditError, OSError) as exc:
        print(json.dumps({"error": str(exc)}) if args.json else f"FAIL  {exc}", file=sys.stderr)
        return 1 if isinstance(exc, AuditError) else 2
    if args.json:
        print(json.dumps(report, sort_keys=True, allow_nan=False))
    else:
        print(f"{report['contact_count']} ground contacts, {report['area_m2']:.6g} m^2 hull")
        for name, model in report["models"].items():
            x, z = model["projection_xz"]
            m = model["margin_m"]
            margin = "undefined" if m is None else f"{m:+.6g} m"
            print(f"{name:10} XZ ({x:.6g}, {z:.6g}) m   margin {margin}")
        if report["bounds_contacts"]:
            print(f"Used bounding-box corners for {len(report['bounds_contacts'])} soles")
        for issue in report["issues"]:
            print("CHECK ", issue)
        print(report["assumptions"][-1])
    return int(bool(report["issues"]))


if __name__ == "__main__":
    sys.exit(main())
