# Project status

## Static assembly toolkit

The access-cover example, GLB reader, support check and optional Blender sidebar are implemented. The exercise starts with eight linked screws, separates one, edits its head and restores the mount. The generated GLBs cover the complete assembly, a branch and an individual mesh.

| Check | Evidence from Blender 4.5.3 LTS on Windows |
| --- | --- |
| Save and reopen | Eight screws remain, one mesh is independent and seven screws share their data. |
| Source against GLB | Thirteen nodes and eleven bounds checked in each complete assembly. |
| Khronos validator 2.0.0-dev.3.10 | Four example GLBs, zero errors and zero warnings. |
| Sidebar operators | Isolate, show, hide, split, offset, restore, export and reopen exercised in background mode. |
| Static footprint | Unit tests cover contact groups, signed margins and stale geometry. |

## Local asset study

The draft whole-body layout and knee inspection passed their first static exchange checks. The knee study changed one of twelve fasteners, reloaded the result and confirmed the eleven neighbours retained their geometry and position. Detailed limbs and a separate maintenance bay are under review. The visual evidence has limitations described in the [reference guide](references/body.md).

The public tree contains no character package, proprietary reference captures, animation or film footage. A local check is separate from clearance for publishing an asset.

## Resume

Use [the reproduction steps](quickstart.md) on a clean checkout. Re-run the sample and tests after changing mesh construction, identity fields or transforms. Retain a source-side manifest for every review export. Continue with torso integration, static fit checks, material tests and scope-specific documentation.
