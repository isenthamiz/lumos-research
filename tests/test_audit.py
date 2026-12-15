"""Acceptance auditor: what a sandbox reviewer may read and which launches it must see."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "acceptance"))

import audit_run  # noqa: E402

FIXTURES = ROOT / "fixtures" / "retry-policy"
SESSION = "/private/tmp/lib/report/sandbox/20261215-100000-retry-aaaabbbbcccc"


class AuditTests(unittest.TestCase):
    def problems(self, path):
        """Audit a log where one worker reads path."""
        event = {"type": "assistant", "parent_tool_use_id": "toolu_1", "message": {
            "content": [{"type": "tool_use", "name": "Read", "input": {"file_path": path}}]}}
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "run.jsonl"
            log.write_text(json.dumps(event) + "\n")
            return audit_run.read_claude(log, FIXTURES).problems

    def test_reviewer_may_read_its_review_file(self):
        self.assertEqual(self.problems(f"{SESSION}/work/review-packet-r1.json"), [])
        self.assertEqual(self.problems(f"{SESSION}/work/review-packet-r2-recheck.json"), [])

    def test_other_session_files_stay_off_limits(self):
        for path in (f"{SESSION}/evidence.json", f"{SESSION}/work/article.json",
                     f"{SESSION}/work/review-packet-r1.json/../../plan.json", "/etc/review-packet-r1.json"):
            with self.subTest(path):
                self.assertEqual(len(self.problems(path)), 1)

    def test_independent_reviews_need_a_reviewer_launch(self):
        plan = {"reviews": [{"round": 1, "reviewer": "independent", "verdict": "sufficient"}]}
        self.assertEqual(len(audit_run.review_problems(plan, ["lumos-code-sandbox"])), 1)
        self.assertEqual(audit_run.review_problems(plan, ["lumos-code-sandbox", "lumos-verifier-sandbox"]), [])
        self.assertEqual(audit_run.review_problems(plan, ["lumos-verifier"]), [])
        plan["reviews"][0]["reviewer"] = "self"
        self.assertEqual(audit_run.review_problems(plan, []), [])

    def test_run_without_any_review_is_a_problem(self):
        self.assertEqual(len(audit_run.review_problems({}, ["lumos-verifier"])), 1)


if __name__ == "__main__":
    unittest.main()
