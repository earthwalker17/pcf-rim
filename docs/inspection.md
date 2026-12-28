# Inspect parts and subassemblies offline

Use [tools/inspect.html](../tools/inspect.html) to inspect a PCF module at its stored pose. Download or check out the repository before opening that file in a desktop browser. The HTML page needs its neighbouring CSS and JavaScript files. This tool reads local files in the browser and works without a server.

![A socket screw selected in the local viewer, with its part ID, dimensions and mounting group](../assets/inspector.png)

## Try the inspection cover

In the standalone viewer, click **Try inspection cover**. Keep the `assets` folder next to `tools` for this option. Save the original pair with the top **GLB** and **JSON** buttons. The [sample data](../assets/manifest.json) is by PCF Rim contributors under CC BY-NC 4.0. The demo can also run without WebGL 2 by selecting individual parts in the list.

To build a new copy, follow the [public example](quickstart.md), then open the viewer and drop these two files together.

- `build/cover/installed.glb` provides the geometry.
- `build/cover/installed.json` preserves the original mounting frames. You can also attach it after opening the GLB.

Search for `lid.screw.02` or click the screw in the view. To see its head shape, choose **Isolate** and turn off **Highlight**. The dimensions refer to axis-aligned bounds in the loaded scene, in metres. Each material slot is listed by name. Choose **Clay** for a neutral relief study. **Evidence** colours a part by the kind of reference recorded for it.

| Control | Result |
| --- | --- |
| Drag in the view | Orbit the camera about the model |
| Shift + drag | Pan |
| Scroll or pinch | Zoom |
| Camera buttons | Fit one of six orthographic views |
| Click or tap a surface | Select the closest visible mesh |
| Filter the list | Find an ID, material, or reference |
| Hide a selected mesh | Inspect a concealed surface |
| Show all | Return hidden parts to view |

The camera looks at the front from glTF +Z. Left is the assembly’s +X side. The model and its installation frames stay fixed. Lighting is an inspection aid. The viewer uses a metallic-roughness approximation and emission, with a selection highlight separate from the material colour. WebGL 2 powers the assembly view.

## Save six views of one part

Select a mesh in the list and click **↓ Six views**. The PNG shows front, left, back, right, top and oblique projections of that mesh. Each panel is centred independently. The scale bar in metres applies to all six panels. The width and height labels measure the projected extents of the triangle vertices. The bounds table in the inspector uses transformed bounding boxes and can be larger.

These stills always use the complete mesh in its orientation in the loaded file. Highlighting, a cut plane or hiding other parts will leave the image unchanged. No placement JSON is needed to save this sheet.

On a computer without WebGL 2, select a part in the list. The CPU renders one still at a time. Use the camera buttons to switch direction. Each on-screen view fits the selected part to the window. The PNG keeps a common scale. The list, section drawings and paired exports remain available. Very dense single meshes or overlapping triangles can exceed the drawing budget. Open a smaller file or separate the geometry in Blender if a still cannot be drawn.

## Look inside a part

1. In the installed example, choose **Show all**, select `lid.panel` and click **Section**. Choose **Y** and type `0.62` metres. Reverse the side until the control shows **Y ≥**.
2. Orbit the view. The removed side is also excluded from picking, so you can click an exposed surface. Use the slider to follow a seam, or **Centre** to move the plane through the selected mesh's bounding box. This uses the combined bounds when the selection is hidden or empty.
3. Choose **Draw section**. The drawing shows intersections with visible meshes only. Use the part menu to highlight a line set, then **Inspect part** to find that mesh in the assembly. **Enlarge** lets you pan across the drawing by scrolling. Download SVG for layout work and JSON for measurements. This part of the tool also works without WebGL.
4. Click **Section** again to remove the plane. Model exports always contain whole parts. A section never changes the source or the mounting records.

![Section through the cover, two screws, seal and frame, with the panel highlighted in orange](../assets/cover-section.svg)

### Repeat a section from the command line

Node.js 22 or newer can write the same files to a new directory. Run these commands from the repository root after building the example.

```sh
node tools/section.cjs build/cover/installed.glb build/cut --axis Y --at 0.62 --keep high --highlight lid.panel
node tools/section.cjs build/cover/installed.glb build/screw --axis X --branch lid --through lid.screw.02
```

