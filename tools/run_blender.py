# SPDX-License-Identifier: MIT
"""Launch a single headless Blender worker and optionally log memory with psutil."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

try:
    import psutil
except ImportError:
    psutil = None


def executable():
    if os.getenv("BLENDER"):
        return os.environ["BLENDER"]
    found = shutil.which("blender")
    if found:
        return found
    base = Path(os.getenv("ProgramFiles", "C:/Program Files"))
    for p in (
        base / "Blender Foundation/Blender 4.5/blender.exe",
        Path("/Applications/Blender.app/Contents/MacOS/Blender"),
    ):
        if p.is_file():
            return str(p)
    raise SystemExit("Set BLENDER to the Blender executable or add it to PATH.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--log", type=Path)
    parser.add_argument("script", type=Path)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.script.is_file():
        parser.error("No such Blender script")
    if args.threads < 1:
        parser.error("Use a positive thread count")
    if args.profile and not psutil:
        parser.error("Memory profiling requires psutil")
    cmd = [
        executable(),
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "-t",
        str(args.threads),
        "--python-exit-code",
        "1",
        "-P",
        str(args.script.resolve()),
        "--",
        *args.args,
    ]
    log = None
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        log = args.log.open("wb")
    start = time.monotonic()
    metrics = {"script": args.script.name, "threads": args.threads}
    if args.profile:
        initial = psutil.virtual_memory().available
        low = initial
        peak = 0
        metrics["initial_free_mib"] = round(initial / 2**20, 1)
        metrics["system_total_mib"] = round(psutil.virtual_memory().total / 2**20, 1)
    try:
        with subprocess.Popen(
            cmd,
            stdout=log,
            stderr=subprocess.STDOUT,
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
        ) as worker:
            try:
                print(f"Blender pid {worker.pid}", flush=True)
                if args.profile:
                    process = psutil.Process(worker.pid)
                    while worker.poll() is None:
                        try:
                            info = process.memory_info()
                            peak = max(peak, info.rss, getattr(info, "peak_wset", 0))
                            low = min(low, psutil.virtual_memory().available)
                        except psutil.NoSuchProcess:
                            break
                        time.sleep(0.25)
                code = worker.wait()
            except BaseException:
                if worker.poll() is None:
                    worker.terminate()
                raise
    finally:
        if log:
            log.close()
    metrics.update(exit_code=code, elapsed_s=round(time.monotonic() - start, 3))
    if args.profile:
        metrics.update(peak_rss_mib=round(peak / 2**20, 1), min_free_mib=round(low / 2**20, 1))
        args.profile.parent.mkdir(parents=True, exist_ok=True)
        args.profile.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metrics))
    if code and args.log:
        print(args.log.read_text(encoding="utf-8", errors="replace")[-2000:], file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
