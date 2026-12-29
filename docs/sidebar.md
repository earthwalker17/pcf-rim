<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Inspect and edit an assembly in Blender

The optional **PCF** sidebar works with Blender 4.5 and the files in this
checkout. It needs no installation or external Python packages. Running
[the script](../blender/pcf_panel.py) registers controls for this Blender
session. The controls act on the open scene when you use them.

## Try the access cover

1. From the repository root, generate the [example](../examples/access_cover.py)
   in a fresh folder. Skip this step when the example already exists.

   ```sh
   python tools/run_blender.py --threads 1 blender/assembly_cli.py --sample build/cover
   ```

2. Launch the file with its sidebar from the checkout.

   ```sh
   python tools/open_blender.py build/cover/access-cover.blend
   ```

   The launcher passes the reviewed panel to Blender as a separate script.
   It leaves automatic execution disabled and keeps the Text Editor free of
   external dependencies. To check registration in the background, append
   `--check` to the command.
3. Press **Home** in the 3D Viewport to frame the assembly. Use a new filename
   when saving edits.
4. In a 3D Viewport, use **Object Mode**, press **N** to open the sidebar and
   select **PCF → Static Assembly**. Paste `lid.screw.02` into **PCF ID**
   and click **Select & Frame**.
   Check that its mount parent is `lid`, its role is `fastener` and it has
   eight mesh users.
5. Click **Split Shared Mesh**. The active screw keeps its ID and now has a
   single mesh user. Enter Edit Mode to modify its vertices, then return to
   Object Mode. The seven other screws still share their original mesh.
6. Click **Detach and Offset…**, choose local **Y**, enter **−0.25 m** and
   confirm. The screw leaves its parent. **Restore Active** puts it back on
   the lid and retains the mesh edit. Save your work under a new filename.

## Find a part in a large assembly

To open the example with a specific part active, run this command from the
checkout after building the [sample](quickstart.md).

```sh
python -B tools/open_blender.py build/cover/access-cover.blend --select lid.screw.02
```

The launcher fills **PCF ID**, selects the object and tries to frame it in
a 3D Viewport outside Camera View. Press **N** in the viewport to see the
**PCF** tab. If the file opens in a camera or another editor, use
**Select & Frame** in a regular 3D Viewport. Opening a selection leaves
visibility and the saved file unchanged.

Pass the complete, case-sensitive ID of a part or mounting group. Use 1–60
ASCII letters, digits, dots, hyphens or underscores, starting with a letter or
digit. A missing, hidden or unselectable match causes the command to fail.
Open the file without the selection option to inspect visibility or change
the active view layer. Save edits to a working copy.

To check the ID without opening a window, use the same launcher in background
mode. Look for **PCF_SELECT_OK lid.screw.02** and a zero exit status. This
checks the selected object and sidebar field. Check framing interactively.

```sh
python -B tools/open_blender.py build/cover/access-cover.blend --select lid.screw.02 --check
```

### Select from the sidebar

Copy a complete ID from the [offline catalogue](catalog.md) or the manifest's
`parts` list. Paste it into **PCF ID**. Matching uses the object's `pcf_id`
property, so a renamed object still works. Case matters. Surrounding whitespace
is ignored. The sidebar reads the current scene when you click a button.
Typing and pasting leave the selection unchanged.

- **Select** makes the match the only selected object. An empty group such as
  `lid` selects its mounting frame. Use **Isolate Branch** separately to inspect
  the attached parts.
- **Select & Frame** also frames the match in this 3D Viewport. In Camera
  View, selection still works. Leave Camera View and click again to frame the
  part without moving a scene camera.
- **Reveal Hidden Match** lets either button reveal the one matching object
  hidden with **H**, **Hide Inferred** or **Isolate Branch** in this view layer.
  The checkbox starts off. Revealing a match leaves other objects and render
  visibility unchanged.

Hidden or excluded collections, disabled objects and selection locks still
apply. Check the Outliner and Local View if the match is unavailable. A failed
lookup leaves your current selection intact. The search controls use temporary
window manager properties. They add no fields to the assembly or scene.

## Open a saved camera view

For a project with cameras, use the exact, case-sensitive **object name**
shown in the Outliner. The following example assumes your project contains
a camera object named `Camera.01`. Replace the path and name with your own.
Quote names containing spaces.

```sh
python -B tools/open_blender.py build/assembly.blend --camera "Camera.01"
```

