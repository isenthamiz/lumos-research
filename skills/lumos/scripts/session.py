#!/usr/bin/env python3
"""Create and update Lumos session files. The orchestrator is the only caller.

Subcommands:
  profiles List the research profiles.
  init    Create a private library entry with plan.json and evidence.json.
  plan    Record the planner's decision, sources, assignments and execution mode.
  merge   Append worker outputs as pending evidence with new EV-### ids.
  packet  Write the file an independent reviewer reads.
  review  Check, apply and save a reviewer's result.
"""

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import editorial
import library
import profiles
import progress
import validate  # noqa: E402
import watch


def _git(args, cwd):
    try:
        out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip()


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


_write = library.save


def _slug(text, limit=40):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:limit].rstrip("-") or "research"


def cmd_profiles(args):
    for name in profiles.names():
        print(f"{name}: {profiles.load(name)['description']}")
    if not profiles.names():
        print("no profiles available")


def cmd_init(args):
    cwd = Path(args.root).resolve()
    if args.profile:
        profiles.load(args.profile)
    if args.env == "sandbox":
        if not args.fixtures:
            sys.exit("sandbox runs need --fixtures")
        fixtures = Path(args.fixtures).resolve()
        if not fixtures.is_dir():
            sys.exit(f"fixtures directory not found: {fixtures}")
    repo_root = _git(["rev-parse", "--show-toplevel"], cwd)
    base = Path(repo_root) if repo_root else cwd
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    plan = {
        "question": args.question,
        "environment": args.env,
        "profile": args.profile,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fixtures": str(fixtures) if args.env == "sandbox" else None,
        "repository": {"root": repo_root, "revision": _git(["rev-parse", "HEAD"], base)}
        if repo_root
        else None,
        "budget": {"workers": args.workers, "rounds": args.rounds, "fetches": args.fetches},
        "execution": None,
        "decision": "",
        "sources": {},
        "assignments": [],
        "rounds": [],
        "gaps": [],
    }
    print(_start(plan, stamp))


def _start(plan, stamp):
    errors = validate.validate_plan(plan)
    if errors:
        sys.exit("\n".join(errors))
    session = library.initialize(f"{stamp}-{_slug(plan["question"])}-{secrets.token_hex(6)}", plan)
    _write(session / "plan.json", plan)
    _write(session / "evidence.json", [])
    return session


def cmd_watch_check(args):
    print(start_watch_check(args.id, args.host))


def start_watch_check(watch_id, host, scheduled=False):
    if not watch.folder().is_dir():
        raise ValueError("unknown watch ID")
    with library.locked():
        saved, records = watch.check_inputs(watch_id, host)
        repository = saved.get("repository")
        gaps = []
        if repository:
            root = Path(repository["root"])
            revision = _git(["rev-parse", "HEAD"], root)
            if revision and _git(["rev-parse", "--show-toplevel"], root) == str(root):
                repository = {"root": str(root), "revision": revision}
            else:
                gaps.append({"source": "repository", "reason": "Saved checkout or its HEAD is unavailable."})
                repository = None

        profile = saved.get("profile")
        if profile:
            profiles.load(profile)
        plan = {
            "question": saved["question"], "profile": profile, "environment": saved["environment"],
            "fixtures": saved.get("fixtures"), "repository": repository, "budget": saved["budget"],
            "created": library.now(), "execution": None, "decision": "", "sources": {},
            "assignments": saved["assignments"], "rounds": [], "gaps": gaps,
            "watch_id": saved["id"], "baseline": saved["baseline"], "checklist": saved["checklist"],
            "prior_sources": [],
        }
        if scheduled:
            plan["scheduled"] = True
        seen = set()
        for record in records:
            if record["status"] not in ("supported", "disputed"):
                continue
            source = record["source"]
            # Use paths without historical line numbers so edits can shift the relevant passage.
            if not source.startswith(("https://", "http://")):
                source = source.partition("#")[0]
            key = record["agent"], record["task"], source
            if key in seen:
                continue
            seen.add(key)
            reason = validate.resolve_source(source, plan, library.root())
            if reason:
                gap = {"source": source, "reason": reason}
                if gap not in gaps:
                    gaps.append(gap)
            else:
                plan["prior_sources"].append({"worker": key[0], "task": key[1], "source": source})

        return _start(plan, datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))


