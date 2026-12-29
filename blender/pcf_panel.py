# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional Blender sidebar. Open this file from disk and use Text > Run Script."""

import sys
from pathlib import Path
from textwrap import wrap

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty
from bpy.types import Operator, Panel
from bpy_extras.io_utils import ExportHelper
from mathutils import Matrix


def _helpers():
    # __file__ can point inside the .blend when running a Text data-block.
    text = getattr(getattr(bpy.context, "space_data", None), "text", None)
    for name in (globals().get("__file__"), getattr(text, "filepath", None)):
        if not name:
            continue
        script = Path(bpy.path.abspath(name))
        if not script.is_absolute() or not script.is_file():
            continue
        folder = script.resolve().parent
        init = folder / "pcf_blend" / "__init__.py"
        if not init.is_file():
            continue
        previous = sys.modules.get("pcf_blend")
        if previous and Path(getattr(previous, "__file__", "") or "").resolve() != init.resolve():
            raise ImportError("Restart Blender to switch PCF checkouts.")
        sys.path.insert(0, str(folder))
        previous_flag = sys.dont_write_bytecode
        try:
            # Opening a verified archive should leave the source tree untouched.
            sys.dont_write_bytecode = True
            from pcf_blend import assembly, exchange

            return assembly, exchange
        finally:
            sys.dont_write_bytecode = previous_flag
            sys.path.remove(str(folder))
    raise ImportError("Open pcf_panel.py from disk beside pcf_blend.")


try:
    assembly, exchange = _helpers()
    _error = None
except ImportError as exc:
    _error = str(exc)
    print("PCF sidebar:", _error)


def _active(context):
    obj = context.view_layer.objects.active
    return obj if obj and obj.get("pcf_id") else None


def _select_match(context, parts, part_id, reveal):
    """Find one exact ID without disturbing the current selection on a miss."""
    uid = part_id.strip()
    if not uid:
        raise ValueError("Paste a complete PCF ID")
    if uid not in parts:
        raise ValueError("No matching PCF ID in this scene. Check the full ID and case.")
    target = parts[uid]
    view = context.view_layer
    if view.objects.get(target.name) != target or target.hide_viewport:
        raise ValueError("Enable the object and its collection in the active view layer first")
    if target.hide_select:
        raise ValueError("Enable selection for the matching object in the Outliner first")
    hidden = target.hide_get(view_layer=view)
    if hidden and not reveal:
        raise ValueError("The match is hidden. Enable Reveal Hidden Match and try again.")

    previous = list(context.selected_objects)
    active = view.objects.active
    try:
        if hidden:
            target.hide_set(False, view_layer=view)
            view.update()
        space = context.space_data
        if space and space.type == "VIEW_3D":
            visible = target.visible_get(view_layer=view, viewport=space)
        else:
            visible = target.visible_get(view_layer=view)
        if not visible:
            raise ValueError("Check the collection, viewport filters and Local View first")
        if target not in context.selectable_objects:
            raise ValueError("Enable selection for the matching object and its collection first")
        target.select_set(True, view_layer=view)
        if not target.select_get(view_layer=view):
            raise ValueError("The match cannot be selected in this view layer")
        view.objects.active = target
        for other in previous:
            if other != target:
                other.select_set(False, view_layer=view)
    except (RuntimeError, TypeError, ValueError):
        if target not in previous and target.select_get(view_layer=view):
            target.select_set(False, view_layer=view)
        if hidden:
            target.hide_set(True, view_layer=view)
        for other in previous:
            if not other.select_get(view_layer=view):
                other.select_set(True, view_layer=view)
        view.objects.active = active
        raise
    return target


def _frame_selected(context):
    """Run only in the invoking viewport's drawing region, away from a camera."""
    area = context.area
    if bpy.app.background or not area or area.type != "VIEW_3D":
        return False
    window = next((region for region in area.regions if region.type == "WINDOW"), None)
    if window is None:
        return False
    with context.temp_override(region=window):
        region = context.region_data
        if not region or region.view_perspective == "CAMERA":
            return False
        if not bpy.ops.view3d.view_selected.poll():
            return False
        try:
            return bpy.ops.view3d.view_selected(use_all_regions=False) == {"FINISHED"}
        except RuntimeError:
            return False


