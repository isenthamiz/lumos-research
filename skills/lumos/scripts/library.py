"""Private, per-user Lumos archive. Only published manifests participate in pruning."""

import fcntl
import json
import os
import re
import shutil
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import editorial

ID = re.compile(r"\d{8}-\d{6}-[a-z0-9-]+-[a-f0-9]{12}")
ENVIRONMENTS = ("personal", "sandbox")
LIMIT = 30


def root():
    home = Path(os.environ.get("LUMOS_HOME", Path.home() / ".lumos"))
    if not home.is_absolute() or ".." in home.parts:
        raise ValueError("LUMOS_HOME must be an absolute directory without traversal")
    return home / "report"


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic(path, text):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(text)
            f.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def save(path, data):
    atomic(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def initialize(name, plan):
    folder = root() / plan["environment"]
    if any(p.is_symlink() for p in (folder, root(), root().parent)):
        raise ValueError("refusing a symlinked library")
    session = folder / name
    session.mkdir(mode=0o700, parents=True)
    (session / "work").mkdir(mode=0o700)
    repo = plan["repository"]
    save(
        session / "session.json",
        {
            "owner": "lumos",
            "version": 1,
            "id": name,
            "environment": folder.name,
            "state": "running",
            "created": plan["created"],
            "pinned": False,
            "baseline": False,
            "project": Path(repo["root"]).name if repo else "Unassigned",
        },
    )
    return session


@contextmanager
def locked():
    if root().is_symlink() or root().parent.is_symlink():
        raise ValueError("refusing a symlinked library")
    with open(
        root() / ".lock", "a", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW, 0o600)
    ) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def manifest(path, running=False):
    if (
        path.parent.parent != root()
        or path.parent.name not in ENVIRONMENTS
        or not ID.fullmatch(path.name)
        or any(
            p.is_symlink()
            for p in (
                root().parent,
                root(),
                path.parent,
                path,
                path / "session.json",
                path / "report.html",
            )
        )
    ):
        return None
    try:
        m = json.loads((path / "session.json").read_text(encoding="utf-8"))
        if not isinstance(m, dict) or any(
            m.get(k) != v
            for k, v in {
                "owner": "lumos",
                "version": 1,
                "id": path.name,
                "environment": path.parent.name,
            }.items()
        ):
            return None
        if type(m.get("pinned")) is not bool or not isinstance(m.get("project"), str):
            return None
        if type(m.get("baseline", False)) is not bool:
            return None
        if not isinstance(m.get("created"), str) or datetime.fromisoformat(m["created"]).tzinfo is None:
            return None
        if running:
            return m if m.get("state") == "running" else None
        if (
            m.get("state") not in ("completed", "partial")
            or not (path / "report.html").is_file()
            or not all(isinstance(m.get(k), str) and m[k] for k in ("title", "summary", "published"))
            or not isinstance(m.get("topics"), list)
            or not all(isinstance(t, str) for t in m["topics"])
        ):
            return None
        if not m["project"].strip() or not all(t.strip() for t in m["topics"]):
            return None
        if not all(m[k].strip() for k in ("title", "summary")):
            return None
        if datetime.fromisoformat(m["published"]).tzinfo is None:
            return None
        return m
    except (ValueError, OSError):
        return None


def entries():
    results = {}
    for env in ENVIRONMENTS:
        folder = root() / env
        if folder.is_dir() and not folder.is_symlink():
            for path in folder.iterdir():
                data = manifest(path)
                if data:
                    results[path] = data
                elif ID.fullmatch(path.name) and (path.is_symlink() or (path / "report.html").exists()):
                    print("Skipped unrecognized report", path.name, file=sys.stderr)
    return results


def set_baseline(path, enabled):
    """Protect or release a published report without changing the user's pin."""
    with locked():
        set_baseline_locked(path, enabled)


def set_baseline_locked(path, enabled):
    """Update protection within a larger transaction holding the library lock."""
    if type(enabled) is not bool:
        raise ValueError("expected a boolean baseline flag")
    data = manifest(path)
    if not data:
        raise ValueError("expected a published Lumos report")
    if data.get("baseline", False) != enabled:
        save(path / "session.json", dict(data, baseline=enabled))


def _protected(data):
    return data["pinned"] or data.get("baseline", False)


def rebuild(items, newest=None):
    ordered = sorted(items, key=lambda p: (p == newest, items[p]["published"], p.name), reverse=True)
    victims = []
    if newest:
        candidates = [p for p in ordered if p.parent == newest.parent and not _protected(items[p])]
        victims = candidates[LIMIT:]
    atomic(root() / "index.html", editorial.archive([items[p] for p in ordered if p not in victims]))
    for path in victims:
        if manifest(path) != items[path] or _protected(items[path]):
            print("Skipped changed report", path.name, file=sys.stderr)
            continue
        try:
            shutil.rmtree(path)
        except OSError as exc:
            print("Cleanup deferred:", exc, file=sys.stderr)


def pin(name, enabled):
    with locked():
        items = entries()
        matches = [p for p in items if p.name == name]
        if len(matches) != 1:
            raise ValueError("unknown or ambiguous report ID")
        path = matches[0]
        items[path]["pinned"] = enabled
        save(path / "session.json", items[path])
        rebuild(items)
        print("Pinned" if enabled else "Unpinned", name)


def publish(path, html, article, partial):
    with locked():
        m = manifest(path, running=True)
        if not m:
            raise ValueError("expected a running Lumos session")
        save(path / "article.json", article)
        atomic(path / "report.html", html)
        m.update(
            state="partial" if partial else "completed",
            published=now(),
            title=article["title"],
            summary=article["answer"]["text"],
            topics=article.get("topics", []),
        )
        save(path / "session.json", m)
        try:
            items = entries()
            if path not in items:
                raise ValueError("published manifest unavailable")
            rebuild(items, path)
        except (OSError, ValueError) as exc:
            print("Archive update deferred:", exc, file=sys.stderr)
    work = path / "work"
    if work.is_dir() and not work.is_symlink():
        shutil.rmtree(work, ignore_errors=True)
    print(m["state"], path / "report.html")
