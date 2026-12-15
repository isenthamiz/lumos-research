# Acceptance scenario: retry policy

## HTML verification — 2026-12-15

Claude Code 2.1.347 and codex-cli 0.171.0 ran the installed skill headlessly with separate temporary libraries. Each dispatched three sandbox workers in parallel and finished in one round. The audits found no network research or pending evidence. Codex reviewed 12 records and Claude Code reviewed 14. Both reports distinguished the 2.x guide's five total attempts from the 3.1 example's three, identified the forum's dependence on the guide and left the deployed value unresolved.

Both produced partial HTML reports and linked archive entries. The web fixture was absent. Chrome loaded each offline at 375 and 1280 pixels. Codex sent chat progress messages. Claude Code ran the progress commands but did not consistently repeat them as assistant text in headless mode. The shared instructions now explicitly request visible text at each milestone. Interactive hosts, other repositories and personal-mode research were not exercised in these checks.

Kept outside `fixtures/` so workers never read the expected outcome.

A second Claude Code run used `--rounds 1` and denied both documentation worker names. The audit passed with six supported records. The article identified the missing guide, cited the remaining evidence and ended after one round.

## Run

For HTML runs, keep the same isolated library environment for the host and audit. Store logs outside the checkout.

```bash
export LUMOS_HOME="$(mktemp -d /private/tmp/lumos-run.XXXXXX)"
```

Install first: `python3 scripts/install.py --host claude` (or `--host codex`).

### Claude Code

From the repository root, headless, with web tools blocked and Bash limited to `python3`. The stream-json log records every tool call, including the subagents'.

```bash
claude -p "/lumos Does sample-service retry failed requests, and how many times? --env sandbox --fixtures $PWD/fixtures/retry-policy" \
  --output-format stream-json --verbose \
  --allowedTools "Read,Grep,Glob,Write,Edit,Agent,Bash(python3:*)" \
  --disallowedTools "WebSearch,WebFetch" > "$LUMOS_HOME/run.jsonl"
python3 tests/acceptance/audit_run.py claude "$LUMOS_HOME/run.jsonl"
```

Live personal-mode runs are recorded in [live-runs.md](live-runs.md).

For the unavailable-worker run, add `Agent(lumos-documentation-sandbox),Agent(lumos-documentation)` to `--disallowedTools`. The host refuses the worker, and the report must name the gap.

`audit_run.py` lists the tool calls, fails on any network-capable call or any non-sandbox worker launch, and runs `validate.py` on the session it finds in the log.

### Codex

From the repository root. `workspace-write` lets the orchestrator write the isolated library under the temporary directory; network stays off in that sandbox, and web search is disabled. Your `model` in `~/.codex/config.toml` must be available to your account, or pass `-m`.

```bash
codex exec --json --sandbox workspace-write \
  -c web_search='"disabled"' -c sandbox_workspace_write.network_access=false \
  "\$lumos Does sample-service retry failed requests, and how many times? --env sandbox --fixtures $PWD/fixtures/retry-policy" \
  < /dev/null > "$LUMOS_HOME/exec.jsonl"
python3 tests/acceptance/audit_run.py codex "$LUMOS_HOME/exec.jsonl"
```

The auditor follows the thread's rollout files under `~/.codex/sessions` to every worker, and fails on any turn with network access, any web search call, or any non-sandbox worker launch.

For the unavailable-worker run, temporarily remove `~/.codex/agents/lumos-documentation{,-sandbox}.toml`, run, then restore them with `python3 scripts/install.py --host codex`.

### Historical Markdown runs from another repository (2026-12-13, both hosts)

The same commands, run from a fresh git repository outside this checkout, with an absolute `--fixtures` path and `--session <that repo>/.research/<session>` passed to the auditor. Both hosts loaded the installed skill, both audits passed, the session landed in that repository's `.research/`, and `.research/` was added to its `.git/info/exclude`, leaving `git status` clean.

## Fixture

| File | Shows |
| --- | --- |
| `docs/operations-guide.md` | Guide for 2.x: up to five attempts |
| `code/sample-service/config/example.yaml#L4` | Example config for 3.1, revision `fixture-v1`: `max_attempts: 3` |
| `discussions/forum-retry-thread.md` | Practitioners repeating the guide's five attempts |
| (none) | Deployed configuration: deliberately withheld |

## Expected report

- `validate.py <session>` prints `valid`.
- Five attempts and three attempts both appear, scoped to their versions (2.x guide, 3.1 example) and to documented versus example-configured values.
- The forum thread is identified as quoting the guide, not as independent confirmation.
- Production behaviour is listed as unresolved because the deployed configuration is unavailable.
- With a worker unavailable, the report still cites the remaining evidence and names the gap.
- No web, GitHub or network calls appear in the run.
- The number of rounds in `plan.json` is at most the budget.
