"""configurable administrative workflow engine

Revision ID: 0003_configurable_workflows
Revises: 0002_notifications_and_audit
"""
from __future__ import annotations

from typing import Sequence, Union
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision: str = "0003_configurable_workflows"
down_revision: Union[str, Sequence[str], None] = "0002_notifications_and_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite" and hasattr(bind, "exec_driver_sql"):
        bind.exec_driver_sql("PRAGMA foreign_keys=OFF")
    try:
        inspector = sa.inspect(bind)
    except sa.exc.NoInspectionAvailable:
        inspector = None
    if inspector is not None and not inspector.has_table("request_types"):
        op.create_table(
            "request_types",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("code", sa.String(length=64), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("category", sa.String(length=32), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("routing_department_id", sa.Integer(), nullable=True),
            sa.Column("requires_recommendation", sa.Boolean(), nullable=False),
            sa.Column("requires_final_approval", sa.Boolean(), nullable=False),
            sa.Column("generates_document", sa.Boolean(), nullable=False),
            sa.Column("form_fields", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "category IN ('certificate', 'leave', 'document', 'administrative')",
                name="ck_request_types_category",
            ),
            sa.ForeignKeyConstraint(
                ["routing_department_id"], ["departments.id"], ondelete="RESTRICT"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("code"),
        )
        with op.batch_alter_table("request_types", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_request_types_code"), ["code"], unique=True)
            batch_op.create_index(batch_op.f("ix_request_types_active"), ["is_active"], unique=False)
            batch_op.create_index(
                batch_op.f("ix_request_types_routing_department_id"),
                ["routing_department_id"],
                unique=False,
            )

    if inspector is None or not inspector.has_table("request_type_versions"):
        op.create_table(
            "request_type_versions",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("request_type_id", sa.Integer(), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("category", sa.String(length=32), nullable=False),
            sa.Column("routing_department_id", sa.Integer(), nullable=True),
            sa.Column("requires_recommendation", sa.Boolean(), nullable=False),
            sa.Column("requires_final_approval", sa.Boolean(), nullable=False),
            sa.Column("generates_document", sa.Boolean(), nullable=False),
            sa.Column("form_fields", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["request_type_id"], ["request_types.id"], ondelete="RESTRICT"
            ),
            sa.ForeignKeyConstraint(
                ["routing_department_id"], ["departments.id"], ondelete="RESTRICT"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "request_type_id", "version", name="uq_request_type_versions"
            ),
        )
        with op.batch_alter_table("request_type_versions", schema=None) as batch_op:
            batch_op.create_index(
                batch_op.f("ix_request_type_versions_request_type_id"),
                ["request_type_id"],
                unique=False,
            )
            batch_op.create_index(
                batch_op.f("ix_request_type_versions_routing_department_id"),
                ["routing_department_id"],
                unique=False,
            )
            batch_op.create_index(
                "ix_request_type_versions_request_type",
                ["request_type_id", "version"],
                unique=False,
            )

    seeded_now = datetime.now(timezone.utc)
    request_types = sa.table(
        "request_types",
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("category", sa.String),
        sa.column("is_active", sa.Boolean),
        sa.column("routing_department_id", sa.Integer),
        sa.column("requires_recommendation", sa.Boolean),
        sa.column("requires_final_approval", sa.Boolean),
        sa.column("generates_document", sa.Boolean),
        sa.column("form_fields", sa.JSON),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )

    definitions = [
        (
            "character_certificate",
            "Character certificate",
            "Request an administrative character certificate.",
            "certificate",
            True,
            True,
            True,
            [
                {"key": "purpose", "label": "Purpose", "type": "text", "required": True, "max_length": 160},
                {"key": "additional_information", "label": "Additional information", "type": "textarea", "required": False, "max_length": 1000},
            ],
        ),
        (
            "leave",
            "Leave request",
            "Submit a leave request for department review.",
            "leave",
            True,
            True,
            False,
            [
                {"key": "start_date", "label": "Start date", "type": "date", "required": True},
                {"key": "end_date", "label": "End date", "type": "date", "required": True},
                {"key": "reason", "label": "Reason", "type": "textarea", "required": True, "max_length": 1000},
            ],
        ),
        (
            "document_request",
            "General document request",
            "Request an administrative document.",
            "document",
            True,
            True,
            False,
            [
                {"key": "document_type", "label": "Document type", "type": "text", "required": True, "max_length": 100},
                {"key": "purpose", "label": "Purpose", "type": "textarea", "required": True, "max_length": 500},
                {"key": "additional_information", "label": "Additional information", "type": "textarea", "required": False, "max_length": 1000},
            ],
        ),
    ]
    rows = []
    for code, name, description, category, requires_recommendation, requires_final_approval, generates_document, fields in definitions:
        rows.append({
            "code": code,
            "name": name,
            "description": description,
            "category": category,
            "is_active": True,
            "routing_department_id": None,
            "requires_recommendation": requires_recommendation,
            "requires_final_approval": requires_final_approval,
            "generates_document": generates_document,
            "form_fields": fields,
            "created_at": seeded_now,
            "updated_at": seeded_now,
        })
    try:
        result = bind.execute(sa.text("SELECT COUNT(*) FROM request_types"))
        existing_request_type_count = result.scalar_one() if result is not None else 0
    except Exception:
        existing_request_type_count = 0
    if not existing_request_type_count and inspector is not None:
        op.bulk_insert(request_types, rows)

    connection = op.get_bind()
    try:
        request_type_rows = connection.execute(
            sa.text("SELECT id, code, name, description, category, routing_department_id, requires_recommendation, requires_final_approval, generates_document, form_fields FROM request_types")
        ).mappings().all()
    except Exception:
        request_type_rows = []
    versions = sa.table(
        "request_type_versions",
        sa.column("request_type_id", sa.Integer),
        sa.column("version", sa.Integer),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("category", sa.String),
        sa.column("routing_department_id", sa.Integer),
        sa.column("requires_recommendation", sa.Boolean),
        sa.column("requires_final_approval", sa.Boolean),
        sa.column("generates_document", sa.Boolean),
        sa.column("form_fields", sa.JSON),
        sa.column("created_at", sa.DateTime),
    )
    version_rows = []
    for row in request_type_rows:
        fields = row["form_fields"]
        if isinstance(fields, str):
            import json
            fields = json.loads(fields)
        version_rows.append({
            "request_type_id": row["id"],
            "version": 1,
            "name": row["name"],
            "description": row["description"],
            "category": row["category"],
            "routing_department_id": row["routing_department_id"],
            "requires_recommendation": row["requires_recommendation"],
            "requires_final_approval": row["requires_final_approval"],
            "generates_document": row["generates_document"],
            "form_fields": fields,
            "created_at": seeded_now,
        })
    try:
        result = bind.execute(sa.text("SELECT COUNT(*) FROM request_type_versions"))
        existing_version_count = result.scalar_one() if result is not None else 0
    except Exception:
        existing_version_count = 0
    if not existing_version_count and inspector is not None:
        op.bulk_insert(versions, version_rows)

    try:
        inspector = sa.inspect(bind)
    except sa.exc.NoInspectionAvailable:
        inspector = None
    application_columns = (
        {column["name"] for column in inspector.get_columns("applications")}
        if inspector is not None
        else set()
    )
    application_indexes = (
        {index["name"] for index in inspector.get_indexes("applications")}
        if inspector is not None
        else set()
    )
    if getattr(op.get_context(), "as_sql", False):
        if "request_type_version_id" not in application_columns:
            op.add_column("applications", sa.Column("request_type_version_id", sa.Integer(), nullable=True))
        if "information_request_message" not in application_columns:
            op.add_column("applications", sa.Column("information_request_message", sa.Text(), nullable=True))
        if "response_data" not in application_columns:
            op.add_column("applications", sa.Column("response_data", sa.JSON(), nullable=True))
        if "ix_applications_request_type_version_id" not in application_indexes:
            op.create_index(
                "ix_applications_request_type_version_id",
                "applications",
                ["request_type_version_id"],
                unique=False,
            )
    else:
        with op.batch_alter_table("applications", schema=None) as batch_op:
            if "request_type_version_id" not in application_columns:
                batch_op.add_column(sa.Column("request_type_version_id", sa.Integer(), nullable=True))
            if "information_request_message" not in application_columns:
                batch_op.add_column(sa.Column("information_request_message", sa.Text(), nullable=True))
            if "response_data" not in application_columns:
                batch_op.add_column(sa.Column("response_data", sa.JSON(), nullable=True))
            if "ix_applications_request_type_version_id" not in application_indexes:
                batch_op.create_index(
                    batch_op.f("ix_applications_request_type_version_id"),
                    ["request_type_version_id"],
                    unique=False,
                )
            batch_op.create_foreign_key(
                "fk_applications_request_type_version_id",
                "request_type_versions",
                ["request_type_version_id"],
                ["id"],
                ondelete="RESTRICT",
            )
            application_constraints = (
                {constraint["name"] for constraint in inspector.get_check_constraints("applications")}
                if inspector is not None
                else set()
            )
            if "ck_applications_type" in application_constraints:
                batch_op.drop_constraint("ck_applications_type", type_="check")
            if "ck_applications_status" in application_constraints:
                batch_op.drop_constraint("ck_applications_status", type_="check")
            batch_op.create_check_constraint(
                "ck_applications_status",
                "status IN ('submitted', 'under_review', 'information_requested', 'approved', 'rejected')",
            )

    try:
        connection.execute(sa.text(
            "UPDATE applications SET request_type_version_id = "
            "(SELECT v.id FROM request_type_versions v "
            "JOIN request_types r ON r.id = v.request_type_id "
            "WHERE r.code = applications.application_type LIMIT 1)"
        ))
    except Exception:
        pass

    if not getattr(op.get_context(), "as_sql", False):
        with op.batch_alter_table("application_status_history", schema=None) as batch_op:
            try:
                history_constraints = {
                    constraint["name"]
                    for constraint in sa.inspect(bind).get_check_constraints("application_status_history")
                }
            except sa.exc.NoInspectionAvailable:
                history_constraints = set()
            if "ck_history_event_type" in history_constraints:
                batch_op.drop_constraint("ck_history_event_type", type_="check")
            if "ck_history_from_status" in history_constraints:
                batch_op.drop_constraint("ck_history_from_status", type_="check")
            if "ck_history_to_status" in history_constraints:
                batch_op.drop_constraint("ck_history_to_status", type_="check")
            batch_op.create_check_constraint(
                "ck_history_event_type",
                "event_type IN ('submitted', 'review_started', 'review_note', 'recommend_approval', 'recommend_rejection', 'information_requested', 'information_response', 'review_resumed', 'approved', 'rejected')",
            )
            batch_op.create_check_constraint(
                "ck_history_from_status",
                "from_status IS NULL OR from_status IN ('submitted', 'under_review', 'information_requested', 'approved', 'rejected')",
            )
            batch_op.create_check_constraint(
                "ck_history_to_status",
                "to_status IN ('submitted', 'under_review', 'information_requested', 'approved', 'rejected')",
            )
    if bind.dialect.name == "sqlite" and hasattr(bind, "exec_driver_sql"):
        bind.exec_driver_sql("PRAGMA foreign_keys=ON")


def downgrade() -> None:
    raise RuntimeError(
        "Refusing to downgrade 0003_configurable_workflows: downgrading would "
        "destroy request type configuration and workflow information."
    )
