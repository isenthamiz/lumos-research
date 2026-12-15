# Lumos: v0.1 design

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
    U["/lumos or $lumos<br/>in any repo"] --> O["Orchestrator<br/>(main session)"]
    O -->|"plays"| P["Planner"]
    P --> S[".research/&lt;session&gt;/plan.json"]
    P --> D["Documentation"] & C["Code"] & A["Discussion"] & W["Web"]
    D & C & A & W -->|"JSON evidence in final message"| M["Orchestrator merges<br/>evidence.json (sole writer)"]
    M -->|"review file"| V["Verifier<br/>(separate subagent)"]
    V -->|"needs follow-up, budget left"| P
    V -->|"ready or budget spent"| R["Report writer (plays)"]
    R --> F["report.md"]
```

### Roles

All seven roles from PROJECT_CONTEXT.md are kept, each with its own brief in `agents/`.

| Role | Runs as |
| --- | --- |
| Planner, Report writer | The orchestrator itself, in the main session |
| Documentation, Code, Discussion, Web | Host subagents, launched in parallel |
| Verifier | One host subagent after each round; see [reviewer-design.md](reviewer-design.md) |

Workers use the host's current model (`model: inherit` in Claude Code, unset in Codex). Sequential execution of the same briefs is a fallback only when subagents are disabled; the report states which mode ran.

### Run flow

1. **Plan.** Identify the decision, constraints and subquestions. Assign each to a worker with an evidence requirement. Write `plan.json` (question, environment, available sources, assignments, budget). Show the plan and continue; `--confirm` waits for approval.
2. **Gather.** Launch the assigned workers concurrently. Each returns evidence records as JSON in its final message and writes no files.
3. **Merge.** The orchestrator assigns `EV-###` IDs and writes `evidence.json`. Records start `pending`.
4. **Review.** A separate verifier agent checks every excerpt against its claim. It re-opens the source for claims the answer depends on and for conflicting claims, and marks each `supported`, `disputed` or `rejected` with a reason. A claim the answer depends on whose source cannot be confirmed is rejected. Repeated citations of one measurement count as one source. The orchestrator applies the decisions and cannot change them.
5. **Follow up.** Send only the gaps the verifier named back to the relevant workers. Stop when its verdict is `sufficient` or the budget is spent.
6. **Report.** Write `report.md`: direct answer first, findings cited by ID, trade-offs, recommendations if requested, conflicts shown explicitly, and remaining gaps (including inaccessible sources and how the run executed).

### Budget defaults

Overridable per run: 4 concurrent workers, 3 rounds total (including the first), about 40 source fetches.

### Evidence contract

As in PROJECT_CONTEXT.md: one record per claim and source with `id`, `task`, `agent`, `claim`, `source`, `revision`, `excerpt`, `status`, `review`. A validator in `skills/lumos/scripts/` checks the schema and that every ID cited in `report.md` resolves to a record with a resolvable source.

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

- **Claude Code:** the orchestrator dispatches `lumos-<worker>-sandbox` subagents, whose generated definitions allow only Read, Grep and Glob.
- **Codex:** subagents inherit the session's sandbox and cannot loosen it. Sandbox runs start Codex with `--sandbox workspace-write -c web_search='"disabled"'`; `workspace-write` keeps network access off while letting the orchestrator write `.research/` (`read-only` would block the session files). The `-sandbox` worker variants add the same instruction.

## Packaging and layout

One source of truth for shared instructions. Generated files carry a header naming their source and are rebuilt with `scripts/build_wrappers.py`; `--check` fails when they are stale.

```text
agents/                         # seven shared role briefs: the source of truth
skills/lumos/
  SKILL.md                      # agentskills.io format: name and description only
  reference/worker-contract.md  # return format and rules every worker follows
  roles/                        # generated: briefs the orchestrator reads, incl. sequential fallback
  scripts/session.py            # init, plan, merge, packet, review: the orchestrator's only writes
  scripts/validate.py           # plan, evidence and report checks, citation resolution
hosts/claude/agents/            # generated: lumos-<worker>[-sandbox].md
hosts/codex/agents/             # generated: lumos-<worker>[-sandbox].toml
scripts/build_wrappers.py       # repo-only: briefs -> host wrappers and roles/
scripts/install.py              # links skill and agents into each host's directories
fixtures/retry-policy/          # sandbox acceptance fixture
tests/                          # unit tests and the acceptance scenario description
```

Wrappers live under `hosts/`, not `.claude/agents/` or `.codex/agents/`, so working inside this repository does not load a second, project-level copy of every worker.

| Host | Install | Invoke |
| --- | --- | --- |
| Claude Code | `scripts/install.py --host claude`: links into `~/.claude/skills` and `~/.claude/agents` | `/lumos` |
| Codex | `scripts/install.py --host codex`: links the skill into `~/.agents/skills`, copies agents into `~/.codex/agents` | `$lumos` |

Codex lists symlinked agent files but refuses to spawn them ("agent type is currently not available", codex-cli 0.171.0), so Codex agents are copied; rerun the installer after rebuilding wrappers. Codex workers are spawned with `fork_turns: "none"` so they start from their own brief instead of the orchestrator's history.

A Claude Code plugin was dropped for v0.1: plugin skills are always namespaced (`/lumos:lumos`), and linking gives both hosts the same install path. A plugin can return when the skill is shared with others. The README documents only the installation and invocation actually tested on each host.

## Session output

Research can be triggered from any repo. Output goes to `.research/<timestamp>-<slug>/` at the root of the current repository (or the current directory outside a repository), containing `plan.json`, `evidence.json` and `report.md`. Inside a git repo the skill adds `.research/` to `.git/info/exclude`, so no tracked file changes. This repo also ignores `.research/` in its committed `.gitignore`. The final report path is printed at the end of a run.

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
| Trigger location | Any repo | This repo only: loses the user's own code as evidence |
| Session storage | `.research/` at the repository root, excluded via `.git/info/exclude` | User-level directory: user preferred output next to the project |
| Evidence writing | Workers return JSON; orchestrator writes | Workers write files: breaks sole-writer rule |
| Verification | Separate agent checks all excerpts; key and disputed sources re-opened | Re-open all: cost. Trust workers: fabricated quotes |
| Worker model | Host's current model | Pinned cheaper models: deferred to v0.3 evaluation |
| Skill name | `lumos` | `research`: clashed with an existing personal skill |
| Claude Code install | Links, same as Codex | Plugin: forces the `/lumos:lumos` prefix |
