# Lumos

A research skill for Claude Code and Codex. Ask a technical question; it plans the research, runs documentation, code, discussion and web workers in parallel, has an independent reviewer check their evidence, and writes a standalone HTML report with the evidence behind every conclusion.

```text
/lumos Should we use SQLite with FTS5 or a JSON-file store for session history?
```

Progress stays in chat. The article opens with the answer, then shows findings with clickable citations, conflicts in context and unresolved questions. Every cited ID resolves to an evidence record with its source, revision and a verbatim excerpt.

## Requirements

Tested on macOS with:

- Claude Code 2.1.348 and codex-cli 0.171.0 (either is enough)
- Python 3.14 (scripts use the standard library only)
- git
- `gh`, logged in, for GitHub research (optional; without it GitHub becomes a recorded gap)

## Install

```bash
git clone https://github.com/isenthamiz/lumos-research.git
cd lumos-research
python3 scripts/install.py            # both hosts; or --host claude / --host codex
```

| Host | What gets installed |
| --- | --- |
| Claude Code | `~/.claude/skills/lumos` and `~/.claude/agents/lumos-*.md`, as links into the checkout |
| Codex | `~/.agents/skills/lumos` as a link; `~/.codex/agents/lumos-*.toml` as copies |

The installer never overwrites a file it did not install. `--dry-run` shows what it would do; `--uninstall` removes only its own files. Start a new Claude Code or Codex session afterwards so it picks up the skill.

**Updating:** `git pull`, then rerun `python3 scripts/install.py`. Claude Code and the Codex skill follow the links automatically. Codex cannot spawn symlinked agent files, so its agents are copies, and the installer refreshes them.

## Research

Open Claude Code or Codex in the repository your question is about (verified from a repository other than this checkout), and ask:

| Host | Invoke |
| --- | --- |
| Claude Code | `/lumos <question>` |
| Codex | `$lumos <question>` |

Verified runs used these invocations headless (`claude -p`, `codex exec`, below); the interactive commands are the same text typed into a session.

Optional flags after the question (defaults verified; overrides not yet exercised in a verified run):

| Flag | Effect | Default |
| --- | --- | --- |
| `--profile <name>` | Use this research profile | Lumos picks one that fits, or none |
| `--confirm` | Show the plan and wait for approval before workers start | Show and continue |
| `--workers N` | Concurrent workers | 4 |
| `--rounds N` | Rounds, including the first | 3 |
| `--fetches N` | Total source fetches | 40 |

**Profiles.** A profile adapts the research to one kind of question: what to ask, which sources count and what the report must cover. The plan message names the profile in use. A question that fits no profile gets a general run. Built in so far:

- `engineering`: how software behaves, or which technical approach to take.
- `purchases`: which product to buy, compared against your budget, must-haves and region.
- `trends`: how adoption and maintenance are changing and how much confidence to place in a forecast.
- `travel`: which trip fits your dates, budget, party, mobility needs and entry requirements.
- `learning`: what to study, in what order and which materials fit your goals and available time.
- `decision-review`: whether the reasons for a past decision still hold.
- `parenting`: age-specific guidance and family experiences, with stricter evidence for health and safety.

**Permissions.** Workers search the web, fetch pages, run `gh` read-only and read the current repository. Approve those when asked, or allow them up front. In Codex, live research needs web search and network access, for example `codex --sandbox workspace-write -c web_search='"live"' -c sandbox_workspace_write.network_access=true`. A worker that is refused a tool records the gap rather than guessing.

**Privacy.** The current repository is read as a local source and cited as `path#Lnn` at its commit. Its code and identifiers are kept out of web searches. Workers are told to search with general details only, such as "toddler" or "under $800", and to leave out people's names, exact birth dates, addresses and health details.

### Output

Open `~/.lumos/report/index.html` to search by title, topic or summary and filter by project, dates and environment. Personal opens by default. For local fixture testing, append `--env sandbox --fixtures <absolute-directory>`. Sandbox workers use only local fixtures.

```text
~/.lumos/report/<personal-or-sandbox>/<report-id>/
  report.html     standalone article, with embedded styles and interactive references
  article.json    structured answer used to render the report (new publications only)
  session.json    archive metadata, pin state and baseline protection
  plan.json       question, assignments, coverage and gaps
  evidence.json   claims, source locations and verification decisions
  progress.json   local quota baselines and warning state
```

