# SPDX-License-Identifier: GPL-3.0-or-later
"""Composable hard-surface meshes. Arguments use metres and Blender Z-up.

A Geo contains one removable part, with as many surfaces and material slots
as it needs. The origin is chosen when the part enters an Assembly.
"""

from math import copysign, cos, pi, sin, tau

import bmesh
import bpy
from mathutils import Matrix, Vector


def unit(value):
    v = Vector(value)
    if v.length < 1e-8:
        raise ValueError("An axis cannot have zero length")
    return v.normalized()


def frame(axis, up=None):
    """Return right-handed radial axes u, v and the axial direction w."""
    w = unit(axis)
    if up is None:
        up = (0, 0, 1) if abs(w.z) < 0.999 else (0, 1, 0)
    u = unit(Vector(up).cross(w))
    return u, w.cross(u), w


def signed_power(x, p):
    return copysign(abs(x) ** p, x)


def ellipse(c, rx, ry, n=24, power=1, tilt=0, phase=0):
    """Horizontal (super)ellipse, counterclockwise viewed from above."""
    co, si = cos(tilt), sin(tilt)
    out = []
    for i in range(n):
        a = tau * i / n + phase
        x, y = rx * signed_power(cos(a), power), ry * signed_power(sin(a), power)
        out.append((c[0] + x * co - y * si, c[1] + x * si + y * co, c[2]))
    return out


