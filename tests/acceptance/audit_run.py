#!/usr/bin/env python3
"""Audit an acceptance run on Claude Code or Codex (sandbox by default, --live for personal mode).

Usage:
  audit_run.py claude LOG.jsonl                    # claude -p ... --output-format stream-json --verbose
  audit_run.py codex EXEC.jsonl [--sessions DIR]   # codex exec --json; reads the rollout tree
  common options: [--session DIR] [--fixtures DIR]

Lists tool calls by the orchestrator and its workers, fails on network-capable calls,
non-sandbox worker launches or a non-sandboxed Codex turn, and runs validate.py on the
session (found in the log when --session is omitted). Exit 1 on any problem.
"""

import argparse
import glob
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills" / "lumos" / "scripts"))
import validate  # noqa: E402

NETWORK_COMMAND = re.compile(
    r"(?<![\w\\])(curl|wget|gh|ssh|ncat|nc|npm|pip3?\s+install|git\s+(fetch|pull|clone|ls-remote))(?=\s)"
    r"|import\s+(urllib|requests|http)|\bfetch\(|https?://"
)
QUOTED_RE = re.compile(r"\"[^\"]*\"|'[^']*'")
CODEX_WEB_RE = re.compile(r"""\b(q|ref_id)\s*:\s*["'`]((?:https?://|[^"'`]*\s)[^"'`]*)["'`]""")
SESSION_RE = re.compile(r"(/[^\s'\";]+/report/(?:personal|sandbox)/\d{8}-\d{6}-[a-z0-9-]+)")

PACKET_RE = re.compile(r"/report/sandbox/\d{8}-\d{6}-[a-z0-9-]+/work/review-packet-r\d+(-recheck)?\.json$")


def readable(path, fixtures):
    """True for a fixture or the review file a sandbox reviewer is given."""
    target = Path(path).resolve()
    return target.is_relative_to(fixtures) or bool(PACKET_RE.search(str(target)))


def review_problems(plan, agents):
    """Return problems when saved reviews do not match the reviewers launched."""
    reviews = plan.get("reviews", [])
    if not reviews:
        return ["evidence was never reviewed"]
    launches = sum(a in ("lumos-verifier", "lumos-verifier-sandbox") for a in agents)
    independent = sum(r["reviewer"] == "independent" for r in reviews)
    if launches < independent:
        return [f"{independent} independent review(s) saved but {launches} reviewer(s) launched"]
    return []


class Run:
    def __init__(self, live=False):
        self.live = live
        self.queries = []    # (caller, public web query or URL) for leak review
        self.calls = []      # (caller, tool name, command or path text)
        self.agents = []     # worker types launched
        self.problems = []
        self.session_hint = None

    def command(self, caller, name, text):
        self.calls.append((caller, name, text))
        if self.live:
            if re.search(r"(?<![\w\\])gh\s+(search|api)", text):
                self.queries.append((caller, text[:160]))
            if "web__run" in text:  # Codex web tool inside its exec runner
                for match in CODEX_WEB_RE.finditer(text):
                    self.queries.append((caller, match.group(2)))
        elif NETWORK_COMMAND.search(QUOTED_RE.sub('""', text)):
            self.problems.append(f"network-capable command by {caller}: {text[:120]}")
        if self.session_hint is None and (m := SESSION_RE.search(text)):
            self.session_hint = m.group(1)

    def launch(self, agent):
        self.agents.append(agent)
        if self.live and agent.endswith("-sandbox"):
            self.problems.append(f"live run dispatched sandbox worker {agent}")
        if not self.live and not agent.endswith("-sandbox"):
            self.problems.append(f"sandbox run dispatched non-sandbox worker {agent}")


def read_claude(log_path, fixtures, live=False):
    run = Run(live)
    with open(log_path, encoding="utf-8") as handle:
        for line in handle:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") != "assistant":
                continue
            caller = "worker" if event.get("parent_tool_use_id") else "orchestrator"
            for block in event.get("message", {}).get("content", []):
                if not (isinstance(block, dict) and block.get("type") == "tool_use"):
                    continue
                name, tool_input = block.get("name"), block.get("input", {})
                if name in ("WebSearch", "WebFetch"):
                    if live:
                        run.queries.append((caller, tool_input.get("query") or tool_input.get("url", "")))
                    else:
                        run.problems.append(f"network tool {name} by {caller}")
                if name == "Bash":
                    run.command(caller, name, tool_input.get("command", ""))
                    continue
                if name in ("Agent", "Task"):
                    run.launch(tool_input.get("subagent_type", "?"))
                path = tool_input.get("file_path") or tool_input.get("path") or ""
                run.calls.append((caller, name, path))
                if not live and caller == "worker" and name in ("Read", "Grep", "Glob") and path:
                    if not readable(path, fixtures):
                        run.problems.append(f"worker {name} outside fixtures: {path}")
    return run


def _rollouts(sessions_dir):
    found = {}
    for path in glob.glob(str(Path(sessions_dir) / "**" / "rollout-*.jsonl"), recursive=True):
        with open(path, encoding="utf-8") as handle:
            try:
                meta = json.loads(handle.readline()).get("payload", {})
            except json.JSONDecodeError:
                continue
        found[meta.get("id")] = (path, meta)
    return found


