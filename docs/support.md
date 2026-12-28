<!-- SPDX-License-Identifier: MIT -->

# Inspect a static footprint

This check compares several estimates of the assembly's centre with the outline
of its ground contacts. Use it to spot a lifted pad, a misaligned export or a
resting arrangement that depends strongly on the assumed weights.

Run the [assembly audit](validation.md) first. Then use the installed assembly
manifest in PowerShell from the repository root.

```powershell
$env:PYTHONPATH = "src"
python -m pcf.support installed.json
python -m pcf.support installed.json --require-group foot.l --require-group foot.r --json
python -m unittest discover -s tests -p "test_support.py"
```

Python callers can use `pcf.support.analyze(manifest)`. Optional keyword
arguments are `tolerance` and `required_groups`. No mesh data is loaded.

## Describe the contacts

Use glTF coordinates in metres with Y up. The level floor is at Y = 0. Provide
world `bounds` for every physical part and batch, including small components.
Mark ground pads with `"role": "sole"`. For example, add these fields to a pad
whose four contact corners fall inside its world box.

```json
{
  "role": "sole",
  "support_group": "foot.l",
  "contact_points": [[1, 0, -2], [2, 0, -2], [2, 0, 1], [1, 0, 1]]
}
```

- Use world XYZ contact candidates from the final mesh after bevels and
  other modifiers. Points outside the world box by more than 0.1 mm indicate
  stale data and fail validation independently of the floor tolerance.
  Points more than 1 mm above the floor are excluded.
  Points more than 1 mm below the floor are excluded and flagged. Change both
  thresholds with `--tolerance` in metres.
- Without explicit points, the four bottom corners of the world box stand in
  for that sole. This can overestimate contact on a curved or rotated pad.
  `bounds_contacts` lists every part that used this approximation.
- Group heel and front pads with the same optional `support_group`. A group
  needs at least one floor contact. `gap_m` records the lowest candidate's
  height above the floor, clamped to zero. Repeat `--require-group` to catch a
  whole missing group, which has a null gap.

## Read the result

The hull encloses the distinct XZ contacts across all soles, including the
space between separate pads. Each model projects a weighted average of part
box midpoints onto XZ. A batch counts once. Group nodes carry no weight.

| Model | Relative weight for one part |
| --- | --- |
| `equal` | One per part. Splitting a fastener into many pieces can shift this estimate. |
| `volume` | World box volume. This treats empty space within the box as filled. |
| `shell` | World box surface area. This approximates a common wall thickness. |
| `weighted` | Optional non-negative `weight` per part, with box volume for unspecified parts. |

The weighted model appears only when at least one override exists. Use one
consistent relative scale with volume as the default, or supply weights for
all parts. Every model needs a positive total. For example, a weight of zero
excludes an ornamental part from the weighted model.

`margin_m` is the distance in metres to the nearest boundary segment. It is
positive inside, zero on the edge and negative outside. Fewer than three
non-collinear contacts give a null margin. Compare all models before drawing
conclusions. Their spread shows how much the result depends on the assumptions.

Exit 0 means every projection has positive margin and the contact checks passed.
Exit 1 reports a contact or margin concern on stdout, or invalid input on
stderr. Exit 2 indicates an I/O or command usage error.

**These are static geometric estimates.** The calculation does not measure
actual mass distribution, contact forces, friction, structural strength or
dynamic balance. A positive result cannot certify physical stability.

## Measure the projected triangles

Use `pcf.footprint` on the neutral installed GLB and the matching JSON. It
reads the binary positions and indices. The earlier `pcf.support` command
uses just the installation data, so the two checks can expose a stale
contact list after a mesh edit.

Run from the repository root. Choose a model with its floor at glTF Y = 0.
The quick-start inspection cover is a component with its own origin.

```powershell
$env:PYTHONPATH = "src"
python -B -m pcf.footprint installed.glb --out build/floor.json
python -B -m unittest discover -s tests -p "test_footprint.py"
python -B -m unittest discover -s tests -p "test_planar.py"
```

The tool reads a same-stem JSON by default. Use `--manifest` if it has a
different name. Standard Python suffices. Existing output files are preserved.

1. Each placed mesh contributes its actual triangle areas after the full
   hierarchy of transforms. Linked instances count at their own placements.
   Every triangle contributes its three-vertex centroid times its area.
   Summing those moments and dividing by total area gives `center_xyz`.
   This assumes a uniform surface weight, including hidden surfaces and
   repeated geometry. Thin trim can contribute as much as a thicker plate.
2. A contact face needs three vertex heights within 0.0001 m of the floor
   and a positive projected area. Adjust the height limit with
   `--tolerance` in metres. A single low vertex or edge adds no pad area.
   This checks the exported pose. It does not cut an intersecting part to
   create a new contact face.
3. The report records the measured faces under `patches`, regardless of
   labels. Where a model has marked soles, the check flags any missing
   or unexpected patches. A material or normal seam can split vertices
   without changing the measured surface.
4. `projected_area_m2` counts every projected triangle.
   `union_area_m2` counts each covered location once. The difference,
   `repeated_area_m2`, includes each extra layer in a stack. Touching at
   an edge or a corner contributes no repeated area. The union test uses
   integer orientation tests and rational clipping on the binary coordinates.
   It uses a sweep on X to narrow down candidate pairs. Large sets of
   overlapping triangles can take longer.
5. `hull_area_m2` includes gaps between the pads. The signed margin uses
   the projected surface centre and this hull. None of these areas is a
   measured pressure distribution.

The command prints a summary. `--out` also saves the individual surface
records and projected triangle coordinates. Treat this report as model
data when reviewing distribution rights. Exit 0 means no flagged issue.
Exit 1 reports floor penetration, missing or unexpected pads, overlap
between distinct parts, a missing polygon or a non-positive margin.
Repeats within a single modelled part are reported separately. Exit 2
indicates invalid input, file errors or incorrect usage.

To combine the surface centres for a subset, pass the selected records
to `pcf.footprint.combine`. The result has the subset’s total area and
its centre in the same world frame.

```python
import json
from pathlib import Path
from pcf.footprint import combine

study = json.loads(Path("build/floor.json").read_text(encoding="utf8"))
pads = combine(study["parts"][uid] for uid in study["patches"])
print(pads)
```
