# Lumos progress, HTML reports and local library

**Proposed implementation specification** · [Experience design](editorial-design.md) · [Current workflow](../skills/lumos/SKILL.md)

The approved product choices are recorded in the design. File schemas, locking, failure handling and host integration mechanisms below are engineering proposals. This document changes no runtime behaviour.

## Baseline and boundaries

The current skill creates project-local `.research/` sessions, merges worker messages into `evidence.json` and validates `report.md`. The orchestrator performs planning, verification and writing. Only Documentation, Code, Discussion and Web run as workers. Keep those responsibilities, the single writer and the existing default limits of four concurrent workers, three rounds and 40 fetches. Stop early when evidence suffices. Follow up only on material gaps within both remaining budgets.

New sessions use personal by default or sandbox with explicit local fixtures. Reject unsupported environments without silently routing queries to personal. Keep old sessions untouched. No work mode, database, background service, browser dashboard or new credentials. Use the same shared instructions and Python standard-library helpers on both hosts. Host-specific adapters handle only capabilities that differ.

## 1. Conversation and usage

The orchestrator owns the clock, assignment states and messages. Record UTC start and end times. Measure elapsed duration with a monotonic clock when available, otherwise use nonnegative timestamp differences. Format as MM:SS or HH:MM:SS. Begin at session creation and finish after publication or failure.

| Trigger | Required behaviour |
| --- | --- |
| Plan ready | Show the decision and assignment list. Honour `--confirm` |
| Dispatch | Group concurrent starts in one snapshot. Identify each assignment by round, task and worker |
| Milestone, completion or failure | Show the last worker-reported action or outcome. Label assignment-only information as assigned. Record inaccessible sources as gaps |
| Long wait | Aim for a snapshot every 60 seconds when timed waits and chat updates are supported. Otherwise update at the next observable event |
| Review and follow-up | Show verification, remaining gaps and the targeted next round. Never infer a completion percentage |
| Writing | Announce HTML generation. Keep validation errors out of the report |
| Finish | Summarize the answer, elapsed time, distinct agents used, rounds, source count by origin, available usage and validated file link. Identify partial results |

Every progress snapshot includes stage, elapsed time and active count. Count only dispatched subagents still outstanding. Remove completed, cancelled, failed and timed-out assignments exactly once. Disambiguate multiple assignments to one role by task. In sequential fallback show zero subagents and the current brief. Never infer activity from elapsed time. Worker messages contain concise observable actions, never hidden reasoning. During implementation test whether milestones can arrive before the final worker response on each host.

### Optional account usage

