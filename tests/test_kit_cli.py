# SPDX-License-Identifier: MIT
"""Run the selected-module CLI against the public rotated fastener fixture."""

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pcf.audit import audit_files
from pcf.glb import read_manifest
from pcf.kit import split
from tools.kit import main

if __package__:
    from .test_kit import fixture, frame, glb
else:
    from test_kit import fixture, frame, glb


class AssembleCLITests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.index = root / "small kit" / "kit.json"
        self.output = root / "installed selection.glb"
        self.side = self.output.with_suffix(".json")
        self.original = root / "source.json"
        doc, manifest, payload = fixture()
        # Even an omitted inferred parent must leave its children as installed roots.
        for row in manifest["parts"]:
            if row["id"] == "lid":
                row["evidence"] = "inferred"
        self.original.write_text(json.dumps(manifest), encoding="utf-8")
        binary = self.original.with_suffix(".glb")
        binary.write_bytes(glb(doc, payload))
        split(binary, self.original, self.index.parent, ["screw.b", "port", "lid"])

    def invoke(self, *options):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(["assemble", str(self.index), str(self.output), *options])
            except SystemExit as error:
                status = error.code
        return status, stdout.getvalue(), stderr.getvalue()

    def test_install_chosen_pairs_without_base_or_original(self):
        for file in (self.original, self.index.with_name("port.json")):
            file.with_suffix(".glb").unlink()
            file.unlink()
        status, stdout, stderr = self.invoke("--roots", "lid", "screw.b")
        self.assertEqual((status, stderr), (0, ""))
        report = json.loads(stdout)
        self.assertEqual((report["modules"], report["nodes"], report["meshes"]), (2, 3, 2))
        self.assertEqual(report["triangles"], 2)
        self.assertEqual(report["glb_sha256"], hashlib.sha256(self.output.read_bytes()).hexdigest())
        self.assertEqual(
            report["manifest_sha256"], hashlib.sha256(self.side.read_bytes()).hexdigest()
        )
        checked = audit_files(self.output, self.side)
        self.assertEqual((checked["part_count"], checked["mesh_count"]), (2, 1))
        rows = {r["id"]: r for r in read_manifest(self.side)["parts"]}
        self.assertEqual(set(rows), {"lid", "screw.a", "screw.b"})
        self.assertEqual(rows["screw.b"]["parent"], "lid")
        self.assertEqual(rows["screw.a"]["contact_points"], [[4, 1, 4]])

    def test_missing_direct_parent_keeps_screw_at_its_world_mount(self):
        status, _, stderr = self.invoke("--roots", "port", "--roots", "screw.b")
        self.assertEqual((status, stderr), (0, ""))
        checked = audit_files(self.output, self.side, installed_path=self.original)
        self.assertEqual(checked["installation_checked"], 3)
        manifest = read_manifest(self.side)
        self.assertEqual(manifest["pcf_placement"], "installed_modules")
        rows = {r["id"]: r for r in manifest["parts"]}
        self.assertEqual(set(rows), {"port", "bracket", "screw.b"})
        screw = rows["screw.b"]
        self.assertIsNone(screw["parent"])
        self.assertEqual(screw["installed_parent"], "lid")
        for key in ("installed_world", "world", "local"):
            self.assertEqual(screw[key], frame(4, -1, 4, rotated=True))

    def test_one_module_is_installed_without_implicit_descendants(self):
        status, stdout, stderr = self.invoke("--roots", "lid")
        self.assertEqual((status, stderr), (0, ""))
        self.assertEqual(json.loads(stdout)["modules"], 1)
        rows = {r["id"]: r for r in read_manifest(self.side)["parts"]}
        self.assertEqual(set(rows), {"lid", "screw.a"})
        self.assertEqual(rows["lid"]["world"], frame(4, 0, 4, rotated=True))

    def test_missing_roots_are_usage_errors(self):
        for options in ((), ("--roots",)):
            with self.subTest(options=options):
                status, stdout, stderr = self.invoke(*options)
                self.assertEqual((status, stdout), (2, ""))
                self.assertIn("--roots", stderr)
                self.assertFalse(self.output.exists() or self.side.exists())

    def test_unknown_duplicate_or_non_module_selection_leaves_no_pair(self):
        for roots in (("absent",), ("lid", "lid"), ("port", "screw.a"), ("../lid",)):
            with self.subTest(roots=roots):
                status, stdout, stderr = self.invoke("--roots", *roots)
                self.assertEqual((status, stdout), (1, ""))
                self.assertIn("Invalid kit or assembly", stderr)
                self.assertFalse(self.output.exists() or self.side.exists())

    def test_invalid_selected_file_and_existing_sidecar(self):
        self.side.write_bytes(b"keep")
        self.assertEqual(self.invoke("--roots", "port")[0], 1)
        self.assertEqual(self.side.read_bytes(), b"keep")
        self.assertFalse(self.output.exists())
        self.side.unlink()
        self.index.with_name("port.json").write_bytes(b"{}")
        self.assertEqual(self.invoke("--roots", "port")[0], 1)
        self.assertFalse(self.output.exists() or self.side.exists())

    def test_reports_io_errors_separately(self):
        with patch("tools.kit.assemble", side_effect=PermissionError("write denied")) as call:
            status, stdout, stderr = self.invoke("--roots", "lid")
        call.assert_called_once_with(self.index, self.output, ["lid"])
        self.assertEqual((status, stdout), (2, ""))
        self.assertIn("I/O error: write denied", stderr)


if __name__ == "__main__":
    unittest.main()
