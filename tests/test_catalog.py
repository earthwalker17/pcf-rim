# SPDX-License-Identifier: MIT
"""Offline catalogue checks with synthetic assembly data."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from tools.catalog import main, records, render


def frame(x=0):
    return [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, 0, 0, 1]


def sample():
    base = {
        "parent": None,
        "kind": "group",
        "id": "base",
        "world": frame(),
        "local": frame(),
        "materials": [],
        "evidence": "example",
    }
    part = dict(
        base,
        id="cap.02",
        parent="base",
        kind="part",
        materials=["Enamel"],
        axis=[0, 0, 1],
        installed_parent="outer.frame",
        installed_world=frame(3.5),
        role="cover",
        module="fixture",
    )
    return {"schema_version": 1, "basis": "glTF", "units": "m", "parts": [part, base]}


def payload(page):
    tag = '<script id="data" type="application/json">'
    return json.loads(page.split(tag, 1)[1].split("</script>", 1)[0])


class CatalogueTests(unittest.TestCase):
    def test_frames_and_static_index(self):
        doc = sample()
        doc["parts"][0]["unused"] = "omit this field"
        page = render(doc)
        root, cap = payload(page)
        self.assertEqual(root["id"], "base")
        self.assertEqual(cap["installed_parent"], "outer.frame")
        self.assertEqual(cap["installed_world"][12], 3.5)
        self.assertEqual(cap["axis"], [0, 0, 1])
        self.assertEqual(cap["command_id"], "cap.02")
        self.assertNotIn("omit this field", page)
        self.assertIn("<td>cap.02</td><td>base</td>", page)
        self.assertIn("YOUR_SOURCE.blend", page)
        self.assertIn("default-src 'none'", page)

    def test_bookmarks_are_exact_id_lookups(self):
        doc = sample()
        doc["parts"][0]["id"] = "plate + fitting #2 & seal"
        page = render(doc)
        self.assertIn("Link to this part", page)
        self.assertIn("new URLSearchParams({part:r.id})", page)
        self.assertIn("byId.get(id)", page)
        self.assertIn('window.addEventListener("hashchange", openBookmark)', page)
        self.assertEqual(payload(page)[1]["id"], "plate + fitting #2 & seal")
        self.assertNotIn("document.write", page)

    def test_untrusted_text_is_data(self):
        doc = sample()
        attack = '</script><img src=x onerror="alert(1)"> & $(echo unsafe)'
        part = doc["parts"][0]
        part.update(id=attack, source=attack, module=attack, role=attack, materials=[attack])
        page = render(doc)
        self.assertNotIn(attack, page)
        self.assertNotIn("<img", page)
        self.assertNotIn("innerHTML", page)
        self.assertEqual(page.count("</script>"), 2)
        self.assertIn("&lt;/script&gt;", page)
        result = payload(page)[1]
        self.assertEqual(result["source"], attack)
        self.assertIsNone(result["command_id"])

    def test_batches_expose_ids_only(self):
        doc = sample()
        doc["parts"][0].update(
            kind="batch", instances=[{"id": "piece", "world": frame(), "notes": "hidden"}]
        )
        row = records(doc)[1]
        self.assertEqual(row["copies"], ["piece"])
        self.assertNotIn("hidden", json.dumps(row))

    def test_invalid_records(self):
        for change in (
            {"parent": "missing"},
            {"parent": "cap.02"},
            {"id": "base"},
            {"world": [0]},
            {"local": None},
            {"installed_world": [0] * 16},
            {"materials": []},
            {"materials": ["X", "X"]},
            {"axis": [1, 2]},
            {"role": 4},
            {"source": {}},
            {"evidence": "unknown"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                doc = sample()
                doc["parts"][0].update(change)
                render(doc)
        for rows in ([], [sample()["parts"][1]]):
            with self.assertRaises(ValueError):
                render(dict(sample(), parts=rows))

    def test_cli_and_failed_input_preserve_output(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            source = Path(folder) / "sample.json"
            target = source.with_suffix(".html")
            source.write_text(json.dumps(sample()), encoding="utf-8")
            self.assertEqual(main([str(source)]), 0)
            page = target.read_text(encoding="utf-8")
            self.assertEqual(page, render(sample()))
            self.assertNotIn(str(folder), page)
            with redirect_stderr(io.StringIO()):
                for bad in ("", "{", "[]", '{"parts":[],"parts":[]}'):
                    source.write_text(bad, encoding="utf-8")
                    self.assertEqual(main([str(source)]), 1)
                    self.assertEqual(target.read_text(encoding="utf-8"), page)
                self.assertEqual(main([str(target), str(target)]), 1)
                self.assertEqual(target.read_text(encoding="utf-8"), page)


if __name__ == "__main__":
    unittest.main()