The host needs write access to `~/.lumos/report`. Create that folder first and use `--add-dir "$HOME/.lumos/report"` with Codex or Claude Code when necessary. Set `LUMOS_HOME` to an isolated absolute directory for tests. Older project-local sessions stay untouched. Successful publication removes scratch files. Failed sessions retain diagnostics.

The library keeps **pinned reports and protected baselines** independently. Each publication, including a partial report, keeps the newest 30 other reports in that environment and deletes older eligible directories with their evidence. Releasing a baseline leaves any user pin intact. Pin important reports with `$lumos pin <report-id>` or `/lumos pin <report-id>`. Use `unpin` to reverse it. Refresh the index after a change. Only share the standalone HTML after reviewing its question, excerpts and links.

Validate a session with `python3 ~/.agents/skills/lumos/scripts/validate.py <absolute-session-directory>` (Claude Code uses `~/.claude/skills`).

### Progress and optional usage

The orchestrator posts elapsed time, active workers and observed milestones. Hosts that cannot stream worker actions show the assigned task and update when a result arrives. Long waits refresh about once per minute when timed waits are available.

Usage is opt-in. Set the environment variable in the host launching the skill and ensure it reaches subprocesses.

- Codex: `LUMOS_USAGE=codex` enables a short-lived `codex app-server` account query at updates. It uses existing sign-in and requires network access.
- Claude Code: `LUMOS_USAGE=claude` reads a local cache. To populate it, pass the status line JSON on stdin to `python3 ~/.claude/skills/lumos/scripts/progress.py claude` from your existing status line command, preserving its normal output. The helper stores only the two usage windows and observation time. No settings are changed automatically.

Unavailable readings are omitted. Claude snapshots expire after two minutes. Account changes can include concurrent work. Warnings at 80% and 95% do not stop research. Sandbox skips quota probes.

### Running headless

Both hosts can run research non-interactively. Create the library first and grant write access to that directory.

```bash
mkdir -p "$HOME/.lumos/report"
claude --add-dir "$HOME/.lumos/report" -p "/lumos <question>" \
  --allowedTools "Read,Grep,Glob,Write,Edit,Agent,WebSearch,WebFetch,Bash(python3:*),Bash(gh:*),Bash(git:*)"

codex exec --add-dir "$HOME/.lumos/report" --sandbox workspace-write \
  -c web_search='"live"' -c sandbox_workspace_write.network_access=true \
  "\$lumos <question>" < /dev/null
```

Watch checks use the same headless research tools. They start in the private check directory and receive the saved repository path in the plan. The scheduled Codex command uses workspace-write with approvals set to never, skips user configuration, and disables apps and plugins. The scheduled Claude Code command runs with `dontAsk`, an empty MCP configuration and this tool list:

| Environment | Claude Code allowed tools | Codex research access |
| --- | --- | --- |
| Personal | Read, Grep, Glob, Write, Edit, Agent, WebSearch, WebFetch, and Bash for `python3`, `git` and `gh` | File reads, workspace writes, shell, agents, web search and shell network access |
| Sandbox | Read, Grep, Glob, Write, Edit, Agent, and Bash for `python3` and `git` | File reads, workspace writes, shell and agents. Web search and shell network access are disabled |

The skill uses only local fixtures for sandbox research. Record refused tools or unavailable sources as gaps.

## Watches

Start with a complete report that has `article.json`. Rerun the question if the report is partial or predates structured answers. Use `/lumos` in Claude Code in place of `$lumos`.

```text
$lumos watch <report-id> Check weekly. I need two drive bays and want to know if a quieter model drops below £400.
$lumos watch list
$lumos watch check <watch-id>
$lumos watch run-due
$lumos watch pause <watch-id>
$lumos watch resume <watch-id>
$lumos watch stop <watch-id>
```

Review the proposed must-haves and change criteria in chat. Only confirmation creates a private JSON file under `~/.lumos/watches/` and protects the baseline. Each watch keeps the confirmed checklist, original question and profile, repository context, host and check budget (default 4 workers, 2 rounds and 20 fetches).

