---
name: engineering
description: Technical questions about how software behaves or which technical approach to take, such as library behaviour, configuration, architecture, performance or migration.
---

## Planning

Establish what the answer depends on:

- **Versions:** the release in use, and any release the user may move to.
- **Platforms:** language, runtime, operating system and hosting.
- **Scale:** load, data size and latency targets, when they could change the answer.
- **Existing code:** what the current repository already does or depends on, when the question concerns it.
- **Operating constraints:** deployment, security, support and the team's ability to run it.

Take these from the question and the current repository. Record an unknown that could change the answer as a gap. Do not assume a value.

When the question is about behaviour, plan separate assignments for what the documentation promises and what the code does.

## Evidence rules

- **Supported behaviour** needs official documentation, a specification or release notes for the version in question.
- **Actual behaviour** needs code or tests at a named revision. A default or example file shows only the value set in that file, not what is deployed.
- **Performance** needs a benchmark that states its workload and date. Without both, its numbers do not count.
- **Practitioner reports** are anecdotes. They can point to a problem worth checking, but cannot establish behaviour or performance on their own. A post that repeats the documentation adds no support to it.
- Evidence for one version does not support a claim about another.

## Report

Cover these in order:

1. **Answer:** the direct answer, with the version and environment it applies to.
2. **Trade-offs:** what the answer or recommended option costs, and when an alternative fits better. For a factual question, give the practical consequences of the behaviour.
3. **Version limits:** which versions the evidence covers, and where behaviour differs or is unknown.
4. **What would change the recommendation:** the specific facts, such as a version, load or deployed setting, that would lead to a different answer.

Describe practitioner reports as anecdotes wherever they appear.
