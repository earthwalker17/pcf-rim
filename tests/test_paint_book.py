# SPDX-License-Identifier: MIT
"""Check local UV sheet entry points without a browser or a Blender install."""

import importlib.util
import sys
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory

from test_paint_pack import model, save

HERE = Path(__file__).resolve().parents[1] / "tools"
spec = importlib.util.spec_from_file_location("local_uv_workbench", HERE / "paint.py")
book = importlib.util.module_from_spec(spec)
spec.loader.exec_module(book)


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []
        self.keys = []
        self.lang = ""

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if data.get("id"):
            self.keys.append(data["id"])
        if tag == "html":
            self.lang = data.get("lang")
        for field in ("href", "src"):
            if data.get(field):
                self.paths.append(data[field])


class PaintBook(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.glb = Path(temp.name) / "test.glb"
        self.root = self.glb.parent / "UV test"
        save(self.glb, *model())

    def test_host_python_example(self):
        for lang in (False, True):
            normal = book.page(zh=lang)
            host = book.page(zh=lang, powershell_host=True)
            self.assertIn('<code id="bake"></code>', normal)
            self.assertIn('<code id="bake" data-host="powershell">', host)
            self.assertIn("$python", host)
            self.assertIn("PowerShell", host)

    def test_assets_and_labels(self):
        stats = book.build(self.glb, self.root, initial="hinge.z")
        self.assertEqual(stats["entries"], 3)
        for name, lang in (("index.html", "en"), ("index.zh.html", "zh-CN")):
            page = Markup()
            content = (self.root / name).read_text(encoding="utf8")
            self.assertIn('data-first="hinge.z"', content)
            page.feed(content)
            page.close()
            self.assertEqual(page.lang, lang)
            self.assertEqual(len(page.keys), len(set(page.keys)))
            self.assertIn("layout", page.keys)
            self.assertIn("object", page.keys)
            self.assertIn("kept", page.keys)
            self.assertIn('id="kept" hidden', content)
            self.assertIn("data/catalog.js", page.paths)
            self.assertTrue(set(book.ASSETS).issubset(page.paths))
            self.assertLess(page.paths.index("paint-pack.js"), page.paths.index("data/catalog.js"))
            for item in page.paths:
                if item.startswith("#"):
                    self.assertIn(item[1:], page.keys)
                else:
                    self.assertNotIn(":", item)
                    self.assertTrue((self.root / item).is_file(), item)
        with self.assertRaises(FileExistsError):
            book.build(self.glb, self.root)

    def test_bad_input_leaves_no_partial_sheet(self):
        self.glb.write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            book.build(self.glb, self.root)
        self.assertFalse(self.root.exists())
        self.assertEqual(list(self.root.parent.iterdir()), [self.glb])

    def test_commands_for_local_input_only(self):
        self.assertEqual(book.command_model("build/paint/Paint.glb"), "build/paint/Paint.blend")
        self.assertEqual(book.command_model("parts/Hatch A.glb"), "parts/Hatch A.blend")
        for name in (
            self.glb.resolve(),
            "../private/cover.glb",
            "build/../cover.glb",
            "build/$USER.glb",
            "build/gear%foo%.glb",
            'build/x" y.glb',
            "build/%1.glb",
            "-b.glb",
        ):
            with self.subTest(path=name):
                self.assertEqual(book.command_model(name), "Paint.blend")
        for html_file in ("index.html", "index.zh.html"):
            with self.subTest(page=html_file):
                if not self.root.exists():
                    book.build(self.glb, self.root)
                self.assertIn(
                    'data-file="Paint.blend"', (self.root / html_file).read_text(encoding="utf8")
                )

    def test_argument_quoting(self):
        text = book.page(initial='"/><img src="network">')
        self.assertNotIn("<img", text)
        self.assertIn("&lt;img", text)

    @unittest.skipUnless(which("node"), "Node.js unavailable")
    def test_cli_vector(self):
        run(
            [sys.executable, "-B", "-S", HERE / "paint.py", self.glb, self.root],
            check=True,
            capture_output=True,
        )
        out = self.root.parent / "guide.svg"
        cmd = ["node", HERE / "paint-guide.cjs", self.root / "data", "hinge.a", out, "1024"]
        run(cmd, check=True, capture_output=True)
        root = ET.parse(out).getroot()
        self.assertEqual(root.get("width"), "1024")
        self.assertIn("hinge.a", root[0].text)
        self.assertIn('Trim </script> & "fastener"', list(root.itertext()))
        saved = out.read_bytes()
        self.assertNotEqual(run(cmd, capture_output=True).returncode, 0)
        self.assertEqual(saved, out.read_bytes())
