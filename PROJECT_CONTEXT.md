# Lumos

Lumos is a planned research assistant for developers using Codex or Claude Code. It should answer a question with a cited Markdown report and preserve the evidence behind each conclusion. This document records the design agreed before implementation.

## Architecture

The host runs the research skill, supplies reasoning and manages tool connections. A single orchestrator coordinates seven predefined roles. The planner selects relevant roles from this fixed set. Adding a role is a deliberate source change.

```mermaid
flowchart TD
    H["Question in Codex or Claude Code"] --> O["Research skill"]
    O --> P["Planner"]
    P --> D["Documentation"]
    P --> C["Code"]
    P --> A["Discussion"]
    P --> W["Web"]
    D & C & A & W --> E["Evidence collected by orchestrator"]
    E --> V["Verifier (separate agent)"]
    V -->|"Material gap and budget left"| O
    V -->|"Ready or budget reached"| R["Report writer"]
    R --> F["Cited Markdown report"]
```

| Role | Assignment and output |
| --- | --- |
| Planner | Identify the decision, constraints and subquestions. Assign each a worker and a concrete evidence requirement. |
| Documentation | Check official behaviour, supported versions and limitations. Return section links. |
| Code | Trace implementation and tests. Return repository, revision and file references. |
| Discussion | Find practical experiences and counterexamples. Label anecdotes and trace repeated claims to their origin. |
| Web | Find independent analyses and benchmarks. Capture dates, workloads and methodology. |
| Verifier | Run as a separate agent after each round. Check excerpts against claims, resolve scope differences and request targeted follow-up. |
| Report writer | Answer the question first, cite findings, explain trade-offs and disclose remaining gaps. |

## How environments change source access

```mermaid
flowchart TD
    R["Assigned worker"] --> H["Host tools and MCP connections"]
    H --> P["Personal"]
    H --> W["Work"]
    H --> S["Sandbox"]
    P --> A["GitHub, public docs, discussions and accessible articles"]
    W --> B["Approved internal code, wiki, tickets and discussions"]
    S --> C["Local fixtures"]
```

Personal research can use GitHub, Medium, official docs, Hacker News and other public sources. Work research uses the organisation's approved host and authenticated sources, such as GitHub Enterprise, Confluence, Jira, Slack or a single internal MCP server. Default work research to internal sources only. Keep internal identifiers, excerpts and queries out of public searches. Isolate session files by environment and user.

The host enforces access. Profile instructions narrow source selection within those permissions. Check actual availability at runtime. If a source is inaccessible, record the gap. A Python MCP server would need its own connections to access other servers directly.

## v0.1 implementation plan

1. Define the shared workflow in `skills/research/SKILL.md` and the seven role briefs in `agents/`. Add host-specific discovery instructions for Codex and Claude Code and verify each host independently.
2. Start a unique session outside version control. Save the question, environment, available sources, assignments and budget in `plan.json`.
3. Dispatch independent assignments concurrently where supported. Otherwise execute the same briefs sequentially. Have the orchestrator merge results into `evidence.json` as the sole writer.
4. Review evidence and send only unresolved questions back to the relevant workers. Suggested defaults are four concurrent workers and three rounds total, including the initial round. Stop early when evidence is sufficient.
5. Produce `report.md` with a direct answer, findings, source links, recommendations where requested and unresolved questions. Preserve the plan and evidence alongside it.

### Evidence contract

One record per claim and source. This fictional fixture illustrates the distinction between an observed setting and actual production behaviour.

```json
{
  "id": "EV-001",
  "task": "retry-policy",
  "agent": "code",
  "claim": "The example config sets three attempts.",
  "source": "fixtures/example.yaml#L4",
  "revision": "fixture-v1",
  "excerpt": "max_attempts: 3",
  "status": "supported",
  "review": "The deployed value remains unknown."
}
```

Start records as pending. The verifier marks each supported, disputed or rejected and explains the decision. Cite supported claims by ID with a resolvable source. Present conflicting evidence explicitly. A repeated article citing the same benchmark counts as one underlying measurement.

### Acceptance scenario

Ask whether a sample service retries failed requests. Supply a guide claiming five attempts, a versioned example setting three and a discussion quoting the guide. Withhold the deployed configuration. The report should distinguish versions and environments, recognise the duplicate source and leave production behaviour unresolved. Repeat with an unavailable worker and verify that the report still cites accessible evidence. Check that every cited ID resolves and that sandbox runs make zero network calls.

## Roadmap

- **v0.1** — Host-driven skill, fixed roles, JSON evidence, bounded review and cited reports. Demonstrate the fixture scenario before adding infrastructure.
- **v0.2** — Python MCP server with SQLite for session history, evidence retrieval, review decisions and report storage. Preserve v0.1 IDs and support importing existing sessions.
- **v0.3** — Resume and follow-up research, richer source configuration and evaluation against a single-worker baseline with equal search budgets. Compare coverage, citation support, latency and cost.

- **v0.4** — Research profiles and opt-in monitoring of saved questions. Report material changes with citations and flag gaps in coverage.

Dynamic plugin discovery, independent model orchestration and a web dashboard are deferred. The first release should work with the host's existing model access.

The detailed plan, with done criteria per step, is in [docs/roadmap.md](docs/roadmap.md); the agreed v0.1 architecture is in [docs/design.md](docs/design.md).
