"""Tests for the v0.1 skeleton: validator, session script, wrapper generator and installer.

Run from the repository root: python3 -m unittest discover tests
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "lumos" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "scripts"))

import build_wrappers  # noqa: E402
import install  # noqa: E402
import validate  # noqa: E402

FIXTURES = ROOT / "fixtures" / "retry-policy"

# The sample record from PROJECT_CONTEXT.md.
SAMPLE = {
    "id": "EV-001",
    "task": "retry-policy",
    "agent": "code",
    "claim": "The example config sets three attempts.",
    "source": "fixtures/example.yaml#L4",
    "revision": "fixture-v1",
    "excerpt": "max_attempts: 3",
    "status": "supported",
    "review": "The deployed value remains unknown.",
}


def run(script, *args, cwd=ROOT):
    return subprocess.run([sys.executable, str(script), *args], cwd=cwd, capture_output=True, text=True)


class ValidatorRecordTests(unittest.TestCase):
    def test_accepts_project_context_sample(self):
        self.assertEqual(validate.validate_record(SAMPLE), [])

    def test_rejects_malformed_records(self):
        cases = {
            "missing excerpt": {k: v for k, v in SAMPLE.items() if k != "excerpt"},
            "bad id": {**SAMPLE, "id": "E1"},
            "unknown agent": {**SAMPLE, "agent": "planner"},
            "unknown status": {**SAMPLE, "status": "maybe"},
            "empty claim": {**SAMPLE, "claim": "  "},
            "decision without review": {**SAMPLE, "review": ""},
            "unknown field": {**SAMPLE, "confidence": "high"},
            "task not kebab": {**SAMPLE, "task": "Retry Policy"},
        }
        for label, record in cases.items():
            with self.subTest(label):
                self.assertNotEqual(validate.validate_record(record), [])

    def test_pending_record_may_have_empty_review(self):
        self.assertEqual(validate.validate_record({**SAMPLE, "status": "pending", "review": ""}), [])

    def test_rejects_duplicate_ids(self):
        errors = validate.validate_evidence([SAMPLE, dict(SAMPLE)])
        self.assertIn("EV-001: duplicate id", errors)


class SessionFlowTests(unittest.TestCase):
    """Drive a sandbox session through init, plan, merge, review and validation."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home = Path(self.tmp.name).resolve()
        env = patch.dict(os.environ, HOME=str(home), LUMOS_HOME=str(home / ".lumos"), LUMOS_USAGE="")
        env.start()
        self.addCleanup(env.stop)
        self.repo = home / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        out = run(SCRIPTS / "session.py", "init", "--question", "Does sample-service retry?",
                  "--env", "sandbox", "--fixtures", str(FIXTURES), "--root", str(self.repo))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.session = Path(out.stdout.strip())

    def write(self, name, data):
        path = self.session / "work" / name
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def test_init_creates_private_session(self):
        self.assertTrue(self.session.is_relative_to(Path.home() / ".lumos/report/sandbox"))
        self.assertFalse((self.repo / ".research").exists())
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(status.stdout, "")

    def test_full_flow_validates_and_catches_bad_citations(self):
        plan = self.write("plan.json", {
            "decision": "Whether sample-service retries.",
            "sources": {"code": "available"},
            "assignments": [{"task": "retry-policy", "subquestion": "What does the config set?",
                             "worker": "code", "evidence_requirement": "The config line."}],
            "execution": "parallel",
        })
        self.assertEqual(run(SCRIPTS / "session.py", "plan", str(self.session), str(plan)).returncode, 0)

        worker = {
            "agent": "code", "task": "retry-policy", "fetches": 2,
            "records": [{"claim": "The example config sets three attempts.",
                         "source": "code/sample-service/config/example.yaml#L4",
                         "revision": "fixture-v1", "excerpt": "max_attempts: 3"}],
            "gaps": [{"source": "deployed configuration", "reason": "withheld"}],
        }
        message = self.write("r1-code-retry-policy.md", "Done.\n\n```json\n" + json.dumps(worker) + "\n```\n")
        out = run(SCRIPTS / "session.py", "merge", str(self.session), "--round", "1", str(message))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("EV-001", out.stdout)

        decisions = self.write("review.json", [{"id": "EV-001", "status": "supported", "review": "Excerpt matches."}])
        self.assertEqual(run(SCRIPTS / "session.py", "review", str(self.session), str(decisions)).returncode, 0)

        claim = {"confidence":"Verified", "ids":["EV-001"], "text":"Three attempts"}
        self.write("article.json", {"title":"Retries", "answer":claim, "findings":[claim],
                                    "limits":"Deployment unknown."})
        result = run(SCRIPTS / "session.py", "publish", str(self.session))
        self.assertEqual(result.returncode, 0, result.stderr)
        report = (self.session / "report.html").read_text()
        self.assertEqual(validate.validate_session(self.session), [])
        (self.session / "report.html").write_text(report.replace("EV-001", "EV-099"))
        self.assertIn("report: EV-099 does not resolve to an evidence record", validate.validate_session(self.session))

        records = json.loads((self.session / "evidence.json").read_text())
        records[0]["source"] = "code/sample-service/config/example.yaml#L400"
        (self.session / "evidence.json").write_text(json.dumps(records))
        (self.session / "report.html").write_text(report)
        self.assertTrue(any("past the end" in e for e in validate.validate_session(self.session)))

    def test_plan_updates_merge_sources_and_gaps(self):
        first = self.write("p1.json", {"sources": {"code": "available", "documentation": "available"}})
        second = self.write("p2.json", {"sources": {"documentation": "unavailable: refused"},
                                        "gaps": [{"source": "documentation", "reason": "refused"}]})
        for path in (first, second):
            self.assertEqual(run(SCRIPTS / "session.py", "plan", str(self.session), str(path)).returncode, 0)
        plan = json.loads((self.session / "plan.json").read_text())
        self.assertEqual(plan["sources"], {"code": "available", "documentation": "unavailable: refused"})
        self.assertEqual(len(plan["gaps"]), 1)

    def test_merge_refuses_rounds_beyond_budget(self):
        message = self.write("r4.json", {"agent": "code", "task": "x", "records": [], "gaps": []})
        out = run(SCRIPTS / "session.py", "merge", str(self.session), "--round", "4", str(message))
        self.assertNotEqual(out.returncode, 0)

    def test_draft_session_without_report_is_valid(self):
        self.assertEqual(validate.validate_session(self.session, draft=True), [])
        self.assertIn("report.html is missing", validate.validate_session(self.session))


