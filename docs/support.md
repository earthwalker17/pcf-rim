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
