from __future__ import annotations

import argparse
import getpass
import re
import sys
from pathlib import Path
from datetime import datetime, timezone

from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import cleanup_expired_sessions, hash_password
from app.config import Settings
from app.database import initialize_database, make_engine, make_session_factory
from app.models import (
    AttendanceGroup,
    AttendanceSession,
    Department,
    StaffDirectoryEntry,
    User,
)
from app.auth import AuthContext
from app.services.attendance_service import (
    add_attendance_members,
    close_attendance_session,
    create_attendance_group,
    create_attendance_session,
    save_attendance_records,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="CAMPUSOS local setup commands")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="Create missing tables and demo departments")
    create = commands.add_parser(
        "create-account", help="Interactively create an administrator or reviewer"
    )
    create.add_argument("--role", required=True, choices=("administrator", "reviewer"))
    cleanup = commands.add_parser(
        "cleanup-sessions",
        help="Delete a bounded batch of old expired or revoked sessions",
    )
    cleanup.add_argument("--retention-days", type=int, default=30)
    cleanup.add_argument("--max-rows", type=int, default=1000)
    commands.add_parser(
        "seed-demo-directory",
        help="Seed fictional faculty/staff entries into an isolated database",
    )
    commands.add_parser(
        "seed-demo-attendance",
        help="Seed fictional attendance scenarios into an isolated database at revision 0007",
    )
    args = parser.parse_args()

    settings = Settings.from_environment()
    if args.command in {"seed-demo-directory", "seed-demo-attendance"}:
        if _targets_live_database(settings.database_url):
            print(
                "Refusing to seed demonstration data into the live database.",
                file=sys.stderr,
            )
            return 2
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    try:
        initialize_database(
            engine,
            session_factory,
            environment=settings.environment,
        )
        if args.command == "init-db":
            print("Database initialized safely; existing tables and records were preserved.")
            return 0
        if args.command == "cleanup-sessions":
            try:
                with session_factory.begin() as db:
                    removed = cleanup_expired_sessions(
                        db,
                        retention_days=args.retention_days,
                        max_rows=args.max_rows,
                    )
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 2
            print(f"Removed {removed} expired or revoked session record(s).")
            return 0
        if args.command == "seed-demo-directory":
            with session_factory() as db:
                return _seed_demo_directory(db)
        if args.command == "seed-demo-attendance":
            with session_factory() as db:
                return _seed_demo_attendance(db, engine)
        with session_factory() as db:
            return _create_privileged_account(db, args.role)
    finally:
        engine.dispose()


def _create_privileged_account(db: Session, role: str) -> int:
    full_name = input("Full name: ").strip()
    email = input("Email: ").strip().lower()
    if not full_name or len(full_name) > 160:
        print("Full name must be between 1 and 160 characters.", file=sys.stderr)
        return 2
    if not _valid_email(email):
        print("Enter a valid email address.", file=sys.stderr)
        return 2
    if db.scalar(select(User.id).where(User.email == email)):
        print("An account already uses that email.", file=sys.stderr)
        return 2

    department_id = None
    if role == "reviewer":
        departments = db.scalars(
            select(Department).where(Department.is_active.is_(True)).order_by(
                Department.name
            )
        ).all()
        if not departments:
            print("Create an active department before adding a reviewer.", file=sys.stderr)
            return 2
        print("Active departments:")
        for department in departments:
            print(f"  {department.id}: {department.name} ({department.code})")
        raw_department_id = input("Department ID: ").strip()
        if not raw_department_id.isdigit():
            print("Department ID must be numeric.", file=sys.stderr)
            return 2
        department_id = int(raw_department_id)
        department = db.get(Department, department_id)
        if department is None or not department.is_active:
            print("Select an active department.", file=sys.stderr)
            return 2

    password = getpass.getpass("Initial password (hidden): ")
    confirmation = getpass.getpass("Confirm password (hidden): ")
    if len(password) < 12 or len(password) > 128:
        print("Password must contain 12 to 128 characters.", file=sys.stderr)
        return 2
    if password != confirmation:
        print("Passwords do not match.", file=sys.stderr)
        return 2

    account = User(
        full_name=full_name,
        email=email,
        password_hash=hash_password(password),
        role=role,
        department_id=department_id,
        student_number=None,
        is_active=True,
    )
    db.add(account)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        print("Account conflicts with an existing record.", file=sys.stderr)
        return 2
    print(f"Created {role} account for {email}.")
    return 0


def _targets_live_database(database_url: str) -> bool:
    if not database_url.startswith("sqlite"):
        return False
    if database_url.startswith("sqlite:///"):
        raw_path = database_url[len("sqlite:///"):]
    else:
        raw_path = database_url
    if raw_path in {"", ":memory:"}:
        return False
    live_path = (Path.cwd() / "campusos.db").resolve()
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = (Path.cwd() / candidate).resolve()
    else:
        candidate = candidate.resolve()
    return candidate == live_path


