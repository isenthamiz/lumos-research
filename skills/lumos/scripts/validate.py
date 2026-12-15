#!/usr/bin/env python3
"""Validate a Lumos session: plan.json, evidence.json and report.html.

Usage: validate.py SESSION_DIR [--draft]

Without --draft, report.html must exist and every cited evidence ID must resolve
to a supported or disputed record with a resolvable source. Exit status 0 when
valid, 1 when errors are found, 2 on usage errors.
"""

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import editorial

WORKERS = ("documentation", "code", "discussion", "web")
STATUSES = ("pending", "supported", "disputed", "rejected")
ENVIRONMENTS = ("personal", "sandbox")
RECORD_FIELDS = ("id", "task", "agent", "claim", "source", "revision", "excerpt", "status", "review")
OPTIONAL_RECORD_FIELDS = ("note", "round")
REPORT_SECTIONS = ("answer", "findings", "limits", "references")
ID_RE = re.compile(r"^EV-\d{3,}$")
TASK_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
ANCHOR_RE = re.compile(r"^L(\d+)(?:-L?(\d+))?$")


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def validate_record(record):
    """Return a list of errors for one evidence record."""
    if not isinstance(record, dict):
        return ["record is not an object"]
    label = record.get("id", "<no id>")
    errors = []
    for field in RECORD_FIELDS:
        if field not in record:
            errors.append(f"{label}: missing field '{field}'")
    unknown = set(record) - set(RECORD_FIELDS) - set(OPTIONAL_RECORD_FIELDS)
    if unknown:
        errors.append(f"{label}: unknown fields {sorted(unknown)}")
    if "id" in record and not (isinstance(record["id"], str) and ID_RE.match(record["id"])):
        errors.append(f"{label}: id must look like EV-001")
    if "task" in record and not (isinstance(record["task"], str) and TASK_RE.match(record["task"])):
        errors.append(f"{label}: task must be a kebab-case id")
    if "agent" in record and record["agent"] not in WORKERS:
        errors.append(f"{label}: agent must be one of {', '.join(WORKERS)}")
    for field in ("claim", "source", "revision", "excerpt"):
        if field in record and not _text(record[field]):
            errors.append(f"{label}: '{field}' must be non-empty text")
    status = record.get("status")
    if "status" in record and status not in STATUSES:
        errors.append(f"{label}: status must be one of {', '.join(STATUSES)}")
    if "review" in record:
        if not isinstance(record["review"], str):
            errors.append(f"{label}: 'review' must be text")
        elif status in ("supported", "disputed", "rejected") and not record["review"].strip():
            errors.append(f"{label}: a {status} record needs a review explaining the decision")
    if "note" in record and not isinstance(record["note"], str):
        errors.append(f"{label}: 'note' must be text")
    if "round" in record and not (isinstance(record["round"], int) and record["round"] >= 1):
        errors.append(f"{label}: 'round' must be a positive integer")
    return errors


def validate_evidence(records):
    """Return errors for the whole evidence list, including duplicate IDs."""
    if not isinstance(records, list):
        return ["evidence.json must contain a JSON array of records"]
    errors = []
    seen = set()
    for record in records:
        errors.extend(validate_record(record))
        rid = record.get("id") if isinstance(record, dict) else None
        if rid in seen:
            errors.append(f"{rid}: duplicate id")
        seen.add(rid)
    return errors


def validate_plan(plan):
    """Return errors for plan.json."""
    if not isinstance(plan, dict):
        return ["plan.json must contain a JSON object"]
    errors = []
    if not _text(plan.get("question")):
        errors.append("plan: 'question' must be non-empty text")
    env = plan.get("environment")
    if env not in ENVIRONMENTS:
        errors.append(f"plan: environment must be one of {', '.join(ENVIRONMENTS)}")
    if env == "sandbox" and not _text(plan.get("fixtures")):
        errors.append("plan: sandbox runs need a 'fixtures' directory")
    budget = plan.get("budget")
    if not isinstance(budget, dict) or not all(
        isinstance(budget.get(k), int) and budget.get(k) > 0 for k in ("workers", "rounds", "fetches")
    ):
        errors.append("plan: budget needs positive integers 'workers', 'rounds' and 'fetches'")
    for i, item in enumerate(plan.get("assignments", [])):
        if not isinstance(item, dict):
            errors.append(f"plan: assignment {i} is not an object")
            continue
        for field in ("task", "subquestion", "worker", "evidence_requirement"):
            if not _text(item.get(field)):
                errors.append(f"plan: assignment {i} needs '{field}'")
        if item.get("worker") not in WORKERS:
            errors.append(f"plan: assignment {i} worker must be one of {', '.join(WORKERS)}")
    rounds = plan.get("rounds", [])
    if (
        isinstance(budget, dict)
        and isinstance(budget.get("rounds"), int)
        and len(rounds) > budget["rounds"]
    ):
        errors.append(f"plan: {len(rounds)} rounds exceed the budget of {budget['rounds']}")
    if plan.get("execution") not in (None, "parallel", "sequential"):
        errors.append("plan: execution must be 'parallel' or 'sequential'")
    return errors


