# CAMPUSOS

CAMPUSOS is a local demonstration of paperless university administrative requests. It supports student submissions, department-scoped reviewer recommendations, administrator decisions, application history, demonstration certificate verification, database-calculated workload statistics, and optional AI assistance.

Competition gap closure adds explicit department-scoped fictional attendance
groups, attendance sessions and immutable record history, plus an explainable
rolling-average application-workload estimate. Attendance and forecasts use
fictional isolated data for demonstrations and must not be presented as official
institutional records.

Generated certificates are labeled **DEMONSTRATION ONLY — NOT AN OFFICIAL UNIVERSITY CERTIFICATE**. Use fictional demonstration identities and records only.

## Requirements

- Windows
- Python 3.14 (the dependency pins were resolved for Python 3.14 on Windows)
- No Bootstrap bundle or external frontend CDN is used. The application uses local CSS and JavaScript; no internet connection is needed at runtime after Python dependencies are installed.
- Installing `requirements.txt` normally needs internet access to the configured Python package index, unless the pinned packages are already cached or available from an approved mirror.
- No paid services, cloud database, GPU, Docker, or Gemini key are required.
- Local RAG and deterministic AI fallbacks run without an external provider.

Milestone 4 adds local TF-IDF policy retrieval, an optional Gemini provider,
authorized application summaries, and administrator management insights.
Gemini is disabled by default.

## Running CAMPUSOS Locally on Windows

Open PowerShell and change to the project directory:

```powershell
Set-Location D:\CAMPUSOS
```

Create and activate a virtual environment, install the pinned requirements, and
prepare the local environment file:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

The `.env.example` values are safe local defaults. Review `.env` before changing the database path, accepted browser origins, session lifetime, or cookie security setting. For local HTTP on loopback, `CAMPUSOS_COOKIE_SECURE=false`; enable it when serving over HTTPS. Do not commit `.env`.

## Environment separation

Set `CAMPUSOS_ENVIRONMENT=development`, `test`, or `production`. Development and test environments may use isolated SQLite databases and demo department seeding. Production startup requires an explicit `CAMPUSOS_DATABASE_URL`, explicit `CAMPUSOS_ALLOWED_ORIGINS`, and `CAMPUSOS_COOKIE_SECURE=true`. Production startup does not automatically create fictional departments or accounts.

Example production values must use deployment-specific, approved configuration; do not point browser verification or automated tests at the production database.

To use Gemini, explicitly set `AI_PROVIDER=gemini`, provide a valid
`GEMINI_API_KEY`, and set `GEMINI_MODEL` to a model available to your account.
No model name or key is hardcoded. Gemini is not required for application
workflows, local RAG, summaries, or management insights.

The public assistant uses a bounded in-memory rate limiter. Configure
`AI_ASSISTANT_RATE_LIMIT_REQUESTS` and
`AI_ASSISTANT_RATE_LIMIT_WINDOW_SECONDS` in `.env`. It is intended for the
current single-process local deployment; distributed production hosting needs
a shared limiter.

Registration, certificate verification, application submission, and CSV exports
also use bounded process-local limiters. Configure them with the
`REGISTRATION_RATE_LIMIT_*`, `CERTIFICATE_VERIFICATION_RATE_LIMIT_*`,
`APPLICATION_SUBMISSION_RATE_LIMIT_*`, and `EXPORT_RATE_LIMIT_*` environment
variables. Login attempts are configurable with `LOGIN_ATTEMPT_MAXIMUM` and
`LOGIN_ATTEMPT_WINDOW_SECONDS`.

### Public deployment limitations

CAMPUSOS is a local demonstration application, not a deployment that has been
independently approved for public internet exposure. Production startup checks
required settings but do not by themselves make a deployment production-ready.
The default database is SQLite, and the rate limiters described above are
process-local; a multi-worker deployment needs appropriate shared services.
Any public deployment requires a separate security and operations review,
including TLS and trusted-proxy configuration, managed secrets, database
backups, monitoring, and deployment-specific origin and access controls. Do not
expose the development server directly to the internet.

### Initialize the database and create staff accounts

Initialize the database without dropping or resetting existing tables/data:

```powershell
python -m app.cli init-db
```

This command creates missing tables and adds fictional demonstration departments only when the database has no departments. It does not create default user accounts or passwords.

Create the first administrator interactively. The password is entered through a hidden prompt and is never accepted as a command-line argument:

```powershell
python -m app.cli create-account --role administrator
```

Create a department reviewer the same way; select an active department shown by the command:

```powershell
python -m app.cli create-account --role reviewer
```

Students register through the application. Public registration cannot create reviewers or administrators.

### Sign in to reviewer and administrator accounts

The login page is shared by all three roles. A reviewer or administrator signs in
through `/login` with the email/password issued during secure account
provisioning. Public registration does not create privileged accounts.

After login, the dashboard redirects by role:

- Student → student dashboard
- Reviewer → department reviewer dashboard
- Administrator → administrator dashboard

To create a privileged account:

```powershell
python -m app.cli create-account --role reviewer
python -m app.cli create-account --role administrator
```