The first drawing highlights the panel among five cut parts. The second keeps the panel assembly at its installed origin and centres the plane on screw 02. The `--through` command and **Centre** button both use the full precision of the bounds midpoint. Intermediate slider steps are rounded to ten significant digits. Pick `--at` for an explicit plane, including negative levels. The default `--keep low` retains smaller coordinates. The observer looks in from the removed side. A named `--highlight` must have lines at that level.

Both tools use the open file's glTF scene coordinates in metres, Y up. A module saved at its own origin has a different frame from the installed assembly. In `section.json`, `axis` is 0, 1 or 2 for X, Y or Z, `level` is the cutting coordinate and `side` is −1 for low or +1 for high. Each entry in `parts` contains an ID and segments `[u1, v1, u2, v2]` along the signed `right` and `up` axes. These coordinates use the file origin. The SVG ticks are relative to the centre identified in its footer. Full-precision grid origins are stored as `data-origin-u` and `data-origin-v`.

The section follows triangle surfaces. It adds no caps and may contain gaps or coincident lines. A point contact has no length and is omitted. Shared interior edges on a coplanar patch are suppressed. The drawing limit is 65,536 segments, including pending edges. Isolate a smaller branch when needed.

## Save and verify

With the part selected, use **Save part** to save the GLB and JSON separately. For the example below, place the downloads together under `build`. If the browser adds duplicate-name suffixes, give them the same stem first.

```powershell
$env:PYTHONPATH = "src"
python -B -m pcf.audit build/part-lid.screw.02.glb build/part-lid.screw.02.json --installed build/cover/installed.json
```

Load the new pair in the viewer or open the GLB in a modelling tool. The extracted node sits at its own origin. The sidecar retains `installed_world` and `installed_parent` for placement in the full assembly. Check those records against a trusted original before reusing a mount. For editing a native Blender component and returning it to the source, use the [component workflow](components.md). For a whole branch or a kit with no duplicate parts, use [the kit tools](kit.md).

## Export the panel with all eight screws

1. Open the two `installed` files and select `lid.screw.02`. Expand **Subassembly** in the details panel.
2. Choose `lid` in the list of ancestors. **Isolate branch** displays nine meshes and limits the list to those parts. Turn off **Visible only** to browse the hidden items. Choose **Show all**, then **Hide branch** to remove the panel and screws and expose the base. Click **Show all** to inspect the complete cover again.
3. Use **Save branch** to download `branch-lid.glb` and `branch-lid.json`. Open the pair in a second inspector. The mounting group and all nine mesh nodes are present. The eight screws still share one mesh.
4. To verify the exported branch against the original, put it in `build` and run the following command.

```powershell
$env:PYTHONPATH = "src"
python -B -m pcf.audit build/branch-lid.glb build/branch-lid.json --installed build/cover/installed.json
```

The branch starts at the chosen root's local origin. Its children keep their local transforms, including nested groups and mesh parents. The JSON preserves each node’s installation record. To reinstall the entire branch, use the recorded installation transform on its root once.

The menu follows parent links in the active GLB. Hidden descendants in the file belong to the export. A branch opened from a kit file is limited to that file’s members. Load the installed assembly to include descendants in other modules. Use [partial exports](subsets.md) when you want to omit particular branches.

## Combine parts from different branches

Use **Combine** beside the search field in **Parts**. The checkboxes start with the meshes active in the view, taking account of hiding and isolation. A clipped surface still represents a whole mesh.

1. Open the two installed cover files. Click **Combine** and **Clear**.
2. Filter by `=port.frame` and click **Add matches**. Repeat for `=lid.screw.02` and `=lid.screw.03`. The equals sign makes an ID match exact. Searches are case insensitive. Changing the search preserves earlier choices.
3. Delete the text in the filter field. **Clear** would remove all checks. Turn on **Checked only** and confirm you see the frame and both screws. Download GLB and JSON in this dialog. Keep both files together under `build`.
4. Use **Show checked** to see the three meshes in context. **Show all** resets the view. If you reopen **Combine**, the initial checks follow the new view. **From view** restores the checks present when the dialog opened. **Add matches** and **Remove matches** work across every page of results.

Reopen the pair in another viewer or check the installation from the command line.

```powershell
$env:PYTHONPATH = "src"
python -B -m pcf.audit build/selection-3.glb build/selection-3.json --installed build/cover/installed.json
```

