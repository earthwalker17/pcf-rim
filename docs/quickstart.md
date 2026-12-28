# A first inspection

Use Blender 4.5 LTS and Python 3.10 or newer. Open a terminal in the checkout. Keep Blender's bundled Python separate from the Python used for the checks. The launcher recognises a standard Windows Blender 4.5 installation, a Blender executable on PATH, or a path in the `BLENDER` environment variable.

## Build an assembly

Run both commands from the repository root. Use a fresh directory for each trial. The sample command stops before writing if any of the example files already exist. To continue with a previous run, skip the first command.

```sh
python tools/run_blender.py blender/assembly_cli.py --sample build/cover
python tools/check_sample.py build/cover
```

The first command creates three editable scenes in `build/cover/`. Open **access-cover.blend** to inspect the eight linked screws. **detached.blend** shows the second screw moved away with an independent mesh. **reassembled.blend** contains its longer head, returned to the saved mounting frame. All other screws retain their original dimensions.

The second command opens the four GLB and JSON pairs outside Blender. Expect “Verified” and zero exit status. The complete model has thirteen nodes, including two mounting groups. Its bounding box remains 1.220 × 1.220 × 0.242 m. Only the second screw should gain a distinct mesh.

## Inspect a part in your browser

Open [the local viewer](../tools/inspect.html) from the checkout. Drop `installed.glb` and `installed.json` from the sample together. Select `lid.screw.02`, isolate it and save the pair of single-part files. The [inspection guide](inspection.md) covers the controls and a readback check.

## Edit and export

To work interactively, follow the [Blender sidebar guide](sidebar.md). The command-line entry points also work without the sidebar. Choose new output names for each run. Before opening the input, the command checks the requested `.blend`, the `.glb` and its companion `.json`. An existing file at any of these destinations stops the operation. Keep earlier copies available for comparison.

```sh
python tools/run_blender.py blender/assembly_cli.py --open build/cover/access-cover.blend --list
python tools/run_blender.py blender/assembly_cli.py --open build/cover/access-cover.blend --unique lid.screw.03 --offset lid.screw.03 0 -0.22 0 --save build/cover/edit.blend
python tools/run_blender.py blender/assembly_cli.py --open build/cover/edit.blend --restore --save build/cover/returned.blend
python tools/run_blender.py blender/assembly_cli.py --open build/cover/returned.blend --root lid --origin --export build/cover/branch.glb
```

- `--unique ID` gives one part its own mesh. Shared material data stays linked.
- `--offset ID X Y Z` offsets the local position in metres relative to the current parent. A branch carries its descendants.
- `--restore` reapplies the saved parent IDs and mounting frames. Geometry edits survive.
- `--root ID` can be repeated to select multiple branches. With one root, `--origin` puts its mount at the exported origin. The sidecar retains its installation transform.
- `--omit-inferred` filters inferred objects before export. Check baked details separately when applying custom materials.

Keep exportable parts visible, selectable and in Object Mode. Supported parts are static mesh objects and empty mounting groups with the PCF properties. A round trip through a generic editor may discard Blender-specific properties, modifiers, procedural shaders and shared data. Use the source scene to continue authoring. Keep the GLB and its same-stem JSON together.

## Independent checks

In PowerShell, run the following commands. On POSIX shells set `export PYTHONPATH=src` instead of the first line.

```powershell
$env:PYTHONPATH = "src"
python -m pcf.audit build/cover/branch.glb build/cover/branch.json --installed build/cover/installed.json
python -m unittest discover -s tests
python tools/run_blender.py --threads 1 tests/blender_panel_smoke.py
```

The branch check should recover ten mounting frames. See [validation](validation.md) for the manifest fields and [support](support.md) for assemblies with ground pads. To check glTF conformance separately, install the [Khronos validator](https://github.com/KhronosGroup/glTF-Validator) from npm.

```sh
npm install --no-save --no-package-lock --ignore-scripts gltf-validator@2.0.0-dev.3.10
node tools/check_khronos.cjs build/cover/installed.glb build/cover/lid.glb build/cover/screw.glb build/cover/reassembled.glb
node --test tests/check-khronos.test.cjs
```

The checker emits one JSON record per file. It counts all diagnostics by code and shows up to eight errors or warnings. It exits with an error if validation reports errors or stops early. Check `numWarnings` separately. A blank [paint layout](painting.md) can have thousands of `UNUSED_OBJECT` notices for texture coordinates before any image uses them. All checks run even when the notices fill several screens.
