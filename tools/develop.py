# SPDX-License-Identifier: MIT
"""Memory-conscious CPU development of static, multilayer Cycles EXRs.

Open Image Denoise 2 and the AgX configuration are loaded from a local
Blender distribution. No native libraries are distributed by the project.
"""

import argparse
import json
import os
import sys
import time
from ctypes import CDLL, POINTER, byref, c_bool, c_char_p, c_int, c_size_t, c_void_p
from pathlib import Path

import numpy as np
import OpenEXR
import PyOpenColorIO as ocio
from PIL import Image
from run_blender import executable, psutil


def blender_files(blender):
    directory = Path(blender).resolve().parent
    native = directory / "blender.shared" / "OpenImageDenoise.dll"
    if not native.exists():
        native = next(iter(directory.glob("lib/libOpenImageDenoise.so*")), native)
    configs = sorted(directory.glob("*/datafiles/colormanagement/config.ocio"))
    return native, configs[-1] if configs else None


class CpuFilter:
    """Small binding to the public OIDN 2 C interface. CPU buffers only."""

    def __init__(self, library, threads, memory):
        self.device = None
        self.dirs = []
        full_path = Path(library).resolve(strict=True)
        if os.name == "nt":
            self.dirs = [os.add_dll_directory(str(full_path.parent))]
        self.lib = CDLL(str(full_path))
        # The Blender distribution ships device backends as sibling DLLs.
        # Resolve the CPU backend explicitly so discovery doesn't depend on PATH.
        cpu = full_path.with_name("OpenImageDenoise_device_cpu.dll")
        if os.name == "nt" and cpu.is_file():
            self.cpu_backend = CDLL(str(cpu))
        self.memory = memory
        self._bind()
        self.device = self.oidnNewDevice(1)  # OIDN_DEVICE_TYPE_CPU
        self._check()
        self.oidnSetDeviceInt(self.device, b"numThreads", threads)
        self.oidnSetDeviceBool(self.device, b"setAffinity", False)
        self.oidnCommitDevice(self.device)
        self._check()

    def _bind(self):
        ptr, key, size = c_void_p, c_char_p, c_size_t
        signatures = {
            "oidnNewDevice": (ptr, c_int),
            "oidnGetDeviceError": (c_int, ptr, POINTER(key)),
            "oidnSetDeviceInt": (None, ptr, key, c_int),
            "oidnSetDeviceBool": (None, ptr, key, c_bool),
            "oidnCommitDevice": (None, ptr),
            "oidnReleaseDevice": (None, ptr),
            "oidnNewFilter": (ptr, ptr, key),
            "oidnSetFilterInt": (None, ptr, key, c_int),
            "oidnSetFilterBool": (None, ptr, key, c_bool),
            "oidnSetSharedFilterImage": (None, ptr, key, ptr, c_int, size, size, size, size, size),
            "oidnCommitFilter": (None, ptr),
            "oidnExecuteFilter": (None, ptr),
            "oidnReleaseFilter": (None, ptr),
        }
        for name, (result, *args) in signatures.items():
            f = getattr(self.lib, name)
            f.restype = result
            f.argtypes = args
            setattr(self, name, f)

    def _check(self):
        desc = c_char_p()
        code = self.oidnGetDeviceError(self.device, byref(desc))
        if code:
            raise RuntimeError(f"Open Image Denoise error {code}: {desc.value!r}")

    def filter(self, color, normal=None, albedo=None):
        if color.ndim != 3 or color.shape[2] != 3:
            raise ValueError("Expected H x W x 3 color")
        h, w, _ = color.shape
        data = {"color": color, "output": np.empty_like(color, dtype=np.float32)}
        if albedo is not None:
            data["albedo"] = albedo
            if normal is not None:
                data["normal"] = normal
        stream = self.oidnNewFilter(self.device, b"RT")
        self._check()
        try:
            for name, input_array in data.items():
                if input_array.shape != color.shape:
                    raise ValueError(f"{name} shape mismatch")
                a = np.ascontiguousarray(input_array, dtype=np.float32)
                data[name] = a  # keep buffer alive to end of execution
                self.oidnSetSharedFilterImage(
                    stream, name.encode("ascii"), a.ctypes.data, 3, w, h, 0, 0, 0
                )
            self.oidnSetFilterBool(stream, b"hdr", True)
            self.oidnSetFilterInt(stream, b"maxMemoryMB", self.memory)
            self.oidnCommitFilter(stream)
            self._check()
            self.oidnExecuteFilter(stream)
            self._check()
            return data["output"]
        finally:
            self.oidnReleaseFilter(stream)

    def close(self):
        if self.device:
            self.oidnReleaseDevice(self.device)
            self.device = None
        for directory in self.dirs:
            directory.close()
        self.dirs = []