def _write_branch(path, parts, uid, omit):
    """Check both destinations before the exporter writes either file."""
    if not path.is_absolute() or path.suffix.lower() != ".glb" or not path.parent.is_dir():
        raise ValueError("Choose a GLB filename in an existing directory")
    if any(p.exists() or p.is_symlink() for p in (path, path.with_suffix(".json"))):
        raise ValueError("Choose a new name for both the GLB and JSON files")
    for key in exchange.descendants(parts, [uid]):
        obj = parts[key]
        if omit and obj["pcf_evidence"] == "inferred":
            continue
        if not obj.is_editable or not obj.visible_get() or obj.hide_select:
            raise ValueError(f"Make {key} local, visible and selectable first")
    exchange.export(path, [uid], omit_inferred=omit, origin=True, parts=parts)


class _Action:
    """Resolve the scene on each click so undo and file loads keep working."""

    requires_active = True

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and (not cls.requires_active or bool(_active(context)))

    def execute(self, context):
        try:
            parts = assembly.index_parts(context.scene)
            if not parts:
                raise ValueError("This scene has no PCF parts")
            self.run(context, parts, _active(context))
        except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class PCF_OT_find(_Action, Operator):
    bl_idname = "pcf.find"
    bl_label = "Select by PCF ID"
    bl_description = "Select the single part or group matching the full case-sensitive PCF ID"
    bl_options = {"UNDO"}
    requires_active = False

    part_id: StringProperty(name="PCF ID", options={"SKIP_SAVE"})
    reveal: BoolProperty(default=False, options={"SKIP_SAVE"})
    frame: BoolProperty(default=False, options={"SKIP_SAVE"})

    def run(self, context, parts, obj):
        if self.properties.is_property_set("part_id"):
            part_id, reveal = self.part_id, self.reveal
        else:
            wm = context.window_manager
            part_id, reveal = wm.pcf_find_id, wm.pcf_find_reveal
        match = _select_match(context, parts, part_id, reveal)
        if self.frame and not _frame_selected(context):
            self.report({"INFO"}, "Selected. Frame from a 3D Viewport outside Camera View.")
        else:
            self.report({"INFO"}, "Selected " + match["pcf_id"])


class PCF_OT_visibility(_Action, Operator):
    bl_idname = "pcf.visibility"
    bl_label = "PCF Visibility"
    bl_description = "Change PCF visibility in this view layer only"
    bl_options = {"UNDO"}
    requires_active = False

    action: EnumProperty(
        items=[
            ("ISOLATE", "Isolate Branch", "Show the active part and its current descendants"),
            ("ALL", "Show All PCF", "Show every PCF object in this view layer"),
            ("HIDE", "Hide Inferred", "Hide objects marked inferred"),
            ("SHOW", "Show Inferred", "Reveal objects marked inferred"),
        ]
    )

    def run(self, context, parts, obj):
        keep = None
        if self.action == "ISOLATE":
            if obj is None:
                raise ValueError("Make a PCF part active first")
            keep = exchange.descendants(parts, [obj["pcf_id"]])
        view = context.view_layer
        for item in view.objects:
            if "pcf_id" not in item:
                continue
            if self.action in {"HIDE", "SHOW"} and item.get("pcf_evidence") != "inferred":
                continue
            hide = self.action == "HIDE" or (keep is not None and item["pcf_id"] not in keep)
            if item.hide_get(view_layer=view) != hide:
                item.hide_set(hide, view_layer=view)


class PCF_OT_split(_Action, Operator):
    bl_idname = "pcf.split"
    bl_label = "Split Shared Mesh"
    bl_description = "Give this part an independent mesh and keep its ID and mount"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        obj = _active(context)
        return bool(
            context.mode == "OBJECT"
            and obj
            and obj.type == "MESH"
            and obj.is_editable
            and obj.data
            and obj.data.users > 1
        )

    def run(self, context, parts, obj):
        assembly.make_unique(obj)


