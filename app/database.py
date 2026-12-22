from __future__ import annotations

from pathlib import Path
from typing import Generator

from sqlalchemy import URL, create_engine, event, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request

from app.models import Base, Department, RequestType, RequestTypeVersion


def make_engine(database_url: str | URL) -> Engine:
    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False, "timeout": 15}
        if str(database_url).startswith("sqlite")
        else {},
    )

    if engine.dialect.name == "sqlite":
        if engine.url.database and engine.url.database != ":memory:":
            Path(engine.url.database).expanduser().parent.mkdir(
                parents=True, exist_ok=True
            )

        @event.listens_for(engine, "connect")
        def enable_sqlite_constraints(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.close()

    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def seed_default_departments(
    session_factory: sessionmaker[Session],
    *,
    allow_demo_departments: bool,
) -> None:
    """Seed fictional departments only when explicitly allowed in a non-production environment."""
    if not allow_demo_departments:
        return
    with session_factory.begin() as session:
        has_departments = session.scalar(select(Department.id).limit(1))
        if has_departments is None:
            session.add_all(
                [
                    Department(code="DEMO-COMP", name="Computing (Demo)"),
                    Department(
                        code="DEMO-SERVICES", name="Student Services (Demo)"
                    ),
                ]
            )


def seed_request_types(session_factory: sessionmaker[Session]) -> None:
    definitions = [
        ("character_certificate", "Character certificate", "Request an administrative character certificate.", "certificate", True, True, True, [
            {"key": "purpose", "label": "Purpose", "type": "text", "required": True, "max_length": 160},
            {"key": "additional_information", "label": "Additional information", "type": "textarea", "required": False, "max_length": 1000},
        ]),
        ("leave", "Leave request", "Submit a leave request for department review.", "leave", True, True, False, [
            {"key": "start_date", "label": "Start date", "type": "date", "required": True},
            {"key": "end_date", "label": "End date", "type": "date", "required": True},
            {"key": "reason", "label": "Reason", "type": "textarea", "required": True, "max_length": 1000},
        ]),
        ("document_request", "General document request", "Request an administrative document.", "document", True, True, False, [
            {"key": "document_type", "label": "Document type", "type": "text", "required": True, "max_length": 100},
            {"key": "purpose", "label": "Purpose", "type": "textarea", "required": True, "max_length": 500},
            {"key": "additional_information", "label": "Additional information", "type": "textarea", "required": False, "max_length": 1000},
        ]),
        ("profile_correction", "Profile correction", "Request verification and correction of an official student profile field.", "administrative", True, True, False, [
            {"key": "field_name", "label": "Field requiring correction", "type": "select", "required": True, "allowed_values": ["full_name", "student_number", "degree_program", "admission_year", "current_semester", "enrollment_status"]},
            {"key": "proposed_value", "label": "Proposed value", "type": "textarea", "required": True, "max_length": 2000},
            {"key": "reason", "label": "Reason", "type": "textarea", "required": True, "max_length": 2000},
        ]),
    ]
    with session_factory.begin() as session:
        for code, name, description, category, requires_recommendation, requires_final_approval, generates_document, fields in definitions:
            existing = session.scalar(select(RequestType).where(RequestType.code == code))
            if existing is not None:
                continue
            request_type = RequestType(
                code=code,
                name=name,
                description=description,
                category=category,
                is_active=True,
                routing_department_id=None,
                requires_recommendation=requires_recommendation,
                requires_final_approval=requires_final_approval,
                generates_document=generates_document,
                form_fields=fields,
            )
            session.add(request_type)
            session.flush()
            session.add(RequestTypeVersion(
                request_type_id=request_type.id,
                version=1,
                name=name,
                description=description,
                category=category,
                routing_department_id=None,
                requires_recommendation=requires_recommendation,
                requires_final_approval=requires_final_approval,
                generates_document=generates_document,
                form_fields=fields,
            ))


def initialize_database(
    engine: Engine,
    session_factory: sessionmaker[Session],
    *,
    environment: str,
    allow_demo_departments: bool = True,
) -> None:
    """Create an unstamped non-production schema and ensure seed data exists."""
    # When Alembic manages the database, skip create_all() so migrations remain authoritative.
    if not inspect(engine).has_table("alembic_version"):
        if environment.strip().lower() == "production":
            raise RuntimeError(
                "Production database is missing Alembic version tracking. "
                "Run `python -m alembic upgrade head` before starting CAMPUSOS."
            )
        Base.metadata.create_all(bind=engine)
    seed_default_departments(
        session_factory,
        allow_demo_departments=allow_demo_departments,
    )
    seed_request_types(session_factory)


def get_db(request: Request) -> Generator[Session, None, None]:
    session_factory = request.app.state.session_factory
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