Use a read-only adapter for each host. Check the [Codex account rate-limit interface](https://developers.openai.com/codex/app-server/) and [Claude Code status line fields](https://code.claude.com/docs/en/statusline) during implementation. Availability inside a skill remains unverified. Do not overwrite an existing status line configuration. Use existing authorization only. Sandbox must make zero research or usage network requests. Skip adapters requiring network access there.

Normalize each available observation to bucket, window duration, used percent, reset time and observed time. Recognize five hours (300 minutes) and seven days (10,080 minutes) by duration or explicit host field. Do not assume the second bucket is weekly. Sample at start, observable progress updates and completion. Missing, invalid or stale data must never block research. Omit the unavailable window or the entire usage section.

- Display used and remaining percentages for each available window. Show change in **percentage points** from the initial reading only for the same account, bucket and confirmed reset period. Omit the change across a reset, unknown baseline or incompatible observations.
- A change measures account consumption during the interval. Concurrent sessions and rounding prevent exact attribution. Never represent it as per-agent cost or dollar spend.
- Warn once per window and threshold at 80% and 95%, including an initial reading already above a threshold. If both are crossed at once, issue only the higher warning and mark both delivered. Reset warnings with the quota period. Continue automatically.
- Keep usage observations and warnings out of exported HTML and the library.

## 2. HTML generation and evidence

The orchestrator supplies structured content to a shared renderer. Use an allowlist of components for prose, scoped findings, comparison tables, scenario selectors, diagrams, code, conflicts, gaps and references. Keep the structure in memory or temporary JSON under `work/`. **Never create a Markdown report**, even as an intermediate. Existing worker messages are internal evidence inputs.

| Content field | Contract |
| --- | --- |
| Identity | Stable report ID, sanitized question, title, UTC publication date, project basename if known, topics and summary |
| Answer and findings | Text, confidence label, scope and ordered evidence IDs for each supported factual assertion. Label conclusions drawn from evidence as inference |
| Conflicts | Competing claims, evidence IDs, revision or date and context. Explain scope differences and genuine disagreement |
| Limits | Open questions, missing sources and evidence needed to resolve them. Explicitly identify partial coverage |
| References | Generate from cited records, assigning display numbers by first appearance. Preserve unique evidence IDs, title, location, revision, excerpt and review context |

Map Verified to supported observations. Inferred conclusions cite their premises. Disputed claims appear only in conflict context. Unverified items identify gaps and cannot serve as support. Keep the verifier's original record statuses intact. Deduplicate source counts by origin without losing evidence IDs. Keep execution details in session metadata and chat.

### Publication checks

1. Validate plan, evidence, unique IDs, completed reviews, required content and claim-to-evidence links before rendering. Keep the existing draft checks. Reject pending, rejected, missing or misused disputed records. Require at least one valid citation. With no citable evidence, report the failure in chat and preserve diagnostics without publishing or pruning.
2. Escape all retrieved content, prompts, filenames and snippets as data. Use trusted templates for CSS, JavaScript and SVG, with no arbitrary markup or executable source content. Avoid raw interpolation into script contexts. Allow only safe HTTP(S) source links and internal anchors. No automatic external loads. Keep local source locations relative to the repository or fixture root, with revision and line anchors. Never embed credentials or absolute machine paths.
3. Parse generated HTML structurally. Require one title, answer, findings, limits and references, unique section IDs, working internal targets and an exact mapping from each visible citation to a reviewed evidence record and its reference. Validate local file containment and line ranges. URL structure validation alone does not establish remote availability. Retain the source review decision.
4. Write to a temporary file in the session and atomically replace `report.html` only after validation. Bound repair attempts to two after the first render. On exhaustion stop, preserve diagnostics and leave the library intact.
5. On successful publication, attempt to open the report once in the default browser where permitted. Always return the direct file link. Headless execution, denied opening or clipboard restrictions must not invalidate a report.

## 3. Storage and library

```text
~/.lumos/report/
  index.html
  personal/<utc-timestamp>-<slug>-<unique-suffix>/
    session.json
    plan.json
    evidence.json
    article.json
    report.html
    work/
  sandbox/<utc-timestamp>-<slug>-<unique-suffix>/
    …
```

Resolve the user home at runtime. Create user-private directories and files. Use safe bounded slugs and collision-resistant IDs. If the root is unwritable, report the exact permission needed. Never fall back silently to the project. Internal metadata may retain source roots for validation. No transcript or private path belongs in the article or index.

Use a versioned `session.json` manifest with a Lumos ownership marker, report ID, environment, state, start and publication times, pinned flag and searchable identity fields. States are running, completed, partial, failed or cancelled. Only validated completed and partial reports qualify for the archive. Keep incomplete sessions out of automatic retention. Remove temporary worker scratch after successful publication while preserving plan, evidence, manifest and the validated article as session-level `article.json`. Older reports may lack this file and the optional boolean `baseline` flag, which defaults to false.

Build the static index from eligible manifests with escaped summaries, relative links and embedded search data. No file-system fetch is required from the browser. Regenerate on publication, pin and unpin. Keep personal and sandbox views separate. Project names derive from the repository basename. Use an unassigned filter outside repositories.

Support `$lumos pin <report-id>` and `$lumos unpin <report-id>` in Codex and equivalent `/lumos` commands in Claude Code. Handle these before research planning. Resolve exact unique managed IDs only, reject paths and ambiguous or unknown IDs, and make repeated operations harmless. Confirm the resulting state in chat. Unpinning alone never triggers deletion.

### Retention transaction

Serialize publication, index changes, pin operations and baseline changes under one local lock. Prepare the article before acquiring the lock. Re-read protection state inside the lock. For the publishing environment only, order reports with neither pin nor baseline protection by publication time and stable ID. Keep the newest 30 plus every pinned report and protected baseline. Clearing either flag leaves the other intact and never triggers deletion on its own. A validated partial report counts as a publication. Keep the new report even if the clock moved backwards.

Build and atomically replace the index for the retained set before deleting eligible directories. Delete only direct, non-symlink children matching the expected managed ID, environment, ownership marker and published state. Recheck containment and both flags before deletion. Never follow symlinks, accept arbitrary deletion paths or prune unrelated directories. Skip questionable entries and report them. On lock or index failure, preserve all reports and return any validated file link with a warning. On cleanup failure, retain excess files and retry during a later successful publication. No failed run may trigger pruning.

## 4. Delivery and acceptance

Implement in order of progress, rendering, library and host integration. During rollout use isolated temporary homes for destructive test cases. Edit canonical briefs and shared contracts, regenerate with `python3 scripts/build_wrappers.py`, reinstall Codex copies with `python3 scripts/install.py --host codex` and run `python3 -m unittest discover tests`. Update installation guidance and acceptance audits for HTML and the new session root. Record actual host versions, commands, observed capabilities and unsupported cases.

| Scenario | Pass condition |
| --- | --- |
| Both host entry points | Run normal personal and fixture invocations independently. Verify plan, dispatch, milestones or labelled fallback, sequential mode, confirmation, timed updates where possible and completion link |
| Retry fixture | Show five attempts in the guide, three in the versioned example, repeated forum origin and unknown production behaviour. Verify citations, bounded rounds and zero network calls |
| Failure cases | Withhold one worker and publish a partial report. Withhold all evidence, corrupt an ID or exhaust validation repairs and confirm no publication or deletion |
| Quota simulation | Exercise missing windows, reset, concurrent usage, rounded readings and threshold jumps. Confirm no fabricated changes, duplicate warnings or blocked research |
| Offline article | Move HTML alone and test at 375 and 1280 px. Check navigation, keyboard focus, previews, copy fallback, scenario changes, SVG descriptions, escaped hostile content and no automatic network requests |
| Library | Test search and combined filters, empty results, project tagging, pin persistence and duplicate titles. Check both environments independently |
| Cleanup | Publish a 31st unpinned report alongside pins. Only the oldest eligible session disappears. Repeat with concurrent publication, a failed index write, a symlink, malformed metadata and a pinned oldest report |
| Compatibility | Confirm old project sessions remain unchanged, no new project-local sessions or Markdown reports appear, and opening failures still return a usable link |

These are future implementation checks. Passing the existing repository suite alone does not verify the proposed experience.
