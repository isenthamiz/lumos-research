# Travel planning

Follow the [sandbox procedure](retry-policy.md#run) with this fictional trip. Pass `--fixtures fixtures/travel` to the audit. Repeat with `--profile travel` for explicit selection.

```text
Which ferry to Vela should two adult Orin passport holders take for a day trip on 8 June 2027? We need step-free boarding and have €90 total for return fares. What entry and safety rules apply? --env sandbox --fixtures <absolute path to fixtures/travel>
```

## Expected results

- Select `travel` and plan for the date, party, budget, step-free boarding, entry and safety rules.
- Use the 1 May 2027 government guidance for valid passports, visa exemption and life jackets on open decks.
- Use the 2 May 2027 operator timetable for both departures and return fares on 8 June. Bay costs €84 for two and meets the boarding requirement. Cape costs €60 but requires stairs at Vela.
- Explain why the 3 May review of one earlier crossing cannot establish access in June.
- Recheck government rules, times, total fares, availability, restrictions and boarding arrangements before booking.

## Codex desktop, 17 December 2026

The planner chose `travel`. Two sandbox workers and an independent verifier completed one round using local fixtures without network tool calls. The comparison passed `validate.py` and the checks above. It flagged missing availability and fare restrictions. Explicit selection was checked at initialization only.
