# Revisiting a subscription

Use the [sandbox procedure](retry-policy.md#run) with this fictional question. Pass `--fixtures fixtures/decision-review` to the audit. Repeat with `--profile decision-review` for explicit selection.

```text
In May 2025 we chose Cove for a monthly price under €50 and offline editing. Should we keep it in December 2026? --env sandbox --fixtures <absolute path to fixtures/decision-review>
```

- Check price and offline editing separately for May 2025 and December 2026.
- The €40 forum account only covers May 2025. The published price rose to €55 while offline editing remained available.
- Revisit the decision because the published price exceeds the limit. Check the actual renewal quote.
- As a separate check, omit both original reasons. The planner should ask for them before dispatch.

## Codex desktop, 17 December 2026

Automatic selection and the dated comparison passed. Two sandbox workers and an independent verifier completed one round without network tool calls. The partial report passed `validate.py` and flagged the unknown renewal quote. Explicit selection was checked at initialization only. The missing-reasons variant was not run.
