# Live personal runs

> These runs were recorded on 2026-12-13, before the project was renamed from Research Gandalf (`/research-gandalf`, `gandalf-*` workers) to Lumos. The commands below use the current names.

One real technical-decision question on each host, in the personal environment: web search, `gh` and the current repository. Reports and transcripts stay in `.research/`, out of version control; this file records how the runs were made and what was checked.

Question, run from this repository's root:

> For Lumos v0.2 session history and evidence retrieval, should we use SQLite with FTS5 or a plain JSON-file store?

## Claude Code (verified 2026-12-13, Claude Code 2.1.346)

```bash
claude -p "/lumos For Lumos v0.2 session history and evidence retrieval, should we use SQLite with FTS5 or a plain JSON-file store?" \
  --output-format stream-json --verbose \
  --allowedTools "Read,Grep,Glob,Write,Edit,Agent,WebSearch,WebFetch,Bash(python3:*),Bash(gh:*),Bash(git:*)" > live.jsonl
python3 tests/acceptance/audit_run.py claude --live live.jsonl
```

Four workers in parallel, then one targeted code follow-up: 2 of 3 rounds, 36 of 40 fetches, 50 supported records, `valid`. About 7 minutes. The report names pages that failed (403, 404, 401) and tool permissions the headless allowlist refused. To re-open sources during verification, the orchestrator used the session's general `web-fetch` helper agent; decisions and session writes stayed with the orchestrator.

## Codex (verified 2026-12-13, codex-cli 0.171.0)

```bash
codex exec --json --sandbox workspace-write \
  -c web_search='"live"' -c sandbox_workspace_write.network_access=true \
  "\$lumos For Lumos v0.2 session history and evidence retrieval, should we use SQLite with FTS5 or a plain JSON-file store?" \
  < /dev/null > live.jsonl
python3 tests/acceptance/audit_run.py codex --live live.jsonl
```

Four workers in parallel: 1 of 3 rounds, 12 supported records, `valid`. Codex reaches the web through `tools.web__run` inside its `exec` runner; the auditor extracts those queries and URLs.

## Checks

- `audit_run.py --live` passes: the report validates, and only non-sandbox `lumos-*` workers were dispatched.
- The auditor lists every public query and URL. Reviewed by hand for both runs: none contains this repository's code, file contents or identifiers.
- Each report's Method section states whether workers ran in parallel and which sources were unavailable.

Both hosts recommended SQLite with an FTS5 index as the v0.2 direction. Claude Code kept the per-session JSON files as the record and the index as rebuildable, with a JSON-scan fallback where FTS5 is missing; Codex kept JSON and Markdown for import and export.
