# Core Modules and End-to-End Workflows

## Authentication and role entry

The shared login page selects a role through the account's server-side role,
not through a user-controlled role switch. Public registration creates only
student accounts. Privileged accounts are provisioned through the local CLI.

## Application workflow

1. A student registers and selects an active department.
2. The student chooses a request type and submits a validated form.
3. The application is stored with status history.
4. A reviewer in the application's department starts review, requests missing
   information, or adds a recommendation.
5. An administrator approves or rejects the application.
6. Approval of a character-certificate request generates a demonstration
   certificate.
7. The student sees status history and may download the generated document.

Reviewers cannot make final approval/rejection decisions.

## Certificates

Generated character certificates are labeled:

**DEMONSTRATION ONLY — NOT AN OFFICIAL UNIVERSITY CERTIFICATE**

Public verification accepts a verification identifier and returns minimal
facts. It does not expose a student's private profile or application details.

## Resource management

Students can discover active resources, check availability, submit bookings,
view their own history, and cancel eligible pending or confirmed bookings.
Reviewers have a department-scoped queue and detail view but no decision
controls. Administrators manage resources and maintenance periods and make
final booking decisions.

Before approving a pending booking, the server rechecks:

- The resource is active.
- The resource is not under maintenance.
- The requested attendee count does not exceed current capacity.
- The requested interval does not conflict with a confirmed booking.
- Maintenance does not overlap the requested interval.

A failed recheck returns HTTP 409 and leaves the booking pending.

## Fictional attendance

Attendance uses explicit department-scoped fictional groups:

- A reviewer owns groups in their department.
- Active same-department students are added as memberships.
- A reviewer creates open sessions and saves Present/Absent/Late records.
- Status changes append immutable history.
- Closing a session makes it read-only.
- Students retrieve only their own attendance.
- Administrators receive aggregate department summaries.
- Individual session detail is limited to the owning reviewer.

This is a demonstration workflow. It does not model a real timetable,
course assignment, official class roster, or institutional academic
integration.

## Faculty/staff directory

The administrator can manage department-backed directory entries. Synthetic
demonstration entries are clearly marked and use reserved `.invalid` domains.
The directory is not evidence of real staff identities or official employment
records.

## Notifications, audit and analytics

The application stores in-app notifications and append-only audit events for
workflow actions. Dashboard statistics and CSV exports are calculated from
database records. The workload estimate is an explainable rolling-average
baseline, not an ML forecast.
