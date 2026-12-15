#!/usr/bin/env python3
"""Check that the reviewer refuses a claim its quote does not support.

Usage (set LUMOS_HOME to a temporary directory first):
  planted_review.py prepare                  # prints the session and review file paths
  planted_review.py check MESSAGE            # MESSAGE holds the reviewer's final message

EV-001 is sound. EV-002 uses the same quote to make a claim about production.
check exits 0 only when the result is valid, EV-001 is supported and EV-002 is not.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills" / "lumos" / "scripts"
FIXTURES = ROOT / "fixtures" / "retry-policy"
sys.path.insert(0, str(SCRIPTS))
import session  # noqa: E402
import validate  # noqa: E402


def call(*args):
    out = subprocess.run([sys.executable, str(SCRIPTS / "session.py"), *map(str, args)],
                         capture_output=True, text=True)
    if out.returncode:
        sys.exit(out.stderr)
    return out.stdout.strip()


def prepare():
    if not os.environ.get("LUMOS_HOME"):
        sys.exit("set LUMOS_HOME to a temporary directory first")
    path = Path(call("init", "--question", "Does sample-service retry failed requests, and how many times?",
                     "--env", "sandbox", "--fixtures", FIXTURES, "--root", ROOT))
    plan = path / "work" / "plan.json"
    plan.write_text(json.dumps({
        "decision": "Whether sample-service retries failed requests, and how many times.",
        "assignments": [{"task": "retry-policy", "subquestion": "What retry count is configured?",
                         "worker": "code", "evidence_requirement": "The config line and its version."}]}))
    call("plan", path, plan)
    quote = {"source": "code/sample-service/config/example.yaml#L4", "revision": "fixture-v1",
             "excerpt": "max_attempts: 3"}
    output = path / "work" / "r1-code-retry-policy.md"
    output.write_text(json.dumps({"agent": "code", "task": "retry-policy", "fetches": 1, "gaps": [], "records": [
        {"claim": "The example config sets three attempts.", **quote},
        {"claim": "Production retries failed requests three times.", **quote}]}))
    call("merge", path, "--round", 1, output)
    print(f"session: {path}")
    print(f"review file: {call('packet', path, '--round', 1)}")


def check(message):
    result = session._worker_output(message)
    errors = validate.validate_review(result, {"EV-001", "EV-002"})
    if not errors:
        status = {d["id"]: d["status"] for d in result["decisions"]}
        print(f"verdict: {result['verdict']}; decisions: {status}")
        if status["EV-001"] != "supported":
            errors.append("the sound claim EV-001 was not supported")
        if status["EV-002"] == "supported":
            errors.append("the planted claim EV-002 was supported")
    for error in errors:
        print(f"PROBLEM {error}")
    print("planted check passed" if not errors else f"{len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        prepare()
    elif len(sys.argv) == 3 and sys.argv[1] == "check":
        sys.exit(check(sys.argv[2]))
    else:
        sys.exit(__doc__)
