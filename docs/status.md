# Project status

PCF Rim covers static mechanical assemblies. The [fieldbook](../README.md) presents the full study. The [inspection cover](toolkit.md) remains a self-contained example for testing the tools. See the [rights notice](../NOTICE.md) for distribution details.

## Static edition 1.0

The [release inventory](release.json) identifies the nine downloads. The Atlas combines the editable scenes and English entry pages. Source contains a prepared construction workspace. The [build guide](rebuild.md) gives exact commands for both paths. The Git tree holds the tools and 75 reviewed display images. It excludes the reference originals, construction geometry and build caches.

| Check | Result |
| --- | --- |
| Distribution copies | Reopened 166 Blender files with automatic execution disabled. The 12 dock camera matrices match the recorded lenses. No linked libraries or unpacked external dependencies were found. |
| Photographs | The 75 [gallery records](../assets/gallery/manifest.json) identify the source PNGs. All PNGs match the original pixels. The 12 dock files omit workstation paths in Blender text chunks. |
| Clean workspace | The 137-stage plan ran without executing render jobs. The first eight construction stages ran separately. The standard GLB, JSON and 47 kit files match the finished edition byte for byte. A full rerender was outside this release check. |
| Offline atlas | Strict verification covered 1,578 inventory entries with no extras, 5,414 local links and 816 part links. The archive also passed its member check. |
| Downloads | Rejoining the 23-region body and 29-region dock kits reproduced both source GLBs and manifests. The independent reader verified 3,217 and 4,329 nodes respectively. |

Reproduction from the extracted Atlas starts in its `PCF` directory. Run `python -B -S ../PCF-local/model/verify_study.py --strict`. To repeat the Python construction tests after installing the pinned dependencies, run `python -B -m unittest discover -s ../PCF-local/model` with `PYTHONPATH=src`. The source-only run passed 491 tests and skipped three that need the installed body. Those three passed in the Atlas. The two construction JavaScript suites passed 16 tests. The independent toolkit passed 205 core, 77 optional and 124 Node tests.

During preparation, two seating suites lacked the fixture survey and plates in a clean workspace. Source now includes those inputs under `test-data`. Resetting saved file browser paths also changed binary sizes and dependent checksums. The original verifier detected the stale inspection template, knee schedule, dock unit sizes and module sheet. Regenerating the affected records restored the checks. The geometry and camera transforms are unchanged.

## What you can use today

