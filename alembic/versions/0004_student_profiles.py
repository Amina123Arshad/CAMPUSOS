"""student profile management and controlled correction fields

Revision ID: 0004_student_profiles
Revises: 0003_configurable_workflows
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004_student_profiles"
down_revision: Union[str, Sequence[str], None] = "0003_configurable_workflows"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    try:
        inspector = sa.inspect(bind)
    except sa.exc.NoInspectionAvailable:
        inspector = None

    if not getattr(op.get_context(), "as_sql", False):
        user_columns = (
            {column["name"] for column in inspector.get_columns("users")}
            if inspector is not None
            else set()
        )
        with op.batch_alter_table("users", schema=None) as batch_op:
            if "contact_number" not in user_columns:
                batch_op.add_column(sa.Column("contact_number", sa.String(length=40), nullable=True))
            if "degree_program" not in user_columns:
                batch_op.add_column(sa.Column("degree_program", sa.String(length=160), nullable=True))
            if "admission_year" not in user_columns:
                batch_op.add_column(sa.Column("admission_year", sa.Integer(), nullable=True))
            if "current_semester" not in user_columns:
                batch_op.add_column(sa.Column("current_semester", sa.String(length=40), nullable=True))
            if "enrollment_status" not in user_columns:
                batch_op.add_column(sa.Column("enrollment_status", sa.String(length=40), nullable=True))
    else:
        op.add_column("users", sa.Column("contact_number", sa.String(length=40), nullable=True))
        op.add_column("users", sa.Column("degree_program", sa.String(length=160), nullable=True))
        op.add_column("users", sa.Column("admission_year", sa.Integer(), nullable=True))
        op.add_column("users", sa.Column("current_semester", sa.String(length=40), nullable=True))
        op.add_column("users", sa.Column("enrollment_status", sa.String(length=40), nullable=True))

    if getattr(op.get_context(), "as_sql", False):
        return

    try:
        count = bind.execute(sa.text("SELECT COUNT(*) FROM request_types WHERE code = 'profile_correction'")).scalar_one()
    except Exception:
        count = 0
    if count:
        return

    now = datetime.now(timezone.utc)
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
    fields = [
        {
            "key": "field_name",
            "label": "Field requiring correction",
            "type": "select",
            "required": True,
            "allowed_values": [
                "full_name",
                "student_number",
                "degree_program",
                "admission_year",
                "current_semester",
                "enrollment_status",
            ],
        },
        {
            "key": "proposed_value",
            "label": "Proposed value",
            "type": "textarea",
            "required": True,
            "max_length": 2000,
        },
        {
            "key": "reason",
            "label": "Reason",
            "type": "textarea",
            "required": True,
            "max_length": 2000,
        },
    ]
    op.bulk_insert(request_types, [{
        "code": "profile_correction",
        "name": "Profile correction",
        "description": "Request verification and correction of an official student profile field.",
        "category": "administrative",
        "is_active": True,
        "routing_department_id": None,
        "requires_recommendation": True,
        "requires_final_approval": True,
        "generates_document": False,
        "form_fields": fields,
        "created_at": now,
        "updated_at": now,
    }])

    row = bind.execute(sa.text("SELECT id FROM request_types WHERE code = 'profile_correction'")).first()
    if row is not None:
        request_type_versions = sa.table(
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
        op.bulk_insert(request_type_versions, [{
            "request_type_id": row[0],
            "version": 1,
            "name": "Profile correction",
            "description": "Request verification and correction of an official student profile field.",
            "category": "administrative",
            "routing_department_id": None,
            "requires_recommendation": True,
            "requires_final_approval": True,
            "generates_document": False,
            "form_fields": fields,
            "created_at": now,
        }])


def downgrade() -> None:
    raise RuntimeError(
        "Refusing to downgrade 0004_student_profiles: downgrading would remove "
        "student profile fields and profile correction configuration."
    )
