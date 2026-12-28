# Portable finishes

Use this optional step to make a presentation copy of a standard PCF GLB.
The copy contains the new UVs, tangent frames and PNGs. Its installation
records, node names and mesh sharing stay intact. Keep the untextured
pair for editing, lossless [kits](kit.md) and [subsets](subsets.md).
The [offline inspector](inspection.md#keep-embedded-finishes) can also
extract parts, branches and custom sets from the finished pair. Its
inspection lighting shows the material factors. To see the images, open
the downloaded GLB in a PBR reader.

## Try the inspection cover

Run the [quick start](quickstart.md) to create `build/cover/installed.glb`
and `installed.json`. In a Python environment with NumPy 2 and Pillow 11 or
newer, run these commands from the checkout root.

```powershell
python -m pip install -e ".[surface]"
python -B examples/finish_cover.py build/cover/installed.glb build/finish/cover.glb
python -B -m pcf.audit build/finish/cover.glb build/finish/cover.json --installed build/cover/installed.json
```

Choose a new destination for every run. Import `build/finish/cover.glb` into
a PBR reader. In Blender use **File → Import → glTF 2.0** and switch to
**Material Preview**. Move a narrow reflection across the panel, then inspect
the frame and a screw from the side. The panel has a fine orange-peel finish.
The steel and frame share a brushing direction and surface relief but retain
different pigments. The gasket, markings and sockets retain their original
materials.

The [example](../examples/finish_cover.py) computes both sets of fields
numerically. It produces seven embedded images, four mapped primitives
and four distinct meshes. The installation audit checks 13 nodes, including
11 mesh objects. As a separate check, run the [glTF validator](validation.md)
on the resulting binary. An installation audit alone cannot certify how
another application will shade it.

## Supply your own fields

Pass an iterable of [Tile records](../src/pcf/surface.py) to
`pcf.surface.apply_tiles(source, destination, tiles)`. Here is a small,
deliberately uniform example for a single named material in the cover.

```python
from pathlib import Path

import numpy as np

from pcf.surface import Tile, apply_tiles


def field(rgb):
    return np.full((32, 32, 3), rgb, np.uint8)


finish = Tile(
    name="satin",
    tile_m=0.25,
    normal=field((128, 128, 255)),
    mr=field((255, 205, 255)),
    bases={"Enamel": field((68, 102, 116))},
    clearcoat=0.15,
    coat_roughness=0.21,
)
print(apply_tiles(Path("build/cover/installed.glb"), Path("build/finish/satin.glb"), [finish]))
```

The input must be a standard, dense [PCF assembly](validation.md) with its
same-stem JSON manifest. Use indexed triangles with float32 positions and
unit normals. The input must have no previous textures, unused data or
compressed attributes. The material names in `bases` are exact and unique
across the tile sets. Each set supplies matching square RGB8 arrays.

| Field | Interpretation |
| --- | --- |
| `bases` | One absolute sRGB colour map per opaque source material. The new base colour multiplier is white. |
| `mr` | Linear data. Red is 255, green is roughness and blue is metalness. |
| `normal` | Linear tangent-space normal map, with the green channel along increasing V. |
| `tile_m` | Repeat length in mesh-local metres. Adjacent primitives use the same mesh-based phase. |
| `normal_scale` | Nonnegative tangent-plane scale, default 1. |
| `metallic_gain`, `roughness_gain` | Each gain first scales its original material factor. The result is capped at 1 before sampling the corresponding map. |
| `clearcoat`, `coat_roughness` | Optional values between 0 and 1. A positive coat requests [KHR_materials_clearcoat](https://github.com/KhronosGroup/glTF/blob/main/extensions/2.0/Khronos/KHR_materials_clearcoat/README.md). Readers without this extension still receive the underlying PBR layer. |

Textures repeat in both directions. Keep opposite edges periodic and use
an unscaled local frame if the specified pitch matters. A generator can
yield one finish set at a time. The writer spools the binary payload to
disk in the destination directory, then reads back the installation.
Allow space for a temporary payload plus the final GLB.

## Projection and seams

[The projection routine](../src/pcf/uv.py) works in glTF coordinates with
Y up. It selects the plane with the greatest projected face area and
preserves a consistent downward V direction on vertical faces. It adds
rows at projection or handedness boundaries and includes a four-component
tangent for every mapped vertex. The source row lookup reconstructs each
original corner, including repeated vertices which share a position.

```python
from pcf.uv import coordinates

rows, uv, tangent, remap = coordinates(positions, normals, indices, tile_m=0.25, mesh_key="panel")
assert (rows[remap] == indices).all()
new_positions = positions[rows]
new_normals = normals[rows]
```

For very thin faces, the algorithm first tries translating a triangle by
whole repeats to improve float32 precision. In extreme cases it can also
reset its phase or rotate its projection. Exact zero-area triangles remain
degenerate. UV islands overlap by design. Use the [paint workbench](painting.md) to unwrap
a fresh standard copy for unique labels or separate per-mesh artwork. Inspect
the result under grazing light for discontinuities on curved surfaces.