For a reviewer, select an active department from the CLI department list. The
CLI asks for the password through a hidden prompt and never accepts it as a
command-line argument.

### Isolated synthetic directory and attendance data

Synthetic demo seeders are explicitly invoked and refuse the live `campusos.db`.
Use a disposable SQLite database and set `CAMPUSOS_DATABASE_URL` before running:

```powershell
$env:CAMPUSOS_DATABASE_URL="sqlite:///C:\temp\campusos_demo.sqlite"
$env:CAMPUSOS_ENVIRONMENT="development"
.\.venv\Scripts\python.exe -m app.cli seed-demo-directory
.\.venv\Scripts\python.exe -m alembic upgrade 0007_attendance_management
.\.venv\Scripts\python.exe -m app.cli seed-demo-attendance
```

Both seeders are idempotent. Directory seeding creates only entries under
`.invalid` fictional identities. Attendance seeding creates only synthetic
accounts, groups, memberships, sessions, records, history, and audit/notification
records in the isolated database.

The original local development database has been reported at
`0007_attendance_management`; it is not included in this repository, and that
revision does not describe the state of a fresh clone or another deployment.
Before running any migration or seeder, verify that
`CAMPUSOS_DATABASE_URL` points to a disposable, isolated database. Do not run
these commands against a shared or production database.

### Start the application

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The default SQLite file is `campusos.db` in the current working directory and is ignored by Git.

### Run automated tests

```powershell
python -m pytest -q
```

Tests create isolated temporary SQLite databases. They do not use or delete the development database.

For JavaScript syntax validation, the frontend harness, and dependency
consistency:

```powershell
Get-ChildItem app\static\js\*.js | ForEach-Object {
    node --check $_.FullName
    if ($LASTEXITCODE -ne 0) { throw "JavaScript syntax check failed: $($_.Name)" }
}
node tests\js\frontend_test.js app\static\js\app.js
python -m pip check
```

## Milestone 4 AI features

- `POST /api/v1/ai/assistant` answers questions from local fictional policy
  documents using TF-IDF retrieval. It is public and does not access private
  application records.
- `POST /api/v1/ai/applications/{public_id}/summary` creates an informational
  summary for an administrator or a reviewer in the application's department.
- `GET /api/v1/ai/management-insights` returns database-calculated metrics and
  an explanation for administrators only.

The local knowledge files are in `app/knowledge_base/`. Startup ingests them
into SQLite and rebuilds the in-memory TF-IDF index. Missing or malformed
knowledge files are skipped safely. If Gemini is unavailable, local retrieval
and deterministic summaries remain available.

## Configurable workflow engine

Phase 2 Step 4 adds versioned administrator-managed request types, dynamic server-validated form fields, department routing configuration, and a request-for-information loop. Existing `character_certificate`, `leave`, and `document_request` codes remain compatible.

Administrators manage request types through the dashboard. Historical applications retain immutable configuration snapshots. The migration revision is `0003_configurable_workflows`.

## Student profile management

Phase 2 Step 5 adds validated contact and academic profile fields. Students may edit permitted display/contact fields directly and use the existing configurable workflow to request corrections to official academic or identity fields. Approved corrections update the profile transactionally; reviewer recommendations and rejected corrections do not. The migration revision is `0004_student_profiles`.

## Faculty and department operations

Phase 2 Step 6 adds department metadata, department operational details, and a database-backed faculty/staff directory with administrator-only management. Existing reviewer/student roles do not automatically imply faculty status. The migration revision is `0005_faculty_department_operations`.

## Campus resource management

Phase 2 Step 7 adds database-backed campus resources, maintenance periods, and resource bookings with server-side overlap, capacity, operating-hour, timezone, cancellation, and final-approval checks. Pending requests do not reserve time; only approved bookings block overlapping confirmed reservations. Approval revalidates the resource's current capacity and active/maintenance status; a booking that no longer satisfies those checks remains pending and receives a conflict response.

Phase 2 Step 8 completes reviewer booking queue, maintenance history, student booking history/cancellation, resource administration, booking detail, and concurrent approval verification.

For detailed architecture and configuration, see
[Milestone 4 AI integration](docs/MILESTONE_4_AI_INTEGRATION.md).

## Advanced AI engineering

Phase 3 improves local retrieval, evidence-strength reporting, structured assistant responses, reviewer advisory assistance, and prompt organization. AI remains local-first and Gemini remains optional.

The assistant returns source metadata and an evidence-strength category. Unsupported questions abstain instead of inventing answers. See [the Phase 3 implementation report](docs/PHASE_3_AI_ENGINEERING_IMPLEMENTATION.md).

## API

The REST API base path is `/api/v1`. Interactive API documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) while the local server is running.

## Database behavior

SQLite foreign-key enforcement is enabled on each connection. Application startup creates missing tables and fictional departments only. `create_all()` is not a schema migration mechanism: do not expect it to change existing table structures. Back up the database before any future schema migration.

## Session cleanup

Expired and revoked session records can be cleaned explicitly with a bounded
30-day retention default:

```powershell
python -m app.cli cleanup-sessions --retention-days 30 --max-rows 1000
```

This command does not delete active sessions or workflow/audit history.
