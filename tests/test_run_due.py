"""Offline scheduler tests using an isolated library, fake dates and simulated hosts."""

import json
import sys
from unittest.mock import patch

from support import SCRIPTS, SandboxSession, run
from test_editorial import sample

sys.path.insert(0, str(SCRIPTS))
import library
import run_due
import watch


class DueWatches(SandboxSession):
    def setUp(self):
        super().setUp()
        plan_file = self.session / "plan.json"
        plan = dict(json.loads(plan_file.read_text()), repository=None)
        library.save(plan_file, plan)
        library.save(self.session / "evidence.json", [{
            "id": "EV-001", "task": "retry", "agent": "code", "claim": "Three attempts",
            "source": "code/sample-service/config/example.yaml#L4", "revision": "fixture",
            "excerpt": "max_attempts: 3", "status": "supported", "review": "Matches the fixture."
        }])
        with patch("builtins.print"):
            library.publish(self.session, "fixture", sample(), False)

    def create(self, schedule="weekly", host="codex"):
        process = run(SCRIPTS / "watch.py", "create", self.session.name, "--confirmed",
                      "--host", host, "--schedule", schedule,
                      "--must-have", "Retry coverage", "--change", "The attempt count changes")
        self.assertEqual(process.returncode, 0, process.stderr)
        saved = json.loads(process.stdout)
        saved.update(created="2028-01-31T12:00:00+00:00", schedule_day=31,
                     next_due="2028-02-01T12:00:00+00:00")
        if schedule == "monthly":
            saved["next_due"] = "2028-02-29T12:00:00+00:00"
        library.save(watch.folder() / (saved["id"] + ".json"), saved)
        return saved["id"]

    def fake_host(self, saved, check, lock_fd, partial=False):
        worker = check / "work" / "worker.json"
        library.save(worker, {"agent": "code", "task": "retry", "fetches": 1, "records": [
            {"claim": "Three attempts", "source": "code/sample-service/config/example.yaml#L4",
             "excerpt": "max_attempts: 3", "revision": "fixture"}
        ]})
        review = check / "work" / "review.json"
        library.save(review, {"verdict": "sufficient", "gaps": [], "decisions": [
            {"id": "EV-001", "status": "supported", "review": "The excerpt matches."}
        ]})
        library.save(check / "work" / "article.json", dict(sample(), changes=[], partial=partial))
        for args in (("merge", check, "--round", "1", worker),
                     ("review", check, "--round", "1", review), ("publish", check)):
            result = run(SCRIPTS / "session.py", *args)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_calendar_and_catch_up(self):
        daily = self.create("daily")
        weekly = self.create("weekly")
        monthly = self.create("monthly")
        with patch.object(run_due, "run_host", side_effect=self.fake_host) as launch:
            self.assertEqual(run_due.run("2028-01-31"), [])
            results = run_due.run("2028-03-10")
            self.assertEqual(len(results), 3)
            self.assertTrue(all(result["outcome"] == "unchanged" for result in results))
            self.assertEqual(run_due.run("2028-03-10"), [])
            self.assertEqual(launch.call_count, 3)
        for key, due in ((daily, "2028-03-11"), (weekly, "2028-03-14"), (monthly, "2028-03-31")):
            saved = watch.get_watch(key)[1]
            self.assertEqual(saved["next_due"], due + "T12:00:00+00:00")
            self.assertEqual(saved["baseline"], self.session.name)

    def test_missing_host_retries_once_and_does_not_stop_others(self):
        missing = self.create(host="claude")
        healthy = self.create(host="codex")

        def launch(saved, check, fd):
            if saved["host"] == "claude":
                run_due.host_command(saved, check)
            else:
                self.fake_host(saved, check, fd)

        with (patch.object(run_due, "run_host", side_effect=launch) as dispatch,
              patch.object(run_due.shutil, "which", return_value=None)):
            outcomes = {r["id"]: r for r in run_due.run("2028-02-02")}
            self.assertEqual(outcomes[healthy]["outcome"], "unchanged")
            self.assertEqual(outcomes[missing]["outcome"], "incomplete")
            self.assertIn("claude CLI is unavailable", outcomes[missing]["reason"])
            self.assertEqual(watch.get_watch(missing)[1]["next_due"][:10], "2028-02-03")
            self.assertEqual(run_due.run("2028-02-03")[0]["outcome"], "incomplete")
            self.assertEqual(run_due.run("2028-02-04"), [])
            self.assertEqual(dispatch.call_count, 3)
        saved = watch.get_watch(missing)[1]
        self.assertEqual(saved["last_result"], "incomplete")
        self.assertEqual(saved["next_due"], "2028-02-08T12:00:00+00:00")
        self.assertEqual(saved["baseline"], self.session.name)
        self.assertTrue(library.manifest(self.session)["baseline"])

    def test_partial_report_retries_and_resume_skips_paused_dates(self):
        key = self.create("monthly")
        watch.transition("pause", key)
        with patch.object(run_due, "run_host") as launch:
            self.assertEqual(run_due.run("2028-04-04"), [])
            launch.assert_not_called()
        with patch.object(library, "now", return_value="2028-04-30T12:00:00+00:00"):
            resumed = watch.transition("resume", key)
        self.assertEqual(resumed["next_due"], "2028-05-30T12:00:00+00:00")
        with patch.object(run_due, "run_host", side_effect=lambda *a: self.fake_host(*a, partial=True)):
            self.assertEqual(run_due.run("2028-05-29"), [])
            result, = run_due.run("2028-05-30")
            self.assertEqual(result["outcome"], "incomplete")
            self.assertIn("report", result)
        self.assertEqual(watch.get_watch(key)[1]["next_due"][:10], "2028-05-31")

    def test_command_reports_a_headless_host_failure(self):
        key = self.create(host="claude")
        bin_dir = self.repo.parent / "bin"
        bin_dir.mkdir()
        executable = bin_dir / "claude"
        executable.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\nexit 17\n")
        executable.chmod(0o700)
        with patch.dict("os.environ", PATH=str(bin_dir)):
            result = run(SCRIPTS / "watch.py", "run-due", "--date", "2028-02-01")
        self.assertEqual(result.returncode, 0, result.stderr)
        row, = json.loads(result.stdout)
        self.assertEqual(row["id"], key)
        self.assertEqual(row["outcome"], "incomplete")
        self.assertIn("17", row["reason"])
        failed, = self.session.parent.glob("*/work/host.log")
        self.assertIn("/lumos watch continue-due", failed.read_text())
        self.assertEqual(watch.get_watch(key)[1]["next_due"][:10], "2028-02-02")

    def test_lock_blocks_second_command(self):
        key = self.create()
        with run_due.batch_lock() as lock_fd:
            self.assertIsNotNone(lock_fd)
            result = run(SCRIPTS / "watch.py", "run-due", "--date", "2028-02-01")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), [])
        self.assertIsNone(watch.get_watch(key)[1]["last_checked"])

    def test_launch_command_uses_saved_host_and_sandbox_settings(self):
        key = self.create(host="codex")
        saved = watch.get_watch(key)[1]
        with patch.object(run_due.shutil, "which", side_effect=lambda host: f"/test/{host}"):
            cmd = run_due.host_command(saved, self.session)
            self.assertEqual(cmd[0], "/test/codex")
            self.assertIn('web_search="disabled"', cmd)
            self.assertIn("sandbox_workspace_write.network_access=false", cmd)
            self.assertIn("$lumos watch continue-due", cmd[-1])
            cmd = run_due.host_command(dict(saved, host="claude"), self.session)
            self.assertEqual(cmd[0], "/test/claude")
            self.assertIn("--strict-mcp-config", cmd)
            self.assertIn("/lumos watch continue-due", cmd[-1])
