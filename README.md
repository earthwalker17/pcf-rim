<!-- SPDX-License-Identifier: MIT -->

# PCF Rim · Gipsy Danger

**[Open the Blender scene](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Dock-1.0.zip) · [Download the full atlas](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Atlas-1.0.zip) · [Get the modelling source](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Source-1.0.zip) · [All files and checksums](https://github.com/earthwalker17/pcf-rim/releases/tag/v1.0.0)**

![Gipsy Danger standing over the floor rails in the Hong Kong service dock](assets/gallery/at-scale.jpg)

*Static model fieldbook · Edition 1.0 · Blender 4.5 LTS · Cycles*

Start on the service floor, take the lift to the visor and look back from inside the helmet. This independent fan study builds the repaired Gipsy Danger from *Pacific Rim* (2013) as a collection of removable mechanical assemblies. Every view in this fieldbook comes from the model. The [gallery manifest](assets/gallery/manifest.json) connects each image to its full-resolution PNG.

| Installation | Regions | Mesh objects | Triangles | Best use |
| --- | ---: | ---: | ---: | --- |
| Standard exterior | 23 | 3,086 | 1,727,828 | Inspect the silhouette, edit a component or apply paint |
| Complete dock | 29 | 4,072 | 3,351,322 | Explore the fitted body, two crew stations, building and service equipment |

## Choose a download

Each link in the table downloads a ZIP. The [release inventory](docs/release.json) lists exact sizes and SHA-256 digests. Extract it before opening a project. All downloads are free. See [rights and attribution](#rights-and-attribution) for the separate software and artwork terms.

| I want to… | Download | Start here |
| --- | --- | --- |
| Open the finished scene | [Dock · 29.1 MiB](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Dock-1.0.zip) | Open `Docked.blend` with automatic scripts disabled. The main aisle is the active view. |
| Browse everything offline | [Atlas · 1.63 GiB](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Atlas-1.0.zip) | Open `index.en.html`. Includes native projects, GLBs, drawings, part picking, surface tools, reports and construction sources. |
| Edit the standard machine | [Body · 35.7 MiB](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Body-1.0.zip) | Open `Gipsy-Danger.blend` or load the GLB and JSON together in the [inspector](docs/inspection.md). |
| Import a textured GLB | [Body · 49.8 MiB](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Enamel-1.0.zip) · [Dock · 85.3 MiB](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Dock-PBR-1.0.zip) | `Enamel.glb` contains 26 images. `Dock-PBR.glb` contains 106. The native scene retains the original lighting. |
| Work on a smaller computer | [23 body units · 38.7 MiB](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Body-Kit-1.0.zip) · [29 dock units · 96.4 MiB](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Dock-Kit-1.0.zip) | Open one file in `units/`, or [reassemble the GLB kit](docs/rebuild.md#reconstruct-a-kit-without-blender). |
| Print or examine the renders | [75 PNGs · 134.6 MiB](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Plates-1.0.zip) | Start with `crest.png` for the upper gallery or `register-systems.png` for the exploded assembly. |
| Rebuild from the blockout | [Source · 6.5 MiB](https://github.com/earthwalker17/pcf-rim/releases/download/v1.0.0/PCF-Source-1.0.zip) | Follow the [build guide](docs/rebuild.md). This attachment includes the matching toolkit, modelling programs and inputs. |

**New to the project?** Try the Dock download first. Choose a camera in **Scene Properties** and use **View → Cameras → Active Camera**. For a browser-only tour, open the Atlas and click a visible part in `docked.en.html`. Use `dock-parts.en.html` to isolate its region or download the mesh with its installation record.

[Service floor](#the-service-floor) · [Structure](#structure-and-armour) · [Modules](#the-23-body-modules) · [Helmet](#inside-the-helmet) · [Reactor](#reactor-and-chest-access) · [Contact](#hand-knee-and-ground-contact) · [Cameras](#twelve-cameras-in-one-scene) · [Edit](#edit-one-bolt) · [Evidence](#evidence-and-limits)

## The service floor

![The empty maintenance bay from the same position as the opening view](assets/gallery/empty-bay.jpg)

The empty bay uses the opening camera. Follow the rails from the foreground to the point where the feet meet the floor. The handrails, crew and tyres of tractor 07 give the dock its scale.

| Tractor 07 at the apron | The inspection lift |
| --- | --- |
| ![A tractor parked next to the armoured foot](assets/gallery/apron.jpg) | ![Crew and lights on the lift near the chest](assets/gallery/inspection.jpg) |

![The upper gallery at visor height, with the bridge crew beside the shoulder markings](assets/gallery/crest.jpg)

At visor height, compare the crew on the bridge with the height of a single painted numeral. The red crown stripe, angular brow and shoulder markings now share a sightline.

## Structure and armour

The crown stands **79.25 m** above the floor. The tips of the dorsal fins reach **81.15 m**. These are measurements of the installed model. The three elevations use one scale.

| Front | Machine left | Rear |
| --- | --- | --- |
| ![Front elevation](assets/gallery/survey-front.jpg) | ![Left elevation](assets/gallery/survey-side.jpg) | ![Rear elevation](assets/gallery/survey-back.jpg) |

| Blockout | Supports | Armour |
| --- | --- | --- |
| ![White blockout](assets/gallery/blockout.jpg) | ![Structural assembly without selected panels](assets/gallery/structure.jpg) | ![Blue armoured assembly](assets/gallery/surface.jpg) |
| Set proportions and axes | 1,869 visible meshes | 3,086 installed meshes |

## The 23 body modules

![Exploded drawing with numbered leaders connecting all 23 regions to their names](assets/gallery/register-systems.jpg)

Start at the pelvic frame, number 06, and follow the assembly lines outwards. The gaps make the connections legible. Each part keeps the transform needed to place it back on the machine. The left and right labels follow the machine's own orientation.

<details>
<summary><strong>Open the illustrated module index</strong> · 23 individually framed studies</summary>

| 01 · Head | 02 · Reactor | 03 · Right shoulder | 04 · Chest |
| --- | --- | --- | --- |
| ![Head](assets/gallery/modules-01.jpg) | ![Reactor](assets/gallery/modules-02.jpg) | ![Right shoulder](assets/gallery/modules-03.jpg) | ![Chest](assets/gallery/modules-04.jpg) |

| 05 · Right upper arm | 06 · Pelvis | 07 · Right forearm | 08 · Right hand |
| --- | --- | --- | --- |
| ![Right upper arm](assets/gallery/modules-05.jpg) | ![Pelvis](assets/gallery/modules-06.jpg) | ![Right forearm](assets/gallery/modules-07.jpg) | ![Right hand](assets/gallery/modules-08.jpg) |

| 09 · Right thigh | 10 · Right knee | 11 · Right shank | 12 · Right foot |
| --- | --- | --- | --- |
| ![Right thigh](assets/gallery/modules-09.jpg) | ![Right knee](assets/gallery/modules-10.jpg) | ![Right shank](assets/gallery/modules-11.jpg) | ![Right foot](assets/gallery/modules-12.jpg) |

| 13 · Spine | 14 · Collar | 15 · Left shoulder | 16 · Left upper arm |
| --- | --- | --- | --- |
| ![Spine](assets/gallery/modules-13.jpg) | ![Collar](assets/gallery/modules-14.jpg) | ![Left shoulder](assets/gallery/modules-15.jpg) | ![Left upper arm](assets/gallery/modules-16.jpg) |

| 17 · Waist | 18 · Left forearm | 19 · Left hand | 20 · Left thigh |
| --- | --- | --- | --- |
| ![Waist](assets/gallery/modules-17.jpg) | ![Left forearm](assets/gallery/modules-18.jpg) | ![Left hand](assets/gallery/modules-19.jpg) | ![Left thigh](assets/gallery/modules-20.jpg) |

| 21 · Left knee | 22 · Left shank | 23 · Left foot |  |
| --- | --- | --- | --- |
| ![Left knee](assets/gallery/modules-21.jpg) | ![Left shank](assets/gallery/modules-22.jpg) | ![Left foot](assets/gallery/modules-23.jpg) |  |

The thumbnails use different scales. The full-size module sheet in the Atlas includes scale bars. The complete dock adds the flight deck, bay, gate, tug, lamp and service equipment as regions 24–29.

</details>

## Inside the helmet

![The detached head over the collar in a stationary maintenance cradle](assets/gallery/saddle.jpg)

The service study lifts the head **4 m** above its installed position. Six pads meet the receiver ring. The cradle and cables are inferred. The model does not specify lifting loads.

| Front | Side | Plan |
| --- | --- | --- |
| ![Closed helmet from the front](assets/gallery/cutaway-face-whole.jpg) | ![Closed helmet in profile](assets/gallery/cutaway-profile-whole.jpg) | ![Closed helmet from above](assets/gallery/cutaway-deck-whole.jpg) |
| ![Front cut through the twin stations](assets/gallery/cutaway-face.jpg) | ![Side cut through the crew station](assets/gallery/cutaway-profile.jpg) | ![Horizontal cut through the cabin](assets/gallery/cutaway-deck.jpg) |

Copper marks the cut surfaces. The three planes intersect **292 distinct parts**. In `cutaway.en.html`, switch back to the closed shell to see where each cut falls.

![Looking aft from the visor at the two operating frames and rear wall](assets/gallery/twins.jpg)

The camera sits just inside the visor, facing aft. Combine dock regions **01** and **24** for the 641-mesh head and crew stations. The available width constrains the layout. The seat spacing, plumbing and console arrangement are interpretations.

| Instruments | Pod assembly |
| --- | --- |
| ![Dedicated close view of the instrument bank](assets/gallery/reticle.jpg) | ![Exploded drawing of the head assembly](assets/gallery/register-pod.jpg) |

## Reactor and chest access

![Orange curved ducts inside a machined reactor rim, seen from the service platform](assets/gallery/chamber.jpg)

Eighteen curved ducts carry a continuous change in colour and brightness. The film suggests the direction of the vanes. Their count and cross sections are modelling choices.

| Access open | Plates restored |
| --- | --- |
| ![Exposed conduit runs and the frame beneath the chest plates](assets/gallery/access.jpg) | ![The same camera with the armour and fittings restored](assets/gallery/closed.jpg) |

The left view hides **97 meshes** including lamps, liners and armour. The camera stays fixed as those parts return. The opening and its brackets are inferred.

<details>
<summary>Inspect the reactor assembly and the service platform</summary>

![Exploded reactor drawing with a separated rim, housing and inlet](assets/gallery/register-reactor.jpg)
![A worker on the bridge below the inlet](assets/gallery/outreach.jpg)

</details>

## Hand, knee and ground contact

![View along the left gauntlet showing the wrist, knuckles and pins](assets/gallery/grasp.jpg)

The left hand contains 99 meshes. Find `arm.l.digit.index.middle.pin` in `crossings.en.html` and look along the pin axis. Compare the original receiver with the bore in the fitted version.

| Right trunnion | Knee assembly |
| --- | --- |
| ![Right knee bearing between the guard and the shin](assets/gallery/bearing.jpg) | ![Knee trunnion and separated bearing surfaces](assets/gallery/register-knee.jpg) |

Each knee keeps 79 parts. The fitted study reshapes 21 on each side. All 6,162 pairs examined within the two knees fell below the 10⁻¹⁰ m³ intersection threshold in this pose. Joint travel remains untested.

![Rear landing and the six ground contact pads beneath the boots](assets/gallery/heel.jpg)

The [footprint calculation](docs/support.md#measure-the-projected-triangles) projects 436 horizontal triangles onto the floor. The six pads touch **100.240 m²** in total, counting shared areas once. Their convex hull spans **719.699 m²** including the gap between the feet. The point in `floor.en.html` is weighted by surface area. Mass distribution and load capacity remain unknown.

## Back and frame

| Rear | Front with armour | Front with panels removed |
| --- | --- | --- |
| ![The dorsal frame, cables and armoured back](assets/gallery/aft.jpg) | ![Full-height portrait from the service floor](assets/gallery/portrait.jpg) | ![The same front camera with the outer layers removed](assets/gallery/exposed.jpg) |

The two front portraits share a camera. Removing 1,217 panels and fittings reveals the internal supports while preserving the mounts. In `layers.en.html`, drag the divider across the torso to follow a single edge between the two views.

<details>
<summary>Overhead gantry, dorsal services and transfer gate</summary>

| Overhead | Dorsal services |
| --- | --- |
| ![Gantry over the head and shoulders](assets/gallery/apex.jpg) | ![Cooling equipment on the dorsal frame](assets/gallery/cooling.jpg) |
| ![Gate jamb at the service tower](assets/gallery/gate-jamb.jpg) | ![The closed entrance seen from the bay](assets/gallery/gate-termination.jpg) |

</details>

## Twelve cameras in one scene

![Docked.blend seen from Camera.docked at 1920 by 1080](assets/gallery/dock-docked.jpg)

`Docked.blend` brings the fitted machine, lined head, two stations, building and equipment together under **104 lights**. All twelve images below use the same installation and exposure. The wide view above is the full-resolution version of the first frame. The other eleven use the 1024 × 576 review preset. The earlier close-ups use dedicated lighting studies.

| 01 · Main aisle | 02 · Tractor 07 | 03 · Right trunnion |
| --- | --- | --- |
| ![Main aisle](assets/gallery/dock-docked.jpg) <br> `Camera.docked` | ![Tractor 07](assets/gallery/dock-tug.jpg) <br> `Camera.tug` | ![Right trunnion](assets/gallery/dock-trunnion.jpg) <br> `Camera.trunnion` |

| 04 · Left gauntlet | 05 · Bridge station | 06 · Reactor ducts |
| --- | --- | --- |
| ![Left gauntlet](assets/gallery/dock-chain.jpg) <br> `Camera.chain` | ![Bridge station](assets/gallery/dock-scaffold.jpg) <br> `Camera.scaffold` | ![Reactor ducts](assets/gallery/dock-chamber.jpg) <br> `Camera.chamber` |

| 07 · Helmet and collar | 08 · Twin stations | 09 · Instrument bank |
| --- | --- | --- |
| ![Helmet and collar](assets/gallery/dock-cowl.jpg) <br> `Camera.cowl` | ![Twin stations](assets/gallery/dock-twins.jpg) <br> `Camera.twins` | ![Instrument bank](assets/gallery/dock-terminal.jpg) <br> `Camera.terminal` |

| 10 · Overhead gantry | 11 · Dorsal frame | 12 · Gate and towers |
| --- | --- | --- |
| ![Overhead gantry](assets/gallery/dock-gantrytop.jpg) <br> `Camera.gantrytop` | ![Dorsal frame](assets/gallery/dock-spine.jpg) <br> `Camera.spine` | ![Gate and towers](assets/gallery/dock-jamb.jpg) <br> `Camera.jamb` |

## Edit one bolt

![Exploded left shoulder carrier, including the cover, axle and retainer](assets/gallery/register-shoulder.jpg)

1. Extract the **Body Kit** beside a [toolkit checkout](https://github.com/earthwalker17/pcf-rim/archive/refs/tags/v1.0.0.zip). Open a terminal in the toolkit folder and run the command below.
2. Use **File → Save As**. In Object Mode open **N → PCF**, confirm the ID and use **Split Shared Mesh** if the fastener shares its geometry.
3. Edit its vertices, retain the origin, part ID and material slots, then restore the mount. [Install the edited part](docs/components.md) into a new copy of the matching body and [compare it](docs/validation.md#compare-a-returned-part) with the original.

```sh
python tools/open_blender.py ../PCF-Body-Kit-1.0/units/arm.l.cap.blend --select arm.l.cap.journal.fix.02
```

To inspect a project without Blender, open `tools/inspect.html` from an extracted toolkit. Drop in a GLB and its matching JSON. Select a part, isolate it and use **Section** to draw a cut. **Try inspection cover** opens the small [standalone example](docs/toolkit.md) immediately.

## Evidence and limits

| Primary basis for each exterior mesh | Count | Examples |
| --- | ---: | --- |
| Film features | 67 | Crown stripe, light positions and vane direction |
| Product or publicity references | 2,122 | Armour breaks, joint covers and surface details |
| Inferred structure | 897 | Internal seats, pipes and brackets |

No matched studio orthographic set was available. Across five product photographs, 23 of 74 measurements differed from the model projection by more than 2% of the estimated crown-to-floor height. Seven differences persisted across the camera and landmark trials, all in the front stance. The shoulders obscure part of the torso depth. See the [body](docs/references/body.md) and [bay](docs/references/hangar.md) reference notes.

The fitted body still has **6,486 within-region crossing pairs**. These include overlapping details and fittings. The static checks do not establish an unobstructed removal path, moving joint limits or physical stability. The [verification record](docs/status.md) describes the tests and their limits.

![A closer view of the helmet beneath the gallery lights](assets/gallery/watch.jpg)

## Build and contribute

[Build from source](docs/rebuild.md) · [Toolkit guide](docs/toolkit.md) · [Rendering on shared memory](docs/rendering.md) · [Test and contribute](CONTRIBUTING.md) · [Report a problem](https://github.com/earthwalker17/pcf-rim/issues)

Keep the installation in metres, with Z up in Blender. Preserve part IDs and mounting frames. When reporting a problem, include the edition, Blender version, file, part ID or camera and a short reproduction. Omit private paths and third-party references from attachments.

## Rights and attribution

PCF Rim is an independent, non-commercial fan study. It has no official affiliation or endorsement. The film, character designs, insignia and other third-party rights remain with their owners. The project cannot grant those rights.

The standalone toolkit uses MIT. Blender integrations and construction programs use GPL-3.0-or-later except as marked. For the contributors' own artwork, credit **PCF Rim contributors · Static edition 1.0**, link to [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) and indicate changes. Read [NOTICE.md](NOTICE.md) before sharing or reusing the combined work.
