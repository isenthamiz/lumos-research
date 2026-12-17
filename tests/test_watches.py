"""Offline watch lifecycle through the same commands used by both hosts."""

import json
import sys
from argparse import Namespace
from datetime import datetime, timezone
from unittest.mock import patch

from support import SCRIPTS, SandboxSession, run
from test_editorial import sample

sys.path.insert(0, str(SCRIPTS))
import library
import watch


class Watches(SandboxSession):
    def setUp(self):
        super().setUp()
        self.plan = json.loads((self.session / "plan.json").read_text())
        self.args = ["create", self.session.name, "--host", "codex", "--schedule", "weekly",
                     "--must-have", "Retry requests", "--change", "Attempt limit changes"]

    def publish(self, partial=False):
        with patch("builtins.print"):
            library.publish(self.session, "example", sample(), partial)

    def cli(self, *args, error=None):
        result = run(SCRIPTS / "watch.py", *args)
        if error:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
            return
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_preview_and_cancel_write_nothing(self):
        self.publish()
        before = (self.session / "session.json").read_bytes()
        self.assertEqual(self.cli("preview", self.session.name)["question"], self.plan["question"])
        self.cli(*self.args, error="--confirmed")
        self.cli(*self.args, "--confirmed", "--change", " ", error="blank")
        self.cli(*self.args, "--confirmed", "--rounds", "0", error="positive")
        self.assertEqual(self.cli("list"), [])
        self.assertFalse(watch.folder().exists())
        self.assertEqual((self.session / "session.json").read_bytes(), before)

    def test_lifecycle(self):
        self.publish()
        created = self.cli(*self.args, "--confirmed")
        key = created["id"]
        self.assertIsNone(created["profile"])
        self.assertEqual(created["budget"], {"workers": 4, "rounds": 2, "fetches": 20})
        self.assertEqual(created["repository"], self.plan["repository"])
        self.assertEqual(created["baseline"], self.session.name)
        self.assertEqual(created["host"], "codex")
        self.assertEqual(created["checklist"], {"must_haves": ["Retry requests"],
                                               "changes": ["Attempt limit changes"]})
        self.assertTrue(library.manifest(self.session)["baseline"])
        row, = self.cli("list")
        self.assertIsNone(row["last_checked"])
        self.assertIsNone(row["last_result"])
        self.assertEqual(row["next_due"], created["next_due"])
        self.assertIsNone(self.cli("pause", key)["next_due"])
        self.assertTrue(library.manifest(self.session)["baseline"])
        resumed = self.cli("resume", key)
        self.assertEqual(resumed["state"], "active")
        self.assertGreater(resumed["next_due"], created["next_due"])
        self.assertEqual(self.cli("resume", key), resumed)
        self.assertEqual(self.cli("stop", key)["state"], "stopped")
        self.assertFalse(library.manifest(self.session)["baseline"])
        self.assertEqual(self.cli("stop", key)["checklist"], created["checklist"])
        self.cli("resume", key, error="stopped")
        self.cli("pause", "../bad", error="unknown")

    def test_shared_baseline_and_pin(self):
        self.publish()
        library.save(self.session / "plan.json", dict(self.plan, profile="engineering", repository=None))
        self.assertEqual(run(SCRIPTS / "session.py", "pin", self.session.name).returncode, 0)
        first = self.cli(*self.args, "--confirmed", "--fetches", "12")
        self.assertEqual(first["profile"], "engineering")
        self.assertIsNone(first["repository"])
        self.assertEqual(first["budget"]["fetches"], 12)
        second = self.cli(*self.args, "--confirmed")
        self.cli("pause", second["id"])
        self.cli("stop", first["id"])
        self.assertTrue(library.manifest(self.session)["baseline"])
        self.cli("stop", second["id"])
        self.assertFalse(library.manifest(self.session)["baseline"])
        self.assertTrue(library.manifest(self.session)["pinned"])

    def test_unfinished_and_partial(self):
        self.cli(*self.args, "--confirmed", error="finished")
        self.publish(partial=True)
        self.cli(*self.args, "--confirmed", error="partial")
        self.assertFalse(library.manifest(self.session)["baseline"])

    def test_legacy_and_symlinks(self):
        self.publish()
        article = self.session / "article.json"
        article.unlink()
        self.cli(*self.args, "--confirmed", error="rerun the question")
        article.symlink_to(self.session / "plan.json")
        self.cli(*self.args, "--confirmed", error="unsafe")
        watch.folder().symlink_to(self.repo)
        self.cli("list", error="symlinked")

    def test_failed_watch_write_restores_protection(self):
        self.publish()
        args = Namespace(report=self.session.name, must_have=["Retries"], change=["New limit"],
                         host="claude", schedule="daily", workers=4, rounds=2, fetches=20)
        save = library.save

        def fail_watch(path, data):
            if path.parent == watch.folder():
                raise OSError("disk full")
            save(path, data)

        with patch.object(library, "save", side_effect=fail_watch), self.assertRaises(OSError):
            watch.create(args)
        self.assertFalse(library.manifest(self.session)["baseline"])
        self.assertEqual(self.cli("list"), [])

    def test_due_dates(self):
        start = datetime(2028, 1, 31, 12, tzinfo=timezone.utc)
        self.assertEqual(watch.next_due(start, "monthly"), start.replace(month=2, day=29))
        self.assertEqual(watch.next_due(start, "weekly"), start.replace(month=2, day=7))
        self.assertEqual(watch.next_due(start, "daily"), start.replace(month=2, day=1))
