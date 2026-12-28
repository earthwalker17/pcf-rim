<!-- SPDX-License-Identifier: MIT -->

# Check a static GLB against its assembly manifest

Use the audit after export to catch lost parts, changed parents, misplaced mounts,
incorrect material assignments and unit conversion errors. It runs with Python
3.10 or later and the standard library. Blender can stay closed.

From the repository root in PowerShell, substitute the paths of the two files
from the same export.

```powershell
$env:PYTHONPATH = "src"
python -m pcf.audit model.glb manifest.json
python -m pcf.audit model.glb manifest.json --json
python -m pcf.audit lid.glb lid.json --installed installed.json
python -m unittest discover -s tests -p "test_audit.py" -v
```

On Linux and macOS, use `export PYTHONPATH=src` and the appropriate Python
executable. Python callers can use `pcf.audit.audit_files(glb_path, manifest_path)`.
It returns the report as a dictionary and raises `AuditError` for bad data or
`OSError` for a file access error.

| Exit | Meaning |
| --- | --- |
| 0 | All applicable checks passed. The report goes to standard output. |
| 1 | Invalid data, unsupported export profile or assembly mismatch. |
| 2 | Incorrect command arguments or an I/O error. |

The CLI writes the first error to standard error. With `--json`, reports and
file or validation errors are JSON objects. Argument errors use Python's
standard usage message.

## Check material assignments

The Blender exporter records each distinct material assigned to a face.
Spare slots left after trimming a panel stay in the editable scene and are
omitted from the manifest. A face with an empty slot, or a mesh with no
faces, stops the export. Re-export both files after changing face assignments.

## Prepare matching inputs

Build the [manifest](../schemas/assembly.schema.json) from the source assembly
before converting to GLB. Deriving both sides from the exported nodes would
hide export losses. Add project-specific metadata freely. The version 1 audit
uses the following fields.

| Field | Rule |
| --- | --- |
| `schema_version`, `units`, `basis` | Use the integer `1`, `"m"` and `"glTF"`. |
| `parts[].id` | Stable, unique, nonblank string matching one node's `extras.pcf_id`. Display names may repeat or change. |
| `parent` | Give the direct parent's ID, or `null` for a scene root. Row order is unrestricted. |
| `kind` | A `group` has children or a mounting frame and no mesh. Each `part` or `batch` has a mesh. |
| `local`, `world` | Supply 16 numbers per affine matrix in column-major order. Translation occupies indices 12, 13 and 14. |
| `materials` | List distinct primitive material names in any order. Groups use `[]`. |
| `evidence` | Choose `film`, `production`, `product`, `inferred`, `example` or `design`. The audit checks the label only. |
| `bounds` | Optional world box as `[[xmin,ymin,zmin],[xmax,ymax,zmax]]`. Include it to check size against the source. |
| `instances` | A batch may list copies with globally unique `id` and an affine `world` matrix. |

Use right-handed metres with Y up. Convert Blender coordinates from
`(x, y, z)` to `(x, z, -y)`. A child's world transform is the parent's world
matrix multiplied by the child's local matrix. For an isolated part, the two
matrices describe the exported scene.

## Verify a part can be reinstalled

First audit the complete model and retain its manifest. Export the part with
its mounting frame at the origin and its children still in place. On every
exported row, record the original parent ID in `installed_parent` and the
original world matrix in `installed_world`. An original root uses `null` for
the installed parent.

Pass the complete manifest to `--installed` or use `installed_path=` in
`audit_files`. The audit restores each isolated root at its recorded mount
and compares every descendant's resulting transform and parent with the
original. A root may also retain its installed coordinates. This checks the
mounts even when you have deliberately changed a part's shape. It does not
compare geometry between versions. The report's `installation_checked` counts
verified nodes and is zero when the option is omitted.

When exporting with `--omit-inferred`, keep `installed_parent` set to the original
direct parent. The exported `parent` points to the nearest retained ancestor
across omitted `inferred` nodes. For example, filtering an inferred sleeve
between a cover and a bolt puts the bolt under the cover while its installation
record still names the sleeve. If the original parent is retained, it remains
the parent regardless of its evidence label. An omitted non-inferred parent
starts a separate branch, so the audit never promotes a child across that gap.

The [kit tool](kit.md) adds `"pcf_placement": "installed_modules"` to the
manifest of a partial module assembly. Every missing direct parent starts a
separate root, including an inferred parent. All nodes must keep their installed
world coordinates. The reader checks both installation fields against the
export itself. Supply `--installed` to verify those fields against the original
assembly as well.

## Compare a returned part

A fastener can keep its original bounding box after an edit. To find the actual
geometry changes, use the [sample](quickstart.md) or two exports of your own.
Each GLB needs its matching JSON alongside it. Run from the repository root
with `PYTHONPATH` set to `src`.

