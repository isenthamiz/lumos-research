"""Independent review: result rules, the review file and saved reviews."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "lumos" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "tests"))

import validate  # noqa: E402
from support import FIXTURES, SandboxSession, run  # noqa: E402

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


class ReviewFlowTests(SandboxSession):
    def setUp(self):
        super().setUp()
        plan = self.write("plan.json", {
            "decision": "Whether sample-service retries.",
            "assignments": [{"task": "retry-policy", "subquestion": "What does the config set?",
                             "worker": "code", "evidence_requirement": "The config line."}],
        })
        self.call("plan", plan)
        self.merge(1)

    def call(self, command, *args, ok=True):
        out = run(SCRIPTS / "session.py", command, str(self.session), *map(str, args))
        self.assertEqual(out.returncode == 0, ok, out.stderr or out.stdout)
        return out.stdout if ok else out.stderr

    def merge(self, number, records=1, ok=True):
        record = {"claim": "The example config sets three attempts.",
                  "source": "code/sample-service/config/example.yaml#L4",
                  "revision": "fixture-v1", "excerpt": "max_attempts: 3"}
        message = self.write(f"r{number}-code.md", {"agent": "code", "task": "retry-policy", "fetches": 1,
                                                    "records": [record] * records, "gaps": []})
        return self.call("merge", "--round", number, message, ok=ok)

    def review(self, result, *args, number=1, ok=True):
        message = self.write("verifier.md", "Reviewed.\n\n```json\n" + json.dumps(result) + "\n```\n")
        return self.call("review", message, "--round", number, *args, ok=ok)

    def packet(self, *args, number=1):
        return json.loads(Path(self.call("packet", "--round", number, *args).strip()).read_text())

    def load(self, name):
        return json.loads((self.session / name).read_text())

    def test_packet_has_evidence_but_no_opinion(self):
        path = Path(self.call("packet", "--round", 1).strip())
        self.assertEqual(path, self.session / "work" / "review-packet-r1.json")
        packet = json.loads(path.read_text())
        self.assertEqual(set(packet), {"question", "decision", "environment", "fixtures", "repository", "round",
                                       "subquestions", "records", "reviewed", "open_gaps", "earlier_gaps",
                                       "sources", "worker_gaps", "evidence_rules"})
        self.assertEqual(packet["fixtures"], str(FIXTURES))
        self.assertEqual(packet["subquestions"], [{"task": "retry-policy", "subquestion": "What does the config set?",
                                                   "evidence_requirement": "The config line."}])
        self.assertEqual([r["id"] for r in packet["records"]], ["EV-001"])
        self.assertEqual(packet["records"][0]["excerpt"], "max_attempts: 3")
        self.assertFalse({"status", "review"} & set(packet["records"][0]))
        self.assertEqual((packet["reviewed"], packet["open_gaps"]), ([], []))

    def test_review_updates_evidence_and_plan(self):
        self.review(RESULT)
        self.assertEqual(self.load("evidence.json")[0]["status"], "supported")
        self.assertEqual(self.load("plan.json")["reviews"], [ENTRY])

    def test_second_round_sees_earlier_decisions(self):
        self.review(RESULT)
        self.merge(2)
        packet = self.packet(number=2)
        self.assertEqual([r["id"] for r in packet["records"]], ["EV-002"])
        self.assertEqual(packet["open_gaps"], [GAP])
        self.assertEqual(packet["reviewed"], [{
            "id": "EV-001", "task": "retry-policy", "claim": "The example config sets three attempts.",
            "source": "code/sample-service/config/example.yaml#L4", "status": "supported",
            "review": "The line sets three attempts."}])

    def test_refused_review_changes_nothing(self):
        before = [(self.session / n).read_bytes() for n in ("evidence.json", "plan.json")]
        self.review({**RESULT, "verdict": "sufficient"}, ok=False)
        self.review({**RESULT, "decisions": []}, ok=False)
        self.assertEqual([(self.session / n).read_bytes() for n in ("evidence.json", "plan.json")], before)

    def test_round_has_one_review(self):
        self.review(RESULT)
        self.review({"verdict": "sufficient", "gaps": [], "decisions": []}, ok=False)
        self.assertEqual(self.load("plan.json")["reviews"], [ENTRY])

    def test_merge_after_review_is_refused(self):
        self.review(RESULT)
        self.assertIn("already reviewed", self.merge(1, ok=False))
        self.assertEqual(len(self.load("evidence.json")), 1)

    def test_next_round_needs_a_follow_up_verdict(self):
        self.merge(2, ok=False)
        self.review({**RESULT, "verdict": "sufficient", "gaps": []})
        self.merge(2, ok=False)
        self.assertEqual(len(self.load("evidence.json")), 1)

    def test_empty_round_can_be_reviewed(self):
        self.review(RESULT)
        self.merge(2, records=0)
        self.assertEqual(self.packet(number=2)["records"], [])
        self.review({**RESULT, "decisions": []}, number=2)
        self.assertEqual(self.load("plan.json")["reviews"][1]["counts"], {"supported": 0, "disputed": 0, "rejected": 0})

    def test_recheck_is_allowed_once(self):
        self.review({**RESULT, "verdict": "sufficient", "gaps": []})
        packet = self.packet("--recheck", "EV-001=line 4, under retry")
        self.assertEqual([r["id"] for r in packet["records"]], ["EV-001"])
        self.assertEqual(packet["records"][0]["location"], "line 4, under retry")
        self.assertEqual(packet["records"][0]["status"], "supported")
        changed = {"id": "EV-001", "status": "disputed", "review": "Only an example."}
        self.review({**RESULT, "decisions": [changed]}, "--recheck")
        self.assertEqual(self.load("evidence.json")[0]["status"], "disputed")
        self.assertEqual(self.load("plan.json")["reviews"], [{
            **ENTRY, "counts": {"supported": 0, "disputed": 1, "rejected": 0}, "rechecked": ["EV-001"]}])
        self.call("packet", "--round", 1, "--recheck", "EV-001=again", ok=False)
        self.review({**RESULT, "decisions": [{**changed, "status": "supported"}]}, "--recheck", ok=False)
        self.assertEqual(self.load("evidence.json")[0]["status"], "disputed")

    def test_recheck_shows_the_gaps_it_could_replace(self):
        self.review(RESULT)
        self.assertEqual(self.packet("--recheck", "EV-001=line 4")["open_gaps"], [GAP])

    def test_new_evidence_can_change_an_earlier_decision(self):
        self.review(RESULT)
        self.merge(2)
        self.review({"verdict": "sufficient", "gaps": [], "decisions": [
            {"id": "EV-002", "status": "supported", "review": "Deployed value found."},
            {"id": "EV-001", "status": "disputed", "review": "EV-002 contradicts it."}]}, number=2)
        self.assertEqual([r["status"] for r in self.load("evidence.json")], ["disputed", "supported"])
        self.assertEqual([r["counts"] for r in self.load("plan.json")["reviews"]], [
            {"supported": 0, "disputed": 1, "rejected": 0}, {"supported": 1, "disputed": 0, "rejected": 0}])

    def test_packet_shows_what_is_unavailable_or_already_tried(self):
        searched = {"source": "release notes", "reason": "searched, absent"}
        self.call("plan", self.write("sources.json", {"sources": {"web": "unavailable: refused"}, "gaps": [searched]}))
        self.review(RESULT)
        self.merge(2, records=0)
        second = {**GAP, "missing": "Default value"}
        self.review({"verdict": "needs_follow_up", "gaps": [second], "decisions": []}, number=2)
        self.merge(3, records=0)
        packet = self.packet(number=3)
        self.assertEqual(packet["sources"], {"web": "unavailable: refused"})
        self.assertEqual(packet["worker_gaps"], [searched])
        self.assertEqual((packet["open_gaps"], packet["earlier_gaps"]), ([second], [GAP]))

    def test_review_prints_the_whole_follow_up(self):
        out = self.review(RESULT)
        for text in ("retry-policy", "code", "Deployed value", "Find the deployed configuration"):
            self.assertIn(text, out)

    def test_self_review_is_recorded(self):
        self.review(RESULT, "--reviewer", "self")
        self.assertEqual(self.load("plan.json")["reviews"][0]["reviewer"], "self")

    def test_publish_follows_review(self):
        self.review(RESULT)
        claim = {"confidence": "Verified", "ids": ["EV-001"], "text": "Three attempts"}
        article = {"title": "Retries", "answer": claim, "findings": [claim], "limits": "Deployment unknown."}
        self.write("article.json", {**article, "partial": False})
        self.call("publish", ok=False)
        self.assertFalse((self.session / "report.html").exists())
        self.write("article.json", {**article, "partial": True})
        self.call("publish")
        self.assertEqual(self.load("session.json")["state"], "partial")


if __name__ == "__main__":
    unittest.main()
