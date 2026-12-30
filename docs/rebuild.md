# Build the static edition

[Get the construction workspace](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Source-1.0.zip) · [See all downloads](https://github.com/earthwalker17/pcf-rim/releases/tag/v1.0.0) · [Return to the fieldbook](../README.md)

Choose the **Source** attachment to build the model. It includes the geometry programs, an early blockout, the matching toolkit, dependency locks and small seating fixtures for the tests. The two automatic GitHub source archives contain the Git tree. They lack the modelling inputs.

For a finished installation, extract **Atlas** and open `index.en.html`. Its `rebuild.html` manual links to the generated files and explains how to reprint a single still, work on a smaller scene, return an edited part or produce a fresh atlas. The source workspace includes this manual as `PCF-local/model/README.md`. Its links to build outputs become available in the completed atlas.

## Verify the download

In PowerShell, compare the result with the line for the exact asset in [SHA256SUMS.txt](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/SHA256SUMS.txt).

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\PCF-Source-1.0.zip
```

Extract to a short path. Keep `PCF` and `PCF-local` side by side. Each build needs an empty output tree apart from the supplied inputs. Make a fresh extraction for a second build. Keep edited projects outside the source tree.

## Set up the tools

The reference workstation used Windows x64, Blender **4.5.3 LTS**, CPython **3.14.2** and Node.js **22 or newer** with npm. Install the full Blender distribution for its colour configuration and denoiser. If automatic discovery fails, set `BLENDER` to the executable. The first package installation may need internet access.

Start PowerShell in the extracted `PCF-Source-1.0` directory. Run one Blender job at a time on a shared-memory system.

```powershell
Set-Location PCF
$env:PYTHONUTF8 = "1"
python -m venv ../env
$py = (Resolve-Path ../env/Scripts/python.exe).Path
& $py -m pip install -r ../PCF-local/model/requirements.txt
npm.cmd ci --ignore-scripts --no-audit --no-fund --prefix ../PCF-local/tools
$build = "../PCF-local/model/production.py"
& $py -B $build --plan --all
```

The plan prints all 137 stages without starting a render. The Source ZIP is already a prepared workspace. The `workspace.py` preparation step in the full manual is for starting from an existing edition.

## Choose a build

**Standard exterior.** Run these first eight stages to check the blockout, create the detailed castings, machine the seats, install the parts, split the modules and scan the assembly. This route avoids the full set of still renders.

```powershell
& $py -B $build --only proxy stock measure cut install certify junctions internal
```

Open `../PCF-local/build/Gipsy-Danger/Gipsy-Danger.blend`. Compare the matching GLB and JSON against the **Body** download. The assembly should contain 3,086 meshes, 131 additional nodes and 1,727,828 installed triangles. The kit directory should have 23 GLB/JSON pairs and `kit.json`.

**Complete production.** Use a fresh source extraction and the setup above. Run the following in place of the short build. For staged work, the manual lists dependency-ordered batches under *Build from construction sources*. If a stage stops, check the last `PCF_STEP` and corresponding log. Move incomplete outputs aside and retry with `--only`.

```powershell
& $py -B $build --all
if ($LASTEXITCODE) { throw "Check the last production step before packaging" }
$atlas = Join-Path (Split-Path (Split-Path (Get-Location).Path)) "rebuilt-atlas"
& $py -B ../PCF-local/model/local_atlas.py $atlas
if ($LASTEXITCODE) { throw "Inspect the atlas build log" }
& $py -B ../PCF-local/model/verify_study.py $atlas --strict
```

Choose a new atlas directory. Open `index.en.html` there. The scripts generate the finished models, stills, diagrams, catalogues and offline inspection pages. Optional typesetting of the bilingual PDF is separate. Font requirements are listed in the manual. Rebuilt Blender files can have different file identities. Compare geometry, part records and matching views before relying on an edit.

## Reconstruct a kit without Blender

For the **Body Kit** or **Dock Kit**, keep every module beside `kit.json`. The following example assumes the extracted Dock Kit directory sits beside the current toolkit checkout. Run from the checkout with Python 3.10 or newer.

```powershell
$env:PYTHONPATH = "src"
New-Item -ItemType Directory -Path build -Force | Out-Null
python tools/kit.py join ../PCF-Dock-Kit-1.0/kit/kit.json build/rejoined.glb
python -m pcf.audit build/rejoined.glb build/rejoined.json
Get-FileHash build/rejoined.glb, build/rejoined.json
```

The expected hashes are under `source` in the kit index. Keep the JSON beside the GLB. The native Blender file has lighting and cameras that the mesh exchange does not carry. See [selected modules](kit.md#assemble-selected-modules) for lighter builds and [portable finishes](surfaces.md) for textures.

## Where to edit

| Change | Starting point | Check |
| --- | --- | --- |
| Shoulder, arm or hand shape | `PCF-local/model/arms.py` | Compare front, side and rear plates. Verify both sides of the mount. |
| Visor and head shell | `helmet.py` and the pod scripts | Compare the shell against all three cutting planes. |
| Legs, stance or foot contact | `legs.py` and the seat tools | Repeat the installed crossing and floor checks. |
| Building and ground equipment | `bay.py`, gate, tug, lamp and yoke scripts | Recheck contact with the body and floor. |
| Whole scene and cameras | `dock_inventory.py`, `dock_lens.py` and `dock_plate.py` | Match the camera transform, dimensions and exposure. The reference still runner explicitly checks CPU settings. |

Keep metres, stable part IDs and local mounting frames. Blender uses Z up, with the front camera looking from negative Y. The machine's left is positive X. The exchange transform is `(x, y, z) → (x, z, −y)`. A stored installation frame does not define a safe animation path.
