<!-- SPDX-License-Identifier: MIT -->

# Edit a component in a small Blender file

Use Blender 4.5 LTS and the [background launcher](../tools/run_blender.py). Work from a trusted, installed PCF assembly you have permission to edit. Extract a branch, partition the whole assembly or [group selected regions in one file](#group-selected-regions-in-one-file). Each command opens the source once. The install command transfers one local mesh into a new copy of that exact assembly. To [merge several edits](merge.md) from the same revision or reuse them in a scene with lighting, run the separate merge command.

Keep the original file unchanged. The component records its SHA-256 digest, root ID and format version. A byte-for-byte copy of the original works. Saving a new revision changes the digest, even if the revision only changes a note. Extract again from that revision before editing. The digest catches mix-ups and stale files. It cannot authenticate an untrusted file.

Close or pause other writers to the input files. The component, piece and
merge commands compare file digests around the final copy. If the source
changes at a checkpoint, the command stops and attempts to withdraw the
outputs it created. It uses exclusive creation for new files. These checks
do not lock the source, make a batch of writes atomic or cover a power loss.

## Prepare a scene with complex materials

If a local PCF assembly uses a node group, a coordinate object or a texture
image, direct extraction may report an unsupported dependency. Use
[prepare_edit.py](../blender/prepare_edit.py) once on that scene. It builds
a plain source for geometry work. Here is the complete round trip on the
[inspection cover](quickstart.md). You can use the same commands with a
lit version of the cover and its own copy of the materials.

```sh
python tools/run_blender.py --threads 1 blender/prepare_edit.py build/cover/access-cover.blend build/edit-base.blend
python tools/run_blender.py --threads 1 blender/component_cli.py extract build/edit-base.blend --root lid.screw.02 build/one-screw.blend
```

Open `one-screw.blend`, change the screw in Edit Mode, return to Object
Mode and save as `build/one-screw-v2.blend`. Leave the original scene and
`edit-base.blend` unchanged. The new working copy takes its lighting and
shaders from the scene after `--onto`.

```sh
python tools/run_blender.py --threads 1 blender/merge_edits.py build/edit-base.blend --edit build/one-screw-v2.blend lid.screw.02 --onto build/cover/access-cover.blend --out build/assembled-v2.blend
```

The preparation step keeps registered meshes, empty mounts, PCF metadata,
slot names and their order. It checks the saved copy's vertex and face
data, linked instances, UVs, attributes and viewport colours. The plain
materials use diffuse colour, roughness and metallic value from Blender's
material properties. Their appearance can differ from the node graph.
The plain scene omits lighting, cameras, notes, shader trees and the
original collection layout. Each component must come from that exact copy.
A second run creates a separate editing source.

Choose a new path for each result. Full assembly preparation and the final
[merge](merge.md) both need enough memory to open the original file. The
ordinary static mesh and installation checks below still apply.

## Extract one or several branches

Use the [inspection cover](quickstart.md) in `build/cover`. If you already
made the sample, keep the exact source file used for extraction. The
`--sample` command protects previous examples by checking for existing
outputs first. For a first run, use a fresh directory. Choose new output paths for each extraction.

```sh
python tools/run_blender.py blender/component_cli.py extract build/cover/access-cover.blend --root lid build/cover/lid-edit.blend --root lid.screw.02 build/cover/screw-edit.blend
```

Each `--root` takes a stable PCF ID and one output filename. Obtain IDs with `blender/assembly_cli.py --open FILE --list` through the same launcher. All filenames must end in `.blend`. Existing outputs are refused.

| Output | Contents |
| --- | --- |
| `lid-edit.blend` | The lid group, cover panel, eight screws sharing one mesh, and the empty port mount. |
| `screw-edit.blend` | The second screw at its installed position. Empty port and lid mounts retain its parent chain. |

Mesh ancestors outside the selected branch become empty reference objects. Their geometry and materials stay behind. The branch keeps its internal mesh sharing and material slots, including the original local shader graphs. The tool rebuilds a simple scene with a fresh layout, leaving source collections, notes and unrelated objects behind.

Open the component with **Load UI** enabled to use the saved orthographic view. The tool frames the transformed mesh bounds and selects the branch. Parent anchors do not contribute to the view bounds. **Frame Selected** adjusts the zoom for a different window shape.

## Divide the whole assembly into separate regions

Use `partition` when every part should have exactly one owner. Supply a new directory and include every top-level PCF root. Group and mesh IDs both work. The command processes roots in the order given. Each ID belongs to its nearest listed ancestor, including itself. Ownership follows the installed parent chain and is independent of the order of the arguments.

```sh
python tools/run_blender.py blender/component_cli.py partition build/cover/access-cover.blend build/kit --roots port lid lid.screw.02
```

| File in `build/kit` | Owned IDs | Extra empty mounts |
| --- | --- | --- |
| `port.blend` | `port`, `port.frame`, `port.seal` | None |
| `lid.blend` | `lid`, `lid.panel`, seven screws sharing one mesh | `port` |
| `lid.screw.02.blend` | `lid.screw.02` | `port`, `lid` |

These three regions own all 13 PCF IDs and all 11 mesh objects in the example. For comparison, the two `extract` outputs above both include the second screw. To count owned objects, skip empties tagged `pcf_component_anchor`. The anchors carry only installation data. Appending every object from every file would duplicate mount IDs. Use the full assembly for the combined hierarchy.

The tool uses each ID as a filename. Use distinct ASCII PCF IDs that differ even after case folding. Directory separators, trailing dots and Windows device names are rejected. If the chosen cuts leave a region with only groups, its viewport shows the owned mount origins. A mount-only region has no geometry to install.

Each partition file records the IDs where ownership passes to the next regions in `pcf_component_cuts`. The scene also stores a digest of its owner ID, source digest, members, anchors and cuts. Keep this metadata intact. During installation the tool applies the same cuts to the original assembly and compares the resulting membership, transforms and other meshes. The other region files are unnecessary for this step.

After editing the screw in its own region, return it to a fresh copy of the original assembly.

```sh
python tools/run_blender.py blender/component_cli.py install build/cover/access-cover.blend build/kit/lid.screw.02.blend --id lid.screw.02 --out build/cover/from-kit.blend
```

## Group selected regions in one file

Use `group` to edit the second screw alongside the frame and seal while
leaving the panel and the other seven screws out of the file. Start with
the [public cover](quickstart.md) and a fresh output name. You can skip
the `partition` step.

```sh
python tools/run_blender.py blender/component_cli.py group build/cover/access-cover.blend build/subset.blend --regions port lid lid.screw.02 --roots port lid.screw.02
python tools/open_blender.py build/subset.blend --select lid.screw.02
```

- `--regions` defines the complete partition, including every top-level
  root. Each object belongs to the first region ID encountered as you
  follow the parent chain up from that object.
- `--roots` chooses which of those regions to include. List each exact
  ID once per option. The order within each list has no effect.

The resulting file has three meshes (`port.frame`, `port.seal` and
`lid.screw.02`) at their installed positions. The two empty mounts
`port` and `lid` preserve the screw's parent chain. Keep both empties and
the component metadata intact.

With only `lid.screw.02` selected, enter Edit Mode and move a few screw
head vertices slightly along local Y. Leave the origin and object transform
in place. Return to Object Mode and save `build/subset.blend`. To install
that edit in a fresh copy of the complete assembly, run the following command.

```sh
python tools/run_blender.py blender/component_cli.py install build/cover/access-cover.blend build/subset.blend --id lid.screw.02 --out build/from-subset.blend
```

[Check the complete assembly](#confirm-the-exported-edit) using `build/from-subset.blend`.
To return several changes, use [merge](merge.md#declare-all-geometry-changes)
with one `--edit FILE ID` per changed mesh. You can combine this file with
other components from the same unchanged source.

The selection must contain geometry and share a common ancestor. The tool
retains empty mounts on the paths to the lowest common ancestor. It rejects
a selection that needs an omitted mesh on one of those paths. Include the
mesh's region to keep that link. Ancestors above the common root become
empty reference anchors. For a static view spanning separate trees or
skipping an intervening mesh, [assemble selected GLB modules](kit.md#assemble-selected-modules).

## Edit one part

Open the extracted lid with screw 02 selected. The launcher registers the
[sidebar](sidebar.md) for this session.

```sh
python tools/open_blender.py build/cover/lid-edit.blend --select lid.screw.02
```

1. With only `lid.screw.02` selected, use **Split Shared Mesh** or **Object → Relations → Make Single User → Object Data**. The other seven screws should still share their mesh.
2. Enter **Edit Mode**. Select a few head vertices and move them slightly along local Y. Leave the origin and object transform in place.
3. Return to **Object Mode** and save `lid-edit.blend`. Keep the IDs, parents, mounting frames, anchor objects and material slot order intact.

Opening a script with **Text → Open** can leave an external text data-block in the saved file. The component tool refuses files with those dependencies. Launching the panel as above avoids adding the text block. If you already opened the script in the Text Editor, remove its text data-block before saving the component. Keep automatic script execution disabled.

Pass the file you edited as the second input to `install`. If you worked
on the isolated screw in `screw-edit.blend`, use that file in place of
`lid-edit.blend`. The isolated screw already has its own mesh.

```sh
python tools/run_blender.py blender/component_cli.py install build/cover/access-cover.blend build/cover/lid-edit.blend --id lid.screw.02 --out build/cover/working.blend
```

Open `working.blend` and inspect the fit. The selected screw has its own mesh. Seven screws still share the original mesh. The object name, parent and placement are preserved. If the original mesh had only one user, the replacement takes its name. For a shared mesh the original keeps its name and other users. The new private mesh gets a separate name.

The transfer uses the edited mesh’s local vertex coordinates, topology, mesh data layers and per-face material indices. The working copy always uses the original material datablocks. Shader edits in the component remain local previews. You may reassign faces among existing slots. Keep the slot names, count and order unchanged. New materials, altered shaders, objects, text blocks, scene settings and scripts from the component are excluded.

When a part has UV layers, keep their names and order. The installer checks
the layers again after reopening the working copy. With [PCF Paint](painting.md),
keep one active render layer named `PCF Paint`. Geometry edits can include
a new layout. The tool checks the triangle corners of the edited mesh for
inverted, collapsed or overlapping UVs. Inspect the fit of any pre-existing
artwork before using it on a changed layout.

The installer keeps any recorded contact points on the original object.
It warns when a returned mesh has `pcf_contacts`. For a sole or foot pad,
export the installed assembly and [check its floor faces](support.md#measure-the-projected-triangles)
with `python -m pcf.footprint path/to/working.glb`. A matching manifest
alone cannot show whether those points still touch the edited surface.

## Confirm the exported edit

Choose the check for the working copy you created. Both examples assume
only screw 02 changed. Set `$env:PYTHONPATH = "src"` in PowerShell or
`export PYTHONPATH=src` in a POSIX shell.

For the [grouped regions](#group-selected-regions-in-one-file), export
the full assembly after installation. The [geometry comparison](validation.md#compare-a-returned-part)
should report ten unchanged parts.

```sh
python tools/run_blender.py blender/assembly_cli.py --open build/from-subset.blend --export build/from-subset.glb
python -m pcf.changes build/cover/installed.glb build/from-subset.glb --expect lid.screw.02
```

For the [extracted component](#edit-one-part), check the complete lid
branch from `working.blend`. Expect eight unchanged parts.

```sh
python tools/run_blender.py blender/assembly_cli.py --open build/cover/working.blend --root lid --origin --export build/cover/working-lid.glb
python -m pcf.changes build/cover/installed.glb build/cover/working-lid.glb --root lid --expect lid.screw.02
```

A missing edit also fails the check. This can happen if the export
command opened the original scene.

The native installation rules above and the exported comparison answer
different questions. The installer permits new face assignments within
existing slots and requires a mesh edit beyond a change of shading alone.
The comparison examines packed arrays, including exported normals. It
requires each primitive to keep its original material and order. Use the
same exporter settings on both sides and check intentional changes to
material grouping separately.

## Checks and limits

- Use a local, static PCF assembly of plain mesh objects and empty mounts. Restore detached or exploded parts first. The selected chain requires installed transforms, identity parent inverses, object parenting and mesh-level materials. Apply intended modelling operations before extraction or installation. Constraints, unapplied modifiers, animation data, vertex groups, shape keys, instances, empty material slots and object-level overrides are unsupported.
- The branch supports self-contained materials with local built-in nodes. Script nodes and dependencies on other datablocks such as images, external node groups or texture-coordinate objects are rejected. Ordinary internal text notes may remain in the full file. The launcher disables automatic script execution. Linked libraries, external text files and text registered as a module are refused. Only use trusted source files.
- The edited file must contain the original branch and its empty ancestor chain. Return a single-user mesh. Changes to other parts’ vertices, edges, polygon topology, UVs or material indices are rejected. An edit limited to UVs, normals, smoothing or shader settings does not count as a geometry change.
- The tool detects changed mounting transforms. It cannot distinguish a desired shape edit from accidentally moving vertices in Edit Mode. Check clearances, seams and any contact-point metadata after installation. Re-export the working copy and its placement manifest together using the [exchange workflow](validation.md).
- Budget temporary disk space for each staged branch and its compressed output, or for a new full working copy during installation. Branches are processed serially. The temporary transfer library contains one mesh with its materials removed. The original model is opened separately and supplies the material slots.

## Verification

```sh
python tools/run_blender.py --threads 1 tests/blender_component_smoke.py
python tools/run_blender.py --threads 1 tests/blender_group_smoke.py
python tools/run_blender.py --threads 1 tests/blender_prepare_edit_smoke.py
```

The [smoke test](../tests/blender_component_smoke.py) uses only the public cover. It checks branch sharing, first-open framing, a rotated installation, material identity and note retention. It also divides the cover among nested roots, verifies unique ownership, and returns an edit from a mesh with a cut child. Unsafe filenames, changed boundaries, external script links, stale sources, extra geometry edits and displaced mounts must fail. A successful run prints `PCF_COMPONENT_OK`.

The [group test](../tests/blender_group_smoke.py) checks the combined component workflow. A successful run prints `PCF_GROUP_OK`.

The [studio test](../tests/blender_prepare_edit_smoke.py) prepares a cover with a material that refers to an object through a shader group. It edits one of eight shared screws, merges it back and reopens the result with the group's reference, UVs, seams, custom properties, camera and notes intact.

The [component command](../blender/component_cli.py) and Blender tests use GPL-3.0-or-later. The [rights notice](../NOTICE.md) covers documentation and asset distribution. Extracting a file does not change its distribution rights.
