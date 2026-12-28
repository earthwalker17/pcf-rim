# SPDX-License-Identifier: GPL-3.0-or-later
"""Protect assembly files before the command enters the Blender API."""

import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import Mock, patch


def assembly_cli():
    source = Path(__file__).resolve().parents[1] / "blender" / "assembly_cli.py"
    spec = importlib.util.spec_from_file_location("assembly_cli", source)
    script = importlib.util.module_from_spec(spec)
    mocks = {name: Mock() for name in ("bpy", "mathutils", "pcf_blend", "pcf_blend.exchange")}
    with patch.dict(sys.modules, mocks), patch.object(sys, "path", list(sys.path)):
        spec.loader.exec_module(script)
    return script


class AssemblyOutputs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cli = assembly_cli()
        self.open = self.cli.bpy.ops.wm.open_mainfile
        self.home = Path(folder.name)
        self.file = self.home / "original.blend"
        self.file.write_bytes(b"master")
        self.project = self.home / "output" / "edited.blend"
        self.exchange = self.home / "output" / "edited.glb"
        self.manifest = self.exchange.with_suffix(".json")

    def run_command(self):
        self.cli.main(
            ["--open", str(self.file), "--save", str(self.project), "--export", str(self.exchange)]
        )

    def blocked(self, reason):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as exc:
            self.run_command()
        self.assertEqual(exc.exception.code, 2)
        self.assertIn(reason, err.getvalue())
        self.open.assert_not_called()
        self.assertEqual(self.file.read_bytes(), b"master")

    def test_no_outputs_on_any_existing_name(self):
        self.project.parent.mkdir()
        for old in (self.project, self.exchange, self.manifest):
            with self.subTest(path=old):
                old.write_bytes(b"original")
                self.blocked("new output name")
                self.assertEqual(old.read_bytes(), b"original")
                self.assertEqual(list(old.parent.iterdir()), [old])
                old.unlink()

    def test_input_name(self):
        self.project = self.file
        self.blocked("new output name")

    def test_missing_parent_does_not_hide_existing_input(self):
        self.project = self.home / "absent" / ".." / self.file.name
        self.blocked("new output name")
        self.assertFalse((self.home / "absent").exists())

    def test_parent_is_existing_file(self):
        self.exchange = self.file / "result.glb"
        self.blocked("not a folder")

    def test_parent_is_another_output(self):
        self.project = self.manifest / "conflict.blend"
        self.blocked("Conflicting output paths")
        self.assertFalse(self.exchange.parent.exists())

    def test_wrong_extensions(self):
        original = self.project
        self.project = self.home / "new.txt"
        self.blocked(".blend destination")
        self.project = original
        self.exchange = self.home / "new.gltf"
        self.blocked("GLB destination")
        self.assertFalse(self.project.parent.exists())

    def test_dangling_sidecar(self):
        self.manifest.parent.mkdir()
        with patch.object(Path, "is_symlink", lambda p: p == self.manifest):
            self.blocked("new output name")

    def test_open_cancelled(self):
        self.open.return_value = {"CANCELLED"}
        with self.assertRaisesRegex(RuntimeError, "Could not open"):
            self.run_command()
        self.cli.index_parts.assert_not_called()
        self.cli.export.assert_not_called()

    def test_new_pair(self):
        self.open.return_value = {"FINISHED"}
        self.cli.bpy.ops.wm.save_as_mainfile.return_value = {"FINISHED"}
        self.run_command()
        self.open.assert_called_once_with(
            filepath=str(self.file.resolve()), load_ui=False, use_scripts=False
        )
        self.cli.export.assert_called_once_with(
            self.exchange, None, False, False, self.cli.index_parts.return_value
        )
        self.assertEqual(self.file.read_bytes(), b"master")
