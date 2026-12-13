# Research Gandalf

A research skill for Claude Code and Codex. Ask a technical question; it plans the research, runs documentation, code, discussion and web workers in parallel, checks their evidence, and writes a cited Markdown report with the evidence behind every conclusion.

```text
/research-gandalf Should we use SQLite with FTS5 or a JSON-file store for session history?
```

The answer comes first, then findings cited as `[EV-007]`, conflicts with their scope, unresolved questions and how the run went. Every cited ID resolves to an evidence record with its source, revision and a verbatim excerpt.

## Requirements

Tested on macOS with:

- Claude Code 2.1.346 and codex-cli 0.171.0 (either is enough)
- Python 3.14 (scripts use the standard library only)
- git
- `gh`, logged in, for GitHub research (optional; without it GitHub becomes a recorded gap)

## Install

```bash
git clone https://github.com/isenthamiz/research-gandalf.git
cd research-gandalf
python3 scripts/install.py            # both hosts; or --host claude / --host codex
```

| Host | What gets installed |
| --- | --- |
| Claude Code | `~/.claude/skills/research-gandalf` and `~/.claude/agents/gandalf-*.md`, as links into the checkout |
| Codex | `~/.agents/skills/research-gandalf` as a link; `~/.codex/agents/gandalf-*.toml` as copies |

The installer never overwrites a file it did not install. `--dry-run` shows what it would do; `--uninstall` removes only its own files. Start a new Claude Code or Codex session afterwards so it picks up the skill.

**Updating:** `git pull`, then rerun `python3 scripts/install.py`. Claude Code and the Codex skill follow the links automatically. Codex cannot spawn symlinked agent files, so its agents are copies, and the installer refreshes them.

## Research

Open Claude Code or Codex in the repository your question is about (verified from a repository other than this checkout), and ask:

| Host | Invoke |
| --- | --- |
| Claude Code | `/research-gandalf <question>` |
| Codex | `$research-gandalf <question>` |

Verified runs used these invocations headless (`claude -p`, `codex exec`, below); the interactive commands are the same text typed into a session.

Optional flags after the question (defaults verified; overrides not yet exercised in a verified run):

| Flag | Effect | Default |
| --- | --- | --- |
| `--confirm` | Show the plan and wait for approval before workers start | Show and continue |
| `--workers N` | Concurrent workers | 4 |
| `--rounds N` | Rounds, including the first | 3 |
| `--fetches N` | Total source fetches | 40 |

**Permissions.** Workers search the web, fetch pages, run `gh` read-only and read the current repository. Approve those when asked, or allow them up front. In Codex, live research needs web search and network access, for example `codex --sandbox workspace-write -c web_search='"live"' -c sandbox_workspace_write.network_access=true`. A worker that is refused a tool records the gap rather than guessing.

**Privacy.** The current repository is read as a local source and cited as `path#Lnn` at its commit. Its code and identifiers are kept out of web searches.

### Output

Each run writes a session at the root of the current repository (or in the current directory outside a repository):

```text
.research/<timestamp>-<question-slug>/
  plan.json       question, assignments, sources available, rounds, gaps
  evidence.json   one record per claim and source, with the verifier's decision
  report.md       the cited report
  work/           worker outputs and review decisions
```

`.research/` is added to the repository's local `.git/info/exclude`, so it never shows up in `git status` and no tracked file changes. Check a session at any time:

```bash
python3 ~/.claude/skills/research-gandalf/scripts/validate.py .research/<session>   # or ~/.agents/skills/... with Codex only
```

### Running headless

Both hosts can run research non-interactively. Pre-approve the tools workers need:

```bash
claude -p "/research-gandalf <question>" \
  --allowedTools "Read,Grep,Glob,Write,Edit,Agent,WebSearch,WebFetch,Bash(python3:*),Bash(gh:*),Bash(git:*)"

codex exec --sandbox workspace-write \
  -c web_search='"live"' -c sandbox_workspace_write.network_access=true \
  "\$research-gandalf <question>" < /dev/null
```

## Known limitations

- **Personal environment only.** Work sources (internal wikis, tickets, private MCP servers) are not supported yet.
- **Codex model.** The `model` in `~/.codex/config.toml` must be available to your account, for spawned workers too. Pass `-m <model>` if it is not.
- **Codex agents are copies.** After `git pull`, rerun the installer or Codex keeps the old worker briefs.
- **Validation is local.** `validate.py` checks that local sources exist at the cited lines and that URLs are well formed; it does not re-fetch URLs. The verifier re-opens key sources during the run.
- **Fetch counts are self-reported** by workers against the budget.
- **No history across sessions yet.** Each session stands alone in the repository it ran in; search, resume and follow-up research are planned (see [roadmap](docs/roadmap.md)).
- Verified on macOS only.

## How it works

The host runs the skill. The main session is the orchestrator: it plans, dispatches four worker subagents, merges their evidence through `session.py` as the only writer, verifies it, and writes the report. See [docs/design.md](docs/design.md) for the architecture and decisions, and [docs/roadmap.md](docs/roadmap.md) for what comes next.

## Development

```bash
python3 scripts/build_wrappers.py     # after editing agents/ or the worker contract
python3 scripts/install.py            # refresh installed Codex copies
python3 -m unittest discover tests    # includes the wrapper freshness check
```

Role briefs in `agents/` are the source of truth; `hosts/` and `skills/research-gandalf/roles/` are generated. The acceptance scenarios and the exact commands used to verify each host are in [tests/acceptance/](tests/acceptance/): a sandbox fixture run with no network access ([retry-policy.md](tests/acceptance/retry-policy.md)) and live runs ([live-runs.md](tests/acceptance/live-runs.md)). `tests/acceptance/audit_run.py` audits a run's log on either host.
