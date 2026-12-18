#!/usr/bin/env python3
"""Opt in to background watch checks on macOS, or remove the Lumos LaunchAgent."""

import argparse
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "lumos" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import library

LABEL = "io.lumos-research.watch-run-due"
LAUNCHCTL = "/bin/launchctl"


def job_config():
    library_home = library.root().parent
    entries = os.environ.get("PATH", os.defpath).split(os.pathsep)
    path = os.pathsep.join(dict.fromkeys(entry for entry in entries if Path(entry).is_absolute()))
    return {
        "Label": LABEL,
        "ProgramArguments": [str(Path(sys.executable).absolute()), str(SCRIPTS / "watch.py"),
                             "run-due", "--notify"],
        "EnvironmentVariables": {"PATH": path, "LUMOS_HOME": str(library_home)},
        "StartCalendarInterval": {"Hour": 9, "Minute": 0},
    }


def preview(job):
    from run_due import host_arguments

    command = shlex.join(job["ProgramArguments"])
    print("Every day at 09:00 local time, while you have a macOS login session.")
    print(command)
    print("Job environment")
    for name, value in job["EnvironmentVariables"].items():
        print(f"  {name}={shlex.quote(value)}")
    report_root = Path(job["EnvironmentVariables"]["LUMOS_HOME"]) / "report"
    for host in ("codex", "claude"):
        executable = shutil.which(host) or host
        prompt = ("$lumos" if host == "codex" else "/lumos") + " watch continue-due <session>"
        for environment in ("personal", "sandbox"):
            args = host_arguments(host, environment == "sandbox", prompt, report_root)
            print(f"{host} ({environment})")
            print("  " + shlex.join([executable, *args]))
    print("Codex uses file reads and workspace writes, shell commands and research agents. "
          "The personal run also enables web search and shell network access. "
          "The Claude Code commands above list the permitted tools and shell command patterns.")


def launchctl(*args, check=True):
    return subprocess.run([LAUNCHCTL, *args], check=check, capture_output=True, text=True)


def uninstall(path, domain):
    if path.is_symlink():
        raise ValueError("refusing a symlinked LaunchAgent")
    if not path.exists():
        print("The Lumos LaunchAgent is already absent.")
        return
    with path.open("rb") as file:
        job = plistlib.load(file)
    args = job.get("ProgramArguments", [])
    if (job.get("Label") != LABEL or not isinstance(args, list) or len(args) != 4
            or args[-2:] != ["run-due", "--notify"]
            or Path(args[1]).parts[-4:] != ("skills", "lumos", "scripts", "watch.py")):
        raise ValueError(f"refusing to remove an unrecognized LaunchAgent at {path}")
    target = f"{domain}/{LABEL}"
    result = launchctl("bootout", target, check=False)
    if result.returncode and launchctl("print", target, check=False).returncode == 0:
        raise ValueError(result.stderr.strip() or "could not unload the Lumos LaunchAgent")
    path.unlink()
    print("Removed the Lumos LaunchAgent.")


def install(path, domain):
    if path.exists() or path.is_symlink():
        raise ValueError(f"a LaunchAgent already exists at {path}")
    job = job_config()
    preview(job)
    try:
        confirmed = input("Type yes to install this job: ")
    except EOFError:
        confirmed = ""
    if confirmed.strip().lower() != "yes":
        print("Installation cancelled.")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    data = plistlib.dumps(job)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
        try:
            file.write(data)
        except OSError:
            path.unlink()
            raise
    try:
        launchctl("bootstrap", domain, str(path))
    except (OSError, subprocess.CalledProcessError):
        path.unlink()
        raise
    print(f"Installed the Lumos LaunchAgent at {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--preview", action="store_true")
    action.add_argument("--uninstall", action="store_true")
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        parser.exit(1, "The Lumos LaunchAgent requires macOS.\n")
    path = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    domain = f"gui/{os.getuid()}"
    try:
        if args.preview:
            preview(job_config())
        elif args.uninstall:
            uninstall(path, domain)
        else:
            install(path, domain)
    except (OSError, ValueError, TypeError, plistlib.InvalidFileException, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", None) or str(exc)
        parser.exit(1, f"Lumos LaunchAgent: {detail.strip()}\n")


if __name__ == "__main__":
    main()
