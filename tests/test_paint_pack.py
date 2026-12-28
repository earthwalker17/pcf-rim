# SPDX-License-Identifier: MIT
"""A local three-object paint catalogue with two shared placements."""

import base64
import hashlib
import io
import json
import shutil
import struct
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pcf import paint_pack


def model(width=1):
    """Two interleaved primitives, one reused without an index accessor."""
    blob = bytearray()
    arrays, views = [], []

    def view(data, **kw):
        blob.extend(b"\0" * (-len(blob) % 4))
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), **kw})
        blob.extend(data)
        return len(views) - 1

    def field(address, kind, offset=0, code=5126, **kw):
        arrays.append(
            dict(
                bufferView=address, componentType=code, type=kind, count=3, byteOffset=offset, **kw
            )
        )
        return len(arrays) - 1

    def triangle(z):
        vertices = bytearray()
        for x, y in ((0, 0), (1, 0), (0, 1)):
            vertices.extend(struct.pack("<8f", x, y, z, 0, 0, 1, (x + 2 * z) / 4, 1 - y / 4))
        address = view(vertices, byteStride=32)
        attrs = {
            "POSITION": field(address, "VEC3", min=[0, 0, z], max=[1, 1, z]),
            "NORMAL": field(address, "VEC3", 12),
            "TEXCOORD_0": field(address, "VEC2", 24),
        }
        fmt, code = {1: ("B", 5121), 2: ("H", 5123), 4: ("I", 5125)}[width]
        index = view(struct.pack("<3" + fmt, 2, 0, 1))
        return {"attributes": attrs, "material": z, "indices": field(index, "SCALAR", code=code)}

    lower, upper = triangle(0), triangle(1)
    blob.extend(b"\0" * (-len(blob) % 4))
    doc = {
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}],
        "nodes": [
            {
                "extras": {"pcf_id": "root"},
                "children": [1, 2, 3],
                "matrix": [0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 10, 20, 30, 1],
            },
            {"extras": {"pcf_id": "hinge.z"}, "mesh": 0, "translation": [2, 3, 4]},
            {"extras": {"pcf_id": "hinge.a"}, "mesh": 0, "translation": [0, 1, 0]},
            {"extras": {"pcf_id": "clip"}, "mesh": 1},
        ],
        "meshes": [
            {"primitives": [lower, upper]},
            {"primitives": [{"attributes": upper["attributes"].copy(), "material": 1}]},
        ],
        "materials": [
            {"name": "Paint", "pbrMetallicRoughness": {"baseColorFactor": [0.5, 0.25, 0.003, 1]}},
            {"name": 'Trim </script> & "fastener"'},
        ],
        "accessors": arrays,
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    return doc, blob


def save(path, doc, blob):
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    header = struct.pack("<4sIII4s", b"glTF", 2, 28 + len(text) + len(blob), len(text), b"JSON")
    path.write_bytes(header + text + struct.pack("<I4s", len(blob), b"BIN\0") + blob)


