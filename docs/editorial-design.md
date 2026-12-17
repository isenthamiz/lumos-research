# Lumos research experience

**Design approved for specification • Implementation pending**

This design covers personal research and sandbox testing in Codex and Claude Code. The [implementation specification](editorial-spec.md) defines the contracts and acceptance tests. The [v0.1 design](design.md) remains the historical baseline.

## One question, two reading contexts

A developer waiting for research wants to know who is investigating what, how long it has taken and whether there are problems. Keep that information in the conversation. A colleague opening the resulting file wants the decision, its evidence and its limits. Give them a standalone article that still works after it leaves the library.

### In the conversation

Show the proposed decision and assignments before dispatch. Continue automatically unless the user requested confirmation. The following example illustrates a snapshot halfway through an investigation.

> **Researching · 02:34 elapsed · 2 agents active · Round 1 of 3**
>
> ✓ Planning → **Researching** → Verifying → Writing
>
> | Agent | State | Latest reported activity |
> | --- | --- | --- |
> | Documentation | Running | Checking the guide's retry defaults |
> | Code | Running | Comparing the example configuration with the guide |
> | Discussion | Done | Traced the forum claim back to the guide |
> | Web | Unavailable | No source available |
>
> Weekly allocation 31% used (+3 percentage points since start) · Five-hour allocation 50% used

Prefer a short update about a material change to repeated tables. Show elapsed time at each update. The timer advances between messages. Do not promise that a posted message will redraw. Keep prompts, reasoning traces, raw commands and credentials private.

End with a two- or three-sentence answer, a compact execution summary and a direct link to the validated report. An example answer for the sandbox case follows.

> The guide describes five attempts, while the versioned example sets three. The forum post repeats the guide. We need the deployed configuration to determine the production value.
>
> **Completed with gaps · 04:12 · 3 agents · 2 rounds**\
> Open research report ↗

The example figures are illustrative. Omit unavailable measurements. For the allocation example, other account activity could contribute to the change.

## The report

Use the approved **Editorial** prototype from the Temporal vs Celery study as the visual baseline. Borrow the workload selector from the Interactive study where it helps the reader make a decision.

```text
✳ L U M O S                                           Copy question
────────────────────────────────────────────────────────────────────
CONTENTS           DISTRIBUTED SYSTEMS                 15 DEC 2026

01  Decision       Temporal vs Celery             [original SVG]
02  Comparison     How should we choose a workflow engine?
03  Recovery
04  Workloads      RECOMMENDATION  /  INFERRED
05  Limits         Choose Temporal when a process must remember
06  References     where it stopped. Choose Celery when a worker
                   can safely repeat a single job. [1] [3]
                   ─────────────────────────────────────────────────
                   What happens after failure?
                   Decision          Temporal          Celery
```

The title, question, answer and first references should be easy to find on the first screen. Use specific section titles drawn from the question. Keep the answer before the optional interactive material. Show a short scope note when a conclusion depends on a version, date or environment. Exclude runtime metrics, agent information and execution logs from the article.

### Visual system

| Element | Editorial direction |
| --- | --- |
| Paper and ink | Warm ivory `#FCF9F2`, ink `#292620`, secondary text `#655E55`, fine rules `#DED8CD` |
| Accent | Terracotta `#A43C20` for citations, active navigation and restrained emphasis. Deep teal `#22625B` for the second diagram series |
| Type | Georgia with serif fallback for headlines and the lead. System sans for text and controls. System monospace for labels and code |
| Scale | Fluid 46–95 px title, 38 px section titles, 26 px lead, 17 px body at 1.6 line height. Reduce on phones |
| Composition | Center a 90% wide layout up to 1180 px. Reserve 190 px for the sticky contents rail, a 6% gap and up to 70 characters per prose line |
| Illustration | Compose a unique inline SVG from the topic, using lines, shapes and the editorial palette. For workflow recovery, show two paths diverging and rejoining. Decorative art carries no assertions |

Use a light theme throughout. At 850 px and below, move the contents into a sticky horizontal strip, stack the illustration and maintain a readable single column. Long tables and code may scroll inside their own region. Keep focus and anchored headings clear of sticky navigation. Use visible keyboard focus, accessible names, text labels alongside colour and meaningful diagram descriptions. Avoid motion that is necessary to understand a result.

### Content and interaction

- **Answer and findings.** Distinguish Verified, Inferred, Disputed and Unverified in words. These describe evidence quality, not numerical likelihood. Present conflicting observations together and explain their scope.
- **Comparison.** Use a matrix for comparable attributes. Offer workload tabs when the recommendation changes by scenario. Selecting a workload updates the explanation and its citations together. Preserve all scenarios in the file.
- **Architecture and troubleshooting.** Choose labelled SVG flows, code examples or a sequence of checks as the question warrants. Identify illustrative code. Do not manufacture benchmarks or force a comparison into every report.
- **References.** A numbered citation opens a preview with title, excerpt, version or date, and source location. Support click, keyboard and touch. Escape closes the preview and restores focus. Keep a linked reference list at the end so evidence remains accessible without scripting.
- **Copy question.** Copy only the original research question. Offer selectable text if clipboard access fails. Exclude host flags, hidden context and worker instructions.
- **Limits.** Explain missing evidence and what would settle the question. A partial report should be recognizable from its opening paragraph.

The HTML needs no server, account, fonts, libraries or other files. Network requests occur only when a reader follows an external source link. No dark mode, dedicated print stylesheet or PDF export is planned.

## The library

Use the same masthead, typography and rules as the article. Present a searchable archive with a pinned section followed by newest-first dated entries. Each entry includes title, summary, project, date, topics, report ID and a direct article link. Show the pin command beside the ID. Pinning takes effect through Lumos, so a browser's local storage cannot determine retention.

Open on Personal. Switching to Sandbox replaces the list with test reports. Search across title, topic and summary. Combine with project and date filters. Show a clear distinction between an empty library and filters with no matches, with a reset action for the latter. Keep the archive usable after regeneration by linking to stable report directories.

Each environment keeps all pinned reports and protected baselines plus its newest 30 other reports. Explain that limit in the archive and warn that unpinning an older report can make it eligible for cleanup on the next successful publication.
