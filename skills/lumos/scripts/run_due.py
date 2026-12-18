"""Run due watches through their saved host and record their scheduling outcome."""

import fcntl
import os
import shlex
import shutil
import subprocess
import sys
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone

import library
import session
import watch


@contextmanager
def batch_lock():
    # Keep the file in place so overlapping processes always lock the same inode.
    path = watch.folder() / ".run-due.lock"
    with open(path, "a", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW, 0o600)) as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
        else:
            yield lock.fileno()


def schedule_after(saved, now, outcome):
    schedule = saved["schedule"]
    anchor = saved.get("schedule_day") or datetime.fromisoformat(saved["created"]).day
    regular = datetime.fromisoformat(saved.get("regular_due") or saved["next_due"])
    while regular <= now:
        regular = watch.next_due(regular, schedule, anchor)
    if outcome == "incomplete" and not saved.get("regular_due"):
        return {"regular_due": regular.isoformat(), "next_due": (now + timedelta(days=1)).isoformat()}
    return {"regular_due": None, "next_due": regular.isoformat()}


def host_arguments(host, sandbox, prompt, report_root):
    """Match the headless permissions documented in the README."""
    if host == "codex":
        return ["-a", "never", "exec", "--ignore-user-config", "--disable", "apps", "--disable", "plugins",
                "--ephemeral", "--skip-git-repo-check", "--sandbox", "workspace-write",
                "--add-dir", str(report_root), "-c",
                'web_search="disabled"' if sandbox else 'web_search="live"',
                "-c", f"sandbox_workspace_write.network_access={str(not sandbox).lower()}", prompt]

    tools = "Read,Grep,Glob,Write,Edit,Agent,Bash"
    allowed = "Read,Grep,Glob,Write,Edit,Agent,Bash(python3:*),Bash(git:*)"
    if not sandbox:
        tools += ",WebSearch,WebFetch"
        allowed += ",WebSearch,WebFetch,Bash(gh:*)"
    return ["--add-dir", str(report_root), "--permission-mode", "dontAsk",
            "--setting-sources", "", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--tools", tools, "--allowedTools", allowed, "-p", prompt]


def host_command(saved, check):
    host = saved["host"]
    if host not in ("codex", "claude"):
        raise ValueError("unknown saved host")
    executable = shutil.which(host)
    if not executable:
        raise ValueError(f"{host} CLI is unavailable")
    prefix = "$lumos" if host == "codex" else "/lumos"
    prompt = f"{prefix} watch continue-due {shlex.quote(str(check))}"
    return [executable, *host_arguments(host, saved["environment"] == "sandbox", prompt, library.root())]


def run_host(saved, check, lock_fd):
    env = dict(os.environ, LUMOS_HOME=str(library.root().parent))
    # Keep the batch lock alive if the parent exits while the host is still running.
    with (check / "work" / "host.log").open("w", encoding="utf-8") as log:
        subprocess.run(host_command(saved, check), cwd=check, env=env, stdin=subprocess.DEVNULL,
                       stdout=log, stderr=subprocess.STDOUT, pass_fds=(lock_fd,), check=True,
                       timeout=1800)


def process(saved, now, lock_fd):
    plan = {"watch_id": saved["id"], "baseline": saved["baseline"],
            "environment": saved["environment"]}
    check = None
    outcome = "incomplete"
    reason = None
    try:
        # Keep a session for diagnostics even if the configured executable is missing.
        check = session.start_watch_check(saved["id"], saved["host"], scheduled=True)
        run_host(saved, check, lock_fd)
        published_plan, _, published_outcome = session.published_watch_result(check)
        if not published_plan.get("scheduled") or any(published_plan.get(k) != v for k, v in plan.items()):
            raise ValueError("published check does not match the scheduled watch")
        outcome = published_outcome
        if outcome == "incomplete":
            reason = "The check report has partial coverage."
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, SystemExit) as exc:
        reason = str(exc)
    with library.locked():
        _, current = watch.get_watch(saved["id"])
        if check:
            manifest = library.manifest(check, running=True)
            if outcome == "incomplete" and not library.manifest(check):
                failed_plan = watch.read_object(check / "plan.json")
                failed_plan["gaps"].append({"source": saved["host"],
                                            "reason": "The headless host did not publish a validated report."})
                library.save(check / "plan.json", failed_plan)
            if manifest:
                library.save(check / "session.json", dict(manifest, state="failed", ended=library.now()))
        if current == saved:
            outcome = watch.record_result(check, plan, now.isoformat(), outcome,
                                          schedule_after(saved, now, outcome))
        else:
            outcome = "stale"
    result = {"id": saved["id"], "outcome": outcome}
    if reason:
        result["reason"] = reason
    if check and outcome in ("changed", "incomplete") and library.manifest(check):
        result["report"] = str(check / "report.html")
    return result


def run(fake_date=None):
    if fake_date:
        day = date.fromisoformat(fake_date)
        # Compare calendar dates in UTC and make any time on the test date eligible.
        now = datetime.combine(day, time.max, timezone.utc)
    else:
        now = datetime.now(timezone.utc)
    if not watch.folder().is_dir():
        return []
    with batch_lock() as lock_fd:
        if lock_fd is None:
            return []
        results = []
        for path in sorted(watch.folder().glob("*.json")):
            try:
                saved = watch.read_object(path)
                if saved["id"] != path.stem:
                    raise ValueError("watch ID does not match filename")
                if saved["state"] != "active" or not saved["next_due"]:
                    continue
                if fake_date and saved["environment"] != "sandbox":
                    continue
                if datetime.fromisoformat(saved["next_due"]) <= now:
                    results.append(process(saved, now, lock_fd))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                print(f"Watch {path.stem}: {exc}", file=sys.stderr)
                results.append({"id": path.stem, "outcome": "error", "reason": str(exc)})
        return results
