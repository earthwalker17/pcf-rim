# Rendering on shared memory

Render one scene at a time. Hide unneeded equipment before rendering. Use linked mesh data for repeated fasteners. Monitor free system memory as well as Blender's working set. The integrated GPU also consumes system RAM. A small Cycles tile can reduce image-buffer cost, while geometry, shader data and acceleration structures still need to fit.

## Profile a job

The optional launcher profile uses [psutil](https://pypi.org/project/psutil/).
Logging alone works with the Python standard library. Run from the repository
root in a separate tools environment. Put launcher options before the script
path. Arguments after the path go to the Blender script.

```sh
python -m pip install psutil
python tools/run_blender.py --threads 4 --profile build/profile.json --log build/build.log blender/assembly_cli.py --sample build/profile-cover
```

Choose fresh filenames for `--log` and `--profile` on every run. The launcher
checks both paths, creates missing parent directories and reserves the files
before starting Blender. It rejects existing files, dangling links and paths
that would use one output file as a directory for the other. Keep these paths
separate from the script's own inputs and outputs. To repeat the example, also
choose a fresh sample directory.

The profile includes startup and shutdown. The launcher samples available memory every quarter second. Windows also provides a peak working set counter. On Windows the launcher defaults to below-normal priority for the Blender process. If it makes little progress during other work, put `--priority normal` before the script path. For a batch, set `PCF_BLENDER_PRIORITY` to `normal` in that terminal. The command-line choice takes precedence. The profile records the requested Windows priority at launch. Other processes and power settings stay unchanged. On other platforms both choices use the host's default scheduling.

With `--log`, Blender's output and errors go to the same file. The launcher
prints a JSON summary and returns the worker's exit code. On a nonzero exit
it also prints the last 2,000 characters of the log to standard error. The
full log stays on disk. If the launch itself fails or the run is interrupted,
the reserved files may be empty or incomplete.

## Keep the denoiser out of the modelling process

For a still, use Cycles with the following settings. Render one view to disk. Close the worker before processing it.

- Save a **multilayer OpenEXR** in scene-linear Rec.709 with a **Combined** pass.
- In the view layer enable **Denoising Data**. Preserve **Denoising Normal** and **Denoising Albedo**. Include the **Z** pass for depth inspection.
- Disable in-render denoising. The render may use half precision for ordinary HDR ranges. Inspect values for clipping on intense emitters.

Install optional dependencies in the separate environment. On Windows the utility discovers the CPU library and colour configuration from Blender 4.5. Other distributions may require explicit `--library` and `--config` paths to a trusted OIDN 2 library and Blender's OCIO configuration. Use the matching CPU backend from the same installation.

```sh
python -m pip install numpy OpenEXR opencolorio Pillow psutil
python tools/develop.py --threads 3 --memory 256 --ev -1.0 build/inspection.exr
```

The utility passes floating-point radiance, normals and diffuse colour to [Open Image Denoise](https://www.openimagedenoise.org/documentation.html). Its memory setting is a target for the filter. EXR decoding, arrays and colour transforms require additional memory. The result uses AgX and goes to a same-stem RGB PNG, replacing a previous PNG of that name. Exposure is in stops. Use `--keep-linear` to preserve intermediate arrays. The default layer is `ViewLayer`.

Measure with representative views. Separate shader compilation and scene loading from actual sampling when comparing EEVEE and Cycles. Keep the raw passes until the processed still is accepted.

## Light through dusty air

For a static camera with linear depth, `pcf.shafts.integrate` measures the
illuminated path through a finite cone of light. It uses NumPy from the
render dependencies. The same function works with a complete array of rays
or a few rows at a time. Supply distances along unit camera rays in metres.

```python
import numpy as np
from pcf.shafts import integrate

eye = (-2, 0, 3)
rays = np.array([(1.0, 0.0, 0.0)] * 3)
depth = np.array([1.0, 2.0, 4.0])
lit = integrate(
    eye,
    rays,
    depth,
    origin=(0, 0, 0),
    axis=(0, 0, 1),
    radius=0.5,
    slope=0.0,
    length=5,
)
np.testing.assert_allclose(lit, [0, 4 / 15, 8 / 15])
```

In this example, the first ray hits a surface before it reaches the lamp
beam. The second stops at the centre. The third sees the full cross section.
The edge tapers smoothly to zero, so the effective path is shorter than the
geometric chord. For a spreading beam, use the tangent of its half-angle as
`slope`. A callback `density(points)` may return a nonnegative multiplier
for each world-space sample. Three samples per visible interval integrate
the uniform-density profile exactly up to floating-point precision. Rapid
density changes may require a finer model.

In a linear RGB pass, multiply the result by an in-scattering coefficient
per metre and the incident lamp radiance before mapping to display values.
The depth array accounts for occlusion from the camera. If a full blocker
ends the beam, shorten its length. For a partly screened lamp, use a
[depth grid from the emitter](shafts.md) to light the open portion.
