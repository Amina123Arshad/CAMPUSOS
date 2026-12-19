from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import URL, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.auth import hash_password
from app.config import Settings
from app.database import make_engine, make_session_factory
from app.main import create_app
from app.models import (
    Application,
    ApplicationStatusHistory,
    AuditEvent,
    Base,
    Certificate,
    Department,
    KnowledgeDocument,
    Notification,
    User,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = PROJECT_ROOT / "alembic.ini"
ORIGIN = "http://testserver"


def _alembic_config(db_path: Path) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def test_fresh_database_alembic_upgrade_and_irreversible_baseline(tmp_path):
    db_path = tmp_path / "fresh.sqlite"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "head")
    command.check(cfg)

    expected_tables = {
        "alembic_version",
        "departments",
        "users",
        "applications",
        "application_status_history",
        "certificates",
        "knowledge_documents",
        "knowledge_chunks",
        "sessions",
        "notifications",
        "audit_events",
        "request_types",
        "request_type_versions",
        "staff_directory_entries",
        "campus_resources",
        "resource_maintenance",
        "resource_bookings",
        "attendance_groups",
        "attendance_memberships",
        "attendance_sessions",
        "attendance_records",
        "attendance_record_history",
    }

    engine = make_engine(URL.create("sqlite", database=str(db_path)))
    try:
        inspector = inspect(engine)
        assert set(inspector.get_table_names()) == expected_tables

        expected_indexes = {
            "departments": {"ix_departments_code"},
            "users": {"ix_users_department_id", "ix_users_email", "ix_users_student_number"},
            "applications": {
                "ix_applications_created_at",
                "ix_applications_department_id",
                "ix_applications_department_status_created",
                "ix_applications_public_id",
                "ix_applications_status",
                "ix_applications_status_created",
                "ix_applications_student_created",
                "ix_applications_student_id",
            },
            "application_status_history": {
                "ix_application_status_history_actor_user_id",
                "ix_application_status_history_application_id",
                "ix_history_application_created",
            },
            "certificates": {"ix_certificates_verification_code"},
            "knowledge_documents": {
                "ix_knowledge_documents_content_sha256",
                "ix_knowledge_documents_slug",
            },
            "knowledge_chunks": {"ix_knowledge_chunks_document_id"},
            "sessions": {
                "ix_sessions_expires_at",
                "ix_sessions_token_hash",
                "ix_sessions_user_expiry",
                "ix_sessions_user_id",
            },
            "notifications": {
                "ix_notifications_created_at",
                "ix_notifications_is_read",
                "ix_notifications_recipient_read_created",
                "ix_notifications_recipient_user_id",
                "ix_notifications_related_application_id",
            },
            "audit_events": {
                "ix_audit_events_actor_created",
                "ix_audit_events_actor_user_id",
                "ix_audit_events_created_at",
                "ix_audit_events_entity",
                "ix_audit_events_entity_type",
                "ix_audit_events_event_created",
                "ix_audit_events_event_type",
            },
        }
        for table_name, required in expected_indexes.items():
            actual = {idx["name"] for idx in inspector.get_indexes(table_name)}
            assert required.issubset(actual), f"Missing indexes on {table_name}"

        session_factory = make_session_factory(engine)
        with session_factory.begin() as db:
            dept = Department(code="DEMO-BASE", name="Baseline Dept")
            db.add(dept)
            db.flush()
            user = User(
                email="baseline.student@example.test",
                password_hash=hash_password("baseline-password-12"),
                full_name="Baseline Student",
                role="student",
                department_id=dept.id,
                student_number="BASE-001",
                is_active=True,
            )
            db.add(user)
            db.flush()
            application = Application(
                public_id="baselineapp001",
                student_id=user.id,
                department_id=dept.id,
                application_type="character_certificate",
                status="submitted",
                form_data={"purpose": "Protected baseline verification"},
            )
            db.add(application)
            db.flush()
            db.add(
                ApplicationStatusHistory(
                    application_id=application.id,
                    actor_user_id=user.id,
                    event_type="submitted",
                    from_status=None,
                    to_status="submitted",
                    remarks=None,
                )
            )
    finally:
        engine.dispose()



    engine = make_engine(URL.create("sqlite", database=str(db_path)))
    try:
        assert set(inspect(engine).get_table_names()) == expected_tables
        with engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert version == "0007_attendance_management"
            mc = MigrationContext.configure(
                conn,
                opts={"compare_type": True, "compare_server_default": True},
            )
            assert compare_metadata(mc, Base.metadata) == []

        session_factory = make_session_factory(engine)
        with session_factory() as db:
            preserved_dept = db.scalar(select(Department).where(Department.code == "DEMO-BASE"))
            preserved_user = db.scalar(select(User).where(User.email == "baseline.student@example.test"))
            preserved_app = db.scalar(select(Application).where(Application.public_id == "baselineapp001"))
            preserved_history = db.scalars(select(ApplicationStatusHistory)).all()
            assert preserved_dept is not None
            assert preserved_user is not None
            assert preserved_app is not None
            assert preserved_app.form_data["purpose"] == "Protected baseline verification"
            assert len(preserved_history) == 1
    finally:
        engine.dispose()