class PaintPack(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "example.glb"
        self.out = self.source.with_name("Paint data #1")
        save(self.source, *model())

    def test_geometry_and_exact_bytes(self):
        for width in (1, 2, 4):
            with self.subTest(width=width):
                out = self.out.with_name(str(width))
                save(self.source, *model(width))
                original = self.source.read_bytes()
                stats = paint_pack.write(self.source, out)
                self.assertEqual(stats, paint_pack.verify(str(self.source), str(out)))
                self.assertEqual(original, self.source.read_bytes())
                self.assertEqual(stats["glb_sha256"], hashlib.sha256(original).hexdigest())
                self.assertEqual(stats["entries"], 3)
                self.assertEqual(stats["meshes"], 2)
                self.assertEqual(stats["triangles"], 5)
                self.assertEqual(stats["distinct_triangles"], 3)
                self.assertEqual(stats["packs"], 1)
                self.assertEqual(stats["bytes"], sum(p.stat().st_size for p in out.iterdir()))
                raw = (out / "parts-0001.js").read_text("ascii")
                self.assertNotIn("</script>", raw)
                sha, number, items = json.loads(
                    "[" + raw.partition("(")[2].removesuffix(");\n") + "]"
                )
                self.assertEqual((sha, number), (stats["glb_sha256"], 1))
                key, n, t, palette, data = items[0]
                self.assertEqual((key, n, t), (0, 6, 2))
                self.assertEqual(palette[0], {"name": "Paint", "color": "#bc890a"})
                self.assertEqual(palette[1]["color"], "#ffffff")
                block = base64.b64decode(data, validate=True)
                self.assertEqual(len(block), 32 * n + 14 * t)
                self.assertEqual(struct.unpack_from("<3f", block, 60), (0, 1, 1))
                self.assertEqual(struct.unpack_from("<3f", block, 12 * n), (0, 0, 1))
                self.assertEqual(struct.unpack_from("<2f", block, 24 * n), (0, 1))
                self.assertEqual(
                    struct.unpack_from("<6I2H", block, 32 * n), (2, 0, 1, 5, 3, 4, 0, 1)
                )
                self.assertEqual(
                    struct.unpack_from("<3IH", base64.b64decode(items[1][-1]), 96), (0, 1, 2, 0)
                )

    def test_catalogue_placements_and_untrusted_labels(self):
        doc, binary = model()
        label = 'Label </script> π\n" \\ <img src=x> \u2028'
        doc["nodes"][3]["extras"]["pcf_id"] = label
        save(self.source, doc, binary)
        paint_pack.write(self.source, self.out)
        raw = (self.out / "catalog.js").read_text("ascii")
        self.assertNotIn("<", raw)
        self.assertNotIn(str(self.out), raw)
        entries = json.JSONDecoder().raw_decode(raw.partition(",")[2])[0]
        self.assertEqual([e["id"] for e in entries], [label, "hinge.a", "hinge.z"])
        self.assertEqual([e["key"] for e in entries], [1, 0, 0])
        self.assertEqual(entries[1]["world"][12:15], [9, 20, 30])
        self.assertEqual(entries[2]["world"][12:15], [7, 22, 34])

    def test_verify_uses_source_and_every_byte(self):
        paint_pack.write(self.source, self.out)
        second = self.out.with_name("second")
        paint_pack.write(self.source, second)
        for name in ("catalog.js", "parts-0001.js"):
            file = self.out / name
            original = file.read_bytes()
            self.assertEqual(original, (second / name).read_bytes())
            for changed in (b"!" + original[1:], original + b" ", None):
                with self.subTest(file=name, corruption=changed and len(changed)):
                    if changed:
                        file.write_bytes(changed)
                    else:
                        file.unlink()
                    with self.assertRaisesRegex(ValueError, name):
                        paint_pack.verify(self.source, self.out)
                    file.write_bytes(original)
        extra = self.out / "readme.txt"
        extra.write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "unexpected file"):
            paint_pack.verify(self.source, self.out)
        extra.unlink()
        doc, binary = model()
        doc["asset"]["generator"] = "different source"
        save(self.source, doc, binary)
        with self.assertRaisesRegex(ValueError, "mismatch"):
            paint_pack.verify(self.source, self.out)

    def test_rollback_after_a_successful_packet(self):
        doc, binary = model()
        doc["meshes"].append({"primitives": []})
        doc["nodes"][2]["mesh"] = 2
        save(self.source, doc, binary)
        with patch.object(paint_pack, "_TARGET", 1), self.assertRaisesRegex(ValueError, "mesh 2"):
            paint_pack.write(self.source, self.out)
        self.assertFalse(self.out.exists())

    def test_verification_rejects_non_files(self):
        paint_pack.write(self.source, self.out)
        packet = self.out / "parts-0001.js"
        packet.unlink()
        packet.mkdir()
        with self.assertRaisesRegex(ValueError, "unexpected file type"):
            paint_pack.verify(self.source, self.out)

    def test_invalid_geometry_rolls_back_fresh_directory(self):
        for problem in ("index", "missing", "infinite", "uv", "stride", "duplicate", "sparse"):
            with self.subTest(problem=problem):
                doc, binary = model()
                if problem == "index":
                    binary[96] = 3
                elif problem == "missing":
                    del doc["meshes"][1]["primitives"][0]["attributes"]["TEXCOORD_0"]
                elif problem == "infinite":
                    struct.pack_into("<f", binary, 12, float("inf"))
                elif problem == "uv":
                    struct.pack_into("<f", binary, 24, -0.5)
                elif problem == "stride":
                    doc["bufferViews"][0]["byteStride"] = 36
                elif problem == "duplicate":
                    doc["nodes"][3]["extras"]["pcf_id"] = "root"
                else:
                    doc["accessors"][2]["sparse"] = {}
                save(self.source, doc, binary)
                with self.assertRaises(ValueError):
                    paint_pack.write(self.source, self.out)
                self.assertFalse(self.out.exists())

    def test_cli_rejects_overwrite_and_missing_packet(self):
        args = [str(self.source), str(self.out)]
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            redirect_stdout(stdout),
            redirect_stderr(stderr),
            patch.object(paint_pack, "_TARGET", 1),
        ):
            self.assertEqual(paint_pack.main(["write", *args]), 0)
            self.assertEqual(json.loads(stdout.getvalue())["packs"], 2)
            self.assertEqual(paint_pack.main(["write", *args]), 2)
            self.assertEqual(paint_pack.main(["verify", *args]), 0)
            (self.out / "parts-0002.js").unlink()
            self.assertEqual(paint_pack.main(["verify", *args]), 2)
        self.assertIn("parts-0002.js", stderr.getvalue())

    @unittest.skipUnless(shutil.which("node"), "Node.js is optional for the Python packer")
    def test_javascript_consumer(self):
        with patch.object(paint_pack, "_TARGET", 1):
            paint_pack.write(self.source, self.out)
            script = Path(__file__).with_name("paint-pack.cjs")
            subprocess.run(["node", script, self.out], check=True, timeout=45)
            paint_pack.verify(self.source, self.out)


if __name__ == "__main__":
    unittest.main()
