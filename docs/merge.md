<!-- SPDX-License-Identifier: MIT -->

# Install several edits together

Use [merge_edits.py](../blender/merge_edits.py) when two or more edits were
made independently from the same installation. It also accepts a single
edit. The optional `--onto` argument applies those edits to a compatible
copy with its own materials, lights and cameras.

If your only source is a studio scene with object-dependent materials,
[prepare an editing source](components.md#prepare-a-scene-with-complex-materials)
first. Pass that same file to extraction and merge. Use the studio scene
as the `--onto` destination.

## Edit two screws in separate files

Begin with the [public cover](quickstart.md) and keep its
`access-cover.blend` unchanged. Run the following command from the checkout
root with fresh filenames.

```sh
python tools/run_blender.py blender/component_cli.py extract build/cover/access-cover.blend --root lid.screw.02 build/second.blend --root lid.screw.05 build/fifth.blend
```

Open the two component files one at a time. In each file, choose the
screw and use Edit Mode to change the head geometry. For a visible test
select all vertices and scale slightly along local Y. Use a different
scale in each file. Return to Object Mode before saving. Keep the object
transform, origin, mounting empties, slot names and slot order intact.

```sh
python tools/run_blender.py blender/merge_edits.py build/cover/access-cover.blend --edit build/second.blend lid.screw.02 --edit build/fifth.blend lid.screw.05 --out build/two-changes.blend
```

The result has two independent screw meshes. The other six screws still
share one mesh. Export the full assembly and [check both edits](validation.md#compare-a-returned-part).
Set `$env:PYTHONPATH = "src"` in PowerShell or `export PYTHONPATH=src` in a POSIX shell.

```sh
python tools/run_blender.py blender/assembly_cli.py --open build/two-changes.blend --export build/two-changes.glb
python -m pcf.changes build/cover/installed.glb build/two-changes.glb --expect lid.screw.02 --expect lid.screw.05
```

Expect two changed parts and nine unchanged parts. Open the resulting GLB
and JSON in the [offline inspector](inspection.md) to check the fit. The
comparison also checks materials, so use the original finishes for this test.

## Reuse the changes under different lighting

For a self-contained test, save a copy of the original `access-cover.blend`
as `build/studio.blend`. In the studio file, change the roughness or colour
of an existing material, keep its name, and add a camera and an area light.
Save in Object Mode.

```sh
python tools/run_blender.py blender/merge_edits.py build/cover/access-cover.blend --edit build/second.blend lid.screw.02 --edit build/fifth.blend lid.screw.05 --onto build/studio.blend --out build/studio-revised.blend
```

The first positional file always identifies the original assembly used for
extraction. The destination supplies the installation hierarchy and local
material datablocks. The tool checks each selected object's original
geometry, the geometry of its mesh ancestors, its ancestor chain, mounting
transforms and slot names. Other scene objects may differ. Consequently a
change elsewhere on the destination need not be lost.

For a target with existing UVs, use the same unedited layout for extraction.
The tool rejects a different starting layout, including a component from an
assembly without UVs. A geometry edit can include revised UVs. Keep the
original layer names in order. Each [PCF Paint](painting.md) mesh requires
one active UV0 layer. Inspect the design against the revised template after
changing topology. Reopening the output checks each returned layout.

Each replacement brings a complete mesh. Before using `--onto`, compare
the selected parts with the extraction source. A separate destination can
have its own shaders, but differences in smooth faces, sharp edges, UV seams,
custom normals, colour layers, mesh properties or named attributes stop the
merge. This protects local surface edits and attributes used by the shaders.
The edited mesh must retain named attribute types and domains, mesh property
keys and any custom normals. Unsupported attribute types stop the transfer.
The checks apply to the meshes being replaced. Other meshes can keep their
own surface data.

Recorded contact points stay on the destination object. If the command
warns about a contact, [check the exported floor faces](support.md#measure-the-projected-triangles)
before relying on that record.

## Declare all geometry changes

- Supply one `--edit FILE ID` per changed mesh. You may name the same file
  more than once when it contains several edits. Use a unique ID for each.
  You can use extracted branches, partitioned regions and
  [grouped components](components.md#group-selected-regions-in-one-file).
- Overlapping branches can contain unchanged copies of a neighbour. Change
  that neighbour in at most one file and declare the change there. Make each
  selected mesh single-user before editing linked geometry.
- Transfer covers local mesh geometry and per-face material assignments.
  A change only to a preview shader, custom normals, smoothing or UVs does
  not qualify as a declared geometry change. Preserve the original parts
  and sharing of unedited neighbours.
- Installation requires the exact extraction source and a fresh output
  filename. The script stages individual meshes without component materials,
  opens one assembly at a time and verifies a saved copy before publishing
  it. Leave room for the temporary files and a complete output copy.
  Keep every input stable until the command finishes. The final copy checks
  the source, all components and any separate destination scene for revision
  changes. See the [component guide](components.md) for limits.
- The [static component restrictions](components.md#checks-and-limits) apply.
  Use trusted, self-contained files. Inspect the changed seams and nearby
  clearances. The merge checks data consistency and cannot approve a fit.

The [integration test](../tests/blender_merge_smoke.py) creates the edits
from scratch. It exercises independent and overlapping branches, multiple
edits in a region, a separate destination and rejection of unrelated changes.

```sh
python tools/run_blender.py --threads 1 tests/blender_merge_smoke.py
```
