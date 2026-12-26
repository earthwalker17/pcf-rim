# Edit a component in a small Blender file

Use Blender 4.5 LTS and the [background launcher](../tools/run_blender.py). Work from a trusted, installed PCF assembly you have permission to edit. Extraction loads the assembly once and creates a standalone `.blend` for each requested ID. Installation transfers one local mesh into a new copy of that exact assembly.

Keep the original file unchanged. The component records its SHA-256 digest, root ID and format version. A byte-for-byte copy of the original works. Saving a new revision changes the digest, even if the revision only changes a note. Extract again from that revision before editing. The digest catches mix-ups and stale files. It cannot authenticate an untrusted file.

## Extract one or several branches

Start with the [inspection cover](quickstart.md). Choose fresh output paths for each run.

```sh
python tools/run_blender.py blender/assembly_cli.py --sample build/cover
python tools/run_blender.py blender/component_cli.py extract build/cover/access-cover.blend --root lid build/cover/lid-edit.blend --root lid.screw.02 build/cover/screw-edit.blend
```

Each `--root` takes a stable PCF ID and one output filename. Obtain IDs with `blender/assembly_cli.py --open FILE --list` through the same launcher. All filenames must end in `.blend`. Existing outputs are refused.

| Output | Contents |
| --- | --- |
| `lid-edit.blend` | The lid group, cover panel, eight screws sharing one mesh, and the empty port mount. |
| `screw-edit.blend` | The second screw at its installed position. Empty port and lid mounts retain its parent chain. |

Mesh ancestors outside the selected branch become empty reference objects. Their geometry and materials stay behind. The branch keeps its internal mesh sharing and material slots, including the original local shader graphs. The tool rebuilds a simple scene with a fresh layout, leaving source collections, notes and unrelated objects behind.

Open the component with **Load UI** enabled to use the saved orthographic view. The tool frames the transformed mesh bounds and selects the branch. Parent anchors do not contribute to the view bounds. **Frame Selected** adjusts the zoom for a different window shape.

## Edit one part

1. Open `screw-edit.blend`, select the screw and enter **Edit Mode**. Select a few head vertices and move them a small amount along the local axis. Leave the origin and the object transform in place.
2. Return to **Object Mode** and save the component. Keep all IDs, parents, mounting frames, anchor objects and material slot names in their original order.
3. To edit a screw in `lid-edit.blend` instead, first use **Make Single User → Object Data** on that one screw, or use the [sidebar](sidebar.md) to split its mesh. Check that only the chosen screw changes. Use that component as the second input below.

```sh
python tools/run_blender.py blender/component_cli.py install build/cover/access-cover.blend build/cover/screw-edit.blend --id lid.screw.02 --out build/cover/working.blend
```

Open `working.blend` and inspect the fit. The selected screw has its own mesh. Seven screws still share the original mesh. The object name, parent and placement are preserved. If the original mesh had only one user, the replacement takes its name. For a shared mesh the original keeps its name and other users. The new private mesh gets a separate name.

The transfer uses the edited mesh’s local vertex coordinates, topology, mesh data layers and per-face material indices. The working copy always uses the original material datablocks. Shader edits in the component remain local previews. You may reassign faces among existing slots. Keep the slot names, count and order unchanged. New materials, altered shaders, objects, text blocks, scene settings and scripts from the component are excluded.

## Checks and limits

- Use a local, static PCF assembly of plain mesh objects and empty mounts. Restore detached or exploded parts first. The selected chain requires installed transforms, identity parent inverses, object parenting and mesh-level materials. Apply intended modelling operations before extraction or installation. Constraints, unapplied modifiers, animation data, vertex groups, shape keys, instances, empty material slots and object-level overrides are unsupported.
- The branch supports self-contained materials with local built-in nodes. Script nodes and dependencies on other datablocks such as images, external node groups or texture-coordinate objects are rejected. Ordinary internal text notes may remain in the full file. The launcher disables automatic script execution. Linked libraries, external text files and text registered as a module are refused. Only use trusted source files.
- The edited file must contain the original branch and its empty ancestor chain. Return a single-user mesh. Changes to other parts’ vertices, edges, polygon topology or material indices are rejected. An edit limited to UVs, normals, smoothing or shader settings does not count as a geometry change.
- The tool detects changed mounting transforms. It cannot distinguish a desired shape edit from accidentally moving vertices in Edit Mode. Check clearances, seams and any contact-point metadata after installation. Re-export the working copy and its placement manifest together using the [exchange workflow](validation.md).
- Budget temporary disk space for each staged branch and its compressed output, or for a new full working copy during installation. Branches are processed serially. The temporary transfer library contains one mesh with its materials removed. The original model is opened separately and supplies the material slots.

## Verification

```sh
python tools/run_blender.py --threads 1 tests/blender_component_smoke.py
```

The [smoke test](../tests/blender_component_smoke.py) uses only the public cover. It checks a mesh ancestor, an installed rotation, shared and independent mesh edits, first-open framing, material identity, retained source notes, and rejection of mismatched sources, extra geometry edits and displaced mounts. It expects `PCF_COMPONENT_OK` after reopening both working copies.

The [component command](../blender/component_cli.py) and Blender test use GPL-3.0-or-later. The [rights notice](../NOTICE.md) covers documentation and asset distribution. Extracting a file does not change its distribution rights.