class Geo:
    def __init__(self):
        self.v, self.f, self.m, self.s = [], [], [], []

    def __bool__(self):
        return bool(self.f)

    def extend(self, other, transform=None):
        k = len(self.v)
        if transform is None:
            self.v.extend(other.v)
        else:
            self.v.extend(tuple(transform @ Vector(v)) for v in other.v)
        flip = transform is not None and transform.to_3x3().determinant() < 0
        self.f.extend(tuple(k + j for j in (reversed(f) if flip else f)) for f in other.f)
        self.m.extend(other.m)
        self.s.extend(other.s)
        return self

    def face(self, ids, mat, smooth=False):
        self.f.append(tuple(ids))
        self.m.append(mat)
        self.s.append(smooth)

    def panel(self, pts, mat, smooth=False):
        k = len(self.v)
        self.v.extend(tuple(p) for p in pts)
        self.face(range(k, len(self.v)), mat, smooth)
        return self

    def loft(self, loops, mat, caps=True, smooth=False, closed=False, flip=False):
        """Stitch equal-length rings. First ring faces toward the next.

        A list of materials supplies one slot per band. A callable accepts
        (band, sector) and returns the face material. End caps use the nearest
        band's material. Capless closed lofts also stitch last to first.
        """
        rings = list(loops)
        n = len(rings[0])
        if n < 3 or len(rings) < 2 or any(len(r) != n for r in rings):
            raise ValueError("Loft needs two or more rings of equal length >= 3")
        start = len(self.v)
        self.v.extend(tuple(p) for r in rings for p in r)

        def slot(i, j):
            return mat(i, j) if callable(mat) else mat[i] if isinstance(mat, (tuple, list)) else mat

        for i in range(len(rings) if closed else len(rings) - 1):
            a, b = start + i * n, start + ((i + 1) % len(rings)) * n
            for j in range(n):
                k = (j + 1) % n
                ids = (a + j, a + k, b + k, b + j)
                self.face(
                    ids[::-1] if flip else ids,
                    slot(i, j),
                    smooth(i, j) if callable(smooth) else smooth,
                )
        if caps and not closed:
            top = start + (len(rings) - 1) * n
            x, y = tuple(range(start, start + n)), tuple(range(top, top + n))
            self.face(x if flip else x[::-1], slot(0, 0))
            self.face(y[::-1] if flip else y, slot(len(rings) - 2, 0))
        return self

    def box(self, c, size, mat, rot=None, chamfer=0):
        """Box with optional corner cuts in its local XY plane. rot is Matrix."""
        x, y, z = (d * 0.5 for d in size)
        if min(x, y, z) <= 0:
            raise ValueError("Box must have positive dimensions")
        a = min(chamfer, x * 0.99, y * 0.99)
        pts = (
            [(-x, -y), (x, -y), (x, y), (-x, y)]
            if a <= 0
            else [
                (-x + a, -y),
                (x - a, -y),
                (x, -y + a),
                (x, y - a),
                (x - a, y),
                (-x + a, y),
                (-x, y - a),
                (-x, -y + a),
            ]
        )
        p = Vector(c)
        if rot is None:
            return self.loft([[(u + p.x, v + p.y, w + p.z) for u, v in pts] for w in (-z, z)], mat)
        return self.loft([[p + rot @ Vector((u, v, w)) for u, v in pts] for w in (-z, z)], mat)

    def beam(self, a, b, width, depth, mat, up=None, chamfer=0):
        a, b = Vector(a), Vector(b)
        u, v, w = frame(b - a, up)
        return self.box(
            (a + b) / 2,
            (width, depth, (b - a).length),
            mat,
            Matrix((u, v, w)).transposed(),
            chamfer,
        )

    def prism(self, pts, vector, mat):
        """Extrude a planar polygon by a vector, accepting either winding."""
        pts = [Vector(p) for p in pts]
        normal = sum((a.cross(b) for a, b in zip(pts, pts[1:] + pts[:1])), Vector())
        v = Vector(vector)
        if abs(normal.dot(v)) < 1e-10:
            raise ValueError("Extrusion has no volume")
        if normal.dot(v) < 0:
            pts.reverse()
        return self.loft([pts, [p + v for p in pts]], mat)

    def lathe(self, c, axis, profile, mat, n=32, closed=False, smooth=True, phase=0, up=None):
        """Revolve (axial distance, positive radius) samples about an axis.

        A tube profile travels up the outside, then back down the inside.
        Circumferential edges across abrupt profile changes are split on bake.
        """
        c = Vector(c)
        u, v, w = frame(axis, up)
        radial = [u * cos(phase + tau * j / n) + v * sin(phase + tau * j / n) for j in range(n)]
        rings = []
        for z, r in profile:
            if r <= 0:
                raise ValueError("Zero radius creates coincident vertices")
            centre = c + w * z
            rings.append([centre + d * r for d in radial])
        return self.loft(rings, mat, not closed, smooth, closed)

    def cyl(self, a, b, r, mat, n=20, r2=None, smooth=None, phase=0):
        a, b = Vector(a), Vector(b)
        return self.lathe(
            a,
            b - a,
            [(0, r), ((b - a).length, r if r2 is None else r2)],
            mat,
            n,
            smooth=n >= 12 if smooth is None else smooth,
            phase=phase,
        )

    def ring(self, c, axis, outer, inner, depth, mat, n=32, lip=0, phase=0):
        if not (outer > inner > 0 and depth > 0):
            raise ValueError("Invalid annular dimensions")
        a, b, h = outer, inner, depth * 0.5
        d = min(lip, h * 0.95, (outer - inner) * 0.45)
        profile = (
            [(-h, a), (h, a), (h, b), (-h, b)]
            if d <= 0
            else [
                (-h, a - d),
                (-h + d, a),
                (h - d, a),
                (h, a - d),
                (h, b + d),
                (h - d, b),
                (-h + d, b),
                (-h, b + d),
            ]
        )
        return self.lathe(c, axis, profile, mat, n, closed=True, smooth=n >= 12, phase=phase)

    def sphere(self, c, r, mat, n=16, rings=10):
        c = Vector(c)
        r = Vector((r, r, r) if isinstance(r, (float, int)) else r)
        k = len(self.v)
        self.v.append(tuple(c - Vector((0, 0, r.z))))
        for i in range(1, rings):
            a = pi * i / rings
            self.v.extend(ellipse((c.x, c.y, c.z - r.z * cos(a)), r.x * sin(a), r.y * sin(a), n))
        t = len(self.v)
        self.v.append(tuple(c + Vector((0, 0, r.z))))
        for j in range(n):
            m = (j + 1) % n
            self.face((k, k + 1 + m, k + 1 + j), mat, True)
            for i in range(rings - 2):
                p = k + 1 + i * n
                self.face((p + j, p + m, p + n + m, p + n + j), mat, True)
            self.face((t - n + j, t - n + m, t), mat, True)
        return self

    def pipe(self, points, radius, mat, n=10, closed=False):
        """Continuous swept round section with parallel-transport frames."""
        pts = [Vector(p) for p in points]
        if len(pts) < 2:
            raise ValueError("Need a path")
        rings = []
        for i, p in enumerate(pts):
            t = unit(pts[(i + 1) % len(pts)] - p) if closed or i < len(pts) - 1 else None
            prev = unit(p - pts[i - 1]) if i or closed else None
            w = unit(t + prev) if prev is not None and t is not None else (prev if t is None else t)
            if i == 0:
                u, v, _ = frame(w)
            else:
                u = unit(u - w * w.dot(u))
                v = w.cross(u)
            rings.append(
                [p + (u * cos(tau * j / n) + v * sin(tau * j / n)) * radius for j in range(n)]
            )
        return self.loft(rings, mat, not closed, True, closed)

    def bake(
        self,
        name,
        material,
        origin=(0, 0, 0),
        bevel=0,
        segments=2,
        sharp_angle=0.58,
        triangulate=False,
    ):
        """Create a plain editable mesh. Material is a callable by slot name."""
        if not self.f:
            raise ValueError("Cannot bake an empty part")
        mesh = bpy.data.meshes.new(name)
        ox, oy, oz = origin
        mesh.from_pydata([(x - ox, y - oy, z - oz) for x, y, z in self.v], [], self.f)
        slots = {}
        for tag in dict.fromkeys(self.m):
            slots[tag] = len(slots)
            mesh.materials.append(material(tag))
        mesh.polygons.foreach_set("material_index", [slots[tag] for tag in self.m])
        mesh.polygons.foreach_set("use_smooth", self.s)
        mesh.update()
        if bevel > 0 or triangulate:
            bm = bmesh.new()
            try:
                bm.from_mesh(mesh)
                if bevel > 0:
                    edges = [e for e in bm.edges if e.is_manifold and e.calc_face_angle() > 0.65]
                    if edges:
                        bmesh.ops.bevel(
                            bm,
                            geom=edges,
                            offset=bevel,
                            offset_type="OFFSET",
                            segments=segments,
                            affect="EDGES",
                            profile=0.5,
                            clamp_overlap=True,
                            material=-1,
                        )
                if triangulate:
                    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
                bm.to_mesh(mesh)
            finally:
                bm.free()
        if any(self.s) or bevel:
            mesh.set_sharp_from_angle(angle=sharp_angle)
        mesh.update()
        return mesh
