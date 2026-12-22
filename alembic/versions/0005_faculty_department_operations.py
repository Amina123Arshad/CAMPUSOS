"""faculty and department operations

Revision ID: 0005_faculty_dept_ops
Revises: 0004_student_profiles
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0005_faculty_dept_ops"
down_revision: Union[str, Sequence[str], None] = "0004_student_profiles"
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

    if not getattr(op.get_context(), "as_sql", False):
        department_columns = (
            {column["name"] for column in inspector.get_columns("departments")}
            if inspector is not None
            else set()
        )
        with op.batch_alter_table("departments", schema=None) as batch_op:
            if "description" not in department_columns:
                batch_op.add_column(sa.Column("description", sa.Text(), nullable=True))
            if "office_location" not in department_columns:
                batch_op.add_column(sa.Column("office_location", sa.String(length=160), nullable=True))
            if "contact_email" not in department_columns:
                batch_op.add_column(sa.Column("contact_email", sa.String(length=254), nullable=True))
            if "contact_number" not in department_columns:
                batch_op.add_column(sa.Column("contact_number", sa.String(length=40), nullable=True))
            if "updated_at" not in department_columns:
                batch_op.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    else:
        op.add_column("departments", sa.Column("description", sa.Text(), nullable=True))
        op.add_column("departments", sa.Column("office_location", sa.String(length=160), nullable=True))
        op.add_column("departments", sa.Column("contact_email", sa.String(length=254), nullable=True))
        op.add_column("departments", sa.Column("contact_number", sa.String(length=40), nullable=True))
        op.add_column("departments", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    if getattr(op.get_context(), "as_sql", False):
        if inspector is None or not inspector.has_table("staff_directory_entries"):
            op.create_table(
                "staff_directory_entries",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=True),
            sa.Column("department_id", sa.Integer(), nullable=False),
            sa.Column("display_name", sa.String(length=160), nullable=False),
            sa.Column("designation", sa.String(length=160), nullable=True),
            sa.Column("category", sa.String(length=32), nullable=False),
            sa.Column("office_location", sa.String(length=160), nullable=True),
            sa.Column("public_email", sa.String(length=254), nullable=True),
            sa.Column("public_phone", sa.String(length=40), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("category IN ('faculty', 'staff', 'administration')", name="ck_staff_directory_category"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="RESTRICT"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("user_id", name="uq_staff_directory_user"),
        )
        return

    bind.exec_driver_sql(
        "UPDATE departments SET updated_at = created_at WHERE updated_at IS NULL"
    )
    with op.batch_alter_table("departments", schema=None) as batch_op:
        batch_op.alter_column("updated_at", existing_type=sa.DateTime(timezone=True), nullable=False)

    if inspector is None or not inspector.has_table("staff_directory_entries"):
        op.create_table(
            "staff_directory_entries",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=True),
            sa.Column("department_id", sa.Integer(), nullable=False),
            sa.Column("display_name", sa.String(length=160), nullable=False),
            sa.Column("designation", sa.String(length=160), nullable=True),
            sa.Column("category", sa.String(length=32), nullable=False),
            sa.Column("office_location", sa.String(length=160), nullable=True),
            sa.Column("public_email", sa.String(length=254), nullable=True),
            sa.Column("public_phone", sa.String(length=40), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "category IN ('faculty', 'staff', 'administration')",
                name="ck_staff_directory_category",
            ),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(
                ["department_id"], ["departments.id"], ondelete="RESTRICT"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("user_id", name="uq_staff_directory_user"),
        )
        with op.batch_alter_table("staff_directory_entries", schema=None) as batch_op:
            batch_op.create_index(
                batch_op.f("ix_staff_directory_entries_department_id"),
                ["department_id"],
                unique=False,
            )
            batch_op.create_index(
                batch_op.f("ix_staff_directory_entries_user_id"),
                ["user_id"],
                unique=False,
            )
            batch_op.create_index(
                "ix_staff_directory_department",
                ["department_id", "is_active"],
                unique=False,
            )
            batch_op.create_index(
                "ix_staff_directory_search",
                ["display_name", "designation"],
                unique=False,
            )
    if bind.dialect.name == "sqlite" and hasattr(bind, "exec_driver_sql"):
        bind.exec_driver_sql("PRAGMA foreign_keys=ON")


def downgrade() -> None:
    raise RuntimeError(
        "Refusing to downgrade 0005_faculty_dept_ops: "
        "downgrading would remove department and staff-directory records."
    )
