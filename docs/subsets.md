<!-- SPDX-License-Identifier: MIT -->

# Save a partial assembly at its installed position

Use this command when the receiving application ignores visibility settings.
The output only contains the retained parts and the geometry, normals and
materials they use. Open it directly, or overlay it on the original in a
second scene with the same origin. The command requires Python 3.10 or later
and uses the standard library.

## Remove a lid or a pair of parts

Start with the [access cover](quickstart.md) in `build/cover`. Each command
requires a new output name in an existing folder. It writes a GLB and a
matching JSON file. Keep the original installed pair for future selections.

```sh
python tools/subset.py build/cover/installed.glb build/cover/installed.json build/open.glb --drop lid
python tools/subset.py build/cover/installed.glb build/cover/installed.json build/maintenance.glb --drop lid.screw.02 --drop port.seal
```

| Output | What remains | Nodes | Mesh objects |
| --- | --- | ---: | ---: |
| `open.glb` | Mount, housing and seal | 3 | 2 |
| `maintenance.glb` | Both mounts, housing, panel and seven screws | 11 | 9 |

Each `--drop` removes an exact ID and its entire branch. Parent links
determine membership. Retained instances still share their mesh. Two distinct
meshes with equal geometry remain distinct. To review the result in a
browser, open the [offline inspector](inspection.md) and select the two
output files together.

## Separate observations from interpretations

Add `--omit-inferred` to remove each node whose `evidence` field is
`inferred`. A retained child of an omitted node moves to the nearest
retained ancestor, or to the scene root. Its world placement stays fixed.
This option also works alone. Every node on the public cover is tagged
`example`, so the following check keeps all thirteen nodes.

```sh
python tools/subset.py build/cover/installed.glb build/cover/installed.json build/documented.glb --omit-inferred
```

When both options are used, an explicitly dropped branch stays out even if
some children have direct evidence. Read `parent` and `local` for the
resulting graph. Read `installed_parent` and `installed_world` for the
original installation. Custom GLB properties such as `pcf_parent` also refer
to the original attachment. The output can contain empty groups and exposed
interfaces. An evidence tag records a modeller's classification. It cannot
verify dimensions or the accuracy of a surface.

## Verify the result

The command checks the input, including the removed branches. It reopens
both output files, checks retained installation records and compares the
binary data with the selected source ranges. The JSON summary reports how
many placements were checked in `installation_checked`. You can repeat the
placement audit independently. On macOS and Linux, use `export PYTHONPATH=src`
for the first line.

```powershell
$env:PYTHONPATH = "src"
python -m pcf.audit build/open.glb build/open.json --installed build/cover/installed.json
python -m unittest discover -s tests -p "test_subset.py"
```

Use a complete installed pair in the [static kit profile](kit.md#supported-inputs-and-limits).
Every selected result must contain geometry. Unknown IDs, repeated IDs,
stale installation data, unused resources, invalid array bounds and new
local transforms that require shear are rejected. An internally consistent
source can still differ from an earlier revision. Use a trusted file
digest to confirm the original revision when needed.

To restore what was removed, reopen the source. For independent files
that can be joined later, use a [partitioned kit](kit.md). For editing a
part in Blender, use a [native component](components.md).
