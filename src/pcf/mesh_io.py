# SPDX-License-Identifier: MIT
"""Read world frames and dense GLB attributes for static measurement and drawing."""

import math
import struct
import sys
from array import array

from .audit import _array, _integer, _local, _nodes, _order, _ref
from .kit import EMISSION, TABLES
from .kit_io import require

_ATTRS = {"POSITION": 3, "NORMAL": 3, "TEXCOORD_0": 2}
_INDEX = {5121: "B", 5123: "H", 5125: "I"}


def _product(parent, local):
    # Use an explicit summation algorithm. Python's built-in sum changed
    # float rounding in 3.12, which can break byte-for-byte verification.
    return tuple(
        math.fsum(parent[r + 4 * k] * local[c + k] for k in range(4))
        for c in range(0, 16, 4)
        for r in range(4)
    )


def _objects(doc):
    """Compute glTF world transforms without applying them to shared vertices."""
    allowed = {"asset", "scene", "scenes", "buffers", "extras", "extensionsUsed", *TABLES}
    require(not doc.keys() - allowed, "expected a static, untextured GLB")
    extensions = _array(doc.get("extensionsUsed", []), "extensionsUsed")
    require(all(name == EMISSION for name in extensions), "unsupported glTF extension")
    meshes = _array(doc.get("meshes"), "meshes", required=True)
    nodes, parents = _nodes(doc)
    worlds, entries = {}, []
    for uid in _order(parents, "GLB"):
        node, parent = nodes[uid], parents[uid]
        require(not node.get("extensions") and "camera" not in node, f"{uid}: unsupported node")
        local = _local(node, uid)
        world = local if parent is None else _product(worlds[parent], local)
        require(all(map(math.isfinite, world)), f"{uid}: invalid world matrix")
        worlds[uid] = world
        if "mesh" in node:
            _ref(meshes, node["mesh"], uid)
            entries.append({"id": uid, "world": world, "key": node["mesh"]})
    require(len({r["key"] for r in entries}) == len(meshes), "unreferenced mesh data")
    return sorted(entries, key=lambda row: row["id"])


def _numbers(code, raw):
    values = array(code)
    require(values.itemsize == struct.calcsize("<" + code), "unsupported native array width")
    values.frombytes(raw)
    if sys.byteorder != "little":
        values.byteswap()
    return values


def _read(stream, start, doc, index, key):
    """Extract dense little-endian rows, discarding any interleaved neighbours."""
    acc = _ref(doc["accessors"], index, key)
    view = _ref(doc["bufferViews"], acc["bufferView"], key)
    require(
        _integer(view["buffer"], key) == 0
        and "sparse" not in acc
        and not acc.get("extensions")
        and not view.get("extensions")
        and acc.get("normalized", False) is False,
        f"expected a dense {key} accessor",
    )
    component = _integer(acc["componentType"], key)
    if key == "indices":
        require(acc["type"] == "SCALAR" and component in _INDEX, "expected unsigned indices")
        require("byteStride" not in view, "interleaved indices")
        code = _INDEX[component]
        width = align = struct.calcsize("<" + code)
    else:
        cols = _ATTRS[key]
        require(component == 5126 and acc["type"] == f"VEC{cols}", f"invalid {key} format")
        width, align = cols * 4, 4
    count = _integer(acc["count"], key, 1)
    offset = _integer(acc.get("byteOffset", 0), key)
    address = _integer(view.get("byteOffset", 0), key)
    size = _integer(view["byteLength"], key, 1)
    stride = _integer(view.get("byteStride", width), key, width)
    length = (count - 1) * stride + width
    require(
        stride <= 252
        and not any(v % align for v in (offset, address, stride))
        and offset + length <= size
        and address + size <= doc["buffers"][0]["byteLength"],
        f"invalid {key} byte range",
    )
    stream.seek(start + address + offset)
    raw = stream.read(length)
    require(len(raw) == length, f"truncated {key} data")
    if key == "indices":
        values = _numbers(code, raw)
        require(max(values) < (1 << (width * 8)) - 1, "reserved triangle index")
        return values
    if stride != width:
        packed = bytearray(count * width)
        for i in range(width):
            packed[i::width] = raw[i::stride]
        raw = packed
    values = _numbers("f", raw)
    require(all(map(math.isfinite, values)), f"non-finite {key} data")
    if key == "TEXCOORD_0":
        require(min(values) >= 0 and max(values) <= 1, "UV outside the unit tile")
    return raw