The launcher sets the active scene camera for this session and enters
Camera View in the first 3D Viewport of the current window. This also works
when that viewport uses a local camera. With no 3D Viewport open, the scene
camera still changes. The launcher leaves the selection, frame and saved file
unchanged. Use a new filename if you want to save the camera choice.

Choose either `--camera` or `--select`. The camera name must identify one
camera object in the current scene. A camera data name or a PCF ID can differ
from its object name. If the camera is unavailable, inspect the active view
layer, collection visibility and Local View in the first 3D Viewport.

To check the scene camera without opening a window, append `--check`.
Look for **PCF_CAMERA_OK Camera.01** and a zero exit status. Background mode
checks the active scene camera and skips viewport filters and framing.

```sh
python -B tools/open_blender.py build/assembly.blend --camera "Camera.01" --check
```

## What the controls affect

The active object determines the part or branch. Selecting a group in the
Outliner lets you work on all of its attached parts together. A branch follows
the **current** parent hierarchy. The panel shows the **saved** mount parent
even while the object is detached.

| Control | Effect |
| --- | --- |
| Hide Inferred / Show Inferred | Change visibility for objects whose evidence is `inferred`. Every part of the example starts with the `example` label. |
| Isolate Branch | Reveal the active object and its current descendants and hide the remaining PCF objects. |
| Show All PCF | Reveal PCF objects in the current view layer, including inferred parts. |
| Split Shared Mesh | Copy the active mesh before editing one of several linked parts. Materials can still be shared. |
| Detach and Offset… | Preserve the current world orientation, release the parent and move along a local X, Y or Z axis. Attached children follow. Negative values reverse direction. Repeating the action adds another offset. |
| Restore Active | Restore one object's saved parent and local transform. A displaced parent stays in its current position. |
| Restore All… | After confirmation, restore the saved mounts of every PCF object in the active scene, including hidden parts. |
| Export Branch at Origin… | Open a file chooser for a GLB and its matching JSON manifest. |

Visibility controls use Blender's [per-view-layer hide state](https://docs.blender.org/api/current/bpy.types.Object.html?highlight=hide_get).
They leave other objects, collection restrictions and render settings alone.
**Show Inferred** can reveal parts outside an isolated branch. Use **Ctrl Z**
to undo a visibility or assembly edit. Undo does not remove exported files.

## Export and check a branch

Select the `lid` group, then click **Export Branch at Origin…**. Choose a
new path such as `build/cover/lid-review.glb`. The sidebar checks for both
`lid-review.glb` and `lid-review.json` before exporting. Choose a different
name if either already exists. For the complete lid, restore any separately
detached screws first.

The GLB places the active mounting frame at the origin. The JSON records the
original installed parent and world transform in glTF coordinates. A detached
lid retains its installation record. Ensure all parts you want to export are
visible and selectable. To exclude inferred parts, check **Omit Inferred** in
the file browser. The branch root must remain in the export.

Use the [audit](validation.md) to verify the branch against the installed
example. From the repository root in PowerShell, run the following commands.

```powershell
$env:PYTHONPATH = "src"
python -m pcf.audit build/cover/lid-review.glb build/cover/lid-review.json --installed build/cover/installed.json
```

The complete lid has ten nodes, including the group, the panel and eight
screws. This check compares mounting frames even when a screw's geometry
has changed. Review GLB custom properties and manifest fields before sharing
files. See the [rights notice](../NOTICE.md).

## Troubleshooting

- When working in a previously opened file, you can load the panel with
  **Text → Open** and **Alt P** in the Text Editor for inspection. This
  can leave the script text in a saved file. Use the launcher above to
  start [component editing](components.md) with a clean project. The
  component tool checks that no external or executable text blocks remain.
- If Blender cannot find the helpers, open the actual script from disk.
  Keep `pcf_panel.py` beside the `pcf_blend/` folder. Pasted text may lack a
  usable path. Restart Blender to switch between checkouts.
- Work on local, unconstrained PCF objects in the source `.blend` file.
  A manually duplicated object can have the same `pcf_id` as its original.
  Resolve duplicate IDs before using the tools.
- For an automated check in a separate process, run
  `python tools/run_blender.py --threads 1 tests/blender_panel_smoke.py`.
  It builds the cover in temporary storage, checks exact IDs and restricted
  visibility, edits and reassembles the cover, audits the exported branch and
  reopens the saved Blender file. Check viewport framing interactively with
  both `lid` and `lid.screw.02`.
- To check the interactive steps, cancel a detach dialog, undo a confirmed
  offset and cancel the export chooser. The first two checks should leave
  the screw seated and the last should create no files.
