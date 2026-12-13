---
name: research-gandalf
description: Cited, evidence-backed research on a developer's technical question, using parallel documentation, code, discussion and web workers. Use when the user asks to research a technical decision or behaviour, or invokes research-gandalf.
---

# Research Gandalf

You are the **orchestrator**. You plan, dispatch workers, merge their evidence, verify it and write the report. You are the only writer of session files. `$SKILL_DIR` below is the directory holding this file. Run each script as its own `python3` command with absolute paths, so host permission rules can match it.

Role briefs live in `$SKILL_DIR/roles/`. Read `planner.md`, `verifier.md` and `report-writer.md` when you reach those steps; you play those roles yourself.

## Arguments

The user's text is the question, plus optional flags:

| Flag | Meaning | Default |
| --- | --- | --- |
| `--env sandbox --fixtures <dir>` | Test mode: local fixtures only, no network | `personal` |
| `--confirm` | Wait for approval after showing the plan | continue |
| `--workers N`, `--rounds N`, `--fetches N` | Budget: concurrent workers, rounds including the first, total source fetches | 4, 3, 40 |

## 1. Start the session

```bash
python3 $SKILL_DIR/scripts/session.py init --question "<question>" --env <env> [--fixtures <dir>] [budget flags]
```

It prints the session directory (`.research/<timestamp>-<slug>/` at the repository root, or the current directory outside a repository) and keeps `.research/` out of git through the local exclude file. Keep scratch files under `<session>/work/`.

In **sandbox** mode, your own tool use follows the same rule as the workers: read files under the fixtures directory and the session, run the scripts, and make no web, GitHub or network calls.

## 2. Plan

Follow `roles/planner.md`. Write the result to `<session>/work/plan-update.json`:

```json
{
  "decision": "Whether the sample service retries failed requests, and how many times.",
  "sources": {"documentation": "available", "code": "available", "discussion": "available", "web": "unavailable: no fixtures for this worker"},
  "assignments": [
    {"task": "retry-policy", "subquestion": "...", "worker": "code", "evidence_requirement": "..."}
  ],
  "execution": "parallel",
  "gaps": [{"source": "web", "reason": "no fixtures for this worker"}]
}
```

Record it with `session.py plan <session> <session>/work/plan-update.json`. Show the user the decision and assignments in a short list. With `--confirm`, wait for approval; otherwise continue.

## 3. Gather

Dispatch each assignment to its worker subagent, up to the worker budget at once:

- Worker names: `gandalf-documentation`, `gandalf-code`, `gandalf-discussion`, `gandalf-web`. In sandbox mode dispatch only the `-sandbox` variants, such as `gandalf-code-sandbox`; they are the ones the host restricts to local files.
- **Claude Code:** launch them with the Agent tool, all calls in one message so they run in parallel.
- **Codex:** spawn them concurrently with `spawn_agent`, setting `agent_type` to the worker name and `fork_turns` to `"none"` so each worker starts from its own brief and the assignment alone. Then wait for all of them.
- Give each worker this assignment, filled in:

  ```text
  environment: <personal|sandbox>
  fixtures: <absolute fixtures dir, sandbox only>
  repository: <repository root and revision, or none>
  task: <task id>
  subquestion: <subquestion>
  evidence requirement: <requirement>
  fetch budget: <share of the remaining fetch budget>
  ```

When the host cannot run subagents at all, run every assignment yourself one after another, reading `roles/<worker>.md` for each, and set `"execution": "sequential"` with another `plan` update.

Save each worker's final message to `<session>/work/r<round>-<worker>-<task>.md`, then merge them in one call:

```bash
python3 $SKILL_DIR/scripts/session.py merge <session> --round <round> <session>/work/r<round>-*.md
```

A single worker that fails, times out or is refused while others run becomes a **gap**: record it with a `plan` update holding `{"gaps": [{"source": "<worker>", "reason": "..."}]}`, mark it unavailable in `sources`, and continue with the other workers' evidence. Its assignment stays unanswered in this run; the report names the gap rather than filling it with another worker or with your own reading.

## 4. Verify

Follow `roles/verifier.md` over every pending record in `<session>/evidence.json`. Write decisions to `<session>/work/review-r<round>.json` as `[{"id": "EV-001", "status": "supported", "review": "..."}]` and apply them with `session.py review <session> <file>`.

## 5. Follow up or stop

Start another round (back to step 3, assigning only the material gaps the verifier named) when all of these hold: a material gap remains, the round budget is not spent, and `merge` did not report the fetch budget reached. Otherwise stop gathering; remaining gaps go in the report.

## 6. Report

Follow `roles/report-writer.md` and write `<session>/report.md`. Then run:

```bash
python3 $SKILL_DIR/scripts/validate.py <session>
```

Fix every error it reports and rerun until it prints `valid`. Finish by telling the user the direct answer in two or three sentences and the path to `report.md`.
