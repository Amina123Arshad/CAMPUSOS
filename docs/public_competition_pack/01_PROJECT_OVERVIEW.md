# Project Overview and Problem Statement

## Purpose

CAMPUSOS is a local, role-based paperless university administrative workflow
prototype. It demonstrates how students, department reviewers, and
administrators can submit, review, track, decide, and verify administrative
requests using a single FastAPI application and SQLite database.

The project is designed for a local competition demonstration. It does not
claim official university adoption, a real institutional registry, or a
publicly deployed production service.

## Problem addressed

Administrative requests commonly involve repeated office visits, paper forms,
disconnected status information, manual handoffs, and unclear verification.
CAMPUSOS demonstrates a bounded alternative:

- Students submit and track their own applications.
- Reviewers operate within their assigned department.
- Administrators make final decisions.
- Status history, notifications, and audit events preserve workflow context.
- Approved character-certificate requests generate clearly labeled
  demonstration certificates.
- Public certificate verification returns only minimal facts.

## Intended users

- **Student:** register, submit requests, view personal history, and use the
  public campus assistant.
- **Reviewer:** review applications in one department, request information,
  and add recommendations without final decision authority.
- **Administrator:** manage departments and request types, decide applications,
  manage resources, and view aggregate operational information.

## Scope

The implemented demonstration includes:

- Authentication, session revocation, CSRF protection and role checks.
- Configurable application types and dynamic forms.
- Student profiles and profile-correction workflows.
- Department-scoped reviewer processing.
- Administrator approval/rejection and demonstration certificates.
- Faculty/staff directory administration using fictional entries.
- Campus resources, maintenance periods, availability and bookings.
- Fictional department attendance groups and sessions.
- Notifications, append-only audit events, and database-derived analytics.
- Local policy retrieval, deterministic summaries, and optional Gemini support.

## Explicit non-goals

CAMPUSOS does not claim:

- Official COMSATS integration or adoption.
- Real university policies, student records, staff identities, or academic
  assignments.
- A live Gemini call or verified external model behavior.
- A calibrated machine-learning forecast.
- A proven distributed or public production deployment.
