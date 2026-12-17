"""Manage private Lumos watches. Research and scheduling happen separately."""

import argparse
import calendar
import json
import secrets
from datetime import datetime, timedelta

import library
import validate


def next_due(start, schedule):
    if schedule == "monthly":
        year = start.year + (start.month == 12)
        month = start.month % 12 + 1
        return start.replace(year=year, month=month, day=min(start.day, calendar.monthrange(year, month)[1]))
    return start + timedelta(days={"daily": 1, "weekly": 7}[schedule])


def folder():
    path = library.root().parent / "watches"
    if any(p.is_symlink() for p in (path.parent, path, library.root())):
        raise ValueError("refusing a symlinked library")
    return path


def read_object(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"missing or unsafe {path.name}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"invalid {path.name}")
    return data


def source(report_id):
    matches = [(p, m) for p, m in library.entries().items() if p.name == report_id]
    if len(matches) != 1:
        raise ValueError("expected a unique, finished report ID")
    path, manifest = matches[0]
    if manifest["state"] != "completed":
        raise ValueError("cannot watch a partial report; rerun the question for a complete answer")
    if not (path / "article.json").is_file():
        raise ValueError("report lacks a structured article; rerun the question before watching it")
    article = read_object(path / "article.json")
    plan = read_object(path / "plan.json")
    if article.get("partial") or plan.get("gaps"):
        raise ValueError("cannot watch a partial report")
    if (
        validate.validate_plan(plan)
        or plan["environment"] != manifest["environment"]
        or article["answer"]["text"] != manifest["summary"]
    ):
        raise ValueError("inconsistent report; rerun the question")
    return path, manifest, plan


def records():
    for path in sorted(folder().glob("*.json")):
        data = read_object(path)
        if data["id"] != path.stem or data["state"] not in ("active", "paused", "stopped"):
            raise ValueError(f"invalid watch {path.name}")
        yield path, data


def check_inputs(watch_id, host):
    """Read the watch and baseline evidence while the caller holds the library lock."""
    saved = next((data for _, data in records() if data["id"] == watch_id), None)
    if saved is None:
        raise ValueError("unknown watch ID")
    if saved["state"] != "active":
        raise ValueError("only active watches can be checked")
    if saved["host"] != host:
        raise ValueError(f"run this watch on its saved host ({saved['host']})")
    path, manifest, _ = source(saved["baseline"])
    if manifest["environment"] != saved["environment"]:
        raise ValueError("watch and baseline environments differ")
    evidence = path / "evidence.json"
    if evidence.is_symlink() or not evidence.is_file():
        raise ValueError("missing or unsafe baseline evidence")
    records_data = json.loads(evidence.read_text(encoding="utf-8"))
    if not isinstance(records_data, list) or any(validate.validate_record(r) for r in records_data):
        raise ValueError("invalid baseline evidence")
    return saved, records_data


def create(args):
    checklist = {"must_haves": args.must_have, "changes": args.change}
    if any(not item.strip() for group in checklist.values() for item in group):
        raise ValueError("checklist items must not be blank")
    budget = {"workers": args.workers, "rounds": args.rounds, "fetches": args.fetches}
    if min(budget.values()) < 1:
        raise ValueError("budget values must be positive")
    if not library.root().is_dir():
        raise ValueError("expected a unique, finished report ID")
    with library.locked():
        path, manifest, plan = source(args.report)
        now = library.now()
        watch = {
            "version": 1, "id": secrets.token_hex(8), "created": now,
            "baseline": path.name, "question": plan["question"], "profile": plan.get("profile"),
            "environment": plan["environment"], "fixtures": plan.get("fixtures"),
            "repository": plan.get("repository"), "assignments": plan.get("assignments", []),
            "host": args.host, "budget": budget, "checklist": checklist,
            "schedule": args.schedule, "state": "active", "last_checked": None, "last_result": None,
            "next_due": next_due(datetime.fromisoformat(now), args.schedule).isoformat(),
        }
        folder().mkdir(mode=0o700, exist_ok=True)
        # Protect first so concurrent publication cannot prune a new watch's baseline.
        library.set_baseline_locked(path, True)
        try:
            library.save(folder() / (watch["id"] + ".json"), watch)
        except OSError:
            library.save(path / "session.json", manifest)
            raise
        return watch


def transition(action, watch_id):
    if not folder().is_dir():
        raise ValueError("unknown watch ID")
    with library.locked():
        watches = list(records())
        for path, watch in watches:
            if watch["id"] == watch_id:
                break
        else:
            raise ValueError("unknown watch ID")
        target = {"pause": "paused", "resume": "active", "stop": "stopped"}[action]
        if watch["state"] == "stopped" and target != "stopped":
            raise ValueError("a stopped watch cannot be restarted")
        if watch["state"] != target:
            watch["state"] = target
            watch["next_due"] = None
            if target == "active":
                watch["next_due"] = next_due(datetime.fromisoformat(library.now()), watch["schedule"]).isoformat()
            library.save(path, watch)
        # Repeated stops can retry a failed release. Paused watches still need the report.
        if target == "stopped" and not any(
            other["state"] != "stopped" and other["baseline"] == watch["baseline"]
            and other["environment"] == watch["environment"] for _, other in watches
        ):
            report = library.root() / watch["environment"] / watch["baseline"]
            manifest = library.manifest(report)
            if manifest and manifest.get("baseline"):
                library.set_baseline_locked(report, False)
        return watch


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("preview").add_argument("report")
    sub.add_parser("list")
    for action in ("pause", "resume", "stop"):
        sub.add_parser(action).add_argument("id")
    p = sub.add_parser("create", allow_abbrev=False)
    p.add_argument("report")
    p.add_argument("--confirmed", action="store_true", required=True)
    p.add_argument("--host", choices=("codex", "claude"), required=True)
    p.add_argument("--schedule", choices=("daily", "weekly", "monthly"), required=True)
    for name in ("--must-have", "--change"):
        p.add_argument(name, action="append", required=True)
    for name, default in (("workers", 4), ("rounds", 2), ("fetches", 20)):
        p.add_argument("--" + name, type=int, default=default)
    args = parser.parse_args()
    try:
        folder()
        if args.action == "list":
            fields = ("id", "question", "state", "schedule", "host", "last_checked", "next_due", "last_result")
            result = [{k: w[k] for k in fields} for _, w in records()]
        elif args.action == "preview":
            _, manifest, plan = source(args.report)
            result = {"question": plan["question"], "answer": manifest["summary"], "profile": plan.get("profile")}
        elif args.action == "create":
            result = create(args)
        else:
            result = transition(args.action, args.id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"watch: {exc}\n")


if __name__ == "__main__":
    main()