| Workflow | Verification |
| --- | --- |
| [Build the cover](quickstart.md) | Thirteen nodes, eleven mesh objects and eight linked fasteners. One screw is edited, reseated and reopened. The other seven retain a shared mesh. |
| [Inspect a mount](sidebar.md) | The panel finds an exact ID, reveals a hidden match on request, isolates parts, splits shared geometry, restores mounts and exports a GLB. Background checks also exercise visibility restrictions and invalid IDs. |
| [Separate one washer](pieces.md) | Lift a shell from a linked screw, export it, edit its vertices and restore the original object count with the other seven screws still linked. |
| [Edit a native component](components.md) | Blender opens a single installed branch or a region with downstream branches removed. A verified mesh can return to a new copy of its source. |
| [Rebuild from a GLB kit](kit.md) | The sample can be split into three modules, moved and reconstructed with Python. The installed and reassembled test cases reproduce both original files byte for byte. |
| [Save a partial assembly](subsets.md) | Removing the lid leaves the base mount and two meshes. The tests include reparenting across rotated and reflected mounts, inferred-node removal and rejection of shear. |
| [Identify parts in a still](picking.md) | The orthographic example resolves all eleven cover meshes. The test suite checks projected pixels against independent rays and tests three installed GLBs sharing the same depth buffer. |
| [Inspect parts and branches offline](inspection.md) | Select, isolate, hide and restore meshes or a branch. Download one screw, or the panel and all eight shared screws, with their original installation records. With WebGL 2 disabled, select a mesh in the list and review [six views](inspection.md#save-six-views-of-one-part) at a shared scale. |
| [Personalise one part](painting.md) | Reopen a UV copy of the cover with four distinct layouts. The trial changed one of the eight linked screws with a transparent PNG and preserved the other ten meshes. Seven GLBs, including a partial kit and the painted example, passed Khronos validation without errors or warnings. |
| [Add portable finishes](surfaces.md) | The cover example embeds seven RGB textures. All 13 installation records pass readback and the textured GLB passes the independent validator with zero errors and warnings. |
| [Keep maps on a part](inspection.md#keep-embedded-finishes) | Six downloads from the tile and decal examples cover one mesh, a branch and a set from each. All passed the installation audit and the validator without errors or warnings. Exporting only the panel kept six of the seven images in the tile example. |
| [Combine parts across branches](inspection.md#combine-parts-from-different-branches) | A frame and two screws retain five installation records and two distinct meshes. All five records matched the installed example. |
| [Draw a cross section](inspection.md#look-inside-a-part) | At Y = 0.62 m, five installed cover meshes produce 283 line segments. The SVG and metric JSON use the same surface intersections. A clipped view leaves exported meshes intact. |
| [Compare a returned part](validation.md#compare-a-returned-part) | The whole sample, lid and screw exports identify the same edit. Position and normal arrays changed on one screw. The other ten meshes in the full assembly retained their data. |
| [Inspect the exported geometry](validation.md) | The reader checks identifiers, placement, bounds, materials and parent links. A separate Khronos check reported zero errors or warnings on the four sample exports. |

The [inspection-cover illustration](../assets/manifest.json) uses the same sample with presentation geometry and lighting. Its display-only additions are documented in [the render script](../examples/presentation.py).

## Full-size study

Measurements below describe the fan model in its standing pose. They are useful workload examples for the toolkit. They do not establish the dimensions of a production asset.

| Check | Measured result |
| --- | --- |
| Editable assembly | 3,086 mesh objects, 131 mount or group nodes, 2,490 distinct meshes and 1,727,828 triangles after machining 46 receiving parts. The 3,217 installation transforms were retained. |
| Partition | 23 regions cover all 3,217 IDs exactly once. All 23 native region files reopened. The matching GLB kit reproduced the full GLB and JSON byte for byte. |
| [Module combinations](kit.md) | 303 distinct assemblies passed comparison with the installed model. The set includes all 23 single modules and all 253 pairs, plus paths to the root, presets and disconnected picks. Repeated across the tests, the comparison covered 92,549 mesh placements, 51,195,092 triangles and 15,904 contact records. |
| Partial assemblies | Two independent exports contain 1,869 mesh objects after removing selected panels and 2,189 after omitting inferred nodes. Comparisons with the master cover 2,326,258 installed triangles, their materials and the retained mounting frames. |
| Service access | 16 additional branch exports cover 2,595 distinct IDs. These selections overlap. A whole arm includes its shoulder cover. |
| Local edits | Separate knee and shoulder tests altered one linked fastener at a time and retained all 3,085 other mesh objects. |
| [One screw within a mesh](pieces.md) | A captive screw made of three of eleven connected shells moved 2 mm along its axis. A return through the head into the assembly changed just the 76 selected vertices. The other 218 vertices and 3,085 other meshes were unchanged. The isolated GLB retained all three materials on reimport. |
| [Combined edits](merge.md) | A knee stud grew by 3 mm and a shoulder fastener by 2 mm in separate files. The installed result reopened with the other 3,084 body meshes, 296 bay meshes, nine cameras and 55 lights unchanged. |
| Single parts | The offline inspector's export function produced one GLB and placement manifest for each of the 3,086 mesh objects. All passed independent readback and Khronos validation with zero errors and warnings. |
| [Six views of a part](inspection.md#save-six-views-of-one-part) | CPU projection at a shared scale produced all six nonempty directions for each of the 3,086 mesh objects. At 96 × 76 per direction, thin sections may cover only a few samples. The separate 900 × 700 checks cover ten selected meshes. |
| Custom combinations | One selection from each of 36 files produced 226 mesh objects and 544 installation records in total. The exported files preserved 33 shared instances and 1,038 contact points. All 36 saved combinations passed reimport and validation with no errors or warnings. These samples overlap and do not cover all possible sets. |
| Subassemblies | The same exporter retained all 540 nested selections in the 23 units. The branch tests checked 8,354 installation records with overlapping membership. All 540 exports passed Khronos validation with zero errors and warnings. |
| Exchange | Seven clean Blender import checks included the complete assembly, bay, shoulder, isolated knee fastener, head, separate cabin and installed cabin. The standard assembly's largest bound difference was under 0.000002 m. |
| Materials | Across 46 finishes, 9,087 material assignments account for every triangle in the assembled GLB, counting shared meshes at each installed position. |
| [Textured exchange](surfaces.md) | The 104.2 MiB presentation copy maps 1,710,625 triangles across 20 finishes. The GLB retains every triangle corner, position and normal, including across UV seams. Blender found all 26 packed textures in a fresh scene. The validator reported zero errors, warnings or informational messages. |
| [Textured parts](inspection.md#keep-embedded-finishes) | The 23 whole modules retained the mesh streams, UVs, tangents, material bindings and image bytes for all 3,086 installed meshes. One part, one branch and one custom selection per module brought the check to 92 GLBs. All 92 passed readback and validation with zero errors and warnings. |
| [Paint edition](painting.md) | A separate 74.9 MiB GLB uses 199,178 UV islands across the 2,490 distinct meshes. The clean Blender import preserved the position and texture coordinate at each of 4,891,500 corners before counting repeated placements. A second 23-module kit reproduced this GLB and the matching manifest byte for byte. |
| Paint coverage | Individual layouts cover 15.0 to 86.1 percent of their unit square, averaging 52.2 percent. The untextured copy has 7,223 unused UV notices, one per primitive. Full validation reported zero errors and zero warnings. A numerical fallback gave 972 faces their own outlines. |
| Interfaces | The local study records 117 mounting axes, 34 pin centres and 22 pairs of actuator endpoints. The comparison uses the exported coordinates. |
| Seated parts | A static screen found 102 crossing pairs between regions and 18 inside specifically selected foot interfaces. The same screen found zero after cutting the receiving surfaces. Two shallow boundary contacts remain separately recorded. |
| Within each region | 327,238 pairs of distinct mesh objects include 21,823 bounding box candidates. A segment passed through a triangle interior in 7,073 pairs. The reader checked each recorded face against the exported geometry. Joined castings, fasteners and overlapping layers can all contribute. This count excludes pairs of shells inside a single mesh. |
| Alternative shaft seats | Using 68 installed shapes as gauges led to 263 revised receivers. All 344 fitted pairs retained contact within the 0.01 mm numerical tolerance. None of the 1,221 positive box candidates among 207,502 shaft pairs had measurable common volume. The full screen cleared 396 crossings, leaving 6,677 within regions. The other 2,823 meshes matched. Two thumb sections lost 55.1 percent of their modeled volume. Inspect these thin features before editing. |
| Returned knee pairs | Two 79-part regions have 6,162 internal pairs. Before revision, 95 pairs on one side and 96 on the other crossed. After 42 edits, none crossed in the isolated files or the installed GLB. The largest computed common volume was below 2 × 10⁻¹³ m³. Each retaining seat and lower sill bears against its guard separately. |
| Combined body | 305 revised receivers, 2,781 unmodified meshes and 1,868,200 triangles. In the 4,760,155-pair repeat, 587 prior crossings disappeared and no new pair crossed. All 6,486 remaining within-region crossings are identified in the offline catalogue. |
| [Contact](support.md#measure-the-projected-triangles) | Blender and an independent GLB reader found 436 horizontal triangles across six pads. The projected union is 100.240 m². A further 1.424 m² counts twice at tread joints within the two forefoot pads. The support hull covers 719.699 m² including gaps. |
| Alternative pads | Fusing 72 shells produced six closed meshes. The repeated area disappeared and the change in the contact outline of each pad was below 0.1 mm². The installed assembly preserves the separate tread shapes for editing. |
| Facility | 296 mesh objects, 444,252 triangles and 24 scale figures. The combined environment contains 2,172,080 triangles. |
| Installation in the bay | A separate screen covered all 913,456 body and facility mesh pairs. The two-way triangle test detected no strict crossing. All six possible contacts were confirmed at sole patches on the floor. |
| Transfer gate | The optional entrance adds 70 meshes and 102,168 triangles to the bay. A separate test of 2,415 pairs inside this structure found no strict crossings. The rear landing scene has 3,452 mesh objects and 2,274,248 triangles. |
| Ground equipment | A separate foreground tractor adds 90 meshes in place of one fleet vehicle. All four tyres meet the apron. The test covered all 26,550 pairs between the tractor and the remaining facility meshes. |
| Maintenance equipment | A 50-mesh light attaches to the gallery rail. The lamp test checked all 14,800 facility pairs and found only the intended contacts. The service view adds 89 detail meshes. Both open and closed states were checked against the fitted panels. |
| Separated assembly | A stationary service fixture supports a 249-mesh branch at a 4 m offset. A new contact screen tested 1,430,679 mesh pairs. The twenty measured seating surfaces include both sides of each of four clamps. The fixture is an interpretation. |
| Optional interior | 392 additional meshes and one revised pressure shell bring the assembled variant to 3,478 mesh objects and 2,310,336 triangles. The added internals are inferred. The 1,224 retained shell vertices keep their original coordinates. |
| Complete dock | One editable project contains the fitted assembly, a lined head, both crew stations, the building and service equipment. Its 4,072 mesh objects have 3,351,322 triangles. The portable export has 4,329 installation nodes. A fresh Blender session imported the shaft study, fitted assembly and complete dock from their GLBs. |
| Occupied set in parts | 29 independent native units cover all 4,072 meshes, including the flight deck and the equipment. Each reopened with the expected mounting frames and sharing. The largest native component is under 4 MiB on disk. All 29 GLB modules passed the glTF validator without errors or warnings. Reassembly restored both the binary file and the manifest byte for byte. |
| [Individual exports from the dock](inspection.md) | All 4,072 single meshes and 725 nested branches passed readback and Khronos validation with zero errors, warnings or informational messages. Branches overlap. The single meshes cover the installed 3,351,322 triangles exactly once. |
| [Portable dock materials](surfaces.md) | A 207.2 MiB GLB carries 106 embedded PNGs. Of 145 materials, 84 use texture maps across 3,219,997 installed triangles. The comparison checked positions, normals and triangle corners against the plain exchange copy, including at texture seams. Both copies have identical placement manifests. |
| Two returns to the set | The [plain editing source](components.md) let a knee stud and ten connector tips return to the lit file. A separate pair of edits changed two light fittings. In each case, the other 4,070 mesh objects, 12 cameras, 104 lights and all installation frames survived the round trip. |
| Equipment interfaces | Of 2,187,127 cross-group pairs, 40 showed triangle crossings. Earlier equipment trials recorded 38 as attached accessories. The remaining two involve the lamp's upper pad and retaining sleeve at the rail. The individual lamp study measured a maximum vertical offset under 0.00012 mm at those seat planes. All 40 remain in the report. |
| Reversible cuts | Three cuts through the 641-part cabin assembly exposed 385 cut regions on 292 distinct parts. Matching closed views restore the source geometry. The six photographs come from the editable projects. |
| [Interactive sections](inspection.md#look-inside-a-part) | Three perpendicular cuts per file produced 316,898 line segments in 108 sections. An independent traversal matched the segment coordinates within 0.000001 m. |
| Photograph picking | Blender reopened 45 projects and cast 30,095 rays, sampling each visible ID and available background in 60 views. The first hit agreed at 30,088 points. At the seven disagreements a separate triangle test found both surfaces within one single-precision step of depth, at most 0.010742 mm apart. The offline report preserves both IDs. Unsampled pixels may differ. |
| [Camera selection](sidebar.md) | All 12 named cameras in the occupied set opened by exact name. An ordinary object and a missing camera were rejected. The saved scene digest stayed unchanged. Across 12 additional ID maps, 3,102 distinct meshes have visible pixels. Of 6,838 sample rays, 6,837 returned the same ID in Blender. The two parallel gallery surfaces at the remaining sample differed in depth by 0.002657 mm or less. |
| Drawings | Five exploded views have 59 callouts. Every leader was checked against a rendered group index. All five scenes restored their installed transforms. |

A separate Blender check reopened 69 scene and component files with automatic scripts disabled. The [reference comparison](references/body.md) used 74 measurements across five product photographs. Of these, 23 differed from the projection by more than 2% of the estimated crown-to-ground height in that photograph. Seven remained outside that band under the sampled camera and landmark changes. All seven were in the front view of a more parallel-footed figure. Sixteen further measurements of another build helped distinguish stance and camera angle from shape. The installed pose keeps the tested ankle and sole contacts.

## Still production on an integrated GPU laptop

Blender 4.5.3 LTS on Windows ran one background job at a time on a four-core CPU with integrated graphics and 7.60 GiB of physical memory. The table separates Cycles CPU sampling time from the atmospheric pass. Denoising and file loading add time.

| View | Pixels | Cycles seconds | Peak Blender MiB | Atmosphere seconds |
| --- | --- | ---: | ---: | ---: |
| Full-height dock | 1920 × 1080 | 6,623 | 1,093 | 143 |
| Portrait | 1800 × 2700 | 9,120 | 1,294 | 68 |
| Upper gallery | 2560 × 1440 | 16,318 | 1,118 | 121 |
| Rear landing | 2560 × 1440 | 8,582 | 1,464 | 52 |
| Reverse portrait | 1800 × 2700 | 9,869 | 1,327 | 64 |
| Exposed structure | 1800 × 2700 | 10,329 | 1,245 | 117 |

A separate 1920 × 1080 exposure from the complete editable dock took 8,250 seconds with up to 48 samples, including denoising and writing the file. Its peak working set was 1,837 MiB. The other eleven cameras in that file use a 1024 × 576 review preset with up to 24 samples.

The full-height dock view in the table used up to 40 samples. The portrait used up to 72. System free memory fell to 32 MiB during the portrait job and to 10 MiB during the exposed structure job. Allow extra memory for interactive work. A separate clean import and render of the textured exchange copy peaked at 1,646 MiB. See [rendering](rendering.md) for the low-memory workflow.

The intersection check looks for edges crossing triangle interiors in the installed pose. It can miss coplanar contacts, complete containment and overlaps inside a mesh. The study does not check clearance along a removal path. A fixed installation frame is a place to put a component back. It carries no joint limits or mass properties. For example, the standing surface centre has a projected margin of 7.763 m inside the support hull. It weights exposed and hidden triangles by area. Real loads, joint travel and dynamic stability remain unknown.

The [body reference notes](references/body.md) and [facility notes](references/hangar.md) distinguish visible evidence from interpretations. Most mesh identifications depend on product references or inferred structure. An authenticated orthographic set for the selected film state was unavailable.

The next visual check is a short set of representative frames at the intended resolution. Compare the visor, inlet, floor reflections and silhouettes with the installed cameras. Measure device memory, file writing and denoising separately. Check swept clearances before moving any fitted part. No GPU timing or motion study is part of this milestone.

## Continue development

1. Reproduce the sample from a clean checkout and run the [tests](../CONTRIBUTING.md).
2. Save a new installation manifest after revising a mount. Compare placements, sharing and mesh bounds after each extraction and return.
3. Repeat the partition and import checks when changing the exchange profile. Preserve the GLB and JSON together and use the kit index from the same revision.
4. Review source attribution, embedded dependencies and distribution rights for each additional work. Recheck the side silhouette and seating surfaces if better-matched references become available.
