#!/usr/bin/env python3
"""Install Research Gandalf by linking this checkout into each host's discovery directories.

  Claude Code: ~/.claude/skills/research-gandalf, ~/.claude/agents/gandalf-*.md
  Codex:       ~/.agents/skills/research-gandalf, ~/.codex/agents/gandalf-*.toml

Links point back at this checkout, so `git pull` plus scripts/build_wrappers.py updates
an installed copy. Existing files are never replaced unless they are links into this checkout.

Usage: install.py [--host claude|codex|all] [--uninstall] [--dry-run]
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "research-gandalf"
SKILL_HOME = {"claude": ".claude/skills", "codex": ".agents/skills"}
AGENT_HOME = {"claude": ".claude/agents", "codex": ".codex/agents"}
AGENT_SOURCE = {"claude": ROOT / "hosts" / "claude" / "agents", "codex": ROOT / "hosts" / "codex" / "agents"}


def planned_links(host, home):
    """Return [(link, target)] for one host."""
    links = [(home / SKILL_HOME[host] / SKILL.name, SKILL)]
    for target in sorted(AGENT_SOURCE[host].glob("gandalf-*")):
        links.append((home / AGENT_HOME[host] / target.name, target))
    return links


def ours(link):
    return link.is_symlink() and link.resolve().is_relative_to(ROOT)


def install(links, dry_run):
    conflicts = [link for link, target in links if (link.exists() or link.is_symlink()) and not ours(link)]
    if conflicts:
        for link in conflicts:
            print(f"conflict: {link} exists and is not a link into {ROOT}")
        print("nothing installed; move those files aside and rerun")
        return 1
    for link, target in links:
        if ours(link) and link.resolve() == target.resolve():
            print(f"ok       {link}")
            continue
        print(f"link     {link} -> {target}")
        if not dry_run:
            link.parent.mkdir(parents=True, exist_ok=True)
            if link.is_symlink():
                link.unlink()
            link.symlink_to(target, target_is_directory=target.is_dir())
    return 0


def uninstall(links, home, host, dry_run):
    # Also remove links to agents that no longer exist in the checkout.
    extra = [p for p in (home / AGENT_HOME[host]).glob("gandalf-*") if ours(p)]
    for link in {link for link, _ in links} | set(extra):
        if ours(link):
            print(f"remove   {link}")
            if not dry_run:
                link.unlink()
        elif link.exists():
            print(f"skip     {link} (not a link into this checkout)")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Link Research Gandalf into Claude Code and Codex.")
    parser.add_argument("--host", choices=("claude", "codex", "all"), default="all")
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="print actions without changing anything")
    parser.add_argument("--home", type=Path, default=Path.home(), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    hosts = ("claude", "codex") if args.host == "all" else (args.host,)
    status = 0
    for host in hosts:
        links = planned_links(host, args.home)
        if not args.uninstall and len(links) == 1:
            print(f"{host}: no generated agents found; run scripts/build_wrappers.py first")
            return 1
        print(f"[{host}]")
        if args.uninstall:
            status |= uninstall(links, args.home, host, args.dry_run)
        else:
            status |= install(links, args.dry_run)
    return status


if __name__ == "__main__":
    sys.exit(main())
