<!-- SPDX-License-Identifier: MIT -->

# Browse a parts catalogue offline

Use the JSON file beside a GLB to make a searchable index. The generator
runs from a checkout with Python 3.10 or later and the standard library.
Blender can stay closed. The resulting HTML is a single file with no network
requests, external scripts or embedded geometry.

## Try the access cover

Generate the [sample assembly](quickstart.md) once. From the repository root,
run the following command.

```sh
python tools/catalog.py build/cover/reassembled.json build/cover/catalog.html
```

Open `build/cover/catalog.html` directly in a browser. Omitting the output
argument writes `reassembled.html` beside the input. A successful run replaces
a previous HTML file at the chosen destination.

1. Search for `lid.screw.02`. Its mesh should be independent. Choose
   `lid.screw.01` under **Siblings** to compare it with a linked copy.
2. Follow **Parent** to the lid. Its nine direct children are the panel and
   eight screws. Use the buttons beneath **Children** to page through them.
3. Select **Clear filters** and choose the `fastener` role to see all eight
   screws. Search terms combine with the evidence, role and module filters.
   Following a relationship outside the current selection clears the filters.
4. Make a second catalogue from `build/cover/screw.json`. Compare the
   installed frame with **Exported transforms and bounds**. The isolated
   screw exports at the origin and retains its original installation position.

The search checks every term against the ID, kind, evidence, module, role,
family, source, materials and recorded batch copy IDs. A batch copy points to
its containing mesh. The index shows 36 matches at a time. **Print record**
prints the selected part with its visible relationships. Expand the additional
transforms before printing to include them. With JavaScript disabled, the
page supplies a plain index for browser search and printing.

## Link a drawing to one part

Use the **Link to this part** anchor beneath the heading. For example,
`catalog.html#part=lid.screw.02` opens the edited fastener. A relative link
keeps working if a drawing and the catalogue move together. The bookmark
matches an exact, case-sensitive ID and resets any filters. An unknown ID
shows no matching record. **Clear filters** returns to the first part.
For a batch, link to its containing mesh. To share a link, send the reviewed
HTML file and the fragment together. A local file path only works on your
computer.

## Read the frame and export a branch

Matrices are displayed in rows. The first three columns give the basis
vectors. The last column contains the origin. The recorded mount axis, if
present, appears separately. Coordinates use right-handed glTF axes, metres
and Y up. Missing installation data is labelled explicitly. An installed
parent outside the current export appears as text.

**Copy command** prepares a [Blender CLI](../blender/assembly_cli.py) example.
If clipboard access is unavailable, copy the selected text manually. Replace
`YOUR_SOURCE.blend` with your editable assembly and `YOUR_OUTPUT.glb` with a
fresh destination. Run the edited command from the repository root. For IDs
outside the builder's ASCII naming rules, the example uses `PART_ID`.
Review any replacement in your shell before running it. The page never runs
commands.

## Validation and sharing

The input must follow the [version 1 manifest](../schemas/assembly.schema.json).
The generator checks the hierarchy, IDs, evidence categories, matrices,
materials and displayed metadata. It uses the project's 64 MiB JSON limit.
Invalid input returns a nonzero status before writing the catalogue. Use the
[GLB audit](validation.md) to compare the actual exported hierarchy, transforms
and materials with the manifest.

The HTML contains readable metadata, including source strings and identifiers.
Review those fields for private paths, restricted references and other
sensitive text before sharing the file. The generator omits unrecognised
metadata and adds no input or output paths. See the [rights notice](../NOTICE.md).

Run the catalogue tests independently with the following command.

```sh
python -m unittest discover -s tests -p "test_catalog.py" -v
```