class PCF_OT_detach(_Action, Operator):
    bl_idname = "pcf.detach"
    bl_label = "Detach and Offset"
    bl_description = "Unparent the active part and move along one of its current local axes"
    bl_options = {"REGISTER", "UNDO"}

    axis: EnumProperty(
        name="Local Axis",
        items=[(axis, axis, "Move along local " + axis) for axis in "XYZ"],
        default="Y",
    )
    distance: FloatProperty(
        name="Distance",
        description="Signed distance from the current position",
        subtype="DISTANCE",
        unit="LENGTH",
        default=-0.25,
        precision=4,
    )

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def run(self, context, parts, obj):
        parent = obj["pcf_parent"]
        if len(obj.get("pcf_mount", ())) != 16 or (parent and parent not in parts):
            raise ValueError("This part has a missing parent or invalid mount")
        context.view_layer.update()
        world = obj.matrix_world.copy()
        axes = world.to_3x3()
        if not obj.is_editable or obj.constraints:
            raise ValueError("Choose a local part without constraints")
        if not axes.is_orthogonal_axis_vectors or abs(axes.determinant()) < 1e-12:
            raise ValueError("Remove shear or zero scale before detaching")
        world.translation += axes.col["XYZ".index(self.axis)].normalized() * self.distance
        obj.parent = None
        obj.matrix_parent_inverse = Matrix.Identity(4)
        obj.matrix_world = world
        context.view_layer.update()


class PCF_OT_restore(_Action, Operator):
    bl_idname = "pcf.restore"
    bl_label = "Restore PCF Mounts"
    bl_description = "Reset parent and transform to the saved mount while preserving mesh edits"
    bl_options = {"UNDO"}
    requires_active = False

    all_parts: BoolProperty(name="All PCF Parts", default=False, options={"SKIP_SAVE"})

    def invoke(self, context, event):
        if self.all_parts:
            return context.window_manager.invoke_confirm(self, event)
        return self.execute(context)

    def run(self, context, parts, obj):
        if not self.all_parts and obj is None:
            raise ValueError("Make a PCF part active first")
        keys = list(parts) if self.all_parts else [obj["pcf_id"]]
        for uid in keys:
            if not parts[uid].is_editable or parts[uid].constraints:
                raise ValueError(f"{uid} must be local and free of constraints")
        assembly.restore_mounts(parts, keys)


class PCF_OT_export_branch(_Action, Operator, ExportHelper):
    bl_idname = "pcf.export_branch"
    bl_label = "Export Branch at Origin"
    bl_description = "Write the active branch as a new GLB and JSON installation manifest"
    filename_ext = ".glb"
    filter_glob: StringProperty(default="*.glb", options={"HIDDEN"})
    omit_inferred: BoolProperty(name="Omit Inferred", default=False, options={"SKIP_SAVE"})
    root_id: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def invoke(self, context, event):
        self.root_id = _active(context)["pcf_id"]
        return ExportHelper.invoke(self, context, event)

    def run(self, context, parts, obj):
        if obj is None or (self.root_id and self.root_id != obj["pcf_id"]):
            raise ValueError("The active part changed. Select the branch and export again.")
        if not self.filepath:
            raise ValueError("Choose a GLB destination")
        path = Path(bpy.path.abspath(self.filepath))
        _write_branch(path, parts, obj["pcf_id"], self.omit_inferred)
        self.report({"INFO"}, f"Wrote {path.name} and {path.stem}.json")


