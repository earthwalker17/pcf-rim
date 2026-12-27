# Inspect parts and subassemblies offline

Use [tools/inspect.html](../tools/inspect.html) to inspect a PCF module at its stored pose. Download or check out the repository before opening that file in a desktop browser. The HTML page needs its neighbouring CSS and JavaScript files. This tool reads local files in the browser and works without a server.

![A socket screw selected in the local viewer, with its part ID, dimensions and mounting group](../assets/inspector.png)

## Try the inspection cover

Build the [public example](quickstart.md), then open the viewer and drop the following two files together.

- `build/cover/installed.glb` provides the geometry.
- `build/cover/installed.json` preserves the original mounting frames. You can also attach it after opening the GLB.

Search for `lid.screw.02` or click the screw in the view. To see its head shape, choose **Isolate** and turn off **Highlight**. The dimensions refer to axis-aligned bounds in the loaded scene, in metres. Each material slot is listed by name. Choose **Clay** for a neutral relief study. **Evidence** colours a part by the kind of reference recorded for it.

| Control | Result |
| --- | --- |
| Drag in the view | Orbit the camera about the model |
| Shift + drag | Pan |
| Scroll or pinch | Zoom |
| Camera buttons | Fit one of six orthographic views |
| Click or tap a surface | Select the closest visible mesh |
| Filter the list | Find an ID, material, or reference |
| Hide a selected mesh | Inspect a concealed surface |
| Show all | Return hidden parts to view |

The camera looks at the front from glTF +Z. Left is the assembly’s +X side. The model and its installation frames stay fixed. Lighting is an inspection aid. The viewer uses a metallic-roughness approximation and emission, with a selection highlight separate from the material colour. WebGL 2 is needed for the 3D surface. The part list and paired export can also work with rendering disabled.

## Save and verify

With the part selected, use **Save part** to save the GLB and JSON separately. For the example below, place the downloads together under `build`. If the browser adds duplicate-name suffixes, give them the same stem first.

```powershell
$env:PYTHONPATH = "src"
python -B -m pcf.audit build/part-lid.screw.02.glb build/part-lid.screw.02.json --installed build/cover/installed.json
```

Load the new pair in the viewer or open the GLB in a modelling tool. The extracted node sits at its own origin. The sidecar retains `installed_world` and `installed_parent` for placement in the full assembly. Check those records against a trusted original before reusing a mount. For editing a native Blender component and returning it to the source, use the [component workflow](components.md). For a whole branch or a kit with no duplicate parts, use [the kit tools](kit.md).

## Export the panel with all eight screws

1. Open the two `installed` files and select `lid.screw.02`. Expand **Subassembly** in the details panel.
2. Choose `lid` in the list of ancestors. **Isolate branch** displays nine meshes and limits the list to those parts. Turn off **Visible only** to browse the hidden items. **Hide branch** removes the panel and screws from view. Click **Show all** to inspect the complete cover again.
3. Use **Save branch** to download `branch-lid.glb` and `branch-lid.json`. Open the pair in a second inspector. The mounting group and all nine mesh nodes are present. The eight screws still share one mesh.
4. To verify the exported branch against the original, put it in `build` and run the following command.

```powershell
$env:PYTHONPATH = "src"
python -B -m pcf.audit build/branch-lid.glb build/branch-lid.json --installed build/cover/installed.json
```

The branch starts at the chosen root's local origin. Its children keep their local transforms, including nested groups and mesh parents. The JSON preserves each node’s installation record. To reinstall the entire branch, use the recorded installation transform on its root once.

The menu follows parent links in the active GLB. Hidden descendants in the file belong to the export. A branch opened from a kit file is limited to that file’s members. Load the installed assembly to include descendants in other modules. Use [partial exports](subsets.md) when you want to omit particular branches.

## Input profile

Use static PCF exports with individually identified mesh nodes. The extraction tool handles the position, normal and index data of untextured triangles, including multiple primitives and shared meshes. It accepts the project’s standard PBR factors and emissive strength. **Save part** exports one mesh. **Save branch** includes its selected root and all descendants in that file. To split a virtual instance, use the [Blender tools](sidebar.md) first. Treat the assembly and its manifest as a pair. The viewer cannot recover installation metadata lost before export.

The viewer is scoped to PCF files. It does not retrieve external buffers or textures. Skinning, animation, texture maps, arbitrary glTF extensions and compressed geometry are outside the inspection profile. Load one module at a time on a shared-memory device. Keep large work in a saved copy and close the viewing tab when you are done.

## Run the checks

Use Node.js 22 or newer. The synthetic cases are independent of the example and require no package installation.

```sh
node --test --test-concurrency=1 tests/inspect-render.test.cjs tests/inspect-extract.test.cjs
```

The tests cover transforms, instances, depth picking, material and geometry checks, single-part and branch exports, invalid input, and renderer lifecycle. To check actual shader compilation and download behaviour, run the inspection cover walkthrough in a browser as well.