def test_offline_sql_generation(tmp_path, capsys):
    cfg = _alembic_config(tmp_path / "offline.sqlite")
    command.upgrade(cfg, "head", sql=True)
    sql_output = capsys.readouterr().out

    assert "CREATE TABLE departments" in sql_output
    assert "CREATE TABLE applications" in sql_output
    assert "CREATE TABLE certificates" in sql_output
    assert "ck_certificates_demo_only" in sql_output


def test_migrated_database_supports_application_and_constraints(tmp_path):
    db_path = tmp_path / "app-migrated.sqlite"
    command.upgrade(_alembic_config(db_path), "head")

    engine = make_engine(URL.create("sqlite", database=str(db_path)))
    settings = Settings(
        database_url="sqlite:///unused-test-setting.sqlite",
        allowed_origins=frozenset({ORIGIN}),
        session_ttl_seconds=8 * 60 * 60,
        cookie_secure=False,
        max_request_bytes=64 * 1024,
    )
    app = create_app(settings, engine=engine)
    try:
        with TestClient(app) as client:
            assert client.get("/").status_code == 200
            departments = client.get("/api/v1/departments").json()["items"]
            assert len(departments) == 2

            reg = client.post(
                "/api/v1/auth/register",
                headers={"Origin": ORIGIN},
                json={
                    "full_name": "Migrated Student",
                    "email": "migrated@example.test",
                    "password": "migrated-student-password-1",
                    "student_number": "MIG-1001",
                    "department_id": departments[0]["id"],
                },
            )
            assert reg.status_code == 201
            login_resp = client.post(
                "/api/v1/auth/login",
                headers={"Origin": ORIGIN},
                json={
                    "email": "migrated@example.test",
                    "password": "migrated-student-password-1",
                },
            )
            assert login_resp.status_code == 200
            csrf = login_resp.json()["csrf_token"]
            submitted = client.post(
                "/api/v1/applications",
                headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
                json={
                    "application_type": "character_certificate",
                    "form_data": {"purpose": "Alembic verification"},
                },
            )
            assert submitted.status_code == 201

        session_factory = make_session_factory(engine)
        with session_factory() as db:
            fk_on = db.execute(text("PRAGMA foreign_keys")).scalar_one()
            assert fk_on == 1
            assert len(db.scalars(select(KnowledgeDocument)).all()) == 5
            version = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert version == "0007_attendance_management"

            # Foreign key ON DELETE RESTRICT check
            dept = db.scalar(select(Department).order_by(Department.id))
            db.delete(dept)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Check constraint: student without student_number must fail
            bad_user = User(
                email="bad.student@example.test",
                password_hash=hash_password("valid-password-12"),
                full_name="Invalid Student",
                role="student",
                department_id=dept.id,
                student_number=None,
                is_active=True,
            )
            db.add(bad_user)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Unique constraint: duplicate department code must fail
            db.add(Department(code=dept.code, name="Duplicate Code Dept"))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Check constraint: non-demo certificate must fail
            app_row = db.scalar(select(Application).limit(1))
            student_row = db.scalar(select(User).limit(1))
            db.add(
                Certificate(
                    application_id=app_row.id,
                    certificate_number="BAD-CERT-1",
                    verification_code="bad-code-1",
                    issued_by_user_id=student_row.id,
                    is_demo=False,
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
    finally:
        engine.dispose()


def test_partial_attendance_migration_fails_safely(tmp_path):
    db_path = tmp_path / "partial-0007.sqlite"
    cfg = _alembic_config(db_path)
    command.upgrade(cfg, "0006_resource_management")

    engine = make_engine(URL.create("sqlite", database=str(db_path)))
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE attendance_groups ("
                "id INTEGER PRIMARY KEY, department_id INTEGER NOT NULL)"
            )
    finally:
        engine.dispose()

    with pytest.raises(
        RuntimeError,
        match="partial attendance schema",
    ):
        command.upgrade(cfg, "0007_attendance_management")


def test_existing_unstamped_database_compatibility_and_stamp(tmp_path):
    db_path = tmp_path / "legacy-copy.sqlite"
    engine = make_engine(URL.create("sqlite", database=str(db_path)))
    try:
        Base.metadata.create_all(bind=engine)
        session_factory = make_session_factory(engine)
        with session_factory.begin() as db:
            dept = Department(code="DEMO-LEGACY", name="Legacy Dept")
            db.add(dept)
            db.flush()
            user = User(
                email="legacy@example.test",
                password_hash=hash_password("legacy-password-12"),
                full_name="Legacy Student",
                role="student",
                department_id=dept.id,
                student_number="LEG-001",
                is_active=True,
            )
            db.add(user)
            db.flush()
            application = Application(
                public_id="legacyapp001",
                student_id=user.id,
                department_id=dept.id,
                application_type="leave",
                status="submitted",
                form_data={
                    "start_date": "2026-12-18",
                    "end_date": "2026-12-19",
                    "reason": "Legacy preserved record",
                },
            )
            db.add(application)
            db.flush()
            db.add(
                ApplicationStatusHistory(
                    application_id=application.id,
                    actor_user_id=user.id,
                    event_type="submitted",
                    from_status=None,
                    to_status="submitted",
                    remarks=None,
                )
            )
        assert not inspect(engine).has_table("alembic_version")
        with engine.connect() as conn:
            mc = MigrationContext.configure(
                conn,
                opts={"compare_type": True, "compare_server_default": True},
            )
            assert compare_metadata(mc, Base.metadata) == []
    finally:
        engine.dispose()

    cfg = _alembic_config(db_path)
    command.stamp(cfg, "0002_notifications_and_audit")
    command.upgrade(cfg, "head")

    engine = make_engine(URL.create("sqlite", database=str(db_path)))
    try:
        assert inspect(engine).has_table("alembic_version")
        assert inspect(engine).has_table("notifications")
        assert inspect(engine).has_table("audit_events")
        with engine.connect() as conn:
            version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            assert version == "0007_attendance_management"
            mc = MigrationContext.configure(
                conn,
                opts={"compare_type": True, "compare_server_default": True},
            )
            assert compare_metadata(mc, Base.metadata) == []

        session_factory = make_session_factory(engine)
        with session_factory() as db:
            preserved = db.scalar(
                select(Application).where(Application.public_id == "legacyapp001")
            )
            assert preserved is not None
            assert preserved.form_data["reason"] == "Legacy preserved record"
    finally:
        engine.dispose()


def test_step_two_migration_from_baseline_preserves_records_and_enforces_constraints(tmp_path):
    db_path = tmp_path / "upgrade-from-0001.sqlite"
    cfg = _alembic_config(db_path)
    command.upgrade(cfg, "0001_baseline")

    engine = make_engine(URL.create("sqlite", database=str(db_path)))
    try:
        session_factory = make_session_factory(engine)
        with session_factory.begin() as db:
            db.execute(
                text(
                    "INSERT INTO departments "
                    "(code, name, is_active, created_at) "
                    "VALUES ('DEMO-MIG', 'Migration Dept', 1, CURRENT_TIMESTAMP)"
                )
            )
            department_id = db.execute(
                text("SELECT id FROM departments WHERE code='DEMO-MIG'")
            ).scalar_one()
            db.execute(
                text(
                    "INSERT INTO users "
                    "(email, password_hash, full_name, role, department_id, student_number, is_active, created_at, updated_at) "
                    "VALUES ('mig.student@example.test', :password_hash, 'Migration Student', 'student', :department_id, 'MIG-9001', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {
                    "password_hash": hash_password("migration-pass-12"),
                    "department_id": department_id,
                },
            )
            student_id = db.execute(
                text("SELECT id FROM users WHERE email='mig.student@example.test'")
            ).scalar_one()
            db.execute(
                text(
                    "INSERT INTO applications "
                    "(public_id, student_id, department_id, application_type, status, form_data, created_at, updated_at) "
                    "VALUES ('migapp001', :student_id, :department_id, 'leave', 'submitted', "
                    "'{\"start_date\":\"2026-12-18\",\"end_date\":\"2026-12-19\",\"reason\":\"Preserved across 0002\"}', "
                    "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {"student_id": student_id, "department_id": department_id},
            )
    finally:
        engine.dispose()

    command.upgrade(cfg, "head")
    command.check(cfg)

    engine = make_engine(URL.create("sqlite", database=str(db_path)))
    try:
        session_factory = make_session_factory(engine)
        with session_factory() as db:
            preserved = db.scalar(
                select(Application).where(Application.public_id == "migapp001")
            )
            assert preserved is not None
            assert preserved.form_data["reason"] == "Preserved across 0002"

            # CheckConstraint: is_read=True requires non-null read_at
            db.add(
                Notification(
                    recipient_user_id=preserved.student_id,
                    notification_type="application_submitted",
                    title="Invalid read state",
                    message="Should fail check constraint",
                    is_read=True,
                    read_at=None,
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # CheckConstraint: invalid audit outcome must fail
            db.add(
                AuditEvent(
                    actor_user_id=preserved.student_id,
                    event_type="application_submitted",
                    entity_type="application",
                    entity_id=preserved.public_id,
                    outcome="invalid_outcome",
                )
            )
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
    finally:
        engine.dispose()
