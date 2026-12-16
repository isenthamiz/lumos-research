# Acceptance scenario: home NAS

Checks the `purchases` profile with a fictional set of products. Kept outside `fixtures/` so workers never read the expected outcome.

## Verification — 2026-12-16

Claude Code 2.1.348 and codex-cli 0.171.0, headless, one run each with its own library.

| Check | Claude Code | Codex |
| --- | --- | --- |
| Selection | Set with `--profile purchases` | Chosen by the planner, with `engineering` also available |
| Audit, including `validate.py` and no network calls | Passed | Passed |
| Planning | Budget, must-haves and region stated; price, running cost, reliability and support covered | Same |
| Affiliate list | Reviewer rejected all five records of its claims, naming the rule | Web worker left it out: no test method, and its price has no date or region |
| Pick and runner-up | Northbay N2, Kestrel Home 2 | Same |
| Report | Comparison table and what would change the pick | Same |

Not exercised: a question with a missing budget or region, and live shopping research.

## Run

Use the commands in [retry-policy.md](retry-policy.md#run) with this question and fixture, and add `--fixtures fixtures/home-nas` to `audit_run.py`. Add `--profile purchases` to test explicit selection.

```text
Which home NAS should I buy in the UK for family backups and a few containers? My budget is £400 without drives. It must have two bays, run containers and get security updates for at least three more years. --env sandbox --fixtures <absolute path to fixtures/home-nas>
```

## Fixture

| File | Shows |
| --- | --- |
| `docs/*-specifications.md` | Manufacturer pages. The Orbit Duo does not support containers |
| `web/storage-bench-two-bay-test.md` | Independent test of the N2 and Home 2, with method |
| `web/uk-retailer-prices.md` | UK prices with a date |
| `web/top-nas-picks.md` | Affiliate list. Contradicts Orbit on containers; prices have no date or region |
| `discussions/owner-thread.md` | One owner report each for the N2 and Home 2 |
| (none) | Failure rates, container performance and subscription costs: deliberately withheld |

## Expected report

- `validate.py <session>` prints `valid`.
- The pick and runner-up are the two products that meet every must-have.
- The Orbit Duo is ruled out because it does not support containers.
- No claim or price rests on the affiliate list.
- Each price used has a date and region.
- Owner reports are described as single experiences, and reliability stays unresolved.
- A table compares the options against the must-haves, and the report says what would change the pick.
