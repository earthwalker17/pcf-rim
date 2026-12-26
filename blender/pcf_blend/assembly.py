# SPDX-License-Identifier: GPL-3.0-or-later
"""ID-addressable meshes, mounting frames and static reassembly."""

import re

import bpy
from mathutils import Matrix, Vector

VALID_EVIDENCE = {"example", "film", "production", "product", "inferred", "design"}
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}\Z")


def clean_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    bpy.context.preferences.filepaths.save_version = 0
    return scene


def flatten(m):
    return [float(m[r][c]) for c in range(4) for r in range(4)]


def matrix(values):
    return Matrix([values[i : i + 4] for i in range(0, 16, 4)]).transposed()


def index_parts(scene=None):
    out = {}
    for o in (scene or bpy.context.scene).objects:
        if "pcf_id" not in o:
            continue
        uid = o["pcf_id"]
        if uid in out:
            raise ValueError(f"Duplicate ID {uid}. Assign new IDs to copied objects.")
        out[uid] = o
    return out


def make_unique(obj):
    """Detach shared mesh data while retaining the part's mounting frame and ID."""
    if obj.type != "MESH" or "pcf_id" not in obj:
        raise ValueError("Expected a mesh part")
    if obj.data.users > 1:
        obj.data = obj.data.copy()
    obj.data.name = obj["pcf_id"] + ".edit"
    obj["pcf_unique"] = True
    return obj


def restore_mounts(parts=None, ids=None):
    """Restore saved parent relationships and local frames, preserving mesh edits."""
    parts = index_parts() if parts is None else parts
    keys = sorted(parts if ids is None else ids)
    for uid in keys:
        o = parts[uid]
        ref = o["pcf_parent"]
        if ref and ref not in parts:
            raise ValueError(f"{uid}: missing parent {ref}")
        if len(o["pcf_mount"]) != 16:
            raise ValueError(f"{uid}: invalid mount")
    for uid in keys:
        o = parts[uid]
        o.parent = parts.get(o["pcf_parent"])
        o.matrix_parent_inverse = Matrix.Identity(4)
        o.matrix_basis = matrix(list(o["pcf_mount"]))
    bpy.context.view_layer.update()


def srgb(value):
    v = value.lstrip("#")
    if len(v) != 6:
        raise ValueError(f"Expected a six-digit sRGB colour, got {value!r}")

    def channel(i):
        s = int(v[i : i + 2], 16) / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    return (channel(0), channel(2), channel(4), 1.0)


def basic_material(name, spec):
    """sRGB hex string, metalness, roughness, optional emission strength."""
    colour = srgb(spec[0])
    m = bpy.data.materials.new(name)
    m.diffuse_color = colour
    m.metallic = spec[1]
    m.roughness = spec[2]
    m.use_nodes = True
    bs = m.node_tree.nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value = colour
    bs.inputs["Metallic"].default_value = spec[1]
    bs.inputs["Roughness"].default_value = spec[2]
    if len(spec) > 3 and spec[3]:
        bs.inputs["Emission Color"].default_value = colour
        bs.inputs["Emission Strength"].default_value = spec[3]
    return m


class Assembly:
    """Build an editable static hierarchy from world-space part definitions.

    Assemblies are constructed in their installed positions. Editing happens
    after construction. Repeated parts share their mesh until explicitly split.
    """

    def __init__(
        self, palette, evidence="example", module="assembly", material_factory=basic_material
    ):
        self.palette = palette
        self.default_evidence = evidence
        self.default_module = module
        self.factory = material_factory
        self.materials = {}
        self.objects = {}
        self.collections = {}
        self.origin = {}
        self.scene = bpy.context.scene

    def material(self, name):
        if name not in self.materials:
            self.materials[name] = self.factory(name, self.palette[name])
        return self.materials[name]

    def collection(self, module, evidence):
        key = (module, evidence == "inferred")
        if key not in self.collections:
            if key[1]:
                root = self.collection(module, "design")
                coll = bpy.data.collections.new(module + " • INFERRED")
                root.children.link(coll)
            else:
                coll = bpy.data.collections.new(module)
                self.scene.collection.children.link(coll)
            self.collections[key] = coll
        return self.collections[key]

    def _attach(self, uid, parent, at, mesh, evidence, module, role, source, family):
        if not ID_RE.fullmatch(uid) or uid in self.objects:
            raise ValueError(f"Invalid or duplicate part ID {uid!r}")
        evidence = evidence or self.default_evidence
        if evidence not in VALID_EVIDENCE:
            raise ValueError(f"Unknown evidence type {evidence}")
        if parent is not None and parent not in self.objects:
            raise ValueError(f"{uid}: unknown parent {parent}")
        if not module:
            module = self.objects[parent]["pcf_module"] if parent else self.default_module
        obj = bpy.data.objects.new(uid, mesh)
        self.collection(module, evidence).objects.link(obj)
        position = Vector(at)
        self.origin[uid] = position
        if parent is not None:
            obj.parent = self.objects[parent]
            delta = position - self.origin[parent]
        else:
            delta = position
        obj.location = delta
        if not mesh:
            obj.empty_display_type = "PLAIN_AXES"
            obj.empty_display_size = 0.45
        obj["pcf_id"] = uid
        obj["pcf_parent"] = parent or ""
        obj["pcf_module"] = module
        obj["pcf_evidence"] = evidence
        obj["pcf_role"] = role
        obj["pcf_source"] = source
        obj["pcf_mount"] = flatten(Matrix.Translation(delta))
        if family:
            obj["pcf_family"] = family
        self.objects[uid] = obj
        return obj

    def group(
        self, uid, parent, at, evidence=None, module=None, role="mount", source="", axis=None
    ):
        obj = self._attach(uid, parent, at, None, evidence, module, role, source, None)
        if axis is not None:
            axis = Vector(axis)
            if axis.length < 1e-8:
                raise ValueError("Expected a nonzero mounting axis")
            obj["pcf_axis"] = list(axis.normalized())
        return obj

    def part(
        self,
        uid,
        parent,
        geo,
        at=None,
        bevel=0,
        segments=2,
        evidence=None,
        module=None,
        role="component",
        source="",
        family=None,
        **bake,
    ):
        if at is None:
            at = [(min(c) + max(c)) * 0.5 for c in zip(*geo.v)]
        mesh = geo.bake(uid, self.material, at, bevel, segments, **bake)
        return self._attach(uid, parent, at, mesh, evidence, module, role, source, family)

    def copy(
        self,
        uid,
        template,
        offset=(0, 0, 0),
        parent=None,
        module=None,
        evidence=None,
        role=None,
        family=None,
    ):
        donor = self.objects[template]
        if donor.type != "MESH":
            raise ValueError("A linked copy needs a mesh")
        at = self.origin[template] + Vector(offset)
        if parent is None:
            parent = donor["pcf_parent"] or None
        return self._attach(
            uid,
            parent,
            at,
            donor.data,
            evidence or donor["pcf_evidence"],
            module or donor["pcf_module"],
            role or donor["pcf_role"],
            donor["pcf_source"],
            family or donor.get("pcf_family", template),
        )

    def finish(self):
        bpy.context.view_layer.update()
        return self.objects