```sh
python -m pcf.changes build/cover/installed.glb build/cover/reassembled.glb --expect lid.screw.02
python -m pcf.changes build/cover/installed.glb build/cover/lid.glb --root lid --expect lid.screw.02
python -m pcf.changes build/cover/installed.glb build/cover/screw.glb --root lid.screw.02 --expect lid.screw.02
```

The first report identifies one changed screw and ten unchanged parts. The
second covers the lid alone, with one changed part and eight unchanged parts.
The third examines the screw by itself. The edited screw has 544 triangles
both times. Its position and normal data change.

Start with the full installed assembly. Use `--root` only if the second file
contains that exact branch, including all descendants. It may be at the
origin or its installation position. A kit member split at a downstream mount
will fail this test if a descendant belongs to a separate module.

For a [selection from a kit](kit.md#assemble-selected-modules), pass the
original index and the same exact root IDs used for assembly. The filenames of
the combined GLB and JSON may change. Keep their stems identical.

```sh
python -m pcf.changes build/cover/installed.glb build/base-and-screw.glb --kit build/cover-kit/kit.json --roots port lid.screw.03 --unchanged
```

The full installed GLB and JSON must match the source hashes in the index.
The comparison rebuilds the groups from the installed hierarchy and looks
for exactly the nodes owned by the chosen modules. It uses the installed
pair, combined pair and index without reading the separate module files.
Partial combinations must retain the absolute coordinates and the
`pcf_placement` marker. Use either `--root` or the pair `--kit` and `--roots`.

Repeat `--expect` for every intended edit. Use `--unchanged` for an export
that should preserve all geometry. Omit both to list changes without setting
an expectation. The command writes JSON to standard output for a valid pair.

| Exit status | Meaning |
| --- | --- |
| 0 | Comparison succeeded and any expectation matched. |
| 1 | The geometry changed on a different set of IDs. See `missing` and `unexpected`. |
| 2 | Invalid input, membership, placement, part description or material change. See standard error. |

The [comparison reader](../src/pcf/changes.py) uses the untextured
[kit profile](kit.md). It checks the installed frames and branch membership,
then compares the typed position, normal, index and optional UV0 bytes
in primitive order. The `texcoords` field records missing or changed
[paint coordinates](painting.md).
It streams each array in blocks and uses a digest for comparison. Reordering
tables or making a mesh single-user with identical contents is harmless.
Changing a shared mesh affects every ID that uses it. Reordering vertices,
changing index widths or retriangulating a surface counts as a change even
when the silhouette stays the same. Material records per primitive, role,
module, family, evidence and source must agree. The reader checks the
parent and mount data, local axis and any support group and contact points.
A branch at the origin is placed back at its mount before comparing contact
locations. A change that drops the original installation records also fails.
Use the standard pair before creating a textured copy. Inspect clearances and contact separately after
an edit. The comparison cannot tell whether a new shape fits.

## Export profile

Use a single glTF 2.0 scene with all roots listed and a single embedded geometry
buffer. Enable **Custom Properties** when exporting from Blender. Give every
node a stable ID, including empty parents. Keep independent copies as separate
nodes even if they share a mesh. Disable hierarchy flattening and GPU instancing
for this deliverable.

Use dense, uncompressed `FLOAT VEC3` positions with accessor minima and maxima.
Interleaved positions and unsigned scalar indices are supported. For a merged
batch, preserve its copy list in the source and manifest. The audit checks copy
IDs and matrix structure. A merged mesh does not expose each copy as a node,
so its individual placement still needs a source-side check.

## Read the result

- `node_count` includes groups. `part_count` includes batches. `instance_count`
  counts copy records inside batches. A mesh shared by two parts contributes
  two parts and one mesh to `mesh_count`. `material_count` counts used names.
- `bounds` and `dimensions` describe the entire assembly in glTF X, Y, Z order.
  The auditor unions all primitive position boxes per mesh and transforms all
  eight corners per node. This gives a conservative world box. A part's own
  box excludes children. A group's box includes all descendants.
- `bounds_checked` counts explicit manifest boxes. A zero means the size was
  computed from GLB metadata alone. Matrix and box comparisons use an absolute
  tolerance of `0.0001` and a relative tolerance of `0.000001`. For positions
  the absolute tolerance is 0.1 mm.

## Limits

The reader loads at most 64 MiB of JSON per input before decoding and seeks
over the binary chunk. Memory use grows with the decoded metadata. The audit
checks container lengths, referenced position and index ranges, hierarchy,
transforms and material names. It trusts accessor extrema. It cannot detect
altered vertex bytes, missing image data, wrong shaders or physical collisions.

Run the [Khronos glTF Validator](https://github.com/KhronosGroup/glTF-Validator)
for format checks. Reopen the file in a second viewer, verify the dimensions
and isolate a representative part and a shared copy. Keep the original source
available to inspect individual fasteners and evidence labels.

See the [glTF 2.0 specification](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html)
and the [Blender 4.5 glTF export guide](https://docs.blender.org/manual/en/4.5/addons/import_export/scene_gltf2.html).
