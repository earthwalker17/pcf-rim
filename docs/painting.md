<!-- SPDX-License-Identifier: MIT -->

# Paint one installed part

Use this workflow to put an independent marking on a single part, even
when several objects share its mesh. Each mesh gets its own non-overlapping
UV square. A small offline workbench links the drawing back to the surface.
You can keep an editable layer in Blender or embed the resulting colours in
a portable GLB.

| Task | Input | Output |
| --- | --- | --- |
| Unwrap the assembly | Installed PCF Blender file without UVs | New Blender project, GLB and installation JSON |
| Draw a guide | Audited UV0 GLB | Local HTML, PNG or editable SVG |
| Keep a separate paint layer | UV0 project and straight-alpha PNG | New Blender project with the PNG packed |
| Show the result in a glTF reader | UV0 GLB, installation JSON and the same PNG | New GLB with embedded RGB images and a new JSON |

The standard assembly, a paint copy and a [repeating finish](surfaces.md)
serve different purposes. Keep the standard files for future rebuilds.
Keep the UV0 copy and the original PNG to revise a marking.

## Make the cover and unwrap it

Use the [quick start](quickstart.md) to create the inspection cover. The
unmodified source is `build/cover/access-cover.blend`. Its exchange pair
is `installed.glb` and `installed.json` in the same directory. Use a fresh
output path for each command. Run from the project root with Blender 4.5
available. The host checks and optional GLB colour step use NumPy and
Pillow from the `surface` extra.

```powershell
python -m pip install -e ".[surface]"
python -B tools/run_blender.py --threads 1 blender/paint_cli.py build/cover/access-cover.blend build/paint/Paint.blend --export build/paint/Paint.glb --report build/paint/native.json
python -B -m pcf.paint_check build/cover/installed.glb build/paint/Paint.glb --native build/paint/native.json --blend build/paint/Paint.blend --out build/paint/corners.json
python -B tools/paint.py build/paint/Paint.glb build/workbench --part lid.screw.02
```

The native tool checks the source installation, writes one **PCF Paint**
UV layer per distinct mesh, then reopens the project. Each linked screw
keeps the same mapping. The first command in Blender refuses to replace
an existing UV layer. A partial run using `--id lid.screw.02` maps all
users of that mesh and leaves other data alone. Omit `--export` in a
partial run.

The host comparison reads both GLB files, their installation records and
the optional native check. It compares the oriented position and normal at
each triangle corner within each material. UV seams may require more
export vertices. The native record also binds each UV to the correct
position on the triangle. With `--blend` the reader checks that the
native file matches the recorded digest.

## Locate the surface

Open `build/workbench/index.html` from disk. This page uses local scripts
and a CPU preview. It needs no web server or GPU. Keep the whole directory
together. Only the data packet for the selected mesh needs to load.
The commands on the page assume the Blender project has the same stem
as the GLB. For absolute paths or names with shell metacharacters they
show the example names `Paint.blend` and `Paint.glb`. Adjust the paths
before applying the layer.

1. Type part of a name and press Enter. Select a screw, then click its
   head in the shaded view. The matching island lights up in the layout.
   **Frame island** magnifies that part of the drawing.
2. Click the layout to turn toward a surface. **Face detail** looks straight
   at the selected triangle. A notice indicates any nearer surface clipped
   from this view. **Whole** restores the three-quarter view. Neither action
   changes the mesh.
3. Use the checker pattern to examine the projection. Drag in the part view
   to change direction. In the layout, use the wheel or zoom buttons, then
   drag to pan. The arrow keys work in both views. A numbered field selects
   small islands that are hard to point at.
4. Choose the square resolution before painting. Export **SVG** for vector
   paths, **Lines** for a transparent guide or **Colour** for flat material
   colours. The SVG contains separate guides, hidden base colours and a
   group reserved for your artwork. The **Triangles** toggle also affects
   the line exports. The exported area is always the complete square.

For a scripted export, use Node.js 22 or newer with a trusted workbench.
The verification step rebuilds and compares every data file without
executing the scripts. The Node tool executes the local data scripts.
Keep the code and the source GLB from a trusted checkout.

```powershell
python -B -m pcf.paint_pack verify build/paint/Paint.glb build/workbench/data
node tools/paint-guide.cjs build/workbench/data lid.screw.02 build/paint/guide.svg 2048 --triangles
```

