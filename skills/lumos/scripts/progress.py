"""Optional usage observations. Never persist credentials or raw host events."""

import json
import os
import subprocess
import sys
import time
from datetime import datetime

import library


def codex():
    # Bound the lifetime of the stdio client even if the server doesn't reply.
    with subprocess.Popen(
        ["codex", "app-server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    ) as proc:
        try:

            def send(message):
                print(json.dumps(message), file=proc.stdin, flush=True)

            send(
                {
                    "id": 1,
                    "method": "initialize",
                    "params": {"clientInfo": {"name": "lumos", "version": "1"}},
                }
            )
            for line in proc.stdout:
                message = json.loads(line)
                if message.get("id") == 1:
                    send({"method": "initialized"})
                    send({"id": 2, "method": "account/rateLimits/read", "params": {}})
                elif message.get("id") == 2:
                    limits = message["result"]["rateLimits"]
                    print(json.dumps({k: limits[k] for k in ("primary", "secondary") if limits.get(k)}))
                    return
        finally:
            proc.kill()


def observe(plan):
    if plan["environment"] != "personal":
        return {}
    host = os.getenv("LUMOS_USAGE")
    try:
        if host == "codex":
            raw = subprocess.check_output(
                [sys.executable, __file__, "codex"], timeout=5, stderr=subprocess.DEVNULL
            )
            data = json.loads(raw)
            return {
                str(v["windowDurationMins"]): [v["usedPercent"], v.get("resetsAt")]
                for v in data.values()
            }
        if host == "claude":
            data = json.loads((library.root() / ".usage.json").read_text())
            if 0 <= time.time() - data["time"] <= 120:
                return data["windows"]
    except (OSError, ValueError, KeyError, AttributeError, TypeError, subprocess.SubprocessError):
        pass
    return {}


def usage(state, readings, timestamp):
    lines = []
    initial = "baseline" not in state
    base = state.setdefault("baseline", {})
    source = os.environ.get("LUMOS_USAGE")
    same_source = state.setdefault("host", source) == source
    for key, label in (("10080", "Weekly"), ("300", "Five-hour")):
        try:
            value, reset = readings[key]
            if type(value) not in (int, float) or not 0 <= value <= 100:
                continue
            if reset is not None and (type(reset) not in (int, float) or not reset > timestamp):
                continue
        except (KeyError, TypeError, ValueError):
            continue
        if initial:
            base[key] = [value, reset]
        line = f"{label} {value:g}% used · {100 - value:g}% remaining"
        if same_source and reset and key in base and base[key][1] == reset and not initial:
            line += f" · {value - base[key][0]:+g} percentage points on account"
        alerts = state.setdefault("alerts", {})
        threshold = 95 if value >= 95 else 80 if value >= 80 else 0
        bucket = f"{key}/{reset}"
        if threshold > alerts.get(bucket, 0):
            alerts[bucket] = threshold
            line += f" · warning: {threshold}% threshold"
        lines.append(line)
    return lines


def snapshot(path, plan, stage, active):
    timestamp = time.time()
    elapsed = max(0, int(timestamp - datetime.fromisoformat(plan["created"]).timestamp()))
    minutes, seconds = divmod(elapsed, 60)
    duration = (
        f"{minutes:02}:{seconds:02}"
        if minutes < 60
        else f"{minutes // 60:02}:{minutes % 60:02}:{seconds:02}"
    )
    print(f"{stage} · {duration} elapsed · {active} agents active")
    cache = path / "progress.json"
    try:
        state = json.loads(cache.read_text()) if cache.exists() else {}
        for line in usage(state, observe(plan), timestamp):
            print(line)
        library.save(cache, state)
    except (OSError, ValueError, TypeError):
        pass


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["codex"]:
        codex()
    elif sys.argv[1:] == ["claude"]:
        limits = json.load(sys.stdin).get("rate_limits") or {}
        windows = {
            key: [limits[k].get("used_percentage"), limits[k].get("resets_at")]
            for k, key in (("five_hour", "300"), ("seven_day", "10080"))
            if limits.get(k)
        }
        library.root().mkdir(mode=0o700, parents=True, exist_ok=True)
        library.save(library.root() / ".usage.json", {"time": time.time(), "windows": windows})