Daily, weekly and monthly schedules start at confirmation or resume in UTC. Monthly dates clamp to the last day of a shorter month. The list shows last checked, next due and last result. Run a check manually from the host that created the watch. It uses the saved checklist, assignments and budget to research a fresh answer and reopens earlier sources where available. Each round receives independent review. A complete check that finds a checklist change cites both runs and becomes the new protected baseline. Unchanged and incomplete checks keep comparing against the last reported baseline. Run `watch run-due` to process active watches whose due date has passed. This launches each check on its saved host using the installed CLI and its existing sign-in. If the host is unavailable or coverage is incomplete, the watch keeps its baseline and retries once the next day. Missed dates produce one check, and monthly dates return to the original day when the month allows it. A sandbox replay can use `watch run-due --date YYYY-MM-DD` to select a UTC date.

Pausing skips missed dates and retains protection. Stopping is permanent and releases protection when no active or paused watch still uses the report. User pins are independent.

### Optional macOS background checks

Install the job from a checkout you keep on disk, with Lumos installed in each host you use. Keep the saved hosts signed in and on your terminal's PATH.

```bash
python3 scripts/install_launchd.py --preview
python3 scripts/install_launchd.py
python3 scripts/install_launchd.py --uninstall
```

The installer shows the exact job command and both hosts' tool settings. Type `yes` to install. The LaunchAgent runs `watch.py run-due --notify` daily at 09:00 local time in your macOS login session. Each new date uses the existing missed-run and retry rules. Uninstalling removes the job and leaves the private watch library intact.

Changed and incomplete checks use generic macOS notifications. If macOS suppresses banners, check Notification settings and use `watch list` for status. Unchanged checks update the last checked time silently.

## Known limitations

- **Personal and sandbox only.** Work sources (internal wikis, tickets, private MCP servers) are not supported yet.
- **Codex model.** The `model` in `~/.codex/config.toml` must be available to your account, for spawned workers too. Pass `-m <model>` if it is not.
- **Codex agents are copies.** After `git pull`, rerun the installer or Codex keeps the old worker briefs.
- **Validation is local.** `validate.py` checks that local sources exist at the cited lines and that URLs are well formed; it does not re-fetch URLs. The reviewer re-opens key sources during the run.
- **The reviewer is verified in sandbox mode only.** Both hosts ran one-round and two-round research with it. Live personal research with the reviewer has not been run yet.
- **Fetch counts are self-reported** by workers against the budget.
- The archive supports browsing and search. Resuming a previous run is still deferred.
- Verified on macOS only.

## How it works

The host runs the skill. The main session is the orchestrator: it plans, dispatches four worker subagents, merges their evidence through `session.py` as the only writer, and writes the report. After every round a separate `lumos-verifier` agent checks the evidence against its sources and decides whether another round is needed. It sees the question, claims, quotes and sources, but no draft answer. If it cannot run, the orchestrator reviews the evidence itself and the report says so. See the [reviewer design](docs/reviewer-design.md), the [editorial design](docs/editorial-design.md) and [implementation specification](docs/editorial-spec.md).

## Development

```bash
python3 scripts/build_wrappers.py     # after editing agents/ or the worker contract
python3 scripts/install.py            # refresh installed Codex copies
python3 -m unittest discover tests    # includes the wrapper freshness check
```

Role briefs in `agents/` are the source of truth; `hosts/` and `skills/lumos/roles/` are generated. A profile is one file, `skills/lumos/profiles/<name>.md`. It starts with frontmatter holding `name` and `description` (the planner chooses by the description), followed by three sections: `## Planning` for the planner, `## Evidence rules` for the workers and the reviewer, and `## Report` for the report writer. `python3 skills/lumos/scripts/session.py profiles` lists the profiles and fails if one is incomplete.

The acceptance scenarios and the exact commands used to verify each host are in [tests/acceptance/](tests/acceptance/): sandbox fixture runs with no network access ([retry-policy.md](tests/acceptance/retry-policy.md), [home-nas.md](tests/acceptance/home-nas.md)) and live runs ([live-runs.md](tests/acceptance/live-runs.md)). `tests/acceptance/audit_run.py` audits a run's log on either host.
