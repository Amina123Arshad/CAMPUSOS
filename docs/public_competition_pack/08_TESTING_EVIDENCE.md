# Testing Evidence and Historical Scope

This document preserves dated historical evidence from repository reports.
It does not claim that the current suite has the same count unless the commands
are rerun.

## Historical gap-closure evidence — 2026-12-19

The repository's competition gap closure test report records:

- Full Python suite: **103 passed, 0 failed**.
- Gap-specific migration/attendance/forecast slice:
  **9 passed, 0 failed**.
- JavaScript syntax checks: passed.
- Frontend modular harness: **15 modules passed**.
- `pip check`: no broken requirements.
- Isolated migration checks: 0007 attendance tables present and integrity/foreign
  key checks passed.

The report's scope covered attendance group/session creation, record updates,
cross-department denial, closed-session edit rejection, student privacy,
administrator summaries, normal and insufficient forecasts, and department
scope.

## Historical attendance deployment evidence — 2026-12-19

The repository's live attendance migration deployment report records:

- Full Python suite: **108 passed, 0 failed**.
- Focused attendance/frontend suite: **20 passed, 0 failed**.
- JavaScript syntax: passed.
- Frontend modular harness: **15 modules passed**.
- `pip check`: no broken requirements.
- `alembic check`: no new upgrade operations detected.

The report also records isolated browser verification for reviewer, student,
and administrator attendance workflows. It does not claim a live public
deployment or formal viewport certification.

## Historical AI engineering evidence

The repository's AI engineering audit records:

- Complete suite: **99 tests successfully executed**.
- Automated coverage for prompt injection, malicious retrieved text,
  private-data requests, malformed Gemini responses, invalid citations,
  provider failure, PII minimization, department scope, summary correctness,
  metric consistency and reviewer advisory behavior.

The audit explicitly states that live Gemini behavior was not verified and
calibrated model accuracy/precision/recall was not claimed.

## Current verification rule

For a current competition submission, rerun the commands in the repository
README and record the exact date, scope, and result. Do not reuse an older
count as current evidence.
