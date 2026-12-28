# Separate one washer inside a screw

The [cover example](quickstart.md) has eight socket screws. These are eight objects sharing one mesh. Each object contains three disconnected shells. A shell is the set of vertices reachable from one vertex along mesh edges. Touching or overlapping surfaces can still be separate shells.

Use [Split Shared Mesh](sidebar.md) to edit a whole instance. Use the workflow below to lift just a washer from one instance, work on it separately and restore the original part count. Each command uses a fresh output name.

## Find the washer

Run the [sample](quickstart.md) first. In the checkout, list the shells in screw 02.

```powershell
$source = "build/cover/access-cover.blend"
$id = "lid.screw.02"
$piece = "lid.screw.02.washer"
python tools/run_blender.py --threads 1 blender/piece_cli.py list $source --id $id --out build/shells.json
(Get-Content build/shells.json -Raw | ConvertFrom-Json).shells | Format-Table seed,vertices,faces,materials
```

Use the local bounds in metres to identify the washer. It is the widest steel ring. Its outer diameter is 88 mm and its first native vertex is **0**. A seed can be any one vertex of the shell. The listing reports the smallest index. Use the file that produced the listing because indices can change after editing. GLB vertex numbers can differ from Blender's.

## Lift and export

```powershell
python tools/run_blender.py --threads 1 blender/piece_cli.py split $source --id $id --seed 0 --piece $piece --out build/washer.blend
python tools/run_blender.py --threads 1 blender/assembly_cli.py --open build/washer.blend --root $piece --origin --export build/washer.glb
$env:PYTHONPATH = "src"
python -m pcf.audit build/washer.glb build/washer.json
```

The new child uses its parent's coordinate frame. The screw keeps its ID. The washer receives the new ID. Both retain the original ordered material slots. Export writes only the materials actually used on the washer. Keep the JSON with the GLB for the installed transform and parent. This new ID exists in the split scene only, so use its own pair for the audit.

To lift a multi-shell part, repeat `--seed` once per distinct shell. For example, a cap and an insert can travel together as one mesh. Leave at least one shell in the original. Use a unique ID containing 1 to 60 ASCII letters, digits, full stops, hyphens or underscores. Begin with a letter or digit.

## Edit and return

1. Open `build/washer.blend`. The washer is selected. In the 3D Viewport use **View → Frame Selected**. Use **Local View** if needed to see the underside.
2. In Edit Mode select all vertices. For a small test, set the pivot to Median Point and scale the ring in its local XZ plane by 1.02. Do not move the object origin or parent.
3. Return to Object Mode. Save a copy as `build/washer-edited.blend`.
4. Install the edit against the original file. The scene must still have its separation record. Use a different output file.

```powershell
python tools/run_blender.py --threads 1 blender/piece_cli.py install $source build/washer-edited.blend --id $id --piece $piece --out build/returned.blend
python tools/run_blender.py --threads 1 blender/assembly_cli.py --open build/returned.blend --export build/returned.glb
python -m pcf.audit build/returned.glb build/returned.json --installed build/cover/installed.json
python -m pcf.changes build/cover/installed.glb build/returned.glb --expect lid.screw.02
```

The audit checks all 13 installation frames. The [geometry comparison](validation.md#compare-a-returned-part)
should identify only the original screw ID as changed. The temporary washer
ID disappears when the screw is restored. Seven screws still share their
mesh. If you installed the untouched split copy, expect the original
geometry and sharing. Use `--unchanged` in place of `--expect lid.screw.02`.

For a shell separated inside a [native component](components.md), keep
both source files unchanged. Run `piece_cli.py install` against the original
component first. Then pass the original full assembly and that newly returned
component to `component_cli.py install` with the original screw ID. Export
the full result for the two checks above.

## Scope of the checks

The temporary scene stores a source SHA-256, IDs and seeds. Installation repeats the separation against that source, compares the PCF mesh records, checks mounts, material slots, piece connectivity and vertex order, then puts only the selected coordinates into a fresh source copy. It reopens the result before writing the destination. The source retains its materials, scene settings and other data. Shader edits, custom properties and unrelated scene edits do not transfer.

Use a trusted, installed static PCF file in Object Mode. This workflow supports one temporary separation per file. The selected mesh must consist of faces with ordinary data-linked material slots. UV layers, custom normals, geometry attributes outside the supported set, modifiers, weights, contact records and shape keys prevent separation. Make the separation on the native source before [adding portable maps](surfaces.md). Keep the split working file when a permanent additional object or new topology is needed. The coordinate return cannot carry a topology change.

The tests check data transfer. Inspect the resulting fit and clearances before accepting a physical change.

```powershell
python tools/run_blender.py --threads 1 tests/blender_pieces_smoke.py
python tools/run_blender.py --threads 1 tests/blender_piece_cli_smoke.py
```
