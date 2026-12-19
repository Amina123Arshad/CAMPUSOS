# CAMPUSOS Public Competition Documentation Pack

This folder contains a curated, public-facing description of CAMPUSOS for
competition review. It is intentionally concise and does not reproduce
historical database counts, private identifiers, backup paths, environment
files, screenshots, or live operational data.

## Package contents

1. [Project overview and problem statement](01_PROJECT_OVERVIEW.md)
2. [Architecture and technology stack](02_ARCHITECTURE.md)
3. [Core modules and end-to-end workflows](03_CORE_MODULES.md)
4. [AI and GenAI architecture](04_AI_GENAI.md)
5. [Data provenance and synthetic-data disclosure](05_DATA_PROVENANCE.md)
6. [Security, privacy and role-based access](06_SECURITY_PRIVACY.md)
7. [Local setup and execution](07_SETUP.md)
8. [Testing evidence and historical scope](08_TESTING_EVIDENCE.md)
9. [Three-minute competition demonstration script](09_DEMO_SCRIPT.md)
10. [Known limitations and future deployment pathway](10_LIMITATIONS.md)

## Public-use boundaries

- CAMPUSOS is a local demonstration application, not an official COMSATS
  implementation or an official university integration.
- Attendance uses fictional department-group workflows. It is not connected to
  a real timetable, course assignment, or institutional academic system.
- Staff directory entries and policy documents are fictional demonstration
  content.
- Workload forecasting is a 7-day rolling-average statistical baseline, not a
  calibrated ML forecast.
- Gemini is optional. Live Gemini operation has not been verified.
- SQLite and process-local rate limiting support the current local,
  single-instance demonstration. They are not evidence of a proven
  multi-worker production deployment.
- The package does not claim that a live public deployment or recorded
  competition video exists.

## Documentation status

The package was prepared from verified source files and dated historical
reports in the project repository. Historical test reports remain historical;
their counts should not be presented as the current suite without rerunning
the commands.
