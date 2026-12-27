# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the sidebar launcher's process boundary without starting Blender."""

import io
import sys
import tempfile
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tools import open_blender as launcher


class OpenSelectionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name).resolve() / "Test's cover.blend"
        self.project.touch()
        binary = patch.object(launcher, "executable", return_value="blender")
        binary.start()
        self.addCleanup(binary.stop)

    def test_existing_launches(self):
        plain = launcher.command(self.project)
        self.assertEqual(
            plain,
            [
                "blender",
                "--disable-autoexec",
                str(self.project),
                "--python-exit-code",
                "1",
                "--python",
                str(launcher.PANEL),
            ],
        )
        checked = launcher.command(self.project, check=True)
        self.assertEqual(checked[1:5], ["--background", "--factory-startup", "-t", "1"])
        self.assertEqual(checked[5:], [*plain[1:], "--python-expr", launcher.CHECK])

    def test_id_is_one_data_argument_after_panel_registration(self):
        with patch.object(launcher.subprocess, "run") as run:
            for check in (False, True):
                base = launcher.command(self.project, check=check)
                for uid in ("lid", "lid.screw.02", "9B_" + "-" * 57):
                    args = [str(self.project), "--select", uid]
                    if check:
                        args.append("--check")
                    launcher.main(args)
                    command = [*base, "--python-expr", launcher.SELECT, "--", uid]
                    run.assert_called_once_with(command, check=True)
                    run.reset_mock()

    def test_missing_executable(self):
        errors = io.StringIO()
        with patch.object(launcher.subprocess, "run", side_effect=FileNotFoundError("missing")):
            with redirect_stderr(errors), self.assertRaises(SystemExit) as exit_code:
                launcher.main([str(self.project)])
        self.assertEqual(exit_code.exception.code, 1)
        self.assertIn("Could not start Blender at 'blender'", errors.getvalue())

    def test_failed_child_does_not_dump_inline_probes(self):
        errors = io.StringIO()
        cmd = launcher.command(self.project, check=True, select="lid.screw.02")
        failure = launcher.subprocess.CalledProcessError(7, cmd)
        with patch.object(launcher.subprocess, "run", side_effect=failure):
            with redirect_stderr(errors), self.assertRaises(SystemExit) as exit_code:
                launcher.main([str(self.project), "--check", "--select", "lid.screw.02"])
        self.assertEqual(exit_code.exception.code, 1)
        self.assertEqual(errors.getvalue(), "Blender exited with code 7.\n")

    def test_invalid_ids_stop_before_launch(self):
        bad = ("", ".lid", "_group", "-screw", "lid*", "lid screw", "a" * 61, "a\n", "é", "x');#")
        with patch.object(launcher.subprocess, "run") as run, redirect_stderr(io.StringIO()):
            for uid in bad:
                with self.subTest(uid=uid):
                    with self.assertRaises(ValueError):
                        launcher.command(self.project, select=uid)
                    with self.assertRaises(SystemExit) as exc:
                        launcher.main([str(self.project), "--select=" + uid])
                    self.assertEqual(exc.exception.code, 2)
            run.assert_not_called()

    def probe(self, *, background=True, area=None, active="lid.screw.02", selected=True, ok=True):
        uid = "lid.screw.02"
        target = Mock()
        target.get.return_value = active
        target.select_get.return_value = selected
        window = SimpleNamespace(screen=SimpleNamespace(areas=[area] if area else []))
        context = SimpleNamespace(
            window=None if background else window,
            window_manager=SimpleNamespace(pcf_find_id="", pcf_find_reveal=True),
            view_layer=SimpleNamespace(objects=SimpleNamespace(active=target)),
            temp_override=Mock(return_value=nullcontext()),
        )
        find = Mock(return_value={"FINISHED" if ok else "CANCELLED"})
        bpy = SimpleNamespace(
            app=SimpleNamespace(background=background),
            context=context,
            ops=SimpleNamespace(pcf=SimpleNamespace(find=find)),
        )
        args = launcher.command(self.project, check=background, select=uid)
        output = io.StringIO()
        with (
            patch.dict(sys.modules, bpy=bpy),
            patch.object(sys, "argv", args),
            redirect_stdout(output),
        ):
            exec(launcher.SELECT, {})
        self.assertEqual(context.window_manager.pcf_find_id, uid)
        target.select_get.assert_called_once_with(view_layer=context.view_layer)
        return context, find, output.getvalue()

    def test_background_readback(self):
        context, find, output = self.probe()
        find.assert_called_once_with(part_id="lid.screw.02", reveal=False, frame=False)
        context.temp_override.assert_not_called()
        self.assertEqual(output.strip(), "PCF_SELECT_OK lid.screw.02")
        for failure in ({"ok": False}, {"selected": False}, {"active": "Lid.screw.02"}):
            with self.subTest(failure=failure), self.assertRaises(RuntimeError):
                self.probe(**failure)

    def test_frame_only_in_a_3d_window_outside_camera_view(self):
        region = SimpleNamespace(type="WINDOW")
        view = SimpleNamespace(view_perspective="CAMERA")
        area = SimpleNamespace(
            type="VIEW_3D",
            spaces=SimpleNamespace(active=SimpleNamespace(region_3d=view)),
            regions=[region],
        )
        for unavailable in (None, area):
            context, find, _ = self.probe(background=False, area=unavailable)
            context.temp_override.assert_not_called()
            find.assert_called_once_with(part_id="lid.screw.02", reveal=False, frame=False)
        view.view_perspective = "ORTHO"
        context, find, _ = self.probe(background=False, area=area)
        context.temp_override.assert_called_once_with(area=area, region=region)
        find.assert_called_once_with(part_id="lid.screw.02", reveal=False, frame=True)
