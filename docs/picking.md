# Identify parts in a still

[The picker](../tools/pick.cjs) turns a fixed camera and a PCF GLB into a compact table of visible part IDs. A reader can highlight the surface under a pointer or link a label to the [catalogue](catalog.md) on a computer without a 3D viewport. The JSON contains the projected silhouette and internal outlines of the subject. Treat it as derived artwork when reviewing a release.

## Check the public cover

Use Node.js 22 or later. No packages are required. After [building the sample](quickstart.md), run the following from the repository root.

```sh
node tools/pick.cjs examples/cover.lens.json build/cover/front.json build/cover/installed.glb
node tests/pick.test.cjs
```

The 700 × 700 orthographic view contains all eleven mesh IDs. Coordinates start at the top left and count from zero. Pixel (350, 350) is `lid.panel`, (514, 186) is `lid.screw.02`, and (0, 0) is the background.

Each run stores two unsigned 16-bit integers in little-endian order. The first value gives its length and the second indexes `ids`. A run can cross a row boundary and will split before its length exceeds 65,535. Entry zero is the empty string. The following Node.js example extracts the fastener from the cover.

```js
const frame = require("./build/cover/front.json");
const data = Buffer.from(frame.rle, "base64");
const target = 186 * frame.width + 514;
let offset = 0;
for (let p = 0; p < data.length; p += 4) {
  offset += data.readUInt16LE(p);
  if (target < offset) {
    console.log(frame.ids[data.readUInt16LE(p + 2)]);
    break;
  }
}
```

For frequent lookups, expand the table into a `Uint16Array` once and address it with `y * width + x`. Map the displayed rectangle to the original image dimensions before sampling. For an offline reference, append `#part=` and the URL-encoded ID to the catalogue filename.

## Match a camera

[cover.lens.json](../examples/cover.lens.json) provides a small sample. Record a still from a Blender camera using the same pose, frame aspect, resolution and render region as the picture. Use a unit-scale camera and the full uncropped frame. Set the output scale to 100%.

| Field | Meaning |
| --- | --- |
| `width`, `height` | Pixel dimensions. The product must be at most 4096 × 2160. |
| `world` | Camera-to-world transform in four Blender rows. The right, up and backward directions are columns 0–2. Translation occupies column 3. |
| `plane` | Four XYZ corners from `camera.data.view_frame(scene=scene)` in camera space. |
| `type` | Blender camera type, either `ORTHO` or `PERSP`. |

The PCF GLB uses metres and glTF axes. The picker accounts for the axis conversion. The mesh hierarchy must be in its actual visible pose, so use the installed GLB when checking an installed view. Supply additional GLBs in the same world frame to include a stand, tools or other assemblies. Files are read in order and share one depth buffer. Each mesh needs an ID unique across the entire scene. The limit is 65,535 included mesh IDs. At equal depth the first hit wins. The `--omit` argument takes a path to a JSON list of exact IDs. Omission skips the named geometries and retains the transforms of their descendants. To hide a whole branch, list every member.

For a scene built from three installed models, prepare a JSON array such as `["lid.panel"]` and pass its path last. Here the stand and tool are separate files supplied by the operator.

```sh
node tools/pick.cjs examples/cover.lens.json build/cover/inspection.json build/cover/installed.glb stand.glb tool.glb --omit omit.json
```

## Limits

The picker projects ordinary, two-sided triangles with embedded float32 positions. The near plane is 0.032 m. There is no far clip. It tests the closest surface at each pixel centre, treating all materials as opaque. A reflected object, glow, haze, depth of field or filtered silhouette may extend outside the indexed geometry. Sub-pixel objects can be absent. A part ID can refer to several small details built into one mesh.

The tests compare two camera projections with an independent ray calculation. They also cover parent transforms, shared meshes, disjoint files, omitted parts, clipping, edge ownership, long runs and malformed input.
