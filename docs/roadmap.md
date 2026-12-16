# Lumos roadmap

The architecture and decisions behind this plan are in [design.md](design.md). Progress is tracked in the GitHub milestones of the same names; this file is the stable plan.

## v0.1: host-driven skill

Fixed roles, JSON evidence, bounded review and cited reports, working in both Claude Code and Codex. Prove the full loop on fixtures before any live run.

### 1. Skeleton

- `skills/lumos/SKILL.md` with the shared workflow, and the worker contract.
- Seven role briefs in `agents/`.
- `session.py` (init, plan, merge, review) and `validate.py` (schema and citation resolution) in `skills/lumos/scripts/`.
- `scripts/build_wrappers.py` generating `hosts/claude/agents/`, `hosts/codex/agents/` and the skill's `roles/`.
- `scripts/install.py` linking the skill and agents into both hosts.
- Retry-policy fixtures and unit tests.

**Done when** the generator produces wrappers for both hosts from the briefs, and the validator accepts the sample record in PROJECT_CONTEXT.md and rejects malformed ones.

### 2. Fixture scenario on Claude Code

Run the retry-policy scenario in sandbox mode through `/lumos`, then rerun with one worker unavailable.

**Done when** the report:

- cites only IDs that resolve;
- shows the guide's five attempts and the example's three as distinct versions and environments;
- treats the discussion quoting the guide as the same underlying source;
- leaves production behaviour unresolved;
- with one worker unavailable, still produces a partial report citing accessible evidence;

and the run makes zero network calls and stops within the round budget.

### 3. Fixture scenario on Codex

The same scenario and rerun through `$lumos`, with the same done criteria.

### 4. Live personal runs

One real technical-decision question on each host, using web search, `gh` and the current repo.

**Done when** each report passes the validator, and the report lists the sources that were inaccessible and whether workers ran in parallel or sequentially.

### 5. Docs

README with installation and invocation as actually tested on each host, plus known limitations.

**Done when** someone could install and run the skill on either host from the README alone.

## v0.2: persistent service

Python MCP server with SQLite for session history, evidence retrieval, review decisions and report storage. Preserve v0.1 IDs and support importing existing `.research/` sessions. This also gathers history currently spread across repos.

## v0.3: follow-ups and evaluation

- Resume and follow-up research on an existing session.
- Richer source configuration, including the work environment.
- Evaluation against a single-worker baseline with equal search budgets, comparing coverage, citation support, latency and cost. Worker model choice is tuned here.

## [v0.4](https://github.com/isenthamiz/lumos-research/milestone/4): research profiles and monitoring

Let users research a decision once and learn when new evidence changes the answer. This milestone builds on the current file library and does not depend on v0.2 or v0.3.

- Offer profiles for engineering, technology trends, purchases, parenting, travel, learning and decision reviews. Each guides the planner's questions, source priorities and comparison criteria within the selected environment's permissions.
- Let users watch a saved question, choose a schedule and define what matters. For example, revisit a home NAS shortlist monthly and flag a new recommendation only if it meets the original budget and storage requirements. Allow users to pause or stop a watch.
- Compare reviewed findings with the last report the user was told about: the original, or the one behind the latest alert. Unchanged checks do not move this baseline, so slow drift is still caught. Cite the previous and current evidence for each material change and explain its effect on the recommendation. Suppress repeat alerts for unchanged findings. Flag incomplete checks and keep the baseline.

**Done when** a sandbox replay with local fixtures demonstrates an unchanged result, a reversal backed by new evidence and an unavailable source. Verify that citations resolve across runs, the partial check preserves the baseline and a paused watch skips its next scheduled run.

## Deferred

Dynamic plugin discovery, independent model orchestration and a web dashboard.
