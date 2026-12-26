# SPDX-License-Identifier: GPL-3.0-or-later
"""A freestanding inspection cover and its eight linked socket screws."""

from math import cos, sin, tau

from pcf_blend import Assembly, Geo

PALETTE = {
    "Frame": ("323f48", 0.62, 0.35),
    "Enamel": ("487993", 0.46, 0.32),
    "Steel": ("c8c9c6", 0.89, 0.25),
    "Gasket": ("181b20", 0.04, 0.72),
    "Marking": ("ffae46", 0.2, 0.34),
    "Socket": ("111920", 0.62, 0.46),
}


def build():
    a = Assembly(PALETTE)
    a.group("port", None, (0.75, 0.04, 0.62), role="fixture")
    a.part(
        "port.frame",
        "port",
        Geo().ring((0.75, 0.04, 0.62), (0, 1, 0), 0.61, 0.375, 0.08, "Frame", 64, 0.009),
    )
    a.part(
        "port.seal",
        "port",
        Geo().ring((0.75, -0.005, 0.62), (0, 1, 0), 0.55, 0.375, 0.01, "Gasket", 64, 0.002),
    )
    a.group("lid", "port", (0.75, -0.01, 0.62), axis=(0, -1, 0))
    disk = Geo().lathe(
        (0.75, -0.01, 0.62),
        (0, -1, 0),
        [(0, 0.54), (0.024, 0.54), (0.032, 0.532), (0.032, 0.395), (0.044, 0.383), (0.044, 0.38)],
        "Enamel",
        64,
    )
    disk.ring((0.75, -0.055, 0.62), (0, -1, 0), 0.332, 0.326, 0.004, "Marking", 64)
    for sign in (-1, 1):
        x = 0.75 + sign * 0.24
        disk.beam((x, -0.054, 0.62), (x, -0.139, 0.62), 0.04, 0.044, "Steel", chamfer=0.006)
    disk.beam((0.49, -0.139, 0.62), (1.01, -0.139, 0.62), 0.046, 0.044, "Steel", chamfer=0.008)
    a.part("lid.panel", "lid", disk, at=(0.75, -0.01, 0.62))
    first = None
    for i in range(8):
        angle = tau * i / 8
        x, z = 0.75 + 0.464 * cos(angle), 0.62 + 0.464 * sin(angle)
        uid = f"lid.screw.{i + 1:02}"
        if first:
            a.copy(uid, "lid.screw.01", offset=(x - first[0], 0, z - first[1]))
            continue
        first = x, z
        bolt = Geo()
        bolt.ring((x, -0.045, z), (0, -1, 0), 0.044, 0.021, 0.006, "Steel", 24, 0.001)
        bolt.lathe(
            (x, -0.048, z), (0, -1, 0), [(0, 0.034), (0.019, 0.034), (0.023, 0.03)], "Steel", 24
        )
        bolt.cyl((x, -0.071, z), (x, -0.072, z), 0.017, "Socket", 6)
        a.part(uid, "lid", bolt, at=(x, -0.042, z), role="fastener", family="socket.m36")
    return a.finish()
