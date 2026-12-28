# SPDX-License-Identifier: MIT
"""Repeating material projection must never overwrite existing UV work."""

import json
import struct
import tempfile
import unittest
from pathlib import Path

from pcf.surface import apply_tiles

if __package__:
    from .test_surface import fixture
else:
    from test_surface import fixture


class UVGuard(unittest.TestCase):
    def test_single_mapped_primitive_stops_before_reading_tiles(self):
        raw, manifest = fixture()
        size = struct.unpack_from("<I", raw, 12)[0]
        doc = json.loads(raw[20 : 20 + size])
        binary = raw[28 + size :]
        attrs = doc["meshes"][-1]["primitives"][0]["attributes"]
        count = doc["accessors"][attrs["POSITION"]]["count"]
        uv = struct.pack("<2f", 0.25, 0.75) * count
        attrs["TEXCOORD_0"] = len(doc["accessors"])
        doc["accessors"].append(
            dict(type="VEC2", componentType=5126, count=count, bufferView=len(doc["bufferViews"]))
        )
        doc["bufferViews"].append(dict(buffer=0, byteOffset=len(binary), byteLength=len(uv)))
        binary += uv
        doc["buffers"][0]["byteLength"] = len(binary)
        text = json.dumps(doc).encode()
        text += b" " * (-len(text) % 4)
        total = 28 + len(text) + len(binary)
        header = struct.pack("<4sIII4s", b"glTF", 2, total, len(text), b"JSON")
        original = header + text + struct.pack("<I4s", len(binary), b"BIN\0") + binary

        def tiles():
            self.fail("an existing UV layer must be detected before consuming any tiles")
            yield

        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "clip.glb"
            target = source.with_name("tiled.glb")
            source.write_bytes(original)
            source.with_suffix(".json").write_bytes(manifest)
            with self.assertRaisesRegex(ValueError, "already has TEXCOORD_0"):
                apply_tiles(source, target, tiles())
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse(target.exists() or target.with_suffix(".json").exists())


if __name__ == "__main__":
    unittest.main()
