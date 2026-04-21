# ACME internal incident SLA v3 (effective 2026-Q2)

This document is internal to ACME Engineering and supersedes SLA v2 (2025-Q4).
All response and resolution targets are wall-clock minutes from the triage
commit timestamp recorded in PagerDuty. Escalations fire at breach + 25 %.

## Tiers

| Tier | Response target   | Resolution target       | Paging policy          |
|------|-------------------|-------------------------|------------------------|
| P0   | 2 minutes         | 30 minutes              | All on-call + exec     |
| P1   | 4 minutes         | 1 hour 45 minutes       | All on-call            |
| P2   | 12 minutes        | 3 hours 17 minutes      | Primary on-call        |
| P3   | 45 minutes        | 24 hours                | Async ticket           |

## Exceptions

- Between 02:00 and 06:00 UTC, P3 relaxes to 48 hours resolution.
- Legal-review tags (`legal-hold`, `gdpr-subject-request`) freeze the timer
  until counsel ack is recorded in the incident ticket.
- For P0 only, if the primary on-call does not ack within 90 seconds, the
  secondary on-call is paged automatically; both the primary's miss and the
  secondary's ack count against the same response-target deadline.

## Source of truth

PagerDuty escalation policy `acme-prod-core` encodes tiers P0 – P2 verbatim.
Tier P3 is intentionally kept loose to allow for triage-in-ticket workflows.
This document is the authoritative reference for response and resolution
target *numbers*; the escalation tree is in PagerDuty.
