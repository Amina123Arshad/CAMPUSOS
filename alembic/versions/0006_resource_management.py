"""campus resource and facility management

Revision ID: 0006_resource_management
Revises: 0005_faculty_department_operations
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006_resource_management"
down_revision: Union[str, Sequence[str], None] = "0005_faculty_department_operations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    try:
        inspector = sa.inspect(bind)
    except sa.exc.NoInspectionAvailable:
        inspector = None
    if inspector is not None and inspector.has_table("campus_resources"):
        return
    op.create_table(
        "campus_resources",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("resource_type", sa.String(length=32), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("department_id", sa.Integer(), nullable=False),
        sa.Column("building", sa.String(length=160), nullable=True),
        sa.Column("room_number", sa.String(length=40), nullable=True),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("facilities", sa.JSON(), nullable=True),
        sa.Column("opening_time", sa.String(length=5), nullable=False),
        sa.Column("closing_time", sa.String(length=5), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_maintenance", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("capacity >= 1", name="ck_campus_resources_capacity"),
        sa.CheckConstraint(
            "resource_type IN ('classroom', 'computer_lab', 'science_lab', 'seminar_hall', 'meeting_room', 'other')",
            name="ck_campus_resources_type",
        ),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    with op.batch_alter_table("campus_resources", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_campus_resources_code"), ["code"], unique=True)
        batch_op.create_index(batch_op.f("ix_campus_resources_department_id"), ["department_id"], unique=False)
        batch_op.create_index("ix_campus_resources_department_active", ["department_id", "is_active"], unique=False)
        batch_op.create_index("ix_campus_resources_search", ["name", "code"], unique=False)

    op.create_table(
        "resource_maintenance",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("resource_id", sa.Integer(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("end_at > start_at", name="ck_resource_maintenance_interval"),
        sa.ForeignKeyConstraint(["resource_id"], ["campus_resources.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("resource_maintenance", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_resource_maintenance_resource_id"), ["resource_id"], unique=False)
        batch_op.create_index("ix_resource_maintenance_resource_start", ["resource_id", "start_at"], unique=False)

    op.create_table(
        "resource_bookings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("public_id", sa.String(length=32), nullable=False),
        sa.Column("resource_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("attendee_count", sa.Integer(), nullable=False),
        sa.Column("additional_information", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("information_request", sa.Text(), nullable=True),
        sa.Column("decision_remarks", sa.Text(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("end_at > start_at", name="ck_resource_booking_interval"),
        sa.CheckConstraint(
            "status IN ('requested', 'under_review', 'information_requested', 'approved', 'rejected', 'cancelled')",
            name="ck_resource_booking_status",
        ),
        sa.CheckConstraint("attendee_count >= 1", name="ck_resource_booking_attendees"),
        sa.ForeignKeyConstraint(["resource_id"], ["campus_resources.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("public_id"),
    )
    with op.batch_alter_table("resource_bookings", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_resource_bookings_public_id"), ["public_id"], unique=True)
        batch_op.create_index(batch_op.f("ix_resource_bookings_resource_id"), ["resource_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_resource_bookings_user_id"), ["user_id"], unique=False)
        batch_op.create_index("ix_resource_booking_resource_status_time", ["resource_id", "status", "start_at", "end_at"], unique=False)
        batch_op.create_index("ix_resource_booking_user_created", ["user_id", "created_at"], unique=False)


def downgrade() -> None:
    raise RuntimeError("Refusing to downgrade 0006_resource_management: would remove resource and booking history.")
