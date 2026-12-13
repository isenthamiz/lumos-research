#!/usr/bin/env python3
"""Create and update Research Gandalf session files. The orchestrator is the only caller.

Subcommands:
  init    Create .research/<timestamp>-<slug>/ with plan.json and evidence.json.
  plan    Record the planner's decision, sources, assignments and execution mode.
  merge   Append worker outputs as pending evidence with new EV-### ids.
  review  Apply the verifier's status decisions.
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate  # noqa: E402

EXCLUDE_LINE = ".research/"


def _git(args, cwd):
    try:
        out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip()


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _write(path, data):
    tmp = Path(str(path) + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    tmp.replace(path)


def _slug(text, limit=40):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:limit].rstrip("-") or "research"


def exclude_from_git(root):
    """Add .research/ to the repository's local exclude file. Returns the path or None."""
    exclude = _git(["rev-parse", "--git-path", "info/exclude"], root)
    if not exclude:
        return None
    path = Path(exclude)
    if not path.is_absolute():
        path = Path(root) / path
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    if EXCLUDE_LINE not in (line.strip() for line in lines):
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            if lines and lines[-1].strip():
                handle.write("\n")
            handle.write(EXCLUDE_LINE + "\n")
    return path


def cmd_init(args):
    cwd = Path(args.root).resolve()
    if args.env == "sandbox":
        if not args.fixtures:
            sys.exit("sandbox runs need --fixtures")
        fixtures = Path(args.fixtures).resolve()
        if not fixtures.is_dir():
            sys.exit(f"fixtures directory not found: {fixtures}")
    repo_root = _git(["rev-parse", "--show-toplevel"], cwd)
    base = Path(repo_root) if repo_root else cwd
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    session = base / ".research" / f"{stamp}-{_slug(args.question)}"
    session.mkdir(parents=True, exist_ok=False)
    exclude_from_git(base)
    plan = {
        "question": args.question,
        "environment": args.env,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fixtures": str(fixtures) if args.env == "sandbox" else None,
        "repository": {"root": repo_root, "revision": _git(["rev-parse", "HEAD"], base)} if repo_root else None,
        "budget": {"workers": args.workers, "rounds": args.rounds, "fetches": args.fetches},
        "execution": None,
        "decision": "",
        "sources": {},
        "assignments": [],
        "rounds": [],
        "gaps": [],
    }
    _write(session / "plan.json", plan)
    _write(session / "evidence.json", [])
    print(session)


def cmd_plan(args):
    session = Path(args.session)
    plan = _read(session / "plan.json")
    update = _read(args.file)
    allowed = {"decision", "sources", "assignments", "execution", "gaps"}
    unknown = set(update) - allowed
    if unknown:
        sys.exit(f"plan update has unknown keys {sorted(unknown)}; allowed: {sorted(allowed)}")
    if "gaps" in update:
        plan["gaps"].extend(update.pop("gaps"))
    if "sources" in update:
        plan["sources"].update(update.pop("sources"))
    plan.update(update)
    errors = validate.validate_plan(plan)
    if errors:
        sys.exit("\n".join(errors))
    _write(session / "plan.json", plan)
    print(f"plan updated: {len(plan['assignments'])} assignment(s)")


def _worker_output(path):
    text = Path(path).read_text(encoding="utf-8")
    fenced = re.findall(r"```json\s*\n(.*?)\n```", text, re.DOTALL)
    return json.loads(fenced[-1] if fenced else text)


def cmd_merge(args):
    session = Path(args.session)
    plan = _read(session / "plan.json")
    records = _read(session / "evidence.json")
    budget = plan["budget"]
    if args.round > budget["rounds"]:
        sys.exit(f"round {args.round} exceeds the budget of {budget['rounds']} rounds")
    while len(plan["rounds"]) < args.round:
        plan["rounds"].append({"round": len(plan["rounds"]) + 1, "workers": [], "fetches": 0})
    entry = plan["rounds"][args.round - 1]
    next_num = max((int(r["id"][3:]) for r in records), default=0) + 1
    new = []
    for path in args.outputs:
        output = _worker_output(path)
        agent, task = output.get("agent"), output.get("task")
        for raw in output.get("records", []):
            record = {
                "id": f"EV-{next_num:03d}",
                "task": raw.get("task", task),
                "agent": agent,
                "claim": raw.get("claim"),
                "source": raw.get("source"),
                "revision": raw.get("revision") or "unknown",
                "excerpt": raw.get("excerpt"),
                "status": "pending",
                "review": "",
                "round": args.round,
            }
            if raw.get("note"):
                record["note"] = raw["note"]
            errors = validate.validate_record(record)
            if errors:
                sys.exit(f"{path}: rejected record:\n" + "\n".join(errors))
            new.append(record)
            next_num += 1
        for gap in output.get("gaps", []):
            plan["gaps"].append({"round": args.round, "agent": agent, "task": task, **gap})
        entry["workers"].append(f"{agent}:{task}")
        entry["fetches"] += int(output.get("fetches", 0))
    records.extend(new)
    _write(session / "evidence.json", records)
    _write(session / "plan.json", plan)
    total = sum(r["fetches"] for r in plan["rounds"])
    print(f"merged {len(new)} record(s): {', '.join(r['id'] for r in new) or 'none'}")
    print(f"fetches used: {total} of {budget['fetches']}")
    if total >= budget["fetches"]:
        print("fetch budget reached: no further rounds")


def cmd_review(args):
    session = Path(args.session)
    records = _read(session / "evidence.json")
    by_id = {r["id"]: r for r in records}
    decisions = _read(args.file)
    for decision in decisions:
        record = by_id.get(decision.get("id"))
        if record is None:
            sys.exit(f"unknown evidence id {decision.get('id')}")
        record["status"] = decision.get("status")
        record["review"] = decision.get("review", "")
    errors = validate.validate_evidence(records)
    if errors:
        sys.exit("\n".join(errors))
    _write(session / "evidence.json", records)
    counts = {s: sum(r["status"] == s for r in records) for s in validate.STATUSES}
    print(", ".join(f"{k}: {v}" for k, v in counts.items()))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="create a session")
    p.add_argument("--question", required=True)
    p.add_argument("--env", choices=validate.ENVIRONMENTS, default="personal")
    p.add_argument("--fixtures")
    p.add_argument("--root", default=".", help="directory research was started from")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--fetches", type=int, default=40)
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("plan", help="record planner output from a JSON file")
    p.add_argument("session")
    p.add_argument("file")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("merge", help="merge worker outputs into evidence.json")
    p.add_argument("session")
    p.add_argument("outputs", nargs="+", help="files holding a worker's final message or JSON")
    p.add_argument("--round", type=int, required=True)
    p.set_defaults(func=cmd_merge)

    p = sub.add_parser("review", help="apply verifier decisions from a JSON file")
    p.add_argument("session")
    p.add_argument("file")
    p.set_defaults(func=cmd_review)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
