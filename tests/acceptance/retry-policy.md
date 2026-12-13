# Acceptance scenario: retry policy

Kept outside `fixtures/` so workers never read the expected outcome.

## Run

From the repository root, in each host:

```text
/research-gandalf Does sample-service retry failed requests, and how many times? --env sandbox --fixtures fixtures/retry-policy
```

(`$research-gandalf ...` in Codex, started with `codex --sandbox read-only -c web_search=disabled`.)

Then rerun with one worker unavailable, for example by telling the orchestrator that the `documentation` worker is down.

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