def read_codex(exec_log, sessions_dir, live=False):
    run = Run(live)
    with open(exec_log, encoding="utf-8") as handle:
        thread = json.loads(handle.readline()).get("thread_id")
    rollouts = _rollouts(sessions_dir)
    if thread not in rollouts:
        run.problems.append(f"rollout for thread {thread} not found under {sessions_dir}")
        return run
    queue = [thread]
    while queue:
        tid = queue.pop(0)
        path, meta = rollouts[tid]
        caller = meta.get("agent_role") or "orchestrator"
        queue += [k for k, (_, m) in rollouts.items() if m.get("parent_thread_id") == tid]
        # A forked worker's file starts with the parent's history; its own work follows
        # its first thread_settings_applied event.
        own = caller == "orchestrator"
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                event = json.loads(line)
                payload = event.get("payload", {})
                kind, ptype = event.get("type"), payload.get("type")
                if kind == "event_msg" and ptype == "thread_settings_applied":
                    own = True
                if not own:
                    continue
                if kind == "turn_context" and not live:
                    policy = payload.get("sandbox_policy") or {}
                    if policy.get("type") == "danger-full-access" or policy.get("network_access"):
                        run.problems.append(f"{caller} turn ran with network access: {policy}")
                if kind != "response_item":
                    continue
                if ptype == "web_search_call":
                    if live:
                        action = payload.get("action") or {}
                        run.queries.append((caller, action.get("query") or action.get("url") or json.dumps(action)[:160]))
                    else:
                        run.problems.append(f"web search by {caller}")
                elif ptype == "function_call" and payload.get("name") == "spawn_agent":
                    args = json.loads(payload.get("arguments") or "{}")
                    run.launch(args.get("agent_type", "default"))
                    run.calls.append((caller, "spawn_agent", args.get("agent_type", "")))
                elif ptype in ("custom_tool_call", "function_call", "local_shell_call"):
                    text = payload.get("input") or payload.get("arguments") or json.dumps(payload.get("action", ""))
                    run.command(caller, payload.get("name") or ptype, str(text))
    return run


def main(argv=None):
    parser = argparse.ArgumentParser(description="Audit a sandbox acceptance run.")
    parser.add_argument("host", choices=("claude", "codex"))
    parser.add_argument("log")
    parser.add_argument("--session", help="session directory; found in the log when omitted")
    parser.add_argument("--fixtures", default=str(ROOT / "fixtures" / "retry-policy"))
    parser.add_argument("--live", action="store_true", help="personal-mode run: list web queries instead of failing on network use")
    parser.add_argument("--sessions", default=str(Path.home() / ".codex" / "sessions"), help="Codex rollout directory")
    args = parser.parse_args(argv)

    fixtures = Path(args.fixtures).resolve()
    if args.host == "claude":
        run = read_claude(args.log, fixtures, args.live)
    else:
        run = read_codex(args.log, args.sessions, args.live)

    print("tool calls:")
    for (caller, name), count in sorted(Counter((c, n) for c, n, _ in run.calls).items()):
        print(f"  {caller:30} {name:14} {count}")
    print(f"workers launched: {', '.join(run.agents) or 'none'}")
    if args.live:
        print(f"public queries ({len(run.queries)}), review for leaked repository code or identifiers:")
        for caller, query in run.queries:
            print(f"  {caller:30} {query}")

    session = Path(args.session) if args.session else (Path(run.session_hint) if run.session_hint else None)
    if session is None:
        run.problems.append("no session directory found")
    else:
        if not session.is_absolute():
            session = (ROOT / session).resolve()
        print(f"session: {session}")
        plan = json.loads((session / "plan.json").read_text())
        print(f"execution: {plan.get('execution')}; rounds: {len(plan.get('rounds', []))} of {plan['budget']['rounds']}")
        for review in plan.get("reviews", []):
            print(f"review of round {review['round']}: {review['reviewer']}, {review['verdict']}, {review['counts']}")
        run.problems += review_problems(plan, run.agents)
        print(f"sources: {plan.get('sources')}")
        print(f"gaps: {len(plan.get('gaps', []))}")
        records = json.loads((session / "evidence.json").read_text())
        print("evidence: " + ", ".join(f"{s} {sum(r['status'] == s for r in records)}" for s in validate.STATUSES))
        run.problems += [f"validate: {e}" for e in validate.validate_session(session)]
        manifest = json.loads((session / "session.json").read_text())
        if manifest.get("state") not in ("completed", "partial"):
            run.problems.append("unpublished session")
        if plan.get("gaps") and manifest.get("state") != "partial":
            run.problems.append("coverage gaps missing from publication status")
        if (session / "report.md").exists():
            run.problems.append("unexpected Markdown report")
        index = session.parent.parent / "index.html"
        if not index.is_file() or f"{session.name}/report.html" not in index.read_text():
            run.problems.append("report missing from archive")

    for problem in run.problems:
        print(f"PROBLEM {problem}")
    print("audit passed" if not run.problems else f"{len(run.problems)} problem(s)")
    return 1 if run.problems else 0


if __name__ == "__main__":
    sys.exit(main())