def _seed_demo_directory(db: Session) -> int:
    departments = db.scalars(
        select(Department).where(Department.is_active.is_(True)).order_by(Department.name)
    ).all()
    if not departments:
        print("No active department exists for synthetic directory records.", file=sys.stderr)
        return 2
    department = departments[0]
    entries = [
        (
            "Dr. Sara Ahmed",
            "Demonstration Faculty Member (Synthetic)",
            "faculty",
            "sara.ahmed@example.invalid",
        ),
        (
            "Mr. Hamza Khan",
            "Demonstration Staff Member (Synthetic)",
            "staff",
            "hamza.khan@example.invalid",
        ),
        (
            "Ms. Ayesha Malik",
            "Demonstration Administrative Officer (Synthetic)",
            "administration",
            "ayesha.malik@example.invalid",
        ),
    ]
    created = 0
    skipped = 0
    for display_name, designation, category, email in entries:
        existing = db.scalar(
            select(StaffDirectoryEntry.id).where(
                StaffDirectoryEntry.department_id == department.id,
                StaffDirectoryEntry.display_name == display_name,
                StaffDirectoryEntry.public_email == email,
            )
        )
        if existing is not None:
            skipped += 1
            continue
        db.add(
            StaffDirectoryEntry(
                user_id=None,
                department_id=department.id,
                display_name=display_name,
                designation=designation,
                category=category,
                office_location="Synthetic Demonstration Office",
                public_email=email,
                public_phone="000-000-0000",
                is_active=True,
            )
        )
        created += 1
    db.commit()
    print(
        "SYNTHETIC DEMONSTRATION DATA — NOT OFFICIAL COMSATS UNIVERSITY RECORDS."
    )
    print(f"Faculty/staff demo seeding complete: {created} created, {skipped} skipped.")
    return 0


def _seed_demo_attendance(db: Session, engine) -> int:
    inspector = inspect(engine)
    required_tables = {
        "attendance_groups",
        "attendance_memberships",
        "attendance_sessions",
        "attendance_records",
        "attendance_record_history",
    }
    if not required_tables.issubset(set(inspector.get_table_names())):
        print(
            "Attendance tables are unavailable. Upgrade the isolated database to 0007 first.",
            file=sys.stderr,
        )
        return 2

    department = db.scalar(
        select(Department).where(Department.is_active.is_(True)).order_by(Department.name)
    )
    if department is None:
        print("No active department exists for synthetic attendance.", file=sys.stderr)
        return 2

    password_hash = hash_password("fictional-demo-attendance-password-42")
    reviewer = db.scalar(
        select(User).where(User.email == "demo.reviewer@example.invalid")
    )
    if reviewer is None:
        reviewer = User(
            full_name="Demo Attendance Reviewer",
            email="demo.reviewer@example.invalid",
            password_hash=password_hash,
            role="reviewer",
            department_id=department.id,
            student_number=None,
            is_active=True,
        )
        db.add(reviewer)
        db.flush()
    elif reviewer.role != "reviewer" or reviewer.department_id != department.id:
        print("Synthetic reviewer account conflicts with existing records.", file=sys.stderr)
        return 2

    administrator = db.scalar(
        select(User).where(User.email == "demo.administrator@example.invalid")
    )
    if administrator is None:
        administrator = User(
            full_name="Demo Attendance Administrator",
            email="demo.administrator@example.invalid",
            password_hash=password_hash,
            role="administrator",
            department_id=None,
            student_number=None,
            is_active=True,
        )
        db.add(administrator)
        db.flush()

    students = []
    student_specs = [
        ("Demo Student One", "demo.student.one@example.invalid", "DEMO-ATT-001"),
        ("Demo Student Two", "demo.student.two@example.invalid", "DEMO-ATT-002"),
        ("Demo Student Three", "demo.student.three@example.invalid", "DEMO-ATT-003"),
    ]
    for full_name, email, student_number in student_specs:
        student = db.scalar(select(User).where(User.email == email))
        if student is None:
            student = User(
                full_name=full_name,
                email=email,
                password_hash=password_hash,
                role="student",
                department_id=department.id,
                student_number=student_number,
                is_active=True,
            )
            db.add(student)
            db.flush()
        elif (
            student.role != "student"
            or student.department_id != department.id
            or not student.is_active
        ):
            print(f"Synthetic student account conflicts: {email}", file=sys.stderr)
            return 2
        students.append(student)

    auth = AuthContext(user=reviewer, session=None)
    group = db.scalar(
        select(AttendanceGroup).where(
            AttendanceGroup.department_id == department.id,
            AttendanceGroup.code == "DEMO-ATT",
        )
    )
    if group is None:
        group = create_attendance_group(
            db,
            auth,
            "DEMO-ATT",
            "Fictional Department Attendance Group",
            [student.id for student in students],
        )
    else:
        add_attendance_members(
            db,
            auth,
            group.id,
            [student.id for student in students],
        )

    session_specs = [
        ("Fictional Session One", datetime(2026, 10, 1, 9, 0, tzinfo=timezone.utc)),
        ("Fictional Session Two", datetime(2026, 10, 8, 9, 0, tzinfo=timezone.utc)),
    ]
    created_sessions = 0
    skipped_sessions = 0
    for title, session_date in session_specs:
        attendance_session = db.scalar(
            select(AttendanceSession).where(
                AttendanceSession.group_id == group.id,
                AttendanceSession.title == title,
            )
        )
        if attendance_session is not None:
            skipped_sessions += 1
            continue
        attendance_session = create_attendance_session(
            db,
            auth,
            group.id,
            title,
            session_date,
        )
        created_sessions += 1
        status_updates = [
            {"student_id": students[0].id, "status": "present"},
            {"student_id": students[1].id, "status": "absent"},
            {"student_id": students[2].id, "status": "late"},
        ]
        save_attendance_records(
            db,
            auth,
            attendance_session.id,
            status_updates,
            "Synthetic demonstration record",
        )
        if title.endswith("One"):
            close_attendance_session(db, auth, attendance_session.id)

    print(
        "SYNTHETIC DEMONSTRATION DATA — NOT OFFICIAL COMSATS UNIVERSITY RECORDS."
    )
    print(
        f"Attendance demo seeding: {created_sessions} sessions created, "
        f"{skipped_sessions} sessions skipped."
    )
    return 0


def _valid_email(value: str) -> bool:
    return (
        len(value) <= 254
        and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value) is not None
    )


if __name__ == "__main__":
    raise SystemExit(main())