class WrapperTests(unittest.TestCase):
    def test_generated_files_are_up_to_date(self):
        out = run(ROOT / "scripts" / "build_wrappers.py", "--check")
        self.assertEqual(out.returncode, 0, out.stdout)

    def test_every_worker_has_both_hosts_and_a_sandbox_variant(self):
        outputs = build_wrappers.build()
        for worker in validate.WORKERS:
            for suffix in ("", "-sandbox"):
                name = f"lumos-{worker}{suffix}"
                claude = outputs[build_wrappers.CLAUDE_OUT / f"{name}.md"]
                codex = tomllib.loads(outputs[build_wrappers.CODEX_OUT / f"{name}.toml"])
                self.assertIn(f"name: {name}\n", claude)
                self.assertEqual(codex["name"], name)
                self.assertIn("## Worker contract", codex["developer_instructions"])
        sandbox = outputs[build_wrappers.CLAUDE_OUT / "lumos-web-sandbox.md"]
        self.assertIn("tools: Read, Grep, Glob\n", sandbox)

    def test_every_role_is_copied_into_the_skill(self):
        names = {p.stem for p in build_wrappers.build() if p.parent == build_wrappers.ROLES_OUT}
        self.assertEqual(names, set(build_wrappers.ROLES))


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)

    def call(self, *args):
        with contextlib.redirect_stdout(io.StringIO()):
            return install.main(["--home", str(self.home), *args])

    def test_install_and_uninstall_both_hosts(self):
        self.assertEqual(self.call(), 0)
        skill = self.home / ".claude/skills/lumos"
        self.assertEqual(skill.resolve(), install.SKILL)
        self.assertTrue((self.home / ".agents/skills/lumos/SKILL.md").exists())
        codex_agent = self.home / ".codex/agents/lumos-code.toml"
        self.assertTrue(codex_agent.is_file() and not codex_agent.is_symlink())  # Codex cannot spawn symlinked agents
        self.assertTrue((self.home / ".claude/agents/lumos-code.md").is_symlink())
        self.assertEqual(self.call(), 0)  # idempotent
        self.assertEqual(self.call("--uninstall"), 0)
        self.assertFalse(skill.exists() or skill.is_symlink())
        self.assertEqual(list((self.home / ".claude/agents").iterdir()), [])

    def test_refreshes_stale_codex_copies(self):
        self.assertEqual(self.call("--host", "codex"), 0)
        copy = self.home / ".codex/agents/lumos-web.toml"
        copy.write_text(copy.read_text().splitlines()[0] + "\nname = \"old\"\n")
        self.assertEqual(self.call("--host", "codex"), 0)
        self.assertEqual(copy.read_bytes(), (install.AGENT_SOURCE["codex"] / "lumos-web.toml").read_bytes())

    def test_refuses_foreign_codex_agent(self):
        foreign = self.home / ".codex/agents/lumos-web.toml"
        foreign.parent.mkdir(parents=True)
        foreign.write_text('name = "lumos-web"\n')
        self.assertEqual(self.call("--host", "codex"), 1)
        self.assertEqual(foreign.read_text(), 'name = "lumos-web"\n')

    def test_refuses_to_replace_foreign_files(self):
        foreign = self.home / ".claude/skills/lumos"
        foreign.mkdir(parents=True)
        self.assertEqual(self.call("--host", "claude"), 1)
        self.assertTrue(foreign.is_dir() and not foreign.is_symlink())
        self.assertFalse((self.home / ".claude/agents").exists())


if __name__ == "__main__":
    unittest.main()
