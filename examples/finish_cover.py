# SPDX-License-Identifier: MIT
"""Add two periodic metal finishes to the inspection cover, using only numerical fields.

    python -B examples/finish_cover.py build/cover/installed.glb build/finish/cover.glb

The source and output GLBs each have a matching JSON sidecar. The cover keeps its
original blue, dark frame and steel swatches. The gasket, orange line and socket
interiors retain their original untextured materials.
"""

import argparse
import json
import sys
from math import cos, pi, sin
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pcf.surface import Tile, apply_tiles  # noqa: E402


def _bytes(values):
    return np.rint(np.clip(values, 0, 255)).astype(np.uint8)


def _swatch(rgb, reflectance):
    """Vary a cover swatch in linear light and return absolute sRGB bytes."""
    colour = np.array(rgb, dtype=np.float32) / 255
    linear = np.where(colour <= 0.04045, colour / 12.92, ((colour + 0.055) / 1.055) ** 2.4)
    light = reflectance[..., None] * linear
    srgb = np.where(light <= 0.0031308, light * 12.92, 1.055 * light ** (1 / 2.4) - 0.055)
    return _bytes(255 * srgb)


def _normal(height_um, pitch_mm):
    """A positive height gradient tilts the normal back towards lower texels."""
    image = np.ones((*height_um.shape, 3), dtype=np.float32)
    # glTF +U goes right and +V goes down. Both derivatives cross the tile boundary.
    for channel, axis in enumerate((1, 0)):
        delta = np.roll(height_um, 1, axis) - np.roll(height_um, -1, axis)
        image[..., channel] = delta / (2000 * pitch_mm)
    image /= np.linalg.norm(image, axis=2, keepdims=True)
    return _bytes((image + 1) * 127.5)


def _finish(name, tile_m, size, swatches, *, brushed):
    """Filter periodic noise in cycles per mm to set the scale of each machining pass."""
    rng = np.random.Generator(np.random.PCG64(371 if brushed else 827))
    pitch = 1000 * tile_m / size
    u = np.fft.rfftfreq(size, pitch).astype(np.float32)[None, :]
    v = np.fft.fftfreq(size, pitch).astype(np.float32)[:, None]

    def grain(along, across, angle=0.0):
        # Rotate the spectral envelope, leaving the tile's integer cycle counts intact.
        # The two distances are standard deviations of the smoothing kernel in mm.
        a = (u * cos(angle) + v * sin(angle)) * along
        b = (v * cos(angle) - u * sin(angle)) * across
        spectrum = np.fft.rfft2(rng.standard_normal((size, size), dtype=np.float32))
        spectrum *= np.exp((-2 * pi**2) * (a * a + b * b))
        spectrum[0, 0] = 0
        spectrum[size // 2, :] = 0
        spectrum[:, -1] = 0
        field = np.fft.irfft2(spectrum).astype(np.float32, copy=False)
        return np.clip(field / field.std(), -3.5, 3.5)

    haze = grain(12, 7, -0.3)
    passes = grain(11, 1.2, 0.035)
    # Short oblique scuffs interrupt the grain. A second, shallower trace
    # catches a little light alongside the deeper score.
    score = np.clip((grain(8, 0.33, -0.41) - 1.86) * 0.93, 0, 1)
    score += 0.38 * np.roll(score, 3, axis=0)
    if brushed:
        fine = grain(5.4, 0.27, 0.036)
        # Shallow tool tracks with slowly changing spacing and pressure.
        row, col = np.ogrid[:size, :size]
        phase = (49 * row - 2 * col).astype(np.float32) / size + 0.18 * haze
        grooves = (0.5 + 0.5 * np.cos(2 * pi * phase)) ** 2
        grooves *= np.clip(0.55 + 0.21 * passes, 0, 1)
        height = 11 * fine + 6 * passes - 8 * grooves
        rough = 12 * fine + 8 * passes + 5 * haze + 14 * grooves
        tone = 0.038 * haze + 0.028 * passes + 0.021 * fine - 0.046 * grooves
    else:
        # A stippled powder coat softens the traces of sanding underneath it.
        peel = grain(0.85, 0.78)
        sanding = grain(3.6, 0.47, 0.19)
        height = 17 * peel + 6 * sanding + 4 * passes
        rough = 11 * peel + 8 * sanding + 9 * haze + 4 * passes
        tone = 0.058 * haze + 0.023 * peel + 0.016 * sanding

    height -= 32 * score
    rough -= 28 * score
    tone += 0.13 * score
    reflectance = 1 + (tone - tone.mean())
    # Keep the original metallic coefficient. Centre the roughness multiplier
    # at one by compensating for the green channel's nominal byte value.
    mr = np.full((size, size, 3), 255, dtype=np.uint8)
    mr[..., 1] = _bytes(180 + (rough - rough.mean()))
    return Tile(
        name=name,
        tile_m=tile_m,
        normal=_normal(height, pitch),
        mr=mr,
        bases={key: _swatch(rgb, reflectance) for key, rgb in swatches.items()},
        roughness_gain=255 / 180,
        clearcoat=0 if brushed else 0.19,
        coat_roughness=0 if brushed else 0.21,
    )


def cover_tiles():
    """The frame and handle share their finish maps but retain distinct pigments."""
    yield _finish("coat", 0.32, 512, {"Enamel": (72, 121, 147)}, brushed=False)
    yield _finish(
        "brush", 0.128, 256, {"Frame": (50, 63, 72), "Steel": (200, 201, 198)}, brushed=True
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description="Apply periodic finishes to the inspection cover.")
    parser.add_argument("source", type=Path, help="cover GLB with a matching JSON sidecar")
    parser.add_argument("destination", type=Path, help="new GLB and matching JSON sidecar")
    args = parser.parse_args(argv)
    try:
        report = apply_tiles(args.source, args.destination, cover_tiles())
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(report, allow_nan=False))


if __name__ == "__main__":
    main()
