# Contributing

Use an independent branch for each feature. State which interfaces and assemblies it changes. Include a reproducible check using public sample data. Blender modules use metres, Z up and a front camera on the negative Y axis. A character's left is positive X. Interchange uses glTF coordinates.

Keep labels in English. Preserve stable part identifiers when renaming a display label. Add provenance for observations, distinguish product features from production evidence and flag inferred connections.

Submit only work you can license under the relevant terms in [NOTICE.md](NOTICE.md). Do not submit movie frames, private reference collections, extracted studio or game assets, unlicensed scans or screenshots from proprietary sources. Describe evidence with a link and a short observation.

## Check a change

Run [the sample](docs/toolkit.md#try-it-in-two-commands) in a fresh folder. From the checkout root run the following checks in PowerShell. On macOS or Linux replace the first line with `export PYTHONPATH=src`.

```powershell
$env:PYTHONPATH = "src"
python -B -m unittest discover -s tests
python tools/run_blender.py --threads 1 tests/blender_panel_smoke.py
python tools/run_blender.py --threads 1 tests/blender_component_smoke.py
python tools/run_blender.py --threads 1 tests/blender_group_smoke.py
python tools/run_blender.py --threads 1 tests/blender_merge_smoke.py
python tools/run_blender.py --threads 1 tests/blender_prepare_edit_smoke.py
python tools/run_blender.py --threads 1 tests/blender_pieces_smoke.py
python tools/run_blender.py --threads 1 tests/blender_piece_cli_smoke.py
python tools/run_blender.py --threads 1 tests/blender_paint_smoke.py
python tools/run_blender.py --threads 1 tests/blender_apply_paint.py
python tools/kit.py split build/cover/installed.glb build/cover/installed.json build/test-kit --roots port lid lid.screw.02
python tools/kit.py join build/test-kit/kit.json build/test-install.glb
python -m pcf.audit build/test-install.glb build/test-install.json
python -B tools/open_blender.py build/cover/access-cover.blend --select lid.screw.02 --check
python -B -m pcf.changes build/cover/installed.glb build/test-install.glb --unchanged
python -B -m pcf.changes build/cover/installed.glb build/cover/lid.glb --root lid --expect lid.screw.02
python tools/subset.py build/cover/installed.glb build/cover/installed.json build/test-open.glb --drop lid
python -m pcf.audit build/test-open.glb build/test-open.json --installed build/cover/installed.json
```

Choose fresh output names for subsequent runs. The core Python tests use only the standard library. The sidebar, component, merge and shell tests run inside Blender and write temporary scenes. Optional render dependencies are described in [the rendering notes](docs/rendering.md).

With the optional [glTF validator](docs/quickstart.md#independent-checks) installed, run `node --test tests/check-khronos.test.cjs`. A sample with 135 unused UV attributes must still report the final deliberate accessor error. These two tests skip when the validator is absent.

To check [portable material copies](docs/surfaces.md), install the `surface` extra and run `python -B -W error -m unittest discover -s tests/optional`. Try the finish example on the installed cover. Verify the resulting GLB with the independent validator and compare its manifest against the original.

For the [paint workbench](docs/painting.md), run `node --test --test-concurrency=1 tests/paint-raster.test.cjs tests/paint-sheet.test.cjs tests/paint-extract.test.cjs` and use the cover walkthrough. Make a fill on one of the linked screws in a separate copy. Check the native readback, the shared instances, the JSON report and the portable version in an independent glTF reader. Exercise template exports, part links and both page languages at desktop and phone widths.

For the optional [pixel picker](docs/picking.md), run `node tests/pick.test.cjs` and `node tools/pick.cjs examples/cover.lens.json build/cover/front.json build/cover/installed.glb` with Node.js 22 or newer. The cover should report 11 visible IDs.

For the [offline inspector](docs/inspection.md), run `node --test --test-concurrency=1 tests/inspect-render.test.cjs tests/inspect-extract.test.cjs tests/inspect-mapped.test.cjs tests/inspect-section.test.cjs tests/section.test.cjs tests/inspect-selection.test.cjs`. Check the actual sample with and without WebGL 2, at desktop and phone widths. Compare the Y = 0.62 m [section](docs/inspection.md#look-inside-a-part) against the public example. A single mesh and the three-part set saved from the viewer should both pass the independent installation audit. Repeat with the [finished cover](docs/surfaces.md). Reopen each GLB in a PBR reader to inspect the material maps.

Include the installed Blender version and platform when reporting an export or rendering problem. Inspect file names and paths for private data before sharing logs.