def cmd_plan(args):
    session = Path(args.session)
    plan = _read(session / "plan.json")
    update = _read(args.file)
    allowed = {"decision", "sources", "assignments", "execution", "gaps", "profile"}
    unknown = set(update) - allowed
    if unknown:
        sys.exit(f"plan update has unknown keys {sorted(unknown)}; allowed: {sorted(allowed)}")
    if plan.get("watch_id"):
        if "profile" in update and update["profile"] != plan["profile"]:
            raise ValueError("a watch check retains its saved profile")
        if plan["assignments"] and "assignments" in update and update["assignments"] != plan["assignments"]:
            raise ValueError("a watch check retains its saved assignments")
    if "profile" in update:
        saved = plan.get("profile")
        if saved and update["profile"] != saved:
            sys.exit(f"this session already uses profile {saved!r}")
        if update["profile"] is not None:
            profiles.load(update["profile"])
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
    if args.round < 1 or args.round > budget["rounds"]:
        sys.exit(f"round {args.round} exceeds the budget of {budget['rounds']} rounds")
    reviews = {r["round"]: r for r in plan.get("reviews", [])}
    if args.round in reviews:
        sys.exit(f"round {args.round} was already reviewed; merge new evidence in a follow-up round")
    if args.round > 1 and reviews.get(args.round - 1, {}).get("verdict") != "needs_follow_up":
        sys.exit(f"round {args.round} needs a needs_follow_up verdict for round {args.round - 1}")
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
        fetches = output.get("fetches", 0)
        if type(fetches) is not int or fetches < 0:
            sys.exit("invalid worker fetch count")
        entry["fetches"] += fetches
    records.extend(new)
    _write(session / "evidence.json", records)
    _write(session / "plan.json", plan)
    total = sum(r["fetches"] for r in plan["rounds"])
    print(f"merged {len(new)} record(s): {', '.join(r['id'] for r in new) or 'none'}")
    print(f"fetches used: {total} of {budget['fetches']}")
    if total >= budget["fetches"]:
        print("fetch budget reached: no further rounds")


def _latest_round(plan, number):
    if number != len(plan["rounds"]):
        sys.exit(f"round {number} is not the latest merged round ({len(plan['rounds'])})")


def _packet_path(session, number, recheck):
    return session / "work" / f"review-packet-r{number}{'-recheck' if recheck else ''}.json"


def _recheckable(plan, records, ids):
    """Exit unless every id was decided before and never rechecked."""
    decided = {r["id"] for r in records if r["status"] != "pending"}
    used = {rid for review in plan.get("reviews", []) for rid in review["rechecked"]}
    for rid in ids:
        if rid not in decided:
            sys.exit(f"{rid} has no decision to recheck")
        if rid in used:
            sys.exit(f"{rid} was already rechecked; that decision is final")


def cmd_packet(args):
    session = Path(args.session).absolute()
    plan = _read(session / "plan.json")
    records = _read(session / "evidence.json")
    _latest_round(plan, args.round)
    locations = {}
    for item in args.recheck:
        rid, _, location = item.partition("=")
        if not location.strip():
            sys.exit('--recheck needs "EV-001=<where to look>"')
        locations[rid] = location.strip()
    _recheckable(plan, records, locations)
    if locations:
        chosen = [{**r, "location": locations[r["id"]]} for r in records if r["id"] in locations]
    else:
        chosen = [
            {k: v for k, v in r.items() if k not in ("status", "review")}
            for r in records
            if r["status"] == "pending"
        ]
    ids = {r["id"] for r in chosen}
    # A recheck replaces this round's verdict, so the reviewer must see the gaps it would drop.
    past = [r for r in plan.get("reviews", []) if r["round"] < args.round or locations]
    packet = {
        **{k: plan.get(k) for k in ("question", "decision", "environment", "fixtures", "repository")},
        "evidence_rules": profiles.load(plan["profile"])["Evidence rules"] if plan.get("profile") else None,
        "round": args.round,
        "subquestions": [
            {k: a[k] for k in ("task", "subquestion", "evidence_requirement")} for a in plan["assignments"]
        ],
        "records": chosen,
        "reviewed": [
            {k: r[k] for k in ("id", "task", "claim", "source", "status", "review")}
            for r in records
            if r["status"] != "pending" and r["id"] not in ids
        ],
        "open_gaps": past[-1]["gaps"] if past else [],
        "earlier_gaps": [gap for review in past[:-1] for gap in review["gaps"]],
        "sources": plan["sources"],
        "worker_gaps": plan["gaps"],
    }
    path = _packet_path(session, args.round, locations)
    _write(path, packet)
    print(path)


