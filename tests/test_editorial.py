"""Offline publication, library safety and usage accounting."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/lumos/scripts"
sys.path.insert(0, str(SCRIPTS))
import editorial
import library
import progress
import validate


def sample():
    claim = {"text": "The example sets three attempts.", "confidence": "Verified", "ids": ["EV-001"]}
    return {
        "title": "How many retries?",
        "topics": ["Reliability"],
        "answer": claim,
        "findings": [claim],
        "limits": "No deployed configuration.",
        "flow": ["Request", "Retry", "Return"],
        "caption": claim,
        "scenarios": [dict(claim, label="Example"), dict(claim, label="Test")],
    }


class Publication(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, LUMOS_HOME=tmp.name, LUMOS_USAGE="")
        env.start()
        self.addCleanup(env.stop)
        self.plan = {
            "question": "How many?",
            "created": library.now(),
            "repository": None,
            "gaps": [],
            "environment": "sandbox",
            "fixtures": str(ROOT / "fixtures/retry-policy"),
            "budget": {"workers": 4, "rounds": 3, "fetches": 40},
        }
        self.records = [
            {
                "id": "EV-001",
                "claim": "Three attempts",
                "agent": "code",
                "task": "retry",
                "source": "code/sample-service/config/example.yaml#L4",
                "revision": "3.1",
                "excerpt": "max_attempts: 3",
                "status": "supported",
                "review": "Example only.",
            }
        ]

    def create(self, number, env="sandbox", publish=True):
        plan = dict(self.plan, environment=env)
        path = library.initialize(f"20261215-100000-test-{number:012x}", plan)
        library.save(path / "plan.json", plan)
        library.save(path / "evidence.json", self.records)
        library.save(path / "work/article.json", sample())
        if publish:
            self.run_cli("publish", path)
        return path

    def run_cli(self, *args, ok=True):
        result = subprocess.run(
            [sys.executable, SCRIPTS / "session.py", *args], capture_output=True, text=True, check=False
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def test_partial_and_untrusted_input(self):
        self.plan["gaps"] = [{"source": "web", "reason": "unavailable"}]
        self.plan["question"] = '</div><script>alert("x")</script>'
        path = self.create(1)
        self.assertEqual(library.manifest(path)["state"], "partial")
        self.assertEqual(json.loads((path / "article.json").read_text()), sample())
        self.assertFalse((path / "work").exists())
        html = (path / "report.html").read_text()
        self.assertIn("Partial coverage", html)
        self.assertNotIn("<script>alert", html)
        self.assertNotIn(str(ROOT), html)
        self.assertEqual(validate.validate_session(path), [])
        self.assertTrue(
            validate.check_report(
                html.replace('id="limits"', 'id="answer"'), self.records, self.plan, path
            )
        )

    def test_sandbox_rejects_external_citations(self):
        self.assertIn("sandbox", validate.resolve_source("https://example.org", self.plan, "."))

    def test_conflicts_only(self):
        self.records[0]["status"] = "disputed"
        with self.assertRaises(ValueError):
            editorial.render(sample(), self.records, self.plan)
        data = dict(sample(), conflicts=[dict(sample()["answer"], confidence="Disputed")])
        self.records.append(dict(self.records[0], id="EV-002", status="supported"))
        data = json.loads(json.dumps(data).replace("EV-001", "EV-002"))
        data["conflicts"][0]["ids"] = ["EV-001", "EV-002"]
        html = editorial.render(data, self.records, self.plan)
        self.assertEqual(validate.check_report(html, self.records, self.plan, "."), [])

    def test_invalid_source_and_empty_evidence(self):
        for i, source in enumerate(
            [
                "javascript:alert(1)",
                "https://u:p@example.org",
                "../escape",
                "code/sample-service/config/example.yaml#L9-L1",
                None,
            ]
        ):
            if source:
                self.records[0]["source"] = source
            else:
                self.records = []
            path = self.create(i, publish=False)
            self.run_cli("publish", path, ok=False)
            self.assertFalse((path / "report.html").exists())
            self.run_cli("stop", path, "failed")
        self.assertFalse((library.root() / "index.html").exists())

    def test_published_article_survives_scratch_cleanup(self):
        path = self.create(1)
        self.assertTrue((path / "report.html").is_file())
        self.assertEqual(json.loads((path / "article.json").read_text()), sample())
        self.assertFalse((path / "work").exists())

    def test_article_write_failure_keeps_draft_for_retry(self):
        path = self.create(1, publish=False)
        with patch.object(library, "save", side_effect=OSError), self.assertRaises(OSError):
            library.publish(path, "example", sample(), False)
        self.assertIsNotNone(library.manifest(path, running=True))
        self.assertFalse((path / "report.html").exists())
        self.assertTrue((path / "work/article.json").exists())
        self.run_cli("publish", path)
        self.assertIn(path, library.entries())

    def test_invalid_baseline_state_is_never_pruned(self):
        path = self.create(1)
        library.save(path / "session.json", dict(library.manifest(path), baseline="false"))
        self.assertIsNone(library.manifest(path))
        with self.assertRaises(ValueError):
            library.set_baseline(path, False)
        with patch.object(library, "LIMIT", 1), patch("builtins.print"):
            library.publish(self.create(2, publish=False), "example", sample(), False)
        self.assertTrue(path.exists())

    def test_baseline_retention_and_release(self):
        baseline = self.create(1)
        library.set_baseline(baseline, True)
        for i in range(2, 33):
            self.create(i)
        self.assertEqual(len(library.entries()), 31)
        self.assertIn(baseline.name, (library.root() / "index.html").read_text())
        self.assertFalse(library.manifest(baseline)["pinned"])
        self.assertTrue((baseline / "article.json").exists())
        library.set_baseline(baseline, False)
        self.assertTrue(baseline.exists())
        self.create(33)
        self.assertFalse(baseline.exists())

    def test_pin_and_baseline_are_independent(self):
        path = self.create(1)
        self.run_cli("pin", path.name)
        library.set_baseline(path, True)
        self.run_cli("unpin", path.name)
        self.assertTrue(library.manifest(path)["baseline"])
        self.run_cli("pin", path.name)
        library.set_baseline(path, False)
        self.assertTrue(library.manifest(path)["pinned"])
        with patch.object(library, "LIMIT", 1), patch("builtins.print"):
            library.publish(self.create(2, publish=False), "example", sample(), False)
        self.assertIn(path, library.entries())

    def test_legacy_report_without_article_or_baseline(self):
        path = self.create(1)
        (path / "article.json").unlink()
        data = library.manifest(path)
        data.pop("baseline", None)
        library.save(path / "session.json", data)
        self.assertIn(path, library.entries())
        self.run_cli("pin", path.name)
        self.assertTrue(library.manifest(path)["pinned"])
        self.run_cli("unpin", path.name)
        self.assertFalse(library.manifest(path)["pinned"])

    def test_pin_retention_and_isolation(self):
        first = self.create(1)
        self.run_cli("pin", first.name)
        self.run_cli("pin", first.name)
        other = self.create(2, "personal", False)
        library.save(other / "evidence.json", [dict(self.records[0], source="https://example.org/doc?a=1&b=2")])
        self.run_cli("publish", other)
        oldest = self.create(3)
        bad = self.create(4, publish=False)
        (bad / "session.json").write_text("null")
        link = first.parent / "20261215-100000-test-aaaabbbbcccc"
        link.symlink_to(other)
        for i in range(5, 35):
            self.create(i)
        self.assertFalse(oldest.exists())
        self.assertTrue(all(p.exists() for p in (first, other, bad, link)))
        self.assertEqual(len(library.entries()), 32)
        self.run_cli("unpin", first.name)
        self.assertTrue(first.exists())
        self.run_cli("pin", "../" + first.name, ok=False)
        self.create(35)
        self.assertFalse(first.exists())
        self.assertTrue(other.exists())

    def test_index_failure_preserves_previous(self):
        previous = self.create(1)
        path = self.create(2, publish=False)
        with (
            patch.object(library, "LIMIT", 1),
            patch.object(editorial, "archive", side_effect=OSError),
            patch("builtins.print"),
        ):
            library.publish(path, "example", sample(), False)
        self.assertTrue(previous.exists())
        self.assertTrue((path / "report.html").exists())

    def test_concurrent_publication(self):
        paths = [self.create(i, publish=False) for i in range(4)]
        processes = [
            subprocess.Popen(
                [sys.executable, SCRIPTS / "session.py", "publish", p], stdout=subprocess.DEVNULL
            )
            for p in paths
        ]
        self.assertEqual([p.wait() for p in processes], [0] * 4)
        index = (library.root() / "index.html").read_text()
        for p in paths:
            self.assertIn(p.name, index)


class Usage(unittest.TestCase):
    def test_thresholds_reset_and_missing_baseline(self):
        state = {}

        def read(value, reset=100):
            return progress.usage(state, {"10080": [value, reset]}, 10)[0]

        self.assertIn("80% threshold", read(80))
        self.assertNotIn("warning", read(81))
        self.assertIn("+15 percentage points", read(95))
        self.assertNotIn("warning", read(95))
        self.assertNotIn("points", read(5, 200))
        self.assertIn("95% threshold", read(96, 200))
        self.assertEqual(progress.usage(state, {"300": [20, 1]}, 10), [])
        self.assertNotIn("points", progress.usage(state, {"300": [50, 100]}, 10)[0])

    def test_claude_status_cache(self):
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, LUMOS_HOME=home, LUMOS_USAGE="claude"),
        ):
            event = {
                "session_id": "private",
                "rate_limits": {
                    "seven_day": {"used_percentage": 20, "resets_at": 2000000000},
                    "five_hour": {"used_percentage": 46, "resets_at": 2000000000},
                },
            }
            subprocess.run(
                [sys.executable, SCRIPTS / "progress.py", "claude"],
                input=json.dumps(event),
                text=True,
                check=True,
            )
            self.assertNotIn("private", (library.root() / ".usage.json").read_text())
            self.assertEqual(progress.observe({"environment": "personal"})["10080"][0], 20)
            with patch.object(progress.time, "time", return_value=2000000001):
                self.assertEqual(progress.observe({"environment": "personal"}), {})

    def test_sandbox_never_probes_usage(self):
        with patch.dict(os.environ, LUMOS_USAGE="codex"), patch("subprocess.check_output") as probe:
            self.assertEqual(progress.observe({"environment": "sandbox"}), {})
            probe.assert_not_called()
