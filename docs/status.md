# Project status

PCF Rim covers static mechanical assemblies. The public example is a small inspection cover. The larger fan study uses the same tools in a separate workspace. See the [rights notice](../NOTICE.md) for distribution details.

## What you can use today

| Workflow | Verification |
| --- | --- |
| [Build the cover](quickstart.md) | Thirteen nodes, eleven mesh objects and eight linked fasteners. One screw is edited, reseated and reopened. The other seven retain a shared mesh. |
| [Inspect a mount](sidebar.md) | The panel finds an exact ID, reveals a hidden match on request, isolates parts, splits shared geometry, restores mounts and exports a GLB. Background checks also exercise visibility restrictions and invalid IDs. |
| [Edit a native component](components.md) | Blender opens a single installed branch or a region with downstream branches removed. A verified mesh can return to a new copy of its source. |
| [Rebuild from a GLB kit](kit.md) | The sample can be split into three modules, moved and reconstructed with Python. The installed and reassembled test cases reproduce both original files byte for byte. |
| [Identify parts in a still](picking.md) | The orthographic example resolves all eleven cover meshes. The test suite checks projected pixels against independent rays. |
| [Inspect one part offline](inspection.md) | Desktop and phone-width tests select, isolate, hide and restore meshes. Single-part downloads retain their installation records. The list and downloads also work with WebGL 2 disabled. |
| [Inspect the exported geometry](validation.md) | The reader checks identifiers, placement, bounds, materials and parent links. A separate Khronos check reported zero errors or warnings on the four sample exports. |

The [inspection-cover illustration](../assets/manifest.json) uses the same sample with presentation geometry and lighting. Its display-only additions are documented in [the render script](../examples/presentation.py).

## Full-size study

Measurements below describe the local fan model in its standing pose. They are useful workload examples for the toolkit. They do not establish the dimensions of a production asset.

| Check | Measured result |
| --- | --- |
| Editable assembly | 3,086 mesh objects, 131 mount or group nodes, 2,490 distinct meshes and 1,701,302 triangles. |
| Partition | 23 regions cover all 3,217 IDs exactly once. All 23 native region files reopened. The matching GLB kit reproduced the full GLB and JSON byte for byte. |
| Service access | 16 additional branch exports cover 2,595 distinct IDs. These selections overlap. A whole arm includes its shoulder cover. |
| Local edits | Separate knee and shoulder tests altered one linked fastener at a time and retained all 3,085 other mesh objects. |
| Exchange | A clean Blender import reproduced the full triangle and material counts. The largest assembly bound difference was under 0.000002 m. |
| Contact | Six sole patches meet the floor. The study tests the selected pose with labelled balance estimates. Joint travel and actual load capacity are unverified. |
| Facility | 296 mesh objects, 444,252 triangles and 24 scale figures. The combined environment contains 2,145,554 triangles. |
| Drawings | Five exploded views have 59 callouts. Every leader was checked against a rendered group index. All five scenes restored their installed transforms. |

Blender 4.5.3 LTS on Windows ran one background worker at a time on a four-core CPU with integrated graphics and 7.60 GiB of physical memory. The CPU renderer used about 1.27 GiB of peak process memory for the 1920 × 1080 full-height dock view. The render itself took about 49 minutes at up to 40 samples. Denoising and lens processing ran separately. See [rendering](rendering.md) for the low-memory workflow.

The [body reference notes](references/body.md) and [facility notes](references/hangar.md) distinguish visible evidence from interpretations. Most mesh identifications depend on product references or inferred structure. An authenticated orthographic set for the selected film state was unavailable. The public checkout includes no film capture, character shape data, set geometry or character renders.

## Continue development

1. Reproduce the sample from a clean checkout and run the [tests](../CONTRIBUTING.md).
2. Save a new installation manifest after revising a mount. Compare placements, sharing and mesh bounds after each extraction and return.
3. Repeat the partition and import checks when changing the exchange profile. Preserve the GLB and JSON together and use the kit index from the same revision.
4. Review source attribution, embedded dependencies and distribution rights for each additional work. Recheck the side silhouette and seating surfaces if better-matched references become available.
