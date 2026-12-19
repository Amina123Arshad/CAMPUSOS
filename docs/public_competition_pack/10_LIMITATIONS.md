# Known Limitations and Future Deployment Pathway

## Current limitations

- CAMPUSOS is a local demonstration, not an official institutional system.
- Attendance uses fictional department groups; it is not a real timetable,
  course assignment or official academic integration.
- The staff directory is demonstration content and does not prove real
  identities or employment.
- Policy documents are fictional and not official university policies.
- Forecasting is a 7-day rolling-average statistical baseline. It has no
  calibrated accuracy or uncertainty model.
- Gemini is optional and live provider behavior has not been verified.
- SQLite and process-local rate limiting are suitable for the current
  single-instance local setup. They are not proof of multi-worker production
  readiness.
- Formal penetration testing, screen-reader testing, contrast certification,
  and external deployment review are incomplete.
- A live public deployment URL and recorded competition video are not claimed
  by this package.

## Future deployment pathway

A separate approved deployment program should include:

1. Institutional authorization and data-governance review.
2. Approved identity and department provisioning.
3. Managed secrets and TLS configuration.
4. Trusted-proxy, origin, cookie and browser-security review.
5. A managed database and backup/restore policy.
6. Shared rate-limit and session infrastructure for multiple workers.
7. Monitoring, incident response and operational ownership.
8. A formal accessibility and penetration test.
9. Verification of the chosen Gemini account/model if external AI is enabled.
10. A separate public deployment and recording process.

No future deployment should copy synthetic fixtures or live development data
into an official or public environment.
