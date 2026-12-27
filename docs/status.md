# Project status

PCF Rim covers static mechanical assemblies. The public example is a small inspection cover. The larger fan study uses the same tools in a separate workspace. See the [rights notice](../NOTICE.md) for distribution details.

## What you can use today

| Workflow | Verification |
| --- | --- |
| [Build the cover](quickstart.md) | Thirteen nodes, eleven mesh objects and eight linked fasteners. One screw is edited, reseated and reopened. The other seven retain a shared mesh. |
| [Inspect a mount](sidebar.md) | The panel finds an exact ID, reveals a hidden match on request, isolates parts, splits shared geometry, restores mounts and exports a GLB. Background checks also exercise visibility restrictions and invalid IDs. |
| [Separate one washer](pieces.md) | Lift a shell from a linked screw, export it, edit its vertices and restore the original object count with the other seven screws still linked. |
| [Edit a native component](components.md) | Blender opens a single installed branch or a region with downstream branches removed. A verified mesh can return to a new copy of its source. |
| [Rebuild from a GLB kit](kit.md) | The sample can be split into three modules, moved and reconstructed with Python. The installed and reassembled test cases reproduce both original files byte for byte. |
| [Save a partial assembly](subsets.md) | Removing the lid leaves the base mount and two meshes. The tests include reparenting across rotated and reflected mounts, inferred-node removal and rejection of shear. |
| [Identify parts in a still](picking.md) | The orthographic example resolves all eleven cover meshes. The test suite checks projected pixels against independent rays. |
| [Inspect parts and branches offline](inspection.md) | Select, isolate, hide and restore meshes or a branch. Download one screw, or the panel and all eight shared screws, with their original installation records. The part list and downloads also work with WebGL 2 disabled. |
| [Add portable finishes](surfaces.md) | The cover example embeds seven RGB textures. All 13 installation records pass readback and the textured GLB passes the independent validator with zero errors and warnings. |
| [Combine parts across branches](inspection.md#combine-parts-from-different-branches) | A frame and two screws retain five installation records and two distinct meshes. All five records matched the installed example. |
| [Draw a cross section](inspection.md#look-inside-a-part) | At Y = 0.62 m, five installed cover meshes produce 283 line segments. The SVG and metric JSON use the same surface intersections. A clipped view leaves exported meshes intact. |
| [Inspect the exported geometry](validation.md) | The reader checks identifiers, placement, bounds, materials and parent links. A separate Khronos check reported zero errors or warnings on the four sample exports. |

The [inspection-cover illustration](../assets/manifest.json) uses the same sample with presentation geometry and lighting. Its display-only additions are documented in [the render script](../examples/presentation.py).

## Full-size study

Measurements below describe the local fan model in its standing pose. They are useful workload examples for the toolkit. They do not establish the dimensions of a production asset.

| Check | Measured result |
| --- | --- |
| Editable assembly | 3,086 mesh objects, 131 mount or group nodes, 2,490 distinct meshes and 1,727,828 triangles after machining 46 receiving parts. The 3,217 installation transforms were retained. |
| Partition | 23 regions cover all 3,217 IDs exactly once. All 23 native region files reopened. The matching GLB kit reproduced the full GLB and JSON byte for byte. |
| Partial assemblies | Two independent exports contain 1,869 mesh objects after removing selected panels and 2,189 after omitting inferred nodes. Comparisons with the master cover 2,326,258 installed triangles, their materials and the retained mounting frames. |
| Service access | 16 additional branch exports cover 2,595 distinct IDs. These selections overlap. A whole arm includes its shoulder cover. |
| Local edits | Separate knee and shoulder tests altered one linked fastener at a time and retained all 3,085 other mesh objects. |
| [One screw within a mesh](pieces.md) | A captive screw made of three of eleven connected shells moved 2 mm along its axis. A return through the head into the assembly changed just the 76 selected vertices. The other 218 vertices and 3,085 other meshes were unchanged. The isolated GLB retained all three materials on reimport. |
| [Combined edits](merge.md) | A knee stud grew by 3 mm and a shoulder fastener by 2 mm in separate files. The installed result reopened with the other 3,084 body meshes, 296 bay meshes, nine cameras and 55 lights unchanged. |
| Single parts | The offline inspector's export function produced one GLB and placement manifest for each of the 3,086 mesh objects. All passed independent readback and Khronos validation with zero errors and warnings. |
| Custom combinations | One selection from each of 32 files produced 209 mesh objects and 489 installation records in total. The exported files preserved 33 shared instances and 516 contact points. All 32 saved combinations passed reimport and validation with no errors or warnings. These samples overlap and do not cover all possible sets. |
| Subassemblies | The same exporter retained all 540 nested selections in the 23 units. The branch tests checked 8,354 installation records with overlapping membership. All 540 exports passed Khronos validation with zero errors and warnings. |
| Exchange | Seven clean Blender import checks included the complete assembly, bay, shoulder, isolated knee fastener, head, separate cabin and installed cabin. The standard assembly's largest bound difference was under 0.000002 m. |
| Materials | Across 46 finishes, 9,087 material assignments account for every triangle in the assembled GLB, counting shared meshes at each installed position. |
| [Textured exchange](surfaces.md) | The 104.2 MiB presentation copy maps 1,710,625 triangles across 20 finishes. The GLB retains every triangle corner, position and normal, including across UV seams. Blender found all 26 packed textures in a fresh scene. The validator reported zero errors, warnings or informational messages. |
| Interfaces | The local study records 117 mounting axes, 34 pin centres and 22 pairs of actuator endpoints. The comparison uses the exported coordinates. |
| Seated parts | A static screen found 102 crossing pairs between regions and 18 inside specifically selected foot interfaces. The same screen found zero after cutting the receiving surfaces. Two shallow boundary contacts remain separately recorded. |
| Contact | Six sole patches meet the floor. The study tests the selected pose with labelled balance estimates. Joint travel and actual load capacity are unverified. |
| Facility | 296 mesh objects, 444,252 triangles and 24 scale figures. The combined environment contains 2,172,080 triangles. |
| Installation in the bay | A separate screen covered all 913,456 body and facility mesh pairs. The two-way triangle test detected no strict crossing. All six possible contacts were confirmed at sole patches on the floor. |
| Ground equipment | A separate foreground tractor adds 90 meshes in place of one fleet vehicle. All four tyres meet the apron. The test covered all 26,550 pairs between the tractor and the remaining facility meshes. |
| Separated assembly | A stationary service fixture supports a 249-mesh branch at a 4 m offset. A new contact screen tested 1,430,679 mesh pairs. The twenty measured seating surfaces include both sides of each of four clamps. The fixture is an interpretation. |
| Optional interior | 392 additional meshes and one revised pressure shell bring the assembled variant to 3,478 mesh objects and 2,310,336 triangles. The added internals are inferred. The 1,224 retained shell vertices keep their original coordinates. |
| [Interactive sections](inspection.md#look-inside-a-part) | Three perpendicular cuts per file produced 305,471 line segments in 96 sections. An independent traversal matched the segment coordinates within 0.000001 m. |
| Drawings | Five exploded views have 59 callouts. Every leader was checked against a rendered group index. All five scenes restored their installed transforms. |

Blender 4.5.3 LTS on Windows ran one background job at a time on a four-core CPU with integrated graphics and 7.60 GiB of physical memory. The revised 1920 × 1080 full-height dock view took 6,623 seconds in Cycles at up to 40 samples. Peak Blender working set was 1,093 MiB. The separate atmospheric pass took 143 seconds and about 338 MiB, excluding denoising. A clean Blender import and render of the textured exchange copy peaked at 1,646 MiB. See [rendering](rendering.md) for the low-memory workflow.

The intersection check looks for edges crossing triangle interiors in the installed pose. It does not resolve all coplanar contacts, complete containment, every possible pair inside a region or clearances along a removal path. A fixed installation frame is a place to put a component back. It carries no joint limits or mass properties.

The [body reference notes](references/body.md) and [facility notes](references/hangar.md) distinguish visible evidence from interpretations. Most mesh identifications depend on product references or inferred structure. An authenticated orthographic set for the selected film state was unavailable. The public checkout includes no film capture, character shape data, set geometry or character renders.

## Continue development

1. Reproduce the sample from a clean checkout and run the [tests](../CONTRIBUTING.md).
2. Save a new installation manifest after revising a mount. Compare placements, sharing and mesh bounds after each extraction and return.
3. Repeat the partition and import checks when changing the exchange profile. Preserve the GLB and JSON together and use the kit index from the same revision.
4. Review source attribution, embedded dependencies and distribution rights for each additional work. Recheck the side silhouette and seating surfaces if better-matched references become available.
