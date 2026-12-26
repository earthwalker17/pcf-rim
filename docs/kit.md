<!-- SPDX-License-Identifier: MIT -->

# Split an assembly and rebuild it from the modules

Use this when each part must appear in exactly one file. A kit holds one GLB
and one placement manifest per module, plus a `kit.json` index. Keep those
files together. A recipient can reconstruct the installed assembly with the
public toolkit and Python 3.10 or later, using only the standard library.

## Try the access cover

Start in the checkout directory with the [sample export](quickstart.md) in
`build/cover`. If you need the sample, this first command creates it with
Blender. The kit commands run with Blender closed.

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

## Verify a module

Split reopens and audits each pair against the installed assembly before
writing `kit.json`. To repeat the [mount check](validation.md) in PowerShell,
run the following commands. On macOS or Linux, use `export PYTHONPATH=src`.

```powershell
$env:PYTHONPATH = "src"
python -m pcf.audit build/cover-kit/lid.glb build/cover-kit/lid.json --installed build/cover/installed.json
python -m pcf.audit build/restored.glb build/restored.json
python -m unittest discover -s tests -p "test_kit.py" -v
```

To position a module by hand, apply its root's column-major
`installed_world` once to the entire branch. Coordinates are in metres with
glTF Y up. Boxes and contact points in the individual sidecars use module
coordinates. The index lists the original mount, digest, counts and remapping
data for each member in `modules`. The one-based `index` follows the supplied
root order.

For a single GLB that excludes some branches and keeps the remaining parts
at their installed positions, use [partial assemblies](subsets.md).

## Supported inputs and limits

- Supply a complete installed assembly with one scene, stable IDs and one
  embedded GLB buffer. Use individual mesh parts and empty mounting groups.
  Each requested module must retain at least one mesh. An empty partition
  usually means all its geometry went to more specific roots.
- Use static triangles with dense float positions, optional float normals,
  optional unsigned indices, one packed array per view and zero alignment
  padding. Standard untextured materials and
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
