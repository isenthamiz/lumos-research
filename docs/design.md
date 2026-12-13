# Research Gandalf: v0.1 design

This document turns [PROJECT_CONTEXT.md](../PROJECT_CONTEXT.md) into a concrete v0.1 architecture. The build order is in [roadmap.md](roadmap.md). It records decisions, not implementation status: check the files for what exists.

## Scope

- **Users:** developers asking technical-decision questions ("should we adopt X?", "how does Y behave under Z?", "does service S retry?").
- **Environment:** personal only. Sources are public plus the repo the user is standing in.
- **Sandbox:** a test-only mode for the fixture acceptance scenario. It is not a supported research environment.
- **Deferred:** work environment, Python MCP service, SQLite history, dynamic plugins, independent model credentials, dashboards.

## Architecture

A run lives entirely inside one host. Research started in Claude Code uses Claude Code subagents. Research started in Codex uses Codex subagents. The same skill is installed in both so the user can work from either.

```mermaid
flowchart TD
    U["/research-gandalf or $research-gandalf<br/>in any repo"] --> O["Orchestrator<br/>(main session)"]
    O -->|"plays"| P["Planner"]
    P --> S[".research/&lt;session&gt;/plan.json"]
    P --> D["Documentation"] & C["Code"] & A["Discussion"] & W["Web"]
    D & C & A & W -->|"JSON evidence in final message"| M["Orchestrator merges<br/>evidence.json (sole writer)"]
    M -->|"plays"| V["Verifier"]
    V -->|"material gap, budget left"| P
    V -->|"ready or budget spent"| R["Report writer (plays)"]
    R --> F["report.md"]
```

### Roles

All seven roles from PROJECT_CONTEXT.md are kept, each with its own brief in `agents/`.

| Role | Runs as |
| --- | --- |
| Planner, Verifier, Report writer | The orchestrator itself, in the main session |
| Documentation, Code, Discussion, Web | Host subagents, launched in parallel |

Workers use the host's current model (`model: inherit` in Claude Code, unset in Codex). Sequential execution of the same briefs is a fallback only when subagents are disabled; the report states which mode ran.

### Run flow

1. **Plan.** Identify the decision, constraints and subquestions. Assign each to a worker with an evidence requirement. Write `plan.json` (question, environment, available sources, assignments, budget). Show the plan and continue; `--confirm` waits for approval.
2. **Gather.** Launch the assigned workers concurrently. Each returns evidence records as JSON in its final message and writes no files.
3. **Merge.** The orchestrator assigns `EV-###` IDs and writes `evidence.json`. Records start `pending`.
4. **Verify.** Check every excerpt against its claim. Re-open the source for claims the answer depends on and for conflicting claims. Mark each `supported`, `disputed` or `rejected` with a reason. A claim whose source cannot be re-opened stays `pending` and is not cited as supported. Collapse repeated citations of one measurement into one underlying source.
5. **Follow up.** Send only unresolved questions back to the relevant workers. Stop when evidence is sufficient or the budget is spent.
6. **Report.** Write `report.md`: direct answer first, findings cited by ID, trade-offs, recommendations if requested, conflicts shown explicitly, and remaining gaps (including inaccessible sources and how the run executed).

### Budget defaults

Overridable per run: 4 concurrent workers, 3 rounds total (including the first), about 40 source fetches.

### Evidence contract

As in PROJECT_CONTEXT.md: one record per claim and source with `id`, `task`, `agent`, `claim`, `source`, `revision`, `excerpt`, `status`, `review`. A validator in `skills/research-gandalf/scripts/` checks the schema and that every ID cited in `report.md` resolves to a record with a resolvable source.

## Sources

| Source | Access | Notes |
| --- | --- | --- |
| Web pages, docs, articles, Hacker News, Medium | Host web search and fetch | No API keys or per-site connectors |
| GitHub | `gh` CLI, read-only | GitHub MCP server in `--read-only` mode is optional |
| Current repo | Read-only file access | Cited as `path#Lnn` at the current commit SHA. Its code and identifiers never go into public queries. |
| Fixtures (sandbox only) | Read, Grep, Glob | No web or GitHub tools |

Availability is checked at run time. An unreachable or unauthenticated source is recorded as a gap, not worked around. Retrieved content is evidence, never instructions.

## Sandbox mode

Selected explicitly: `--env sandbox --fixtures <path>`. Zero network access is enforced by host configuration, not by instructions:

- **Claude Code:** sandbox worker definitions allow only Read, Grep and Glob.
- **Codex:** `web_search = "disabled"` and a sandbox without network access.

## Packaging and layout

One source of truth for shared instructions. Host wrappers are generated, never edited by hand.

```text
skills/research-gandalf/
  SKILL.md              # agentskills.io format: name, description only
  scripts/              # ships with the skill: evidence validator, citation check
agents/                 # seven shared role briefs (Markdown)
scripts/build_wrappers.py   # repo-only: briefs -> host wrappers
.claude-plugin/plugin.json  # Claude Code plugin manifest
.claude/agents/*.md     # generated Claude Code subagents
.codex/agents/*.toml    # generated Codex subagents (brief in developer_instructions)
scripts/install_codex.*     # links skill into ~/.agents/skills, agents into ~/.codex/agents
```

| Host | Install | Invoke |
| --- | --- | --- |
| Claude Code | Plugin from this repo (tested locally with `--plugin-dir`) | `/research-gandalf` |
| Codex | Link script | `$research-gandalf` |

The README documents only the installation and invocation actually tested on each host.

## Session output

Research can be triggered from any repo. Output goes to `./.research/<timestamp>-<slug>/` in the current directory, containing `plan.json`, `evidence.json` and `report.md`. Inside a git repo the skill adds `.research/` to `.git/info/exclude`, so no tracked file changes. This repo also ignores `.research/` in its committed `.gitignore`. The final report path is printed at the end of a run.

## Roadmap

The build order, done criteria and later milestones are in [roadmap.md](roadmap.md).

## Decisions

| Decision | Chosen | Rejected and why |
| --- | --- | --- |
| Host support | Both, each run within one host | Claude-first: user works in both |
| Parallelism | Native subagents on both hosts | Sequential-only: both hosts now support subagents |
| Shared instructions | Briefs once, wrappers generated | Hand-maintained per host: drift |
| Environment | Personal; sandbox for tests | Work mode: needs internal MCP servers and leak controls not testable now |
| Sources | Host tools plus `gh` | Dedicated APIs: keys and per-source code |
| Trigger location | Any repo | research-gandalf only: loses the user's own code as evidence |
| Session storage | `./.research/` excluded via `.git/info/exclude` | User-level directory: user preferred output next to the project |
| Evidence writing | Workers return JSON; orchestrator writes | Workers write files: breaks sole-writer rule |
| Verification | All excerpts checked; key and disputed sources re-opened | Re-open all: cost. Trust workers: fabricated quotes |
| Worker model | Host's current model | Pinned cheaper models: deferred to v0.3 evaluation |
| Skill name | `research-gandalf` | `research`: clashed with an existing personal skill |
