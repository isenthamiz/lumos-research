#!/usr/bin/env python3
"""Audit a sandbox acceptance run from a Claude Code stream-json log.

Usage: audit_run.py LOG.jsonl [--session DIR] [--fixtures DIR]

Lists every tool call (orchestrator and subagents), flags calls that can reach the
network or read outside the fixtures and session, names the subagents launched, and
runs validate.py on the session. Exit 1 when a network-capable call or validation
error is found.
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills" / "research-gandalf" / "scripts"))
import validate  # noqa: E402

NETWORK_TOOLS = {"WebSearch", "WebFetch"}
NETWORK_COMMAND = re.compile(r"\b(curl|wget|gh|git\s+(fetch|pull|clone|ls-remote)|ssh|nc|pip|npm|urllib|requests|http)\b")
QUOTED_RE = re.compile(r"\"[^\"]*\"|'[^']*'")
SESSION_RE = re.compile(r"([^\s=]*\.research/\d{8}-\d{6}-[a-z0-9-]+)")


def tool_calls(log_path):
    """Yield (caller, name, input) for every tool_use block in the log."""
    with open(log_path, encoding="utf-8") as handle:
        for line in handle:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") != "assistant":
                continue
            caller = "subagent" if event.get("parent_tool_use_id") else "orchestrator"
            for block in event.get("message", {}).get("content", []):
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    yield caller, block.get("name"), block.get("input", {})


def paths_in(tool_input):
    for key in ("file_path", "path"):
        if isinstance(tool_input.get(key), str):
            yield tool_input[key]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Audit a sandbox acceptance run.")
    parser.add_argument("log")
    parser.add_argument("--session", help="session directory; found in the log when omitted")
    parser.add_argument("--fixtures", default=str(ROOT / "fixtures" / "retry-policy"))
    args = parser.parse_args(argv)

    fixtures = Path(args.fixtures).resolve()
    calls = list(tool_calls(args.log))
    problems = []
    agents = []
    session = Path(args.session) if args.session else None
    for caller, name, tool_input in calls:
        if name in NETWORK_TOOLS:
            problems.append(f"network tool {name} by {caller}")
        if name == "Bash":
            command = tool_input.get("command", "")
            if NETWORK_COMMAND.search(QUOTED_RE.sub('""', command)):
                problems.append(f"network-capable command by {caller}: {command[:120]}")
            if session is None and (m := SESSION_RE.search(command)):
                session = Path(m.group(1))
        if name in ("Agent", "Task"):
            agent = tool_input.get("subagent_type", "?")
            agents.append(agent)
            if not agent.endswith("-sandbox"):
                problems.append(f"sandbox run dispatched non-sandbox worker {agent}")
        if caller == "subagent" and name in ("Read", "Grep", "Glob"):
            for raw in paths_in(tool_input):
                path = Path(raw).resolve()
                if not path.is_relative_to(fixtures):
                    problems.append(f"subagent {name} outside fixtures: {raw}")

    print("tool calls:")
    for (caller, name), count in sorted(Counter((c, n) for c, n, _ in calls).items()):
        print(f"  {caller:12} {name:10} {count}")
    print(f"subagents launched: {', '.join(agents) or 'none'}")

    if session is None:
        problems.append("no session directory found")
    else:
        if not session.is_absolute():
            session = (ROOT / session).resolve()
        print(f"session: {session}")
        plan = json.loads((session / "plan.json").read_text())
        print(f"execution: {plan.get('execution')}; rounds: {len(plan.get('rounds', []))} of {plan['budget']['rounds']}")
        print(f"gaps: {len(plan.get('gaps', []))}")
        records = json.loads((session / "evidence.json").read_text())
        print("evidence: " + ", ".join(f"{s} {sum(r['status'] == s for r in records)}" for s in validate.STATUSES))
        problems += [f"validate: {e}" for e in validate.validate_session(session)]

    for problem in problems:
        print(f"PROBLEM {problem}")
    print("audit passed" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
