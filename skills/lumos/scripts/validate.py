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
VERDICTS = ("sufficient", "needs_follow_up")
REVIEWERS = ("independent", "self")
GAP_FIELDS = ("task", "missing", "why", "worker", "follow_up")
REVIEW_FIELDS = ("round", "reviewer", "verdict", "gaps", "counts", "rechecked")
SELF_REVIEW_NOTICE = "not independently reviewed"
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


def _validate_verdict(verdict, gaps):
    """Return errors for a verdict and the gaps that must explain it."""
    errors = []
    if verdict not in VERDICTS:
        errors.append(f"review: verdict must be one of {', '.join(VERDICTS)}")
    if not isinstance(gaps, list):
        return [*errors, "review: 'gaps' must be a list"]
    if verdict == "needs_follow_up" and not gaps:
        errors.append("review: needs_follow_up must name at least one gap")
    if verdict == "sufficient" and gaps:
        errors.append("review: a sufficient verdict cannot leave gaps")
    for i, gap in enumerate(gaps):
        if not isinstance(gap, dict):
            errors.append(f"review: gap {i} is not an object")
            continue
        for field in GAP_FIELDS:
            if not _text(gap.get(field)):
                errors.append(f"review: gap {i} needs '{field}'")
        if _text(gap.get("task")) and not TASK_RE.match(gap["task"]):
            errors.append(f"review: gap {i} task must be a kebab-case id")
        if gap.get("worker") not in WORKERS:
            errors.append(f"review: gap {i} worker must be one of {', '.join(WORKERS)}")
    return errors


def validate_review(result, expected_ids, reviewed_ids=()):
    """Return errors for a reviewer's result.

    It must decide every one of expected_ids and may change decisions on reviewed_ids.
    """
    if not isinstance(result, dict):
        return ["review: result must be a JSON object"]
    errors = _validate_verdict(result.get("verdict"), result.get("gaps"))
    decisions = result.get("decisions")
    if not isinstance(decisions, list):
        return [*errors, "review: 'decisions' must be a list"]
    seen = set()
    for decision in decisions:
        rid = decision.get("id") if isinstance(decision, dict) else None
        if not isinstance(rid, str):
            errors.append("review: each decision needs an evidence id")
            continue
        if rid in seen:
            errors.append(f"review: {rid} has more than one decision")
        seen.add(rid)
        if rid not in expected_ids and rid not in reviewed_ids:
            errors.append(f"review: {rid} is not awaiting a decision")
        if decision.get("status") not in ("supported", "disputed", "rejected"):
            errors.append(f"review: {rid} must be supported, disputed or rejected")
        if not _text(decision.get("review")):
            errors.append(f"review: {rid} needs a reason")
    errors += [f"review: {rid} has no decision" for rid in sorted(set(expected_ids) - seen)]
    return errors


def _validate_saved_review(entry):
    if not isinstance(entry, dict) or set(entry) != set(REVIEW_FIELDS):
        return [f"plan: each review needs exactly {', '.join(REVIEW_FIELDS)}"]
    errors = _validate_verdict(entry["verdict"], entry["gaps"])
    if entry["reviewer"] not in REVIEWERS:
        errors.append(f"plan: reviewer must be one of {', '.join(REVIEWERS)}")
    return errors


def publication_errors(plan, article):
    """Return errors when an article hides an open verdict or a self-review."""
    reviews = plan.get("reviews", [])
    errors = []
    if reviews and reviews[-1]["verdict"] == "needs_follow_up" and article.get("partial") is not True:
        errors.append("article: the last review left gaps, so 'partial' must be true")
    if any(r["reviewer"] == "self" for r in reviews):
        if SELF_REVIEW_NOTICE not in str(article.get("limits", "")).lower():
            errors.append(f"article: 'limits' must say the evidence was {SELF_REVIEW_NOTICE}")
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
    # Check the form only: a saved session stays valid after its profile is renamed or removed.
    profile = plan.get("profile")
    if profile is not None and not (isinstance(profile, str) and TASK_RE.fullmatch(profile)):
        errors.append("plan: 'profile' must be null or a kebab-case name")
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
    reviews = plan.get("reviews", [])
    if not isinstance(reviews, list):
        errors.append("plan: 'reviews' must be a list")
    else:
        for entry in reviews:
            errors.extend(_validate_saved_review(entry))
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


def change_errors(plan, article, records, prior):
    """Check that each proposed change cites reviewed evidence from both runs."""
    changes = article.get("changes", [])
    if not isinstance(changes, list):
        return ["changes must be a list"]
    if not changes:
        return ["unexpected prior evidence"] if prior else []
    if not plan.get("watch_id") or plan.get("gaps") or article.get("partial"):
        return ["changes require a complete watch check"]
    checklist = plan["checklist"]["must_haves"] + plan["checklist"]["changes"]
    current = {r["id"] for r in records if r["status"] == "supported"}
    older = {f"{plan['baseline']}/{r['id']}" for r in prior if r["status"] == "supported"}
    used = set()
    for change in changes:
        if not isinstance(change, dict) or change.get("item") not in checklist:
            return ["each change must name a saved checklist item"]
        if not all(_text(change.get(k)) for k in ("text", "effect")):
            return ["each change needs a description and an effect on the recommendation"]
        for field, allowed in (("before", older), ("after", current)):
            ids = change.get(field)
            if not isinstance(ids, list) or not ids or any(
                not isinstance(rid, str) or rid not in allowed for rid in ids
            ):
                return [f"each change needs supported {field} evidence from the correct run"]
        used.update(change["before"])
    if used != older:
        return ["unexpected prior evidence"]
    return []


def archived_evidence(records, plan, prior):
    return records + [dict(r, id=f"{plan['baseline']}/{r['id']}") for r in prior]


def check_report(report, records, plan, session_dir, prior=()):
    parser = ArticleParser()
    parser.feed(report)
    parser.close()
    errors = parser.errors
    if parser.titles != 1:
        errors.append("expected one report heading")
    for target in (*REPORT_SECTIONS, *parser.targets):
        if target not in parser.ids:
            errors.append(f"missing HTML target {target}")
    by_id = {r["id"]: r for r in archived_evidence(records, plan, prior)}
    if not parser.citations:
        errors.append("report: cites no evidence")
    if set(parser.references) != set(parser.citations):
        errors.append("reference list and citations differ")
    if any(r["status"] == "pending" for r in records):
        errors.append("pending evidence")
    if prior and any("changes" not in parser.citations.get(r["id"], set())
                     for r in archived_evidence([], plan, prior)):
        errors.append("material changes must cite the archived evidence")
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
        # A copied baseline record can outlive both its report and its local source.
        if "/" in rid and sections != {"changes"}:
            errors.append(f"report: {rid} can only be cited in material changes")
        problem = None if "/" in rid and not urlparse(source).scheme else resolve_source(source, plan, session_dir)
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
        prior = []
        if plan.get("watch_id"):
            article, err = _load(session / "article.json")
            if err:
                return [err]
            if not isinstance(article, dict):
                return ["article.json must be an object"]
            if article.get("changes"):
                prior, err = _load(session / "prior-evidence.json")
                if err:
                    return [err]
                errors += validate_evidence(prior)
                if errors:
                    return errors
            errors += change_errors(plan, article, records, prior)
        errors += check_report(report_path.read_text(encoding="utf-8"), records, plan, session, prior)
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
