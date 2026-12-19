# Architecture and Technology Stack

## Runtime architecture

CAMPUSOS uses a single-process FastAPI application:

```text
Browser / local JavaScript
        |
        | HTTP + session cookie + CSRF header
        v
FastAPI routes and dependencies
        |
        v
Service and authorization layer
        |
        v
SQLAlchemy ORM
        |
        v
SQLite database
```

The application serves HTML pages and local static assets. The frontend uses
vanilla JavaScript modules and local CSS; it does not require a Bootstrap CDN
or another external frontend asset provider.

## Technology stack

- **Backend:** FastAPI and Uvicorn.
- **Persistence:** SQLAlchemy 2 and SQLite.
- **Schema management:** Alembic migration revisions.
- **Templates:** Jinja2 server-rendered HTML.
- **Authentication:** Argon2id password hashing, opaque server-side sessions,
  hashed session and CSRF tokens.
- **Local AI:** scikit-learn TF-IDF retrieval.
- **Optional external AI:** Google `google-genai` SDK, disabled by default.
- **Testing:** pytest, HTTPX, JavaScript syntax checks and a frontend harness.
- **Environment:** Windows local setup using Python 3.14 and a virtual
  environment.

## Backend organization

The application separates:

- Route modules for authentication, pages, applications, administration,
  departments, certificates, resources, attendance, notifications, audit,
  staff directory, users and AI.
- Service modules for workflow, authorization, attendance, resources,
  analytics, notifications, audit and AI runtime coordination.
- SQLAlchemy models and Pydantic request/response schemas.
- Database creation and session factory helpers.
- Alembic migration revisions.

## Authorization model

Protected operations use server-derived session identity and role dependencies.
Department-scoped reviewer operations are checked against the reviewer
department. Students are limited to their own applications and attendance.
Administrators retain final decision authority for application and booking
workflows.

## Deployment boundary

The current design is intended for one local process with SQLite. Process-local
rate limiters and SQLite's single-instance concurrency behavior do not
demonstrate a proven multi-worker or public production deployment.
