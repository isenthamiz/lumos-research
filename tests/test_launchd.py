"""Exercise the LaunchAgent lifecycle without changing the login session."""

import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from support import ROOT, SCRIPTS

sys.path[:0] = [str(ROOT / "scripts"), str(SCRIPTS)]
import install_launchd
import notifications


class LaunchAgent(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root / "LaunchAgents" / f"{install_launchd.LABEL}.plist"
        self.domain = "gui/501"
        self.output = StringIO()
        env = patch.dict(os.environ, LUMOS_HOME=str(self.root / ".lumos"))
        env.start()
        self.addCleanup(env.stop)

    def test_preview_and_decline_leave_no_files(self):
        with (patch("builtins.input", side_effect=["no", EOFError]),
              patch.object(install_launchd, "launchctl") as launch,
              redirect_stdout(self.output)):
            install_launchd.preview(install_launchd.job_config())
            install_launchd.install(self.path, self.domain)
            install_launchd.install(self.path, self.domain)
        launch.assert_not_called()
        self.assertFalse(self.path.parent.exists())
        for setting in ("run-due --notify", "--sandbox workspace-write", "--allowedTools",
                        "--permission-mode dontAsk", "web_search="):
            self.assertIn(setting, self.output.getvalue())

    def test_confirmation_and_uninstall_leave_watches_intact(self):
        watches = self.root / ".lumos" / "watches"
        watches.mkdir(parents=True)
        sentinel = watches / "fixture.json"
        sentinel.write_text("unchanged")
        with (patch("builtins.input", return_value="yes"),
              patch.object(install_launchd, "launchctl") as launch,
              redirect_stdout(self.output)):
            launch.return_value = subprocess.CompletedProcess([], 0)
            install_launchd.install(self.path, self.domain)
            launch.assert_called_once_with("bootstrap", self.domain, str(self.path))
            job = plistlib.loads(self.path.read_bytes())
            self.assertEqual(job["Label"], install_launchd.LABEL)
            self.assertEqual(job["StartCalendarInterval"], {"Hour": 9, "Minute": 0})
            self.assertEqual(job["ProgramArguments"][-2:], ["run-due", "--notify"])
            self.assertEqual(job["EnvironmentVariables"]["LUMOS_HOME"], str(watches.parent))
            install_launchd.uninstall(self.path, self.domain)
            launch.assert_called_with("bootout", f"{self.domain}/{install_launchd.LABEL}", check=False)
        self.assertFalse(self.path.exists())
        self.assertEqual(sentinel.read_text(), "unchanged")

    def test_conflict_and_failed_bootstrap(self):
        self.path.parent.mkdir()
        self.path.write_bytes(plistlib.dumps({"Label": "other"}))
        with patch.object(install_launchd, "launchctl") as launch:
            with self.assertRaisesRegex(ValueError, "already exists"):
                install_launchd.install(self.path, self.domain)
            with self.assertRaisesRegex(ValueError, "unrecognized"):
                install_launchd.uninstall(self.path, self.domain)
            launch.assert_not_called()
        self.path.unlink()
        error = subprocess.CalledProcessError(1, ["launchctl", "bootstrap"])
        with (patch("builtins.input", return_value="yes"),
              patch.object(install_launchd, "launchctl", side_effect=error),
              redirect_stdout(self.output), self.assertRaises(subprocess.CalledProcessError)):
            install_launchd.install(self.path, self.domain)
        self.assertFalse(self.path.exists())

    def test_notifications_use_only_fixed_text(self):
        private = "PRIVATE_QUESTION_OR_WATCH_ID"
        with patch.object(notifications.sys, "platform", "darwin"), patch.object(notifications.subprocess, "run") as call:
            notifications.notify([{"outcome": "unchanged", "id": private}])
            call.assert_not_called()
            notifications.notify([{"outcome": "changed", "report": private},
                                  {"outcome": "incomplete", "reason": private},
                                  {"outcome": "incomplete", "question": private},
                                  {"outcome": "stale", "id": private}])
            self.assertEqual(call.call_count, 2)
            commands = [args[0] for args, _ in call.call_args_list]
            self.assertNotIn(private, str(commands))
            self.assertIn("A watched answer changed.", commands[0][-1])
            self.assertIn("A watch check is incomplete.", commands[1][-1])
