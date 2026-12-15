"""Independent review: result rules, the review file and saved reviews."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "lumos" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import validate  # noqa: E402

GAP = {
    "task": "retry-policy",
    "missing": "Deployed value",
    "why": "The example may not match production",
    "worker": "code",
    "follow_up": "Find the deployed configuration",
}
DECISION = {"id": "EV-001", "status": "supported", "review": "The line sets three attempts."}
RESULT = {"verdict": "needs_follow_up", "gaps": [GAP], "decisions": [DECISION]}
ENTRY = {
    "round": 1,
    "reviewer": "independent",
    "verdict": "needs_follow_up",
    "gaps": [GAP],
    "counts": {"supported": 1, "disputed": 0, "rejected": 0},
    "rechecked": [],
}
PLAN = {
    "question": "Does it retry?",
    "environment": "personal",
    "budget": {"workers": 4, "rounds": 3, "fetches": 40},
    "rounds": [{"round": 1, "workers": ["code:retry-policy"], "fetches": 1}],
}


class ReviewRuleTests(unittest.TestCase):
    def test_accepts_valid_review(self):
        self.assertEqual(validate.validate_review(RESULT, {"EV-001"}), [])
        done = {"verdict": "sufficient", "gaps": [], "decisions": [DECISION]}
        self.assertEqual(validate.validate_review(done, {"EV-001"}), [])

    def test_rejects_invalid_reviews(self):
        cases = {
            "undecided record": {**RESULT, "decisions": []},
            "unknown record": {**RESULT, "decisions": [DECISION, {**DECISION, "id": "EV-009"}]},
            "two decisions": {**RESULT, "decisions": [DECISION, {**DECISION, "status": "rejected"}]},
            "pending status": {**RESULT, "decisions": [{**DECISION, "status": "pending"}]},
            "empty reason": {**RESULT, "decisions": [{**DECISION, "review": " "}]},
            "unknown verdict": {**RESULT, "verdict": "maybe"},
            "follow-up without gap": {**RESULT, "gaps": []},
            "sufficient with gap": {**RESULT, "verdict": "sufficient"},
            "gap without why": {**RESULT, "gaps": [{k: v for k, v in GAP.items() if k != "why"}]},
            "gap for non-worker": {**RESULT, "gaps": [{**GAP, "worker": "verifier"}]},
            "unhashable values": {**RESULT, "decisions": [{"id": ["EV-001"], "status": {}, "review": "x"}]},
            "missing lists": {"verdict": "sufficient"},
            "a list": [DECISION],
        }
        for label, result in cases.items():
            with self.subTest(label):
                self.assertNotEqual(validate.validate_review(result, {"EV-001"}), [])

    def test_plan_without_reviews_is_valid(self):
        self.assertEqual(validate.validate_plan(PLAN), [])

    def test_plan_checks_saved_reviews(self):
        self.assertEqual(validate.validate_plan({**PLAN, "reviews": [ENTRY]}), [])
        for label, bad in {
            "reviewer": {**ENTRY, "reviewer": "orchestrator"},
            "verdict": {**ENTRY, "verdict": "maybe"},
            "missing counts": {k: v for k, v in ENTRY.items() if k != "counts"},
            "extra key": {**ENTRY, "score": 9},
        }.items():
            with self.subTest(label):
                self.assertNotEqual(validate.validate_plan({**PLAN, "reviews": [bad]}), [])

    def test_publication_rules(self):
        open_plan = {**PLAN, "reviews": [ENTRY]}
        article = {"partial": False, "limits": "None."}
        self.assertNotEqual(validate.publication_errors(open_plan, article), [])
        self.assertEqual(validate.publication_errors(open_plan, {**article, "partial": True}), [])

        self_plan = {**PLAN, "reviews": [{**ENTRY, "reviewer": "self", "verdict": "sufficient", "gaps": []}]}
        self.assertNotEqual(validate.publication_errors(self_plan, article), [])
        disclosed = {**article, "limits": "The evidence was Not independently reviewed."}
        self.assertEqual(validate.publication_errors(self_plan, disclosed), [])

        self.assertEqual(validate.publication_errors(PLAN, article), [])


if __name__ == "__main__":
    unittest.main()
