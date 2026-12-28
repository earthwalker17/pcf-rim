<!-- SPDX-License-Identifier: MIT -->

# Split an assembly and rebuild it from the modules

Use this when each part must appear in exactly one file. A kit holds one GLB
and one placement manifest per module, plus a `kit.json` index. Keep the
complete kit for a full rebuild. To [assemble selected modules](#assemble-selected-modules),
you only need the index and the chosen file pairs. Both workflows use the
public toolkit and the Python 3.10+ standard library.

## Try the access cover

Start in the checkout directory with the [sample export](quickstart.md) in
`build/cover`. If you need the sample, this first command creates it with
Blender. Skip that command if the sample is already present. The kit
commands run with Blender closed.

```sh
python tools/run_blender.py blender/assembly_cli.py --sample build/cover
```

Choose a new output directory. Supply the module roots in the order you want
them listed in the index. Include every scene root.

```sh
python tools/kit.py split build/cover/installed.glb build/cover/installed.json build/cover-kit --roots port lid lid.screw.03
```

Each node belongs to the nearest selected ancestor, counting itself. Labels
and ID prefixes have no effect on membership. The parent links determine the
following partition of the thirteen nodes in this example.

| Module | Contents | Nodes | Mesh objects |
| --- | --- | ---: | ---: |
| `port` | Base mounting frame, housing and seal | 3 | 2 |
| `lid` | Lid mounting frame, panel and seven screws | 9 | 8 |
| `lid.screw.03` | One screw | 1 | 1 |

Open a module by itself to inspect it at the origin. A root's `parent` is
`null` in its local manifest. Its `installed_parent` and `installed_world`
identify the original attachment. The GLB retains custom properties such as
`pcf_id` and `pcf_parent`. Each file contains the meshes and materials its
nodes use. If two modules need the same mesh, both carry its geometry.

## Assemble selected modules

For an editable Blender file made from the original assembly, follow
[Group selected regions in one file](components.md#group-selected-regions-in-one-file).

For the lid with all eight screws, select both `lid` and `lid.screw.03`.
The split above put the third screw in its own module. List the exact
`root` value of each desired module once. Find these IDs in `kit.json`
under `modules`. Choose new output names in an existing directory.

```sh
python tools/kit.py assemble build/cover-kit/kit.json build/lid-installed.glb --roots lid lid.screw.03
python tools/kit.py assemble build/cover-kit/kit.json build/base-and-screw.glb --roots port lid.screw.03
```

| Output | Contents | Nodes | Mesh objects |
| --- | --- | ---: | ---: |
| `lid-installed.glb` | Lid mount, panel and eight screws sharing one screw mesh | 10 | 9 |
| `base-and-screw.glb` | Base mount, housing, seal and one screw | 4 | 3 |

Each GLB opens in the original assembly's coordinates. Where the direct
parent is present, the original link is restored. In the second example
the screw's parent `lid` is absent, so the screw becomes a scene root.
Its matching JSON record has `parent: null` and `local` equal to `world`.
The original `installed_parent` and `installed_world` still describe its
mount on the lid. Applying that matrix again would move the screw twice.

When you select fewer than all the modules, the output JSON has a top-level field
`"pcf_placement": "installed_modules"`. With this marker,
[`pcf.audit --installed`](#verify-a-module-or-assembly) checks every world
matrix against the original and requires the original direct parent whenever
present. Even when a more distant ancestor survives, a missing direct parent
leaves a scene root. The same rule applies to inferred mounts.

On success the command prints a JSON summary with counts for `modules`,
`nodes`, `meshes` and `triangles` plus SHA-256 digests of both output files.
The mesh and triangle counts include every installed instance.

To use the first command on another computer, take the unchanged index,
`lid.glb`, `lid.json`, `lid.screw.03.glb` and `lid.screw.03.json` together
in one directory. Adjust the index path in the command. The tool checks
the index and selected files. The index includes names and mounting data
for omitted modules, so review it before sharing.

To check a partial assembly against the original, follow the
[geometry comparison](validation.md#compare-a-returned-part). Use the same
index and root IDs and add `--unchanged` or an explicit list of intended edits.

## Rebuild the complete kit

To rebuild, copy the entire kit directory to a new location if desired.
Choose a new GLB name in an existing folder. The following command writes
`restored.glb` and `restored.json`. It never opens the source assembly.

```sh
python tools/kit.py join build/cover-kit/kit.json build/restored.glb
```

The join restores original parents, root transforms, table order and
cross-module mesh sharing. It checks the reconstructed geometry bytes and
decoded metadata against the source digests. The two Boolean fields
`glb_byte_identical` and `manifest_byte_identical` also compare the complete
files, including whitespace. Unusual JSON formatting may change these flags
even when all data checks pass.

Listing every module in `assemble` also restores the original pair. The
full rebuild preserves the source manifest, including any omissions of
optional `installed_*` fields. Use the ordinary audit shown below for a
full rebuild and `join` when you need the byte comparison.

## Verify a module or assembly

Split reopens and audits each pair against the installed assembly before
writing `kit.json`. The [mount check](validation.md) with `--installed`
requires the original installation manifest. If you received only the kit,
omit `--installed` and its path to check the GLB against its matching JSON.
Run the following commands in PowerShell. On macOS or Linux, use
`export PYTHONPATH=src` for the first line.

```powershell
$env:PYTHONPATH = "src"
python -m pcf.audit build/cover-kit/lid.glb build/cover-kit/lid.json --installed build/cover/installed.json
python -m pcf.audit build/lid-installed.glb build/lid-installed.json --installed build/cover/installed.json
python -m pcf.audit build/base-and-screw.glb build/base-and-screw.json --installed build/cover/installed.json
python -m pcf.audit build/restored.glb build/restored.json
python -m unittest discover -s tests -p "test_kit*.py" -v
python -m unittest discover -s tests -p "test_compose.py" -v
```

To position a local module from `split` by hand, apply its root's column-major
`installed_world` once to the entire branch. Coordinates are in metres with
glTF Y up. Boxes and contact points in the individual sidecars use module
coordinates. The index lists the original mount, digest, counts and remapping
data for each member in `modules`. The one-based `index` follows the supplied
root order.

For a single GLB that excludes some branches and keeps the remaining parts
at their installed positions, use [partial assemblies](subsets.md).

## Supported inputs and limits

- For `split`, supply a complete installed assembly with one scene, stable IDs and one
  embedded GLB buffer. Use individual mesh parts and empty mounting groups.
  Each requested module must retain at least one mesh. An empty partition
  usually means all its geometry went to more specific roots.
- For `assemble`, select at least one module. Unknown IDs, duplicate IDs
  and missing or altered selected files are rejected. A new scene root
  must have a world transform that can be expressed without shear.
- Use static triangles with dense float positions, optional float normals,
  an optional pair of float texture coordinates per vertex in `TEXCOORD_0`,
  optional unsigned indices, one packed array per view and zero alignment
  padding. The [paint workflow](painting.md) prepares a compatible UV layer. Standard untextured materials and
  `KHR_materials_emissive_strength` are supported. Export without compression,
  interleaving, images, skins, morph targets, animations or merged batches.
- Use portable ASCII root IDs up to 60 characters, starting with a letter or
  digit. Subsequent characters may include periods, underscores and hyphens.
  Avoid trailing periods, Windows device names, `kit` and case-only duplicates.
  Keep the parent directory available. Existing destinations are refused.
- The reader holds metadata in memory and copies binary views in blocks.
  Allow disk space for the modules, including shared geometry, and one
  assembled output pair.
- Changing a member or its index invalidates the recorded checksums. Keep
  the original kit intact. For edits, use the [native component workflow](components.md)
  and split a new export. Checksums detect accidental changes. Verify a kit's
  origin separately and review custom metadata before distributing it.