def _line_count(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return sum(1 for _ in handle)


def resolve_source(source, plan, session_dir):
    """Return an error string when the source cannot be resolved, else None."""
    try:
        parsed = urlparse(source)
        if parsed.scheme and (
            not parsed.hostname
            or parsed.username is not None
            or any(ch.isspace() for ch in source)
            or "\\" in source
        ):
            return "unsafe URL"
    except ValueError:
        return "malformed URL"
    if parsed.scheme in ("http", "https"):
        if plan.get("environment") == "sandbox":
            return "sandbox citations must resolve to local fixtures"
        return None if parsed.netloc else f"malformed URL '{source}'"
    if parsed.scheme:
        return f"unsupported source scheme in '{source}'"
    path_part, _, anchor = source.partition("#")
    if Path(path_part).is_absolute() or ".." in Path(path_part).parts:
        return "expected a relative local source"
    if plan.get("environment") == "sandbox":
        root = Path(plan.get("fixtures", ""))
    else:
        repo = plan.get("repository") or {}
        if not repo.get("root"):
            return f"local source '{source}' but the session has no repository root"
        root = Path(repo["root"])
    if not root.is_absolute():
        root = (Path(session_dir) / root).resolve()
    target = (root / path_part).resolve()
    if root.resolve() not in target.parents and target != root.resolve():
        return f"local source '{source}' points outside {root}"
    if not target.is_file():
        return f"local source '{source}' does not exist under {root}"
    if anchor:
        match = ANCHOR_RE.match(anchor)
        if not match:
            return f"local source '{source}' anchor must look like #L4 or #L4-L9"
        last = int(match.group(2) or match.group(1))
        if not 1 <= int(match.group(1)) <= last:
            return "invalid line range"
        if last > _line_count(target):
            return f"local source '{source}' points past the end of the file"
    return None


class ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.targets = []
        self.citations = {}
        self.references = {}
        self.section = None
        self.titles = 0
        self.errors = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        ident = a.get("id")
        if ident:
            if ident in self.ids:
                self.errors.append(f"duplicate HTML id {ident}")
            self.ids.add(ident)
        if tag == "h1":
            self.titles += 1
        if tag == "section":
            self.section = ident
        if tag == "details" and ident and ident.startswith("ref-"):
            self.references[ident[4:]] = None
        if tag == "a":
            href = a.get("href") or ""
            if href.startswith("#") and len(href) > 1:
                self.targets.append(href[1:])
            if href.startswith("#ref-") or "data-cite" in a:
                key = a.get("data-cite") or ""
                if href != "#ref-" + key:
                    self.errors.append("mismatched citation target")
                self.citations.setdefault(key, set()).add(self.section)
            elif not href.startswith("#") and self.references:
                self.references[next(reversed(self.references))] = href
            elif not href.startswith("#"):
                self.errors.append("unexpected external link")

    def handle_endtag(self, tag):
        if tag == "section":
            self.section = None


def check_report(report, records, plan, session_dir):
    parser = ArticleParser()
    parser.feed(report)
    parser.close()
    errors = parser.errors
    if parser.titles != 1:
        errors.append("expected one report heading")
    for target in (*REPORT_SECTIONS, *parser.targets):
        if target not in parser.ids:
            errors.append(f"missing HTML target {target}")
    by_id = {r["id"]: r for r in records}
    if not parser.citations:
        errors.append("report: cites no evidence")
    if set(parser.references) != set(parser.citations):
        errors.append("reference list and citations differ")
    if any(r["status"] == "pending" for r in records):
        errors.append("pending evidence")
    for rid, sections in parser.citations.items():
        record = by_id.get(rid)
        if record is None:
            errors.append(f"report: {rid} does not resolve to an evidence record")
            continue
        if record["status"] != "supported" and not (
            record["status"] == "disputed" and sections == {"conflicts"}
        ):
            errors.append(f"report: {rid} cannot be cited here")
        source = record["source"]
        problem = resolve_source(source, plan, session_dir)
        if problem:
            errors.append(f"report: {rid} {problem}")
        if parser.references.get(rid) != (source if urlparse(source).scheme else None):
            errors.append(f"report: {rid} source mismatch")
        if editorial.reference(list(parser.citations).index(rid) + 1, record) not in report:
            errors.append(f"report: {rid} reference content differs from evidence")
    return errors


def _load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle), None
    except FileNotFoundError:
        return None, f"{path.name} is missing"
    except json.JSONDecodeError as exc:
        return None, f"{path.name} is not valid JSON: {exc}"


def validate_session(session_dir, draft=False):
    session = Path(session_dir)
    plan, err = _load(session / "plan.json")
    if err:
        return [err]
    records, err = _load(session / "evidence.json")
    if err:
        return [err]
    errors = validate_plan(plan) + validate_evidence(records)
    report_path = session / "report.html"
    if errors:
        return errors
    if report_path.exists():
        errors += check_report(report_path.read_text(encoding="utf-8"), records, plan, session)
    elif not draft:
        errors.append("report.html is missing")
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("session", help="session directory")
    parser.add_argument("--draft", action="store_true", help="allow a session without report.html")
    args = parser.parse_args(argv)
    if not Path(args.session).is_dir():
        print(f"not a directory: {args.session}", file=sys.stderr)
        return 2
    errors = validate_session(args.session, draft=args.draft)
    for error in errors:
        print(f"ERROR {error}")
    print("valid" if not errors else f"{len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
