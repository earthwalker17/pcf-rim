# SPDX-License-Identifier: MIT
"""Confirm the public illustration remains traceable and self-contained."""

import hashlib
import json
import struct
import unittest
import zlib
from pathlib import Path


class ArtworkTests(unittest.TestCase):
    def test_documented_cover(self):
        self.check_artwork("access-cover.png", "examples/presentation.py")

    def test_documented_inspector(self):
        self.check_artwork("inspector.png", "tools/inspect.html")

    def check_artwork(self, filename, source):
        root = Path(__file__).resolve().parents[1]
        assets = root / "assets"
        report = json.loads((assets / "manifest.json").read_text(encoding="utf-8"))
        covers = [row for row in report["artworks"] if row["file"] == filename]
        self.assertEqual(len(covers), 1)
        row = covers[0]
        self.assertEqual(row["license"], "CC-BY-NC-4.0")
        self.assertTrue(row["creator"])
        self.assertEqual(
            (assets / row["source"]).resolve(strict=True), root / source
        )
        raw = (assets / row["file"]).read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), row["sha256"])
        self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
        width, height = struct.unpack_from(">II", raw, 16)
        self.assertEqual((width, height), (row["width"], row["height"]))
        offset = 8
        tags = []
        while offset < len(raw):
            length, tag = struct.unpack_from(">I4s", raw, offset)
            end = offset + 8 + length
            crc = struct.unpack_from(">I", raw, end)[0]
            self.assertEqual(zlib.crc32(raw[offset + 4 : end]), crc)
            tags.append(tag)
            offset = end + 4
        self.assertEqual(offset, len(raw))
        self.assertEqual(tags[0], b"IHDR")
        self.assertEqual(tags[-1], b"IEND")
        self.assertGreater(len(tags), 2)
        self.assertEqual(set(tags[1:-1]), {b"IDAT"})
