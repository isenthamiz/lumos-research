"""Offline watch lifecycle through the same commands used by both hosts."""

import json
import sys
import subprocess
from pathlib import Path
from argparse import Namespace
from datetime import datetime, timezone
from unittest.mock import patch

from support import FIXTURES, SCRIPTS, SandboxSession, run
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

    def test_check_snapshots_watch_and_reuses_only_source_locations(self):
        plan = dict(self.plan, profile="engineering", assignments=[{
            "task": "retry", "subquestion": "What is the retry policy?", "worker": "code",
            "evidence_requirement": "Current configuration",
        }])
        library.save(self.session / "plan.json", plan)
        source = next(FIXTURES.glob("code/**/example.yaml")).relative_to(FIXTURES).as_posix()
        record = {"id": "EV-001", "task": "retry", "agent": "code",
                  "claim": "Baseline conclusion", "source": source + "#L4", "revision": "old",
                  "excerpt": "Old excerpt", "status": "supported", "review": "Old review"}
        library.save(self.session / "evidence.json", [record, dict(
            record, id="EV-002", source="code/deleted.yaml#L9"
        )])
        self.publish()
        created = self.cli(*self.args, "--confirmed", "--rounds", "1", "--fetches", "3")
        watch_path = watch.folder() / (created["id"] + ".json")
        before = {p: p.read_bytes() for p in (*self.session.iterdir(), watch_path) if p.is_file()}
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.test",
                        "commit", "--allow-empty", "-qm", "Current revision"], cwd=self.repo, check=True)
        args = ("watch-check", created["id"], "--host")
        self.assertIn("saved host", run(SCRIPTS / "session.py", *args, "claude").stderr)
        result = run(SCRIPTS / "session.py", *args, "codex")
        self.assertEqual(result.returncode, 0, result.stderr)
        path = Path(result.stdout.strip())
        self.assertNotEqual(path, self.session)
        raw = (path / "plan.json").read_text()
        fresh = json.loads(raw)
        for key in ("profile", "question", "assignments", "checklist", "budget", "baseline"):
            self.assertEqual(fresh[key], created[key])
        self.assertEqual(fresh["watch_id"], created["id"])
        self.assertEqual(fresh["repository"]["revision"],
                         subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip())
        self.assertEqual(fresh["prior_sources"], [{"worker": "code", "task": "retry", "source": source}])
        self.assertEqual(fresh["gaps"][0]["source"], "code/deleted.yaml")
        for text in ("Baseline conclusion", "Old excerpt", "Old review"):
            self.assertNotIn(text, raw)
        self.assertEqual(json.loads((path / "evidence.json").read_text()), [])
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        worker = path / "work" / "worker.json"
        library.save(worker, {"agent": "code", "task": "retry", "fetches": 3, "records": [
            {"claim": "The example config sets three attempts.", "source": source + "#L4",
             "excerpt": "max_attempts: 3", "revision": "fixture-v1"}
        ]})
        self.assertIn("exceeds the budget", run(
            SCRIPTS / "session.py", "merge", path, "--round", "2", worker
        ).stderr)
        merged = run(SCRIPTS / "session.py", "merge", path, "--round", "1", worker)
        self.assertEqual(merged.returncode, 0, merged.stderr)
        self.assertIn("fetch budget reached", merged.stdout)
        library.save(path / "work" / "article.json", dict(sample(), partial=True))
        self.assertIn("independent review", run(SCRIPTS / "session.py", "publish", path).stderr)
        packet = run(SCRIPTS / "session.py", "packet", path, "--round", "1")
        self.assertEqual(packet.returncode, 0, packet.stderr)
        self.assertNotIn("Baseline conclusion", Path(packet.stdout.strip()).read_text())
        review = path / "work" / "review.json"
        library.save(review, {"verdict": "sufficient", "gaps": [], "decisions": [
            {"id": "EV-001", "status": "supported", "review": "The excerpt matches."}
        ]})
        reviewed = run(SCRIPTS / "session.py", "review", path, "--round", "1", review)
        self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
        published = run(SCRIPTS / "session.py", "publish", path)
        self.assertEqual(published.returncode, 0, published.stderr)
        self.assertEqual(library.manifest(path)["state"], "partial")
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        self.cli("pause", created["id"])
        self.assertIn("only active", run(SCRIPTS / "session.py", *args, "codex").stderr)

    def test_due_dates(self):
        start = datetime(2028, 1, 31, 12, tzinfo=timezone.utc)
        self.assertEqual(watch.next_due(start, "monthly"), start.replace(month=2, day=29))
        self.assertEqual(watch.next_due(start, "weekly"), start.replace(month=2, day=7))
        self.assertEqual(watch.next_due(start, "daily"), start.replace(month=2, day=1))
