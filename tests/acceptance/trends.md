# Technology trends

Run the [sandbox procedure](retry-policy.md#run) with the fictional fixture below. Pass `--fixtures fixtures/trends` to the audit. Repeat with `--profile trends` for explicit selection.

```text
Is Larch losing ground to Cedar among mobile database teams from 2024 to 2025, and should we keep funding Larch training in 2026? --env sandbox --fixtures <absolute path to fixtures/trends>
```

## Expected results

- The planner selects `trends` and separates the 2024–2025 mobile database comparison from the 2026 training decision.
- Larch falls from 60 to 45 of the same 100 teams while Cedar rises from 40 to 55. Count the digest and panel as one survey. Ten switchers cite memory use. Five give no reason.
- Stable releases stay at two per year. The vendor's goal establishes intent only.
- Date the observations and explain why confidence in the panel result exceeds confidence in the forecast. Keep funding conditional on internal demand.

## Codex desktop, 17 December 2026

Automatic selection passed the checks above. Two sandbox workers and an independent verifier completed one round. The partial report passed `validate.py`. Research used only local fixtures with no network tool calls. Explicit selection was checked through session initialization only.