def cmd_review(args):
    session = Path(args.session).absolute()
    plan = _read(session / "plan.json")
    records = _read(session / "evidence.json")
    result = _worker_output(args.file)
    _latest_round(plan, args.round)
    reviews = plan.setdefault("reviews", [])
    entry = next((r for r in reviews if r["round"] == args.round), None)
    if args.recheck:
        if entry is None:
            sys.exit(f"round {args.round} has no review to recheck")
        expected = {r["id"] for r in _read(_packet_path(session, args.round, True))["records"]}
        revisable = set()
        _recheckable(plan, records, expected)
    else:
        if entry is not None:
            sys.exit(f"round {args.round} was already reviewed")
        expected = {r["id"] for r in records if r["status"] == "pending"}
        revisable = {r["id"] for r in records} - expected
        entry = {"round": args.round, "reviewer": args.reviewer, "rechecked": []}
        reviews.append(entry)
    errors = validate.validate_review(result, expected, revisable)
    if errors:
        sys.exit("\n".join(errors))
    by_id = {r["id"]: r for r in records}
    for decision in result["decisions"]:
        by_id[decision["id"]].update(status=decision["status"], review=decision["review"])
    entry.update(verdict=result["verdict"], gaps=result["gaps"])
    if args.reviewer == "self":
        entry["reviewer"] = "self"
    if args.recheck:
        entry["rechecked"] = sorted({*entry["rechecked"], *expected})
    for review in reviews:
        review["counts"] = {
            s: sum(r["status"] == s and r.get("round") == review["round"] for r in records)
            for s in ("supported", "disputed", "rejected")
        }
    errors = validate.validate_evidence(records) + validate.validate_plan(plan)
    if errors:
        sys.exit("\n".join(errors))
    _write(session / "evidence.json", records)
    _write(session / "plan.json", plan)
    print(f"round {args.round}: {entry['verdict']} ({entry['reviewer']} review)")
    print(", ".join(f"{k}: {v}" for k, v in entry["counts"].items()))
    for gap in entry["gaps"]:
        print(f"gap for {gap['worker']} ({gap['task']}): {gap['missing']}. Follow-up: {gap['follow_up']}")


def _require_watch_review(plan):
    if not plan.get("watch_id"):
        raise ValueError("expected a watch check")
    reviewed = {r["round"] for r in plan.get("reviews", []) if r["reviewer"] == "independent"}
    if not plan["rounds"] or any(r["round"] not in reviewed for r in plan["rounds"]):
        raise ValueError("watch checks require independent review of every round")


def cmd_watch_compare(args):
    path = Path(args.session).absolute()
    if not library.manifest(path, running=True):
        raise ValueError("expected a running Lumos session")
    plan = _read(path / "plan.json")
    _require_watch_review(plan)
    with library.locked():
        baseline = watch.comparison_baseline(plan)
        prior = [r for r in watch.reviewed_evidence(baseline) if r["status"] == "supported"]
    print(json.dumps({"checklist": plan["checklist"],
                      "before": validate.archived_evidence([], plan, prior),
                      "after": [r for r in watch.reviewed_evidence(path) if r["status"] == "supported"]},
                     ensure_ascii=False, indent=2))


def cmd_watch_result(args):
    path = Path(args.session).absolute()
    with library.locked():
        plan, manifest, outcome = published_watch_result(path)
        if plan.get("scheduled"):
            raise ValueError("the due watch runner records scheduled results")
        print(watch.record_result(path, plan, manifest["published"], outcome))


def published_watch_result(path):
    manifest = library.manifest(path)
    if not manifest:
        raise ValueError("expected a published watch check")
    plan = _read(path / "plan.json")
    _require_watch_review(plan)
    errors = validate.validate_session(path)
    if errors:
        raise ValueError("; ".join(errors))
    article = _read(path / "article.json")
    if manifest["state"] == "partial":
        return plan, manifest, "incomplete"
    return plan, manifest, "changed" if article.get("changes") else "unchanged"


