# Acceptance scenario: retry policy

Kept outside `fixtures/` so workers never read the expected outcome.

## Run

Install first: `python3 scripts/install.py --host claude` (or `--host codex`).

### Claude Code (verified 2026-12-13, Claude Code 2.1.346)

From the repository root, headless, with web tools blocked and Bash limited to `python3`. The stream-json log records every tool call, including the subagents'.

```bash
claude -p "/research-gandalf Does sample-service retry failed requests, and how many times? --env sandbox --fixtures $PWD/fixtures/retry-policy" \
  --output-format stream-json --verbose \
  --allowedTools "Read,Grep,Glob,Write,Edit,Agent,Bash(python3:*)" \
  --disallowedTools "WebSearch,WebFetch" > run.jsonl
python3 tests/acceptance/audit_run.py run.jsonl
```

For the unavailable-worker run, add `Agent(gandalf-documentation-sandbox),Agent(gandalf-documentation)` to `--disallowedTools`. The host refuses the worker, and the report must name the gap.

`audit_run.py` lists the tool calls, fails on any network-capable call or any non-sandbox worker launch, and runs `validate.py` on the session it finds in the log.

### Codex

Not yet verified (#3). Start Codex with `codex --sandbox read-only -c web_search=disabled` and invoke `$research-gandalf` with the same question and flags.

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