class PCF_PT_assembly(Panel):
    bl_label = "Static Assembly"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "PCF"

    def draw(self, context):
        layout = self.layout
        if _error:
            layout.label(text="Could not load PCF helpers", icon="ERROR")
            for line in wrap(_error, width=28):
                layout.label(text=line)
            layout.label(text="See docs/sidebar.md")
            return
        if context.mode == "OBJECT":
            # No assembly scan on redraw, even while editing a long ID.
            wm = context.window_manager
            search = layout.box().column(align=True)
            search.prop(wm, "pcf_find_id", text="PCF ID")
            search.prop(wm, "pcf_find_reveal")
            buttons = search.row(align=True)
            buttons.operator_context = "EXEC_DEFAULT"
            buttons.enabled = bool(wm.pcf_find_id.strip())
            buttons.operator("pcf.find", text="Select").frame = False
            buttons.operator("pcf.find", text="Select & Frame").frame = True
        obj = _active(context)
        if obj:
            info = layout.box().column(align=True)
            info.label(text=obj["pcf_id"], translate=False)
            for label, key in (
                ("Role", "pcf_role"),
                ("Evidence", "pcf_evidence"),
                ("Mount parent", "pcf_parent"),
            ):
                row = info.split(factor=0.43)
                row.label(text=label)
                row.label(text=obj.get(key, "") or "—", translate=False)
            if obj.get("pcf_parent") and not obj.parent:
                info.label(text="Detached", icon="UNLINKED")
            if obj.type == "MESH" and obj.data:
                info.label(text=f"Mesh users  {obj.data.users}")
        else:
            layout.label(text="Select a PCF part or group")
        if context.mode != "OBJECT":
            layout.label(text="Switch to Object Mode for tools")
            return
        tools = layout.column(align=True)
        tools.operator_context = "INVOKE_DEFAULT"
        row = tools.row(align=True)
        row.operator("pcf.visibility", text="Hide Inferred").action = "HIDE"
        row.operator("pcf.visibility", text="Show Inferred").action = "SHOW"
        row = tools.row(align=True)
        active = row.row(align=True)
        active.enabled = bool(obj)
        active.operator("pcf.visibility", text="Isolate Branch").action = "ISOLATE"
        row.operator("pcf.visibility", text="Show All PCF").action = "ALL"
        tools.separator()
        tools.operator("pcf.split")
        tools.operator("pcf.detach", text="Detach and Offset…")
        row = tools.row(align=True)
        active = row.row(align=True)
        active.enabled = bool(obj)
        active.operator("pcf.restore", text="Restore Active").all_parts = False
        row.operator("pcf.restore", text="Restore All…").all_parts = True
        tools.separator()
        tools.operator("pcf.export_branch", text="Export Branch at Origin…")


_CLASSES = (
    (
        PCF_OT_visibility,
        PCF_OT_split,
        PCF_OT_detach,
        PCF_OT_restore,
        PCF_OT_find,
        PCF_OT_export_branch,
        PCF_PT_assembly,
    )
    if not _error
    else (PCF_PT_assembly,)
)


def unregister():
    old = getattr(bpy.types, "PCF_PT_assembly", None)
    for key in getattr(old, "_pcf_find_fields", ()):
        if hasattr(bpy.types.WindowManager, key):
            delattr(bpy.types.WindowManager, key)
    for cls in reversed(getattr(old, "_pcf_sidebar_classes", ())):
        bpy.utils.unregister_class(cls)


def register():
    # Text > Run Script creates new Python classes on every invocation.
    unregister()
    if not _error:
        # Session-only input. No property is added to the scene or its parts.
        bpy.types.WindowManager.pcf_find_id = StringProperty(
            name="PCF ID",
            description="Paste the full case-sensitive pcf_id from the catalogue or manifest",
            options={"SKIP_SAVE", "TEXTEDIT_UPDATE"},
        )
        bpy.types.WindowManager.pcf_find_reveal = BoolProperty(
            name="Reveal Hidden Match",
            description="Allow a hidden match to appear in this view layer. Collections stay unchanged",
            default=False,
            options={"SKIP_SAVE"},
        )
        PCF_PT_assembly._pcf_find_fields = ("pcf_find_id", "pcf_find_reveal")
    PCF_PT_assembly._pcf_sidebar_classes = _CLASSES
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


if __name__ == "__main__":
    register()
