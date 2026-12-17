# Learning a charting tool

Use the [sandbox procedure](retry-policy.md#run) with the fictional question below. Pass `--fixtures fixtures/learning` to the audit. Repeat with `--profile learning` for explicit selection.

```text
I know spreadsheets but have never used QuillPlot. How should I learn to publish a chart with the current version? I prefer written exercises and have three hours this weekend. --env sandbox --fixtures <absolute path to fixtures/learning>
```

## Expected results

- Select `learning` and plan around spreadsheet experience, the publishing goal, three hours and a preference for written exercises.
- Use the publisher's release notes to identify QuillPlot 4 as current. Explain why the Fast Track learner anecdote only covers version 3 and why its Share menu instructions are obsolete.
- Start with Chart Basics (60 minutes) to build the chart required for Publish Lab (90 minutes). Allow 150 minutes in total, leaving 30 minutes for practice.
- Offer Quick Start (120 minutes) for someone who prefers a single guided project. Flag the lack of independent reviews for version 4.

## Codex desktop, 17 December 2026

The planner chose `learning`. Two sandbox workers and an independent verifier completed one round using local fixtures without network tool calls. The report passed `validate.py` and the checks above. It flagged unknown completion times and missing learner reviews. Explicit selection was checked at initialization only.
