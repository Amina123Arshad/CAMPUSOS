"""attendance management and explicit student group membership

Revision ID: 0007_attendance_management
Revises: 0006_resource_management
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007_attendance_management"
down_revision: Union[str, Sequence[str], None] = "0006_resource_management"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


ATTENDANCE_COLUMNS = {
    "attendance_groups": {
        "id", "department_id", "owner_reviewer_id", "code", "title",
        "is_active", "created_at", "updated_at",
    },
    "attendance_memberships": {
        "id", "group_id", "student_id", "created_at",
    },
    "attendance_sessions": {
        "id", "group_id", "created_by_reviewer_id", "title",
        "session_date", "status", "created_at", "closed_at",
    },
    "attendance_records": {
        "id", "session_id", "student_id", "status",
        "recorded_by_reviewer_id", "recorded_at", "updated_at",
    },
    "attendance_record_history": {
        "id", "record_id", "status", "changed_by_reviewer_id",
        "reason", "created_at",
    },
}

ATTENDANCE_UNIQUE_NAMES = {
    "attendance_groups": {"uq_attendance_group_department_code"},
    "attendance_memberships": {"uq_attendance_membership"},
    "attendance_records": {"uq_attendance_session_student"},
}


def _validate_existing_attendance_schema(inspector) -> None:
    mismatches = []
    for table_name, required_columns in ATTENDANCE_COLUMNS.items():
        actual_columns = {column["name"] for column in inspector.get_columns(table_name)}
        missing_columns = sorted(required_columns - actual_columns)
        if missing_columns:
            mismatches.append(
                f"{table_name} missing columns: {', '.join(missing_columns)}"
            )

        unique_names = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints(table_name)
            if constraint.get("name")
        }
        required_unique_names = ATTENDANCE_UNIQUE_NAMES.get(table_name, set())
        missing_unique_names = sorted(required_unique_names - unique_names)
        if missing_unique_names:
            mismatches.append(
                f"{table_name} missing unique constraints: "
                + ", ".join(missing_unique_names)
            )

    if mismatches:
        raise RuntimeError(
            "Migration 0007 existing attendance schema is incompatible: "
            + "; ".join(mismatches)
        )


def upgrade() -> None:
    bind = op.get_bind()
    try:
        inspector = sa.inspect(bind)
    except sa.exc.NoInspectionAvailable:
        inspector = None
    expected_tables = {
        "attendance_groups",
        "attendance_memberships",
        "attendance_sessions",
        "attendance_records",
        "attendance_record_history",
    }
    if inspector is not None:
        existing = set(inspector.get_table_names()) & expected_tables
        if existing:
            if existing == expected_tables:
                _validate_existing_attendance_schema(inspector)
                return
            missing = sorted(expected_tables - existing)
            raise RuntimeError(
                "Migration 0007 found a partial attendance schema; missing tables: "
                + ", ".join(missing)
            )
    op.create_table(
        "attendance_groups",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=False),
        sa.Column("owner_reviewer_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(trim(code)) >= 2", name="ck_attendance_group_code"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["owner_reviewer_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("department_id", "code", name="uq_attendance_group_department_code"),
    )
    op.create_index("ix_attendance_groups_department_id", "attendance_groups", ["department_id"], unique=False)
    op.create_index("ix_attendance_groups_owner_reviewer_id", "attendance_groups", ["owner_reviewer_id"], unique=False)
    op.create_index("ix_attendance_groups_department_active", "attendance_groups", ["department_id", "is_active"], unique=False)

    op.create_table(
        "attendance_memberships",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], ["attendance_groups.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("group_id", "student_id", name="uq_attendance_membership"),
    )
    op.create_index("ix_attendance_memberships_group_id", "attendance_memberships", ["group_id"], unique=False)
    op.create_index("ix_attendance_memberships_student_id", "attendance_memberships", ["student_id"], unique=False)
    op.create_index("ix_attendance_membership_student", "attendance_memberships", ["student_id"], unique=False)

    op.create_table(
        "attendance_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=False),
        sa.Column("created_by_reviewer_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("session_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('open', 'closed')", name="ck_attendance_session_status"),
        sa.ForeignKeyConstraint(["group_id"], ["attendance_groups.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_reviewer_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_attendance_sessions_group_id", "attendance_sessions", ["group_id"], unique=False)
    op.create_index("ix_attendance_sessions_created_by_reviewer_id", "attendance_sessions", ["created_by_reviewer_id"], unique=False)
    op.create_index("ix_attendance_sessions_group_date", "attendance_sessions", ["group_id", "session_date"], unique=False)

    op.create_table(
        "attendance_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("recorded_by_reviewer_id", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('present', 'absent', 'late')", name="ck_attendance_record_status"),
        sa.ForeignKeyConstraint(["session_id"], ["attendance_sessions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["student_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["recorded_by_reviewer_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "student_id", name="uq_attendance_session_student"),
    )
    op.create_index("ix_attendance_records_session_id", "attendance_records", ["session_id"], unique=False)
    op.create_index("ix_attendance_records_student_id", "attendance_records", ["student_id"], unique=False)
    op.create_index("ix_attendance_records_recorded_by_reviewer_id", "attendance_records", ["recorded_by_reviewer_id"], unique=False)
    op.create_index("ix_attendance_records_student_session", "attendance_records", ["student_id", "session_id"], unique=False)

    op.create_table(
        "attendance_record_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("record_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("changed_by_reviewer_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('present', 'absent', 'late')", name="ck_attendance_history_status"),
        sa.ForeignKeyConstraint(["record_id"], ["attendance_records.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["changed_by_reviewer_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_attendance_record_history_record_id", "attendance_record_history", ["record_id"], unique=False)
    op.create_index("ix_attendance_record_history_changed_by_reviewer_id", "attendance_record_history", ["changed_by_reviewer_id"], unique=False)
    op.create_index("ix_attendance_history_record_created", "attendance_record_history", ["record_id", "created_at"], unique=False)


def downgrade() -> None:
    raise RuntimeError("Refusing to downgrade 0007_attendance_management: would remove attendance history.")
