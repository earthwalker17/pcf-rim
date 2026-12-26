# SPDX-License-Identifier: MIT
"""Read a static assembly's JSON metadata without loading its binary payload."""

import json
import math
import struct
from os import PathLike
from typing import Any, BinaryIO

_HEADER = struct.Struct("<4sII")
_CHUNK = struct.Struct("<I4s")
_MAX_JSON = 64 * 1024 * 1024


class AuditError(ValueError):
    """Input data is invalid or outside the supported assembly profile."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise AuditError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise AuditError(f"non-finite JSON number {token!r}")
    return value


def _read_json(stream: BinaryIO, size: int, label: str) -> dict:
    if not 0 < size <= _MAX_JSON:
        raise AuditError(f"{label} JSON size must be between 1 byte and 64 MiB")
    raw = stream.read(size)
    if len(raw) != size:
        raise AuditError(f"truncated {label} JSON")
    try:
        doc = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_float=_finite_float,
            parse_constant=_finite_float,
        )
    except (ValueError, RecursionError) as exc:
        raise AuditError(f"invalid {label} JSON ({exc})") from exc
    if not isinstance(doc, dict):
        raise AuditError(f"{label} JSON root must be an object")
    return doc


def read_manifest(path: str | PathLike) -> dict:
    """Read a UTF-8 object with the same size and uniqueness rules as GLB JSON."""
    with open(path, "rb", buffering=0) as stream:
        size = stream.seek(0, 2)
        stream.seek(0)
        return _read_json(stream, size, "manifest")


def _read_glb(stream: BinaryIO) -> dict:
    size = stream.seek(0, 2)
    stream.seek(0)
    header = stream.read(_HEADER.size)
    if len(header) != _HEADER.size:
        raise AuditError("truncated GLB header")
    magic, version, length = _HEADER.unpack(header)
    if magic != b"glTF" or version != 2:
        raise AuditError("expected a GLB 2.0 header")
    if length != size:
        raise AuditError(f"GLB header declares {length} bytes, file contains {size}")

    doc = None
    bin_size = None
    chunk_index = 0
    while stream.tell() < size:
        header = stream.read(_CHUNK.size)
        if len(header) != _CHUNK.size:
            raise AuditError("truncated GLB chunk header")
        n, tag = _CHUNK.unpack(header)
        if n % 4 or stream.tell() + n > size:
            raise AuditError(f"GLB chunk {chunk_index} has invalid length {n}")
        if chunk_index == 0:
            if tag != b"JSON":
                raise AuditError("first GLB chunk must be JSON")
            doc = _read_json(stream, n, "GLB")
        else:
            if tag == b"JSON":
                raise AuditError("duplicate JSON chunk")
            if tag == b"BIN\x00":
                if chunk_index != 1:
                    raise AuditError("BIN must be the second GLB chunk")
                bin_size = n
            # Unknown extension chunks are skippable under the GLB spec.
            stream.seek(n, 1)
        chunk_index += 1
    if doc is None:
        raise AuditError("missing GLB JSON chunk")

    buffers = doc.get("buffers", [])
    if not isinstance(buffers, list):
        raise AuditError("GLB buffers must be an array")
    if buffers or bin_size is not None:
        if len(buffers) != 1 or not isinstance(buffers[0], dict) or "uri" in buffers[0]:
            raise AuditError("expected one embedded GLB buffer")
        byte_length = buffers[0].get("byteLength")
        if type(byte_length) is not int or byte_length < 1:
            raise AuditError("invalid GLB buffer byteLength")
        if bin_size is None or not 0 <= bin_size - byte_length <= 3:
            raise AuditError("GLB BIN length disagrees with buffer byteLength")
    return doc


def read_glb(path: str | PathLike) -> dict:
    """Check the GLB 2.0 container and return only its decoded JSON document."""
    # Disable read-ahead so even a partial final page of JSON never reads BIN.
    with open(path, "rb", buffering=0) as stream:
        return _read_glb(stream)
