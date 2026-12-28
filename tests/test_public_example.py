# SPDX-License-Identifier: MIT
"""Confirm the public illustration remains traceable and self-contained."""

import base64
import hashlib
import json
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path


class ArtworkTests(unittest.TestCase):
    def test_documented_cover(self):
        self.check_artwork("access-cover.png", "examples/presentation.py")

    def test_documented_inspector(self):
        self.check_artwork("inspector.png", "tools/inspect.html")

    def test_portable_inspection_cover(self):
        from pcf.audit import audit_files
        from pcf.glb import read_glb
        from tools.pack_cover import PREFIX, transport

        row, raw = self.artwork("inspection-cover.js", "examples/access_cover.py")
        prefix = PREFIX.encode("ascii")
        self.assertTrue(raw.startswith(prefix) and raw.endswith(b";\n"))
        payload = json.loads(raw[len(prefix) : -2])
        self.assertEqual(set(payload), {"glb", "json"})
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for key, chunks in payload.items():
                data = base64.b64decode("".join(chunks), validate=True)
                filename = f"installed.{key}"
                self.assertEqual(hashlib.sha256(data).hexdigest(), row["files"][filename])
                (root / filename).write_bytes(data)
            self.assertEqual(transport(root), raw)
            model, side = root / "installed.glb", root / "installed.json"
            stats = audit_files(model, side)
            self.assertEqual(stats["node_count"], 13)
            self.assertEqual(stats["part_count"], 11)
            doc = read_glb(model)
            self.assertEqual(len(doc["buffers"]), 1)
            self.assertNotIn("uri", doc["buffers"][0])
            self.assertFalse({"images", "textures", "extensionsUsed", "animations"} & doc.keys())
            ids = {n["extras"]["pcf_id"] for n in doc["nodes"]}
            expected = {"lid", "port", "port.frame", "port.seal", "lid.panel"}
            self.assertEqual(ids, expected | {f"lid.screw.{i:02}" for i in range(1, 9)})
            side.write_bytes(side.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "Different bytes"):
                transport(root)

    def test_documented_section(self):
        row, raw = self.artwork("cover-section.svg", "tools/section.cjs")
        root = ET.fromstring(raw)
        namespace = "{http://www.w3.org/2000/svg}"
        self.assertEqual(root.tag, namespace + "svg")
        for attr in ("width", "height"):
            self.assertEqual(int(root.attrib[attr]), row[attr])
        self.assertEqual(root.attrib["data-axis"], "Y")
        self.assertEqual(root.attrib["data-level-m"], "0.62")
        self.assertEqual(root.attrib["data-side"], "1")
        allowed = {"svg", "title", "desc", "g", "path", "rect", "text"}
        for node in root.iter():
            self.assertIn(node.tag, {namespace + tag for tag in allowed})
            for key, value in node.attrib.items():
                self.assertFalse(key.startswith("on") or key.endswith("href"))
                self.assertNotIn("url(", value.lower())
        layers = [group.attrib["data-part"] for group in root.findall(namespace + "g")]
        self.assertCountEqual(
            layers,
            [
                "lid.screw.01",
                "lid.screw.05",
                "lid.panel",
                "port.seal",
                "port.frame",
            ],
        )
        self.assertEqual(layers[-1], "lid.panel")

    def artwork(self, filename, source):
        root = Path(__file__).resolve().parents[1]
        assets = root / "assets"
        report = json.loads((assets / "manifest.json").read_text(encoding="utf-8"))
        covers = [row for row in report["artworks"] if row["file"] == filename]
        self.assertEqual(len(covers), 1)
        row = covers[0]
        self.assertEqual(row["license"], "CC-BY-NC-4.0")
        self.assertTrue(row["creator"])
        self.assertEqual((assets / row["source"]).resolve(strict=True), root / source)
        raw = (assets / row["file"]).read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), row["sha256"])
        return row, raw

    def check_artwork(self, filename, source):
        row, raw = self.artwork(filename, source)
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
