# SPDX-License-Identifier: MIT
"""Exercise the headless launcher with a mock worker and real temporary files."""

import io
import json
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from tools import run_blender as launcher


class LauncherTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.script = self.root / "job.py"
        self.script.write_bytes(b"# original script")
        self.log = self.root / "reports" / "worker.log"
        self.profile = self.root / "reports" / "memory.json"
        self.worker = MagicMock(pid=41)
        self.worker.__enter__.return_value = self.worker
        self.worker.poll.return_value = 0
        self.worker.wait.return_value = 0
        self.start = Mock(return_value=self.worker)
        self.memory = Mock(NoSuchProcess=ProcessLookupError)
        self.memory.virtual_memory.return_value = SimpleNamespace(available=8 << 20, total=16 << 20)
        for substitution in (
            patch.object(launcher, "executable", return_value="mock-blender"),
            patch.object(launcher.subprocess, "Popen", self.start),
            patch.object(launcher.time, "sleep"),
            patch.dict(launcher.os.environ, {}),
        ):
            substitution.start()
            self.addCleanup(substitution.stop)
        launcher.os.environ.pop("PCF_BLENDER_PRIORITY", None)

    def run_job(self, *options, memory=None):
        args = [*map(str, options), str(self.script), "--log", "script-option"]
        self.out, self.err = io.StringIO(), io.StringIO()
        with (
            patch.object(launcher, "psutil", memory),
            redirect_stdout(self.out),
            redirect_stderr(self.err),
        ):
            return launcher.main(args)

    def reject(self, *options, memory=None):
        with self.assertRaises(SystemExit) as caught:
            self.run_job(*options, memory=memory)
        self.assertEqual(caught.exception.code, 2)
        self.start.assert_not_called()
        self.assertEqual(self.script.read_bytes(), b"# original script")

    def test_plain_job_without_psutil_forwards_only_script_arguments(self):
        self.assertEqual(self.run_job("--threads", "1"), 0)
        self.start.assert_called_once()
        command = self.start.call_args.args[0]
        self.assertEqual(command[command.index("-t") + 1], "1")
        self.assertIn("--background", command)
        self.assertIn("--disable-autoexec", command)
        self.assertEqual(command[-4:], [str(self.script.resolve()), "--", "--log", "script-option"])
        self.assertIsNone(self.start.call_args.kwargs["stdout"])
        self.assertEqual(self.err.getvalue(), "")
        metrics = json.loads(self.out.getvalue().splitlines()[-1])
        self.assertEqual(set(metrics), {"script", "threads", "exit_code", "elapsed_s"})
        self.assertEqual((metrics["threads"], metrics["script"]), (1, self.script.name))

    def test_bytecode_preference_reaches_the_worker_before_the_job(self):
        for suppress in (True, False):
            with self.subTest(suppress=suppress):
                with patch.object(launcher.sys, "dont_write_bytecode", suppress):
                    self.assertEqual(self.run_job(), 0)
                command = self.start.call_args.args[0]
                script = command.index("-P")
                if suppress:
                    self.assertEqual(
                        command[script - 2 : script],
                        ["--python-expr", "import sys; sys.dont_write_bytecode = True"],
                    )
                else:
                    self.assertNotIn("--python-expr", command)
                self.assertEqual(command[script + 1], str(self.script.resolve()))

    def test_worker_priority_default_override_and_explicit_choice(self):
        with (
            patch.object(subprocess, "CREATE_NO_WINDOW", 8, create=True),
            patch.object(subprocess, "NORMAL_PRIORITY_CLASS", 4, create=True),
            patch.object(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 2, create=True),
        ):
            self.assertEqual(self.run_job(), 0)
            self.assertEqual(self.start.call_args.kwargs["creationflags"], 10)
            launcher.os.environ["PCF_BLENDER_PRIORITY"] = "normal"
            self.assertEqual(self.run_job("--profile", self.profile, memory=self.memory), 0)
            self.assertEqual(self.start.call_args.kwargs["creationflags"], 12)
            profile = json.loads(self.profile.read_text(encoding="utf8"))
            self.assertEqual(profile["windows_priority"], "normal")
            self.assertEqual(self.run_job("--priority", "below-normal"), 0)
            self.assertEqual(self.start.call_args.kwargs["creationflags"], 10)
            self.assertNotIn("--priority", self.start.call_args.args[0])

    def test_invalid_priority_creates_no_output(self):
        self.reject("--priority", "high", "--log", self.log)
        launcher.os.environ["PCF_BLENDER_PRIORITY"] = "realtime"
        self.reject("--log", self.log)
        self.assertFalse(self.log.exists())
        self.assertEqual(self.run_job("--priority", "normal"), 0)

    def test_profile_requires_psutil_before_log_creation(self):
        self.reject("--log", self.log, "--profile", self.profile)
        self.assertIn("psutil", self.err.getvalue())
        self.assertFalse(self.log.parent.exists())

    def test_checks_both_names_before_creating_either(self):
        old = self.root / "source.blend"
        old.write_bytes(b"original scene")
        for log, profile in (
            (self.script, self.profile),
            (self.log, old),
            (self.log, self.root / "missing" / ".." / old.name),
            (self.log, self.root / "missing" / ".." / old.name / "report.json"),
            (self.log, self.root),
            (self.log, self.log),
            (self.log, self.log.parent / "alias" / ".." / self.log.name),
            (self.log, self.log / "sub" / "report.json"),
            (self.profile / "nested.log", self.profile),
            (self.log, old / "report.json"),
        ):
            with self.subTest(log=log, profile=profile):
                self.reject("--log", log, "--profile", profile, memory=self.memory)
                self.assertEqual(old.read_bytes(), b"original scene")
                self.assertFalse(self.log.parent.exists())

    def test_dangling_link_and_dangling_parent(self):
        # Windows may require privileges to create a real symlink.
        link = self.root / "broken"
        with patch.object(Path, "is_symlink", autospec=True, side_effect=lambda p: p == link):
            for name in (link, link / "out.json"):
                self.reject("--log", self.log, "--profile", name, memory=self.memory)
        self.assertFalse(self.log.parent.exists())
        self.assertFalse(link.exists())

    def test_exclusive_creation_if_an_output_appears_during_startup(self):
        for flag, name in (("--log", self.log), ("--profile", self.profile)):
            with self.subTest(flag=flag):
                name.parent.mkdir(exist_ok=True)

                def compete():
                    name.write_bytes(b"another job")
                    return "mock-blender"

                with patch.object(launcher, "executable", side_effect=compete):
                    self.reject(flag, name, memory=self.memory)
                self.assertEqual(name.read_bytes(), b"another job")

    def test_profile_and_log_reserved_and_written_on_failure(self):
        def start(cmd, **options):
            self.assertTrue(self.profile.is_file())
            self.assertTrue(self.log.is_file())
            self.assertEqual(options["stderr"], subprocess.STDOUT)
            options["stdout"].write(b"early output\r\n" + b"a" * 3000 + b"\r\nfailed")
            return self.worker

        self.start.side_effect = start
        self.worker.poll.side_effect = [None, 17]
        self.worker.wait.return_value = 17
        self.memory.Process.return_value.memory_info.return_value = SimpleNamespace(
            rss=2 << 20, peak_wset=5 << 20
        )
        self.assertEqual(
            self.run_job("--log", self.log, "--profile", self.profile, memory=self.memory), 17
        )
        self.assertTrue(self.log.read_bytes().startswith(b"early output\r\n"))
        self.assertEqual(self.err.getvalue(), "a" * 1993 + "\nfailed\n")
        metrics = json.loads(self.profile.read_text(encoding="utf-8"))
        self.assertEqual(metrics, json.loads(self.out.getvalue().splitlines()[-1]))
        self.assertEqual(metrics["exit_code"], 17)
        self.assertEqual(metrics["peak_rss_mib"], 5.0)
        self.assertEqual(metrics["min_free_mib"], 8.0)
        self.assertTrue(self.start.call_args.kwargs["stdout"].closed)

    def test_worker_can_exit_before_first_memory_sample(self):
        self.memory.Process.side_effect = ProcessLookupError
        self.assertEqual(self.run_job("--profile", self.profile, memory=self.memory), 0)
        metrics = json.loads(self.profile.read_text(encoding="utf-8"))
        self.assertEqual(metrics["peak_rss_mib"], 0.0)
        self.assertEqual(metrics["system_total_mib"], 16.0)
        self.worker.wait.assert_called_once()

    def test_log_alone_without_psutil_handles_invalid_utf8(self):
        def start(cmd, **options):
            options["stdout"].write(b"bad \xff")
            return self.worker

        self.start.side_effect = start
        self.worker.wait.return_value = 3
        self.assertEqual(self.run_job("--log", self.log), 3)
        self.assertEqual(self.err.getvalue(), "bad \ufffd\n")
        self.assertEqual(self.log.read_bytes(), b"bad \xff")

    def test_tail_reads_a_bounded_byte_range_for_multibyte_text(self):
        text = "\U0001f527" * 2000
        stream = Mock(wraps=io.BytesIO(b"skip" * 4096 + text.encode("utf-8")))
        self.assertEqual(launcher._log_tail(stream), text)
        stream.read.assert_called_once_with(8192)


if __name__ == "__main__":
    unittest.main()
