# Acceptance scenario: retry policy

> The runs dated below were first recorded on 2026-12-13 under the old name, Research Gandalf (`/research-gandalf`, `gandalf-*` workers). The commands use the current names.
>
> After the rename:
> - **Claude Code:** re-verified on 2026-12-13 with `/lumos` on Claude Code 2.1.346. The audit passed, the session was `valid`, and the three `lumos-*-sandbox` workers ran in parallel in one round.
> - **Codex:** not yet re-verified. The run loaded `$lumos` and created a session, then stopped on the account's usage limit.
> - **Unavailable-worker and other-repository variants:** not rerun on either host.

Kept outside `fixtures/` so workers never read the expected outcome.

## Run

Install first: `python3 scripts/install.py --host claude` (or `--host codex`).

### Claude Code (verified 2026-12-13, Claude Code 2.1.346)

From the repository root, headless, with web tools blocked and Bash limited to `python3`. The stream-json log records every tool call, including the subagents'.

```bash
claude -p "/lumos Does sample-service retry failed requests, and how many times? --env sandbox --fixtures $PWD/fixtures/retry-policy" \
  --output-format stream-json --verbose \
  --allowedTools "Read,Grep,Glob,Write,Edit,Agent,Bash(python3:*)" \
  --disallowedTools "WebSearch,WebFetch" > run.jsonl
python3 tests/acceptance/audit_run.py claude run.jsonl
```

Live personal-mode runs are recorded in [live-runs.md](live-runs.md).

For the unavailable-worker run, add `Agent(lumos-documentation-sandbox),Agent(lumos-documentation)` to `--disallowedTools`. The host refuses the worker, and the report must name the gap.

`audit_run.py` lists the tool calls, fails on any network-capable call or any non-sandbox worker launch, and runs `validate.py` on the session it finds in the log.

### Codex (verified 2026-12-13, codex-cli 0.171.0)

From the repository root. `workspace-write` lets the orchestrator write `.research/`; network stays off in that sandbox, and web search is disabled. Your `model` in `~/.codex/config.toml` must be available to your account, or pass `-m`.

```bash
codex exec --json --sandbox workspace-write \
  -c web_search='"disabled"' -c sandbox_workspace_write.network_access=false \
  "\$lumos Does sample-service retry failed requests, and how many times? --env sandbox --fixtures $PWD/fixtures/retry-policy" \
  < /dev/null > exec.jsonl
python3 tests/acceptance/audit_run.py codex exec.jsonl
```

The auditor follows the thread's rollout files under `~/.codex/sessions` to every worker, and fails on any turn with network access, any web search call, or any non-sandbox worker launch.

For the unavailable-worker run, temporarily remove `~/.codex/agents/lumos-documentation{,-sandbox}.toml`, run, then restore them with `python3 scripts/install.py --host codex`.

### From another repository (verified 2026-12-13, both hosts)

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
