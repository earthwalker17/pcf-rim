# PCF Rim

Tools for building, inspecting and exchanging modular, static mechanical models in Blender. This independent, non-commercial fan project studies **Gipsy Danger** and the maintenance bay in *Pacific Rim* (2013).

The public code is designed to work without film stills, third-party geometry or private asset packs. Its assembly example uses ordinary mechanical parts. Character-specific designs and reference files have separate rights and distribution checks.

## Try it in two commands

From a checkout with **Python 3.10+** and **Blender 4.5 LTS** available, run the following commands. Set `BLENDER` to the executable path if the launcher cannot find it.

```sh
python tools/run_blender.py blender/assembly_cli.py --sample build/cover
python tools/check_sample.py build/cover
```

Open `build/cover/reassembled.blend`. The second socket screw has a longer head. The remaining seven still share a single mesh. The example includes whole-assembly, branch and single-part GLBs with matching placement manifests. No extra Python packages are needed for the example.

| Task | Guide |
| --- | --- |
| Build, inspect, change and reinstall a part | [First inspection](docs/quickstart.md) |
| Use a Blender panel instead of the command line | [Static assembly sidebar](docs/sidebar.md) |
| Search parts, mounting frames and evidence offline | [Parts catalogue](docs/catalog.md) |
| Validate the hierarchy and installation transforms | [Exchange profile](docs/validation.md) |
| Check ground contacts and approximate balance | [Support polygon](docs/support.md) |
| Control memory during offline still production | [Rendering](docs/rendering.md) |
| Understand the visual evidence and gaps | [Body references](docs/references/body.md) · [Hangar references](docs/references/hangar.md) |

## Project map

- `src/pcf/` contains the independent Python reader and checks.
- `blender/` contains the Blender-side assembly and export tools.
- `examples/` contains the redistributable mechanical example.
- `docs/` tracks reference evidence, design decisions and verified milestones.
- `tests/` contains automated checks.

Stage one covers editable static assemblies, disassembly views and stills. See [project status](docs/status.md), [contributing](CONTRIBUTING.md) and the [rights notice](NOTICE.md).
