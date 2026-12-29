# SPDX-License-Identifier: MIT
"""Launch a single headless Blender worker and optionally log memory with psutil."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import ExitStack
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


def _destination(path):
    """Check a new file without following its final symlink or creating any directories."""
    if path is None:
        return None
    if not path.name or path.name == ".." or path.exists() or path.is_symlink():
        raise ValueError(f"Choose a new output file: {path}")
    resolved = path.parent.resolve() / path.name
    if resolved.exists() or resolved.is_symlink():
        raise ValueError(f"Choose a new output file: {path}")
    for destination in (path, resolved):
        for parent in destination.parents:
            if parent.is_dir():
                break
            if parent.exists() or parent.is_symlink():
                raise ValueError(f"Expected an output directory: {parent}")
    return resolved


def _log_tail(stream):
    """Read at most 8 KiB for the last 2,000 UTF-8 characters, including Windows newlines."""
    end = stream.seek(0, os.SEEK_END)
    stream.seek(max(0, end - 8192))
    text = stream.read(8192).decode("utf-8", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")[-2000:]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument(
        "--priority",
        choices=("below-normal", "normal"),
        help="Windows worker priority. Defaults to PCF_BLENDER_PRIORITY or below-normal",
    )
    parser.add_argument("--profile", type=Path, help="New JSON file for memory metrics")
    parser.add_argument("--log", type=Path, help="New file for Blender output and errors")
    parser.add_argument("script", type=Path)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.priority is None:
        args.priority = os.getenv("PCF_BLENDER_PRIORITY", "below-normal")
        if args.priority not in ("normal", "below-normal"):
            parser.error("PCF_BLENDER_PRIORITY must be normal or below-normal")
    if not args.script.is_file():
        parser.error("No such Blender script")
    if args.threads < 1:
        parser.error("Use a positive thread count")
    if args.profile and not psutil:
        parser.error("Memory profiling requires psutil")
    try:
        log_path = _destination(args.log)
        profile_path = _destination(args.profile)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    if (
        log_path
        and profile_path
        and (log_path.is_relative_to(profile_path) or profile_path.is_relative_to(log_path))
    ):
        parser.error("--log and --profile require separate files, neither inside the other")
    # Blender runs an isolated Python interpreter. Forward the host's -B
    # preference before the worker imports its first local module.
    cache_flags = (
        ["--python-expr", "import sys; sys.dont_write_bytecode = True"]
        if sys.dont_write_bytecode
        else []
    )
    cmd = [
        executable(),
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "-t",
        str(args.threads),
        "--python-exit-code",
        "1",
        *cache_flags,
        "-P",
        str(args.script.resolve()),
        "--",
        *args.args,
    ]
    with ExitStack() as files:
        try:
            for path in (log_path, profile_path):
                if path:
                    path.parent.mkdir(parents=True, exist_ok=True)
            # Reserve both names before incurring the cost of a worker. Exclusive
            # creation also catches a file that appeared after the initial check.
            log = files.enter_context(log_path.open("x+b")) if log_path else None
            profile = (
                files.enter_context(profile_path.open("x", encoding="utf-8"))
                if profile_path
                else None
            )
        except OSError as exc:
            parser.error(f"Cannot create launcher output: {exc}")
        return _run(args, cmd, log, profile)


def _run(args, cmd, log, profile):
    start = time.monotonic()
    metrics = {"script": args.script.name, "threads": args.threads}
    flag = "BELOW_NORMAL_PRIORITY_CLASS"
    if args.priority == "normal":
        flag = "NORMAL_PRIORITY_CLASS"
    if profile:
        if hasattr(subprocess, flag):
            metrics["windows_priority"] = args.priority
        initial = psutil.virtual_memory().available
        low = initial
        peak = 0
        metrics["initial_free_mib"] = round(initial / 2**20, 1)
        metrics["system_total_mib"] = round(psutil.virtual_memory().total / 2**20, 1)
    with subprocess.Popen(
        cmd,
        stdout=log,
        stderr=subprocess.STDOUT,
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"},
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, flag, 0),
    ) as worker:
        try:
            print(f"Blender pid {worker.pid}", flush=True)
            if profile:
                try:
                    process = psutil.Process(worker.pid)
                    while worker.poll() is None:
                        info = process.memory_info()
                        peak = max(peak, info.rss, getattr(info, "peak_wset", 0))
                        low = min(low, psutil.virtual_memory().available)
                        time.sleep(0.25)
                except psutil.NoSuchProcess:
                    # Short jobs may finish before even the first sample.
                    pass
            code = worker.wait()
        except BaseException:
            if worker.poll() is None:
                worker.terminate()
            raise
    metrics.update(exit_code=code, elapsed_s=round(time.monotonic() - start, 3))
    if profile:
        metrics.update(peak_rss_mib=round(peak / 2**20, 1), min_free_mib=round(low / 2**20, 1))
        profile.write(json.dumps(metrics, indent=2) + "\n")
    print(json.dumps(metrics))
    if code and log:
        print(_log_tail(log), file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
