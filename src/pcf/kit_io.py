# SPDX-License-Identifier: MIT
"""Stream packed geometry between self-contained PCF GLBs."""

import hashlib
import json
import math
import re
import struct
from contextlib import ExitStack, contextmanager, suppress

from .audit import _vector
from .glb import AuditError

_CHUNK = struct.Struct("<I4s")
_BLOCK = 128 * 1024
_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,59}")
_DEVICE = re.compile(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", re.I)
_PACKED = {
    ("SCALAR", 5121): struct.Struct("<B"),
    ("SCALAR", 5123): struct.Struct("<H"),
    ("SCALAR", 5125): struct.Struct("<I"),
    ("VEC2", 5126): struct.Struct("<2f"),
    ("VEC3", 5126): struct.Struct("<3f"),
}


def require(ok, message):
    if not ok:
        raise AuditError(message)


def packed_format(acc):
    fmt = _PACKED.get((acc["type"], acc["componentType"]))
    require(fmt is not None, "unsupported packed accessor")
    return fmt


def check_array(stream, acc, index, *, limit=None, hashes=()):
    """Read one packed accessor in blocks, optionally updating caller-owned hashes."""
    fmt = packed_format(acc)
    scalar = acc["type"] == "SCALAR"
    bounds = "min" in acc or "max" in acc
    dimensions = 1 if scalar else fmt.size // 4
    lo, hi = [math.inf] * dimensions, [-math.inf] * dimensions
    remaining = acc["count"]
    while remaining:
        n = min(8192, remaining)
        block = stream.read(n * fmt.size)
        require(len(block) == n * fmt.size, "truncated geometry")
        for sha in hashes:
            if sha is not None:
                sha.update(block)
        values = fmt.iter_unpack(block)
        if scalar:
            indices = [v for (v,) in values]
            lo[0] = min(lo[0], min(indices))
            hi[0] = max(hi[0], max(indices))
        else:
            for point in values:
                if not math.isfinite(sum(point)):
                    raise AuditError(f"nonfinite coordinates in accessor {index}")
                if not bounds:
                    continue
                for j, v in enumerate(point):
                    if v < lo[j]:
                        lo[j] = v
                    if v > hi[j]:
                        hi[j] = v
        remaining -= n
    if scalar:
        require(limit is not None, f"missing index limit for accessor {index}")
        limit = min(limit, 2 ** (8 * fmt.size) - 1)
        require(hi[0] < limit, f"invalid triangle index in accessor {index}")
    for label, actual in (("min", lo), ("max", hi)):
        if label in acc:
            declared = _vector(acc[label], dimensions, f"accessor {index}.{label}")
            if not scalar:
                try:
                    declared = fmt.unpack(fmt.pack(*declared))
                except OverflowError as exc:
                    raise AuditError(f"accessor {index} {label} outside float32 range") from exc
            require(
                tuple(actual) == declared, f"accessor {index} {label} disagrees with binary data"
            )


def validate_roots(roots):
    """IDs become filenames on every platform, including Windows."""
    require(roots, "supply at least one module root")
    seen = {"kit"}
    for key in roots:
        require(
            isinstance(key, str)
            and _SAFE.fullmatch(key)
            and not key.endswith(".")
            and not _DEVICE.fullmatch(key.partition(".")[0]),
            "expected a portable assembly ID as a module root",
        )
        require(key.lower() not in seen, f"duplicate or reserved module name {key!r}")
        seen.add(key.lower())


def digest(path, start=0):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        stream.seek(start)
        for block in iter(lambda: stream.read(_BLOCK), b""):
            sha.update(block)
    return sha.hexdigest()


def fingerprint(doc):
    """Hash decoded metadata in insertion order, independently of whitespace."""
    return hashlib.sha256(
        json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _remove(path):
    with suppress(OSError):
        if path.is_dir():
            path.rmdir()
        else:
            path.unlink()


@contextmanager
def outputs(folder=None):
    """Use exclusive creates. Roll back only paths created by this operation."""
    with ExitStack() as rollback:
        if folder is not None:
            folder.mkdir()
            rollback.callback(_remove, folder)

        def create(path):
            stream = path.open("xb")
            rollback.callback(_remove, path)
            return stream

        yield create
        rollback.pop_all()


def binary_start(path):
    """The shared reader has already checked the GLB header and chunk lengths."""
    with path.open("rb") as stream:
        stream.seek(12)
        length, tag = _CHUNK.unpack(stream.read(8))
        stream.seek(length, 1)
        size, binary = _CHUNK.unpack(stream.read(8))
        require(tag == b"JSON" and binary == b"BIN\0", "expected GLB JSON and embedded BIN")
        require(stream.tell() + size == path.stat().st_size, "unsupported extra GLB chunk")
        return stream.tell()


def style(path, binary=None):
    """Keep common JSON formatting, including the originating platform's newlines."""
    start = 20 if binary else 0
    size = binary - 28 if binary else path.stat().st_size
    with path.open("rb") as stream:
        stream.seek(start)
        head = stream.read(min(size, 512))
        ascii_only = head.isascii()
        left = size - len(head)
        while ascii_only and left:
            data = stream.read(min(left, _BLOCK))
            require(data, "truncated JSON")
            ascii_only = data.isascii()
            left -= len(data)
        stream.seek(start + size - 1)
        end = stream.read(1)
    pretty = re.match(rb'\{\r?\n( {1,4})"', head)
    indent = len(pretty[1]) if pretty else (0 if b'": ' in head else -1)
    return [indent, ascii_only, b"\r\n" in head, end == b"\n"]


def encode(doc, formatting):
    indent, ascii_only, crlf, newline = formatting
    require(type(indent) is int and -1 <= indent <= 4, "unsupported JSON formatting")
    require(all(type(v) is bool for v in formatting[1:]), "invalid JSON formatting")
    text = json.dumps(
        doc,
        ensure_ascii=ascii_only,
        allow_nan=False,
        separators=(",", ":") if indent == -1 else None,
        indent=indent if indent > 0 else None,
    )
    if newline:
        text += "\n"
    if crlf:
        text = text.replace("\n", "\r\n")
    return text.encode()


def write_json(create, path, doc, formatting=(2, True, False, True)):
    data = encode(doc, formatting)
    require(len(data) <= 64 * 1024**2, "output JSON exceeds the PCF reader limit")
    with create(path) as dest:
        dest.write(data)


def aligned(n):
    return (n + 3) & ~3


def view_order(doc):
    """A complete packed buffer cannot conceal arbitrary gaps or unrelated ranges."""
    spans = []
    for i, view in enumerate(doc["bufferViews"]):
        offset, size = view.get("byteOffset", 0), view["byteLength"]
        require(
            type(offset) is int and type(size) is int and size > 0 and view["buffer"] == 0,
            "invalid buffer view",
        )
        spans.append((offset, i, size))
    spans.sort()
    end = 0
    for offset, _, size in spans:
        require(offset == aligned(end), "expected disjoint, tightly packed buffer views")
        end = offset + size
    require(end <= doc["buffers"][0]["byteLength"] <= aligned(end), "unexpected buffer tail")
    return spans


def write_glb(create, path, doc, sources, formatting=(-1, True, False, False)):
    """Copy one mapped view at a time. At most one input file stays open."""
    header = encode(doc, formatting)
    size = aligned(doc["buffers"][0]["byteLength"])
    length = 28 + aligned(len(header)) + size
    require(len(header) <= 64 * 1024**2 and length < 2**32, "output exceeds GLB limits")
    with create(path) as dest, ExitStack() as reader:
        dest.write(struct.pack("<4sII", b"glTF", 2, length))
        dest.write(_CHUNK.pack(aligned(len(header)), b"JSON"))
        dest.write(header)
        dest.write(b" " * (-len(header) % 4))
        dest.write(_CHUNK.pack(size, b"BIN\0"))
        previous, end = None, 0
        for offset, index, count in view_order(doc):
            src, start = sources[index]
            if previous != src:
                reader.close()
                stream = reader.enter_context(src.open("rb"))
                previous = src
            dest.write(b"\0" * (offset - end))
            stream.seek(start)
            left = count
            while left:
                data = stream.read(min(left, _BLOCK))
                require(data, "truncated source geometry")
                dest.write(data)
                left -= len(data)
            end = offset + count
        dest.write(b"\0" * (size - end))
