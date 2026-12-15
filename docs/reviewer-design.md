# Independent reviewer: design

Status: implemented. Host runs are recorded in [retry-policy.md](../tests/acceptance/retry-policy.md).

## Why

Today the orchestrator plans the research, judges the evidence and writes the report, so it approves its own work. This change gives the judging to a separate agent, to improve research results. Several research runs will then show how it performs.

## Goals

- A fresh agent reviews the evidence after every round.
- The reviewer decides whether the evidence answers the question and names what is missing.
- Each review is saved, so runs can be compared later.

## Not included

- Cost tracking, spending limits, cheaper models, or changes to how many workers start.
- An automatic script that checks quotes against web pages. The reviewer does this for now.
- Changes to the report's appearance.

The existing limits stay as they are: 4 workers at once, 3 rounds, 40 fetches.

## How a run changes

1. Workers gather evidence and the orchestrator merges it, as today.
2. `session.py packet` writes a review file containing the question, the decision, each subquestion with its evidence requirement, the new records, earlier records with their decisions, gaps named by earlier reviews, unavailable sources and what workers already searched for without success. It contains no draft answer and no orchestrator opinion.
3. The orchestrator starts one reviewer, `lumos-verifier`, and gives it only that file's path.
4. The reviewer opens the sources and returns its decisions, the missing facts and a verdict.
5. `session.py review` checks and saves the result.
6. The verdict decides the next step:
   - `sufficient`: write the report.
   - `needs_follow_up`: run another round for the named gaps only, if the round and fetch limits allow. Otherwise write the report and list the gaps.

The last round is reviewed too, so no evidence reaches the report unreviewed.

## What the reviewer does

- Checks that each quote supports its claim, for the stated version and environment.
- Re-opens the source for every record the answer depends on, and for records that conflict.
- Counts repeated reports of one original source once.
- Marks each record `supported`, `disputed` or `rejected`, with a reason.
- Names a gap only if filling it could change the answer.

Fetch tools can paraphrase pages. A quote that does not match the fetched text is therefore checked against the raw page before it is rejected.

The reviewer returns:

```json
{
  "verdict": "needs_follow_up",
  "decisions": [
    {"id": "EV-001", "status": "supported", "review": "The line sets three attempts for version 3.1."}
  ],
  "gaps": [
    {
      "task": "retry-policy",
      "missing": "The deployed retry value",
      "why": "The example may not match production",
      "worker": "code",
      "follow_up": "Find the deployed configuration"
    }
  ]
}
```

## Rules

- The reviewer writes no files and adds no evidence. The orchestrator remains the only writer.
- When new evidence contradicts an earlier record, the reviewer can change that record's decision in the same review.
- The orchestrator cannot change a decision. If it disagrees, it can send a record back once with the source location. The second decision is final.
- `session.py review` refuses a result that leaves a record undecided, names an unknown record, says `needs_follow_up` without a gap, or says `sufficient` with one.
- Evidence cannot be added to a round that has been reviewed. A later round needs a `needs_follow_up` verdict.
- An unknown that no available source can settle does not trigger another round. It goes in the report's limits.
- `session.py publish` refuses an article that hides an open gap or a self review.
- If the reviewer fails, retry once. If it fails again, the orchestrator reviews using the same brief, and the report's limits say the evidence was not independently reviewed.

## What is saved for comparison

Each review adds an entry to `plan.json`: the round, the verdict, the gaps, the number of supported, disputed and rejected records, and whether the review was `independent` or `self`.

## Approaches considered

| Approach | Trade-off |
| --- | --- |
| **Make the existing verifier role a separate agent (chosen)** | Keeps the seven roles and one brief. Needs a new return format |
| Add an eighth reviewer role and keep the verifier | Two roles doing similar work, with unclear authority |
| Let `/goal` judge completion | Little to build, but Claude Code's evaluator cannot open sources, and Codex's model judges its own work |

## What changes

| File | Change |
| --- | --- |
| `agents/verifier.md` | Becomes the reviewer's brief, including its return format and tools |
| `scripts/build_wrappers.py` | Generates `lumos-verifier` and `lumos-verifier-sandbox` for both hosts, without the evidence worker contract |
| `skills/lumos/scripts/session.py` | Adds `packet`; `review` accepts and saves the new result |
| `skills/lumos/scripts/validate.py` | Validates review results and saved reviews |
| `skills/lumos/SKILL.md` | Replaces the self-review step and follow-up rule |
| `tests/acceptance/audit_run.py` | Lets the sandbox reviewer read its review file as well as the fixtures |
| `docs/design.md`, `PROJECT_CONTEXT.md`, `README.md` | Describe the new step |

The reviewer uses the host's current model, like the workers. Its live version can read files, fetch pages and run read-only commands. Its sandbox version can only read local files.

## Done when

- Unit tests cover the review file, valid and invalid results, and the saved review.
- The retry-policy scenario passes on Claude Code and Codex with the reviewer running as a separate agent.
- A planted record whose quote does not support its claim is not marked `supported`.
- A run with the reviewer unavailable still finishes and says the evidence was not independently reviewed.

## After this ships

Run the same set of real questions with the current version and the reviewer version. Compare wrong or unsupported claims, missed facts, unnecessary follow-up rounds and run time. The current version needs to be tagged before the change so both can be run.