def read_passes(source, layer="ViewLayer"):
    with OpenEXR.File(str(source)) as exr:
        channels = exr.channels()

        def values(name):
            return np.ascontiguousarray(channels[layer + "." + name].pixels, dtype=np.float32)

        beauty = values("Combined")
        if beauty.ndim != 3 or beauty.shape[2] < 3:
            raise ValueError("Expected a composite with RGB channels")
        rgb = np.ascontiguousarray(beauty[:, :, :3])
        color = values("Denoising Albedo")
        normal = np.stack([values("Denoising Normal." + v) for v in "XYZ"], axis=-1)
        depth = values("Depth.Z") if layer + ".Depth.Z" in channels else None
    np.nan_to_num(rgb, copy=False, nan=0, posinf=65504, neginf=0)
    np.maximum(rgb, 0, out=rgb)
    np.clip(color, 0, 1, out=color)
    np.clip(normal, -1, 1, out=normal)
    return rgb, normal, color, depth


def agx(linear, config, look="AgX - Medium High Contrast", ev=0):
    cfg = ocio.Config.CreateFromFile(str(config))
    src = cfg.getColorSpace("scene_linear").getName()
    effects = ocio.GroupTransform()
    if look:
        effects.appendTransform(ocio.LookTransform(src=src, dst=src, looks=look))
    effects.appendTransform(ocio.DisplayViewTransform(src=src, display="sRGB", view="AgX"))
    cpu = cfg.getProcessor(effects).getDefaultCPUProcessor()
    out = np.ascontiguousarray(linear * 2.0**ev, dtype=np.float32)
    cpu.applyRGB(out)
    return np.clip(out, 0, 1, out=out)


def save_png(display, path):
    image = Image.fromarray((np.clip(display, 0, 1) * 255 + 0.5).astype("uint8"))
    Path(path).parent.mkdir(exist_ok=True, parents=True)
    image.save(path, format="PNG", compress_level=3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exrs", type=Path, nargs="+")
    parser.add_argument("--ev", default=0, type=float)
    parser.add_argument("--look", default="AgX - Medium High Contrast")
    parser.add_argument("--threads", type=int, default=3)
    parser.add_argument("--memory", default=256, type=int, help="OIDN memory target in MB")
    parser.add_argument("--library", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--layer", default="ViewLayer")
    parser.add_argument("--keep-linear", action="store_true")
    args = parser.parse_args()
    if args.threads < 1 or args.memory < 1:
        parser.error("Use positive thread and memory values")
    if not args.library or not args.config:
        library, config = blender_files(executable())
    config = args.config or config
    if not config:
        parser.error("Supply --config for the Blender OCIO configuration")
    f = CpuFilter(args.library or library, args.threads, args.memory)
    try:
        for source in args.exrs:
            t = time.monotonic()
            rgb, normal, albedo, depth = read_passes(source, args.layer)
            clean = f.filter(rgb, normal, albedo)
            del rgb, normal, albedo
            if args.keep_linear:
                np.save(source.with_suffix(".linear.npy"), clean, allow_pickle=False)
                if depth is not None:
                    np.save(source.with_suffix(".depth.npy"), depth, allow_pickle=False)
            display = agx(clean, config, args.look, args.ev)
            target = source.with_suffix(".png")
            save_png(display, target)
            metrics = {
                "file": target.name,
                "elapsed_s": round(time.monotonic() - t, 3),
                "size": [display.shape[1], display.shape[0]],
                "oidn_target_mb": args.memory,
            }
            if psutil:
                mem = psutil.Process().memory_info()
                metrics["peak_rss_mib"] = round(getattr(mem, "peak_wset", mem.rss) / 2**20, 2)
            print(json.dumps(metrics), flush=True)
            del clean, display, depth
    finally:
        f.close()


if __name__ == "__main__":
    sys.exit(main())