The example gives five nodes, three parts and two distinct meshes. The frame and both screws keep their mutual spacing and the screws still share geometry. The other nodes, `port` and `lid`, are mounting groups.

A set stays in the open file’s coordinates. A kit member can use a different origin from the full assembly. Start in the installed file to combine parts from different kit members. Unchecked ancestors needed to locate selected parts remain as empty groups. Their own surfaces, material assignments, weights and contact points are omitted. Their bounds describe the retained descendants. Use **Save branch** for a complete subtree at its root, or **Save part** for one mesh at the origin.

## Input profile

Use static PCF exports with individually identified mesh nodes. The inspector accepts indexed triangles, shared meshes, multiple primitives and one UV set. It keeps positions, normals, indices and any UV0 and tangent streams. It supports standard PBR factors, emissive strength and scalar clearcoat settings. Split a virtual instance with the [Blender tools](sidebar.md) first. Keep the assembly and manifest together. The viewer cannot recover installation metadata lost before export.

### Keep embedded finishes

1. Build the [finished cover](surfaces.md#try-the-inspection-cover). Drop `build/finish/cover.glb` and `build/finish/cover.json` together. The same procedure works on a [baked paint copy](painting.md).
2. Choose `lid.panel` and save both part files. To keep the eight screws too, choose the `lid` branch and save its pair. In a file you open yourself, the selected surfaces carry their maps automatically. Filename stems stay the same as in the standard walkthrough. Keep different versions in separate folders.
3. Import the downloaded GLB into Blender and use **Material Preview**. The browser view and PNG sheet use material factors alone. A white multiplier on a painted surface can make that area look white in the inspector. The GLB keeps the original image bytes, sampler settings and material bindings needed by those meshes. Any unused maps are removed.

Some local catalogues supply both standard and textured versions of a module. **Export textured GLB** appears only for those entries. Enable it and wait for **PBR ready** before downloading either file. The module, part, branch and combination controls add `-pbr` to the names of both files. If a map is missing, use **Retry** or clear the checkbox for the standard version. Choosing another module clears the option. The native Blender link and the inspection view always stay on the original version.

The supported maps are base colour, metallic-roughness and tangent-space normals. Use the embedded non-interlaced RGB8 PNGs produced by the PCF writers, up to 8192 pixels per axis. Export checks the PNG chunk layout, dimensions and CRCs without decoding pixels. Keep the standard pair for lossless kit assembly. For unique labels, start the [paint workbench](painting.md) from a clean paint layout. The tiled finish can reuse the same UV area many times.

Use one module at a time on a shared-memory device. The viewer never retrieves external buffers or textures. Skinning, animation, compressed geometry and other extensions are outside this profile.

### Preview an installed set from a catalogue

A local catalogue can open a generated combination in a new tab. The top
**GLB** and **JSON** controls save the entire combination as it was opened.
Use **Combine** to take a smaller set. **Show all** restores only meshes in
the open file. The link remembers the assembly and the active part. Keep
the sidecar with the GLB to retain installation records.

For catalogue authors, the optional `PCFLibrary.derive(key)` hook handles
keys outside the fixed unit list. Resolve only a known recipe and return
`{key, title, read}`, where `read()` supplies an installed `{glb, manifest}`
pair. A recipe can call `PCFExtract.visible` on the original assembly and
a verified list of mesh IDs. The result can also include an asynchronous
`readFinish(stillCurrent)` function returning a matching textured GLB as an
`ArrayBuffer`. Check `stillCurrent()` between file reads so a cancelled
request releases its memory promptly. Store the recipe separately from the byte
buffers. The menu keeps only the last generated entry. Use a short filename
stem for each key, reject malformed recipes and never use fragment text as
a filesystem path. The stand-alone viewer has no library and opens local
files directly.

## Run the checks

Use Node.js 22 or newer. The synthetic cases are independent of the example and require no package installation.

```sh
node --test --test-concurrency=1 tests/inspect-render.test.cjs tests/inspect-proof.test.cjs tests/inspect-extract.test.cjs tests/inspect-mapped.test.cjs tests/inspect-section.test.cjs tests/section.test.cjs tests/inspect-selection.test.cjs
```

The tests cover transforms, instances, six static projections, depth picking on both sides of a plane, section lines and files, material, image and geometry checks, single-part, branch and multi-part exports, invalid input, and renderer lifecycle. To check actual shader compilation and download behaviour, run the inspection cover walkthrough in a browser as well.
