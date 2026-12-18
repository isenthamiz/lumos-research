"""Notify without putting private watch data in macOS Notification Center."""

import subprocess
import sys


MESSAGES = {
    "changed": "A watched answer changed. Open Lumos to review it.",
    "incomplete": "A watch check is incomplete. Open Lumos to review its status.",
}


def notify(results):
    if sys.platform != "darwin":
        print("Watch notifications require macOS.", file=sys.stderr)
        return
    outcomes = {r["outcome"] for r in results}
    for outcome, message in MESSAGES.items():
        if outcome not in outcomes:
            continue
        try:
            subprocess.run(
                ["/usr/bin/osascript", "-e", f'display notification "{message}" with title "Lumos"'],
                capture_output=True, check=True, timeout=15,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"Lumos notification delivery failed: {exc}", file=sys.stderr)
