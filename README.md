<!-- SPDX-License-Identifier: MIT -->

# PCF Rim

Tools for building, inspecting and exchanging modular, static mechanical models in Blender. This independent, non-commercial fan project studies **Gipsy Danger** and the maintenance bay in *Pacific Rim* (2013).

![A blue inspection cover, eight socket screws, a seal and a mounting ring separated along their axes](assets/access-cover.png)

[The studio illustration](examples/presentation.py) adds bores, threads, finishes and alignment guides to the public example. The [artwork manifest](assets/manifest.json) includes the render commands and credit.

The public toolkit runs on its own. You can build an assembly, extract one component into a smaller Blender file, edit a single fastener and return it to the original mounting frame. A searchable HTML catalogue links part IDs to installation records. The [offline 3D inspector](docs/inspection.md) can cut a view through the assembly, draw the intersected surfaces and save whole parts with their original mounting information.

The character study and service bay use this same workflow. Their shape data, renders and source references remain outside the public checkout. See [project status](docs/status.md) for measurements and [distribution scope](NOTICE.md) for the distinction between software and artwork.

## Explore the sample in a browser

[Download the repository](https://github.com/earthwalker17/pcf-rim/archive/refs/heads/main.zip), extract it and open [tools/inspect.html](tools/inspect.html) from the extracted folder. Choose **Try inspection cover**. Select `lid.screw.02`, then **Isolate**. **Show all** restores the complete cover. Use **Section** to see how the screws meet the panel.

The [offline viewer](docs/inspection.md) works without a server or a Blender installation. The top **GLB** and **JSON** buttons save the [sample data](assets/manifest.json) for use in an editor. The sample artwork is by PCF Rim contributors under CC BY-NC 4.0.

## Try it in two commands

From a checkout with **Python 3.10+** and **Blender 4.5 LTS** available, run the following commands. Set `BLENDER` to the executable path if the launcher cannot find it. Use a fresh example folder and save personal edits elsewhere. The sample command checks all output names before writing so that an existing cover stays usable for reinstallation.

```sh
python tools/run_blender.py blender/assembly_cli.py --sample build/cover
python tools/check_sample.py build/cover
```

Open `build/cover/reassembled.blend` directly or use `python tools/open_blender.py build/cover/reassembled.blend` to include the PCF sidebar for this session. The second socket screw has a longer head. The remaining seven still share a single mesh. The example includes whole-assembly, branch and single-part GLBs with matching placement manifests. No extra Python packages are needed for the example.

| Task | Guide |
| --- | --- |
| Build, inspect, change and reinstall a part | [First inspection](docs/quickstart.md) |
| Locate an exact ID, isolate a branch or restore a mount | [Blender sidebar](docs/sidebar.md) |
| Partition the model and rebuild it from the modules | [Self-contained GLB kit](docs/kit.md) |
| Place selected modules at their original mounts | [Assemble part of a kit](docs/kit.md#assemble-selected-modules) |
| Remove branches or omit inferred geometry for a GLB reader | [Partial assemblies](docs/subsets.md) |
| Edit one mesh on a low-memory workstation | [Lightweight native components](docs/components.md) |
| Extract a washer from one screw and return it | [Shell separation](docs/pieces.md) |
| Extract geometry from a scene with shader groups or coordinate objects | [Prepare an editing source](docs/components.md#prepare-a-scene-with-complex-materials) |
| Bring several edits into a working copy or a lit scene | [Merge mesh edits](docs/merge.md) |
| Check which meshes changed after an edit | [Compare a returned part](docs/validation.md#compare-a-returned-part) |
| Search parts, mounting frames and evidence offline | [Parts catalogue](docs/catalog.md) |
| Save parts, branches or custom selections with embedded maps | [Offline 3D inspector](docs/inspection.md) |
| Identify a visible part at a pixel in a still | [Static view picker](docs/picking.md) |
| Validate the hierarchy and installation transforms | [Exchange profile](docs/validation.md) |
| Check ground contacts and approximate balance | [Support polygon](docs/support.md) and [measured footprint](docs/support.md#measure-the-projected-triangles) |
| Add UVs and embedded material maps to a display copy | [Portable finishes](docs/surfaces.md) |
| Draw on a specific part and apply a PNG to one installation | [Paint templates](docs/painting.md) |
| Save a custom set in the open file’s coordinates | [Combine parts](docs/inspection.md#combine-parts-from-different-branches) |
| Draw a cross section and measure its lines without a GPU | [Section tool](docs/inspection.md#look-inside-a-part) |
| Control memory during offline still production | [Rendering](docs/rendering.md) and [light occlusion](docs/shafts.md) |
| Understand the visual evidence and gaps | [Body references](docs/references/body.md) · [Hangar references](docs/references/hangar.md) |

## Project map

- `src/pcf/` contains the independent Python reader and checks.
- `tools/` contains the headless launcher, catalogue generator, static view picker, validator wrapper and optional image development step.
- `schemas/` defines the exchange manifest.
- `blender/` contains the Blender-side assembly and export tools.
- `examples/` contains the source scripts for the inspection cover.
- `docs/` tracks reference evidence, design decisions and verified milestones.
- `tests/` contains automated checks.

## Contributing

Use the [test commands](CONTRIBUTING.md#check-a-change) before changing the exchange format. [Project status](docs/status.md) lists the checked use cases and measurement limits.

The standalone Python, Node.js and browser tools use MIT. Blender integrations use GPL-3.0-or-later. The [artwork manifest](assets/manifest.json) credits PCF Rim contributors for three images and the bundled inspection cover, including the downloadable GLB and JSON. These assets use CC BY-NC 4.0. See the [rights notice](NOTICE.md) for coverage and exclusions.