## Make the overlay

Draw in a new transparent layer. Leave the square intact, without cropping
or flipping. UV coordinates in this drawing start at the upper left, as
in glTF. Blender handles the vertical conversion. Hide the guide and export
a single still RGBA PNG in sRGB with straight alpha. An alpha of zero keeps
the old colour. An alpha of one replaces it. Intermediate values mix in
linear light. UVs follow the stored rows of pixels. The browser ignores
EXIF orientation for the preview. If an image editor displays a rotated
or mirrored version, apply the transform to the pixels and export a fresh
PNG without an orientation tag.

For a quick test select an island in the workbench and press **Fill island**.
Only pixel centres inside that island receive colour. **Erase** clears that
island on the layer. **Undo** walks back recent island edits.

Choose **Save transparent PNG**. Check the file in your downloads before
pressing **I have the PNG**. Until then, the workbench will ask before
discarding your edits. If you cancelled the download, you can save again.
A new edit always resets the confirmation. The workbench keeps edits in
memory for the current page only.

The preview
accepts square PNGs up to 4096 pixels per side and 80 MiB. The save command
excludes the guide, background and highlight. A browser can re-encode
colours on an imported PNG. Keep your original if you painted it elsewhere.

Put the chosen PNG in your working directory under the name
`lid.screw.02.overlay.png` for the examples below.

## Apply the layer

To keep the editable image and shader connections in a native project,
use the first command. To take a rendered colour map into a glTF reader,
use the second. Each operation starts from the same clean UV0 edition.

```powershell
python -B tools/run_blender.py --threads 1 blender/apply_paint.py build/paint/Paint.blend build/paint/Marked.blend --id lid.screw.02 --image lid.screw.02.overlay.png --report build/paint/marked-blend.json
python -B -m pcf.decal build/paint/Paint.glb build/paint/Marked.glb --id lid.screw.02 --image lid.screw.02.overlay.png --report build/paint/marked-glb.json
python -B -m pcf.audit build/paint/Marked.glb build/paint/Marked.json
```

The native version detaches the chosen instance if needed, copies its
materials and mixes the PNG into the base colour of a directly connected
Principled BSDF. The original source image, including any metadata, is
packed in the file. Check it before sharing. The background job reopens
the result and checks the packed bytes and remaining instances.

The portable version composites the PNG over each affected colour factor,
embeds RGB8 textures and preserves the original opacity and surface factors.
Only shared mesh and material records that need a separate finish are
duplicated. The source geometry buffer stays byte-for-byte intact. Keep
the new JSON beside the GLB because per-part material names can change.
For a [kit](kit.md), split the plain UV0 pair before applying the image.
The [inspector](inspection.md#keep-embedded-finishes) can extract a
painted part from the baked GLB together with its embedded colours.
Use a PBR reader to see the paint. A baked or packed result can include
artwork with its own licence.

## Return an edited shape

For a [native component](components.md) or [combined edit](merge.md), start
with the untextured UV0 Blender file and keep its active `PCF Paint` layer.
A declared geometry edit may include an updated layout. Recheck the guide
against the new geometry before painting. A change exclusively to UVs does
not register as a geometry edit. When using `--onto`, a selected part with
UVs must still have the original layout from the extraction source.
Apply your overlay to the returned working copy after fitting its geometry.

## Layout limits

- A UV square belongs to **one mesh**. Independent meshes can occupy
  the same region of their respective squares. Use a different paint image
  per mesh. This layout cannot be used as a shared whole-model light map.
- Each chart is a planar projection or an isolated face. Sharp bends and
  narrow slivers can require extra seams. A numerically unstable polygon
  can receive a separate convex outline. The native report counts these
  fallback faces. The colour preview is a drawing aid with simplified lighting.
- The UV reader checks finite coordinates, positive areas and overlapping
  interiors after converting to Blender's V direction. Touching boundaries
  are allowed. A valid triangle can occupy less than one texel. Increase
  resolution, adjust that layout in Blender or use the vector guide.
- Use a plain paint GLB with one UV set for layout checks. The kit preserves packed UV bytes. The
  [change reader](validation.md#compare-a-returned-part) reports changes to
  `texcoords` as well as geometry. Applying a PNG is a separate material
  edit. The original assembly remains available for further edits.
