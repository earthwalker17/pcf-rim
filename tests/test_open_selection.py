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


class LauncherCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name).resolve() / "Test's cover.blend"
        self.project.touch()
        binary = patch.object(launcher, "executable", return_value="blender")
        binary.start()
        self.addCleanup(binary.stop)


class OpenSelectionTests(LauncherCase):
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


class OpenCameraTests(LauncherCase):
    def test_camera_is_a_single_data_argument(self):
        with patch.object(launcher.subprocess, "run") as run:
            for check in (False, True):
                base = launcher.command(self.project, check=check)
                for name in ("Camera.01", "Caméra A", "Tripod's view", "x');raise Exception()#"):
                    with self.subTest(name=name, check=check):
                        args = [str(self.project), "--camera", name]
                        launcher.main([*args, "--check"] if check else args)
                        expected = [*base, "--python-expr", launcher.CAMERA, "--", name]
                        run.assert_called_once_with(expected, check=True)
                        run.reset_mock()

    def test_bad_names_and_conflicting_targets_do_not_start_blender(self):
        with patch.object(launcher.subprocess, "run") as run, redirect_stderr(io.StringIO()):
            for name in ("", "  ", "A\nB", "A\0B", "A\t"):
                with self.subTest(name=name):
                    with self.assertRaises(ValueError):
                        launcher.command(self.project, camera=name)
                    with self.assertRaises(SystemExit) as exc:
                        launcher.main([str(self.project), "--camera", name])
                    self.assertEqual(exc.exception.code, 2)
            with self.assertRaises(ValueError):
                launcher.command(self.project, camera=1)
            with self.assertRaises(ValueError):
                launcher.command(self.project, select="lid", camera="Camera.01")
            with self.assertRaises(SystemExit) as exc:
                launcher.main([str(self.project), "--camera", "Camera.01", "--select", "lid"])
            self.assertEqual(exc.exception.code, 2)
            run.assert_not_called()

    def fixture(self, *areas):
        camera = SimpleNamespace(
            name="Camera.01",
            type="CAMERA",
            data=SimpleNamespace(name="Lens", is_missing=False),
            is_missing=False,
            hide_viewport=False,
            visible_get=Mock(return_value=True),
        )
        scene = SimpleNamespace(objects=[camera], camera=None, is_editable=True)
        layer = SimpleNamespace(objects={camera.name: camera})
        window = SimpleNamespace(screen=SimpleNamespace(areas=areas))
        context = SimpleNamespace(scene=scene, view_layer=layer, window=window)
        return context, camera

    def probe(self, context, *, background=False, name="Camera.01"):
        bpy = SimpleNamespace(app=SimpleNamespace(background=background), context=context)
        args = launcher.command(self.project, camera=name, check=background)
        self.output = io.StringIO()
        with (
            patch.dict(sys.modules, bpy=bpy),
            patch.object(sys, "argv", args),
            redirect_stdout(self.output),
        ):
            exec(launcher.CAMERA, {})
        self.assertEqual(self.output.getvalue(), "PCF_CAMERA_OK " + name + "\n")

    @staticmethod
    def viewport():
        space = SimpleNamespace(
            camera=object(),
            use_local_camera=True,
            region_3d=SimpleNamespace(view_perspective="ORTHO"),
        )
        return SimpleNamespace(type="VIEW_3D", spaces=SimpleNamespace(active=space))

    def test_background_checks_the_scene_and_leaves_the_view_alone(self):
        area = self.viewport()
        context, camera = self.fixture(area)
        self.probe(context, background=True)
        self.assertIs(context.scene.camera, camera)
        camera.visible_get.assert_called_once_with(view_layer=context.view_layer)
        self.assertEqual(area.spaces.active.region_3d.view_perspective, "ORTHO")

    def test_interactive_local_camera_in_first_viewport_only(self):
        first, second = self.viewport(), self.viewport()
        context, camera = self.fixture(SimpleNamespace(type="OUTLINER"), first, second)
        space = first.spaces.active
        self.probe(context)
        self.assertIs(context.scene.camera, camera)
        camera.visible_get.assert_called_once_with(view_layer=context.view_layer, viewport=space)
        self.assertIs(space.camera, camera)
        self.assertTrue(space.use_local_camera)
        self.assertEqual(space.region_3d.view_perspective, "CAMERA")
        self.assertEqual(second.spaces.active.region_3d.view_perspective, "ORTHO")

    def test_no_viewport_still_sets_scene_camera(self):
        context, camera = self.fixture(SimpleNamespace(type="TEXT_EDITOR"))
        self.probe(context)
        self.assertIs(context.scene.camera, camera)

    def test_unknown_ambiguous_wrong_type_and_unavailable(self):
        cases = (
            ("wrong case", lambda ctx, cam: setattr(cam, "name", "camera.01")),
            ("other scene", lambda ctx, cam: ctx.scene.objects.clear()),
            ("duplicate", lambda ctx, cam: ctx.scene.objects.append(cam)),
            ("not camera", lambda ctx, cam: setattr(cam, "type", "MESH")),
            ("no data", lambda ctx, cam: setattr(cam, "data", None)),
            ("missing object", lambda ctx, cam: setattr(cam, "is_missing", True)),
            ("data missing", lambda ctx, cam: setattr(cam.data, "is_missing", True)),
            ("outside layer", lambda ctx, cam: ctx.view_layer.objects.clear()),
            ("disabled", lambda ctx, cam: setattr(cam, "hide_viewport", True)),
            ("hidden", lambda ctx, cam: setattr(cam.visible_get, "return_value", False)),
            ("read-only", lambda ctx, cam: setattr(ctx.scene, "is_editable", False)),
        )
        for label, change in cases:
            with self.subTest(label=label):
                context, camera = self.fixture()
                change(context, camera)
                with self.assertRaises(RuntimeError):
                    self.probe(context, background=True)
                self.assertIsNone(context.scene.camera)
                self.assertNotIn("PCF_CAMERA_OK", self.output.getvalue())

    def test_filtered_viewport_keeps_previous_camera(self):
        area = self.viewport()
        context, camera = self.fixture(area)
        previous = context.scene.camera = object()
        camera.visible_get.return_value = False
        with self.assertRaisesRegex(RuntimeError, "first 3D Viewport"):
            self.probe(context)
        self.assertIs(context.scene.camera, previous)
        self.assertEqual(area.spaces.active.region_3d.view_perspective, "ORTHO")

    def test_background_detects_ignored_assignment(self):
        class UnchangedScene(SimpleNamespace):
            camera = property(lambda self: None, lambda self, value: None)

        context, camera = self.fixture()
        context.scene = UnchangedScene(objects=[camera], is_editable=True)
        with self.assertRaisesRegex(RuntimeError, "Could not activate"):
            self.probe(context, background=True)
        self.assertNotIn("PCF_CAMERA_OK", self.output.getvalue())