def cmd_publish(args):
    path = Path(args.session).absolute()
    if not library.manifest(path, running=True):
        sys.exit("expected a running session")
    errors = validate.validate_session(path, draft=True)
    if errors:
        sys.exit("\n".join(errors))
    plan = _read(path / "plan.json")
    records = _read(path / "evidence.json")
    data = _read(path / "work" / "article.json")
    prior = []
    partial = bool(plan["gaps"] or data.get("partial"))
    if plan.get("watch_id"):
        _require_watch_review(plan)
        if not partial and "changes" not in data:
            raise ValueError("complete watch checks need a changes list (empty when unchanged)")
        data.setdefault("changes", [])
        if isinstance(data["changes"], list) and data["changes"] and not partial:
            with library.locked():
                baseline = watch.comparison_baseline(plan)
                evidence = watch.reviewed_evidence(baseline)
            ids = {rid for change in data["changes"] if isinstance(change, dict)
                   and isinstance(change.get("before"), list) for rid in change["before"]
                   if isinstance(rid, str)}
            prior = [r for r in evidence if f"{baseline.name}/{r['id']}" in ids]
    errors = validate.change_errors(plan, data, records, prior)
    if errors:
        raise ValueError("; ".join(errors))
    errors = validate.publication_errors(plan, data)
    if errors:
        sys.exit("\n".join(errors))
    html = editorial.render(data, validate.archived_evidence(records, plan, prior), plan)
    errors = validate.check_report(html, records, plan, path, prior)
    if errors:
        sys.exit("\n".join(errors))
    if prior:
        _write(path / "prior-evidence.json", prior)
    library.publish(path, html, data, partial)
    if args.open and not plan.get("watch_id"):
        try:
            webbrowser.open((path / "report.html").as_uri())
        except (OSError, webbrowser.Error):
            print("Open the report link manually.")


def cmd_progress(args):
    path = Path(args.session)
    progress.snapshot(path, _read(path / "plan.json"), args.stage, args.active)


def cmd_stop(args):
    path = Path(args.session).absolute()
    with library.locked():
        m = library.manifest(path, running=True)
        if not m:
            sys.exit("expected a running session")
        m.update(state=args.state, ended=library.now())
        library.save(path / "session.json", m)
        if args.state == "failed":
            plan = _read(path / "plan.json")
            if plan.get("watch_id") and not plan.get("scheduled"):
                print(watch.record_result(path, plan, m["ended"], "incomplete"))



def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    for name, func in (("watch-compare", cmd_watch_compare), ("watch-result", cmd_watch_result)):
        p = sub.add_parser(name)
        p.add_argument("session")
        p.set_defaults(func=func)

    p = sub.add_parser("watch-check", help="start a fresh research session from a watch")
    p.add_argument("id")
    p.add_argument("--host", choices=("codex", "claude"), required=True)
    p.set_defaults(func=cmd_watch_check)

    p = sub.add_parser("profiles", help="list the research profiles")
    p.set_defaults(func=cmd_profiles)

    p = sub.add_parser("init", help="create a session")
    p.add_argument("--question", required=True)
    p.add_argument("--env", choices=validate.ENVIRONMENTS, default="personal")
    p.add_argument("--fixtures")
    p.add_argument("--profile", help="research profile; omit to let the planner choose")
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

    p = sub.add_parser("packet", help="write the file an independent reviewer reads")
    p.add_argument("session")
    p.add_argument("--round", type=int, required=True)
    p.add_argument("--recheck", action="append", default=[], metavar="ID=LOCATION")
    p.set_defaults(func=cmd_packet)

    p = sub.add_parser("review", help="check, apply and save a reviewer's result")
    p.add_argument("session")
    p.add_argument("file", help="file holding the reviewer's final message or JSON")
    p.add_argument("--round", type=int, required=True)
    p.add_argument("--recheck", action="store_true", help="apply the second, final look at named records")
    p.add_argument("--reviewer", choices=validate.REVIEWERS, default="independent")
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("publish")
    p.add_argument("session")
    p.add_argument("--open", action="store_true")
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser("progress")
    p.add_argument("session")
    p.add_argument("stage")
    p.add_argument("active", type=int)
    p.set_defaults(func=cmd_progress)

    p = sub.add_parser("stop")
    p.add_argument("session")
    p.add_argument("state", choices=["failed", "cancelled"])
    p.set_defaults(func=cmd_stop)

    for name in ("pin", "unpin"):
        p = sub.add_parser(name)
        p.add_argument("id")
        p.set_defaults(func=lambda a: library.pin(a.id, a.command == "pin"))

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        sys.exit(f"{args.command}: {exc}")


if __name__ == "__main__":
    main()
