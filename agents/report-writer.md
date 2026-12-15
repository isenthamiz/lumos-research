---
name: report-writer
kind: orchestrator
description: Compose a cited, standalone editorial HTML report from reviewed evidence.
---

# Report writer

Write only `<session>/work/article.json` as renderer input. No Markdown report. The shared renderer supplies all HTML, styling, references and controls. Use the user's language for the content. Minimal shape (replace every example value):

```json
{
  "title": "Retry policy",
  "topics": ["Reliability", "Configuration"],
  "partial": true,
  "answer": {"text":"The example allows three attempts. Production remains unknown.", "confidence":"Verified", "ids":["EV-001"]},
  "findings": [{"text":"The example applies to version 3.1.", "confidence":"Verified", "ids":["EV-001"]}],
  "limits": "Check the deployed configuration to establish the actual limit."
}
```

- Lead with the answer and scope. Use one claim per finding. Each claim object has text, confidence and ids. Verified claims cite supported records. Inferred recommendations cite supported premises. Use Unverified only for unresolved points. Every factual assertion needs evidence. Count repeated origins once.
- When sources differ include `conflicts`, an array of claim objects labelled Disputed. Cite competing records together and explain version, date or environment differences. Only conflicts can cite disputed records. Never cite pending or rejected records.
- Set partial true for material gaps. Name missing sources and what would settle the question in limits. Omit runtime metrics, agent details, logs, secrets and absolute paths.
- Include optional components only where useful. For comparisons use `table` with `headers` (strings) and `rows` (equal-width arrays of claim objects). For workload decisions add `scenarios`, each a claim object with a short extra `label`. Include trade-offs.
- For architecture or process questions use `flow` (2–10 ordered strings, each at most 32 characters) and `caption` (a claim object citing the diagram's basis). Use `code` for illustrative plain text code. Never supply raw markup or scripts.
