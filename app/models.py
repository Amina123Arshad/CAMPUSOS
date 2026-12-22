from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    office_location: Mapped[str | None] = mapped_column(String(160), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    contact_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    users: Mapped[list[User]] = relationship(back_populates="department")
    applications: Mapped[list[Application]] = relationship(
        back_populates="department"
    )
    routed_request_types: Mapped[list[RequestType]] = relationship(
        back_populates="routing_department",
        foreign_keys="RequestType.routing_department_id",
    )
    staff_directory_entries: Mapped[list[StaffDirectoryEntry]] = relationship(
        back_populates="department",
        foreign_keys="StaffDirectoryEntry.department_id",
    )
    campus_resources: Mapped[list[CampusResource]] = relationship(
        back_populates="department",
        foreign_keys="CampusResource.department_id",
    )
    attendance_groups: Mapped[list[AttendanceGroup]] = relationship(
        back_populates="department",
        foreign_keys="AttendanceGroup.department_id",
    )

class StaffDirectoryEntry(Base):
    __tablename__ = "staff_directory_entries"
    __table_args__ = (
        CheckConstraint(
            "category IN ('faculty', 'staff', 'administration')",
            name="ck_staff_directory_category",
        ),
        UniqueConstraint("user_id", name="uq_staff_directory_user"),
        Index("ix_staff_directory_department", "department_id", "is_active"),
        Index("ix_staff_directory_search", "display_name", "designation"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    designation: Mapped[str | None] = mapped_column(String(160), nullable=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    office_location: Mapped[str | None] = mapped_column(String(160), nullable=True)
    public_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    public_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    department: Mapped[Department] = relationship(
        back_populates="staff_directory_entries",
        foreign_keys=[department_id],
    )
    user: Mapped[User | None] = relationship(
        back_populates="staff_directory_entry",
        foreign_keys=[user_id],
    )


class CampusResource(Base):
    __tablename__ = "campus_resources"
    __table_args__ = (
        CheckConstraint("capacity >= 1", name="ck_campus_resources_capacity"),
        CheckConstraint(
            "resource_type IN ('classroom', 'computer_lab', 'science_lab', 'seminar_hall', 'meeting_room', 'other')",
            name="ck_campus_resources_type",
        ),
        Index("ix_campus_resources_department_active", "department_id", "is_active"),
        Index("ix_campus_resources_search", "name", "code"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    building: Mapped[str | None] = mapped_column(String(160))
    room_number: Mapped[str | None] = mapped_column(String(40))
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    facilities: Mapped[list[str] | None] = mapped_column(JSON)
    opening_time: Mapped[str] = mapped_column(String(5), nullable=False, default="08:00")
    closing_time: Mapped[str] = mapped_column(String(5), nullable=False, default="20:00")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_maintenance: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    department: Mapped[Department] = relationship(
        back_populates="campus_resources",
        foreign_keys=[department_id],
    )
    maintenance_periods: Mapped[list[ResourceMaintenance]] = relationship(
        back_populates="resource",
        foreign_keys="ResourceMaintenance.resource_id",
    )
    bookings: Mapped[list[ResourceBooking]] = relationship(
        back_populates="resource",
        foreign_keys="ResourceBooking.resource_id",
    )


class ResourceMaintenance(Base):
    __tablename__ = "resource_maintenance"
    __table_args__ = (
        CheckConstraint("end_at > start_at", name="ck_resource_maintenance_interval"),
        Index("ix_resource_maintenance_resource_start", "resource_id", "start_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    resource_id: Mapped[int] = mapped_column(
        ForeignKey("campus_resources.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    resource: Mapped[CampusResource] = relationship(
        back_populates="maintenance_periods",
        foreign_keys=[resource_id],
    )


class ResourceBooking(Base):
    __tablename__ = "resource_bookings"
    __table_args__ = (
        CheckConstraint("end_at > start_at", name="ck_resource_booking_interval"),
        CheckConstraint(
            "status IN ('requested', 'under_review', 'information_requested', 'approved', 'rejected', 'cancelled')",
            name="ck_resource_booking_status",
        ),
        CheckConstraint("attendee_count >= 1", name="ck_resource_booking_attendees"),
        Index("ix_resource_booking_resource_status_time", "resource_id", "status", "start_at", "end_at"),
        Index("ix_resource_booking_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    resource_id: Mapped[int] = mapped_column(
        ForeignKey("campus_resources.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    attendee_count: Mapped[int] = mapped_column(Integer, nullable=False)
    additional_information: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="requested")
    information_request: Mapped[str | None] = mapped_column(Text)
    decision_remarks: Mapped[str | None] = mapped_column(Text)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    resource: Mapped[CampusResource] = relationship(
        back_populates="bookings",
        foreign_keys=[resource_id],
    )
    user: Mapped[User] = relationship(foreign_keys=[user_id])


class RequestType(Base):
    __tablename__ = "request_types"
    __table_args__ = (
        CheckConstraint("category IN ('certificate', 'leave', 'document', 'administrative')",
                       name="ck_request_types_category"),
        Index("ix_request_types_active", "is_active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    routing_department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), index=True
    )
    requires_recommendation: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    requires_final_approval: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    generates_document: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    form_fields: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    routing_department: Mapped[Department | None] = relationship(
        back_populates="routed_request_types",
        foreign_keys=[routing_department_id],
    )
    versions: Mapped[list[RequestTypeVersion]] = relationship(
        back_populates="request_type",
        foreign_keys="RequestTypeVersion.request_type_id",
    )


class RequestTypeVersion(Base):
    __tablename__ = "request_type_versions"
    __table_args__ = (
        UniqueConstraint("request_type_id", "version", name="uq_request_type_versions"),
        Index("ix_request_type_versions_request_type", "request_type_id", "version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    request_type_id: Mapped[int] = mapped_column(
        ForeignKey("request_types.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    routing_department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), index=True
    )
    requires_recommendation: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    requires_final_approval: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    generates_document: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    form_fields: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    request_type: Mapped[RequestType] = relationship(
        back_populates="versions",
        foreign_keys=[request_type_id],
    )
    applications: Mapped[list[Application]] = relationship(
        back_populates="request_type_version",
        foreign_keys="Application.request_type_version_id",
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('student', 'reviewer', 'administrator')",
            name="ck_users_role",
        ),
        CheckConstraint(
            "(role = 'administrator' AND department_id IS NULL "
            "AND student_number IS NULL) OR "
            "(role = 'reviewer' AND department_id IS NOT NULL "
            "AND student_number IS NULL) OR "
            "(role = 'student' AND department_id IS NOT NULL "
            "AND student_number IS NOT NULL)",
            name="ck_users_role_fields",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(
        String(254), unique=True, index=True, nullable=False
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), index=True
    )
    student_number: Mapped[str | None] = mapped_column(
        String(40), unique=True, index=True
    )
    contact_number: Mapped[str | None] = mapped_column(String(40), nullable=True)
    degree_program: Mapped[str | None] = mapped_column(String(160), nullable=True)
    admission_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_semester: Mapped[str | None] = mapped_column(String(40), nullable=True)
    enrollment_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    department: Mapped[Department | None] = relationship(back_populates="users")
    applications: Mapped[list[Application]] = relationship(
        back_populates="student", foreign_keys="Application.student_id"
    )
    history_events: Mapped[list[ApplicationStatusHistory]] = relationship(
        back_populates="actor", foreign_keys="ApplicationStatusHistory.actor_user_id"
    )
    sessions: Mapped[list[SessionRecord]] = relationship(back_populates="user")
    issued_certificates: Mapped[list[Certificate]] = relationship(
        back_populates="issuer", foreign_keys="Certificate.issued_by_user_id"
    )
    notifications: Mapped[list[Notification]] = relationship(
        back_populates="recipient", foreign_keys="Notification.recipient_user_id"
    )
    audit_events: Mapped[list[AuditEvent]] = relationship(
        back_populates="actor", foreign_keys="AuditEvent.actor_user_id"
    )
    staff_directory_entry: Mapped[StaffDirectoryEntry | None] = relationship(
        back_populates="user",
        foreign_keys="StaffDirectoryEntry.user_id",
        uselist=False,
    )
    owned_attendance_groups: Mapped[list[AttendanceGroup]] = relationship(
        back_populates="owner",
        foreign_keys="AttendanceGroup.owner_reviewer_id",
    )


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('submitted', 'under_review', 'information_requested', 'approved', 'rejected')",
            name="ck_applications_status",
        ),
        Index("ix_applications_student_created", "student_id", "created_at"),
        Index(
            "ix_applications_department_status_created",
            "department_id",
            "status",
            "created_at",
        ),
        Index("ix_applications_status_created", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(32), unique=True, index=True, nullable=False
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    application_type: Mapped[str] = mapped_column(String(32), nullable=False)
    request_type_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("request_type_versions.id", ondelete="RESTRICT"), index=True
    )
    information_request_message: Mapped[str | None] = mapped_column(Text)
    response_data: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(
        String(24), default="submitted", nullable=False, index=True
    )
    form_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    student: Mapped[User] = relationship(
        back_populates="applications", foreign_keys=[student_id]
    )
    department: Mapped[Department] = relationship(back_populates="applications")
    status_history: Mapped[list[ApplicationStatusHistory]] = relationship(
        back_populates="application", order_by="ApplicationStatusHistory.id"
    )
    certificate: Mapped[Certificate | None] = relationship(
        back_populates="application", uselist=False
    )
    request_type_version: Mapped[RequestTypeVersion | None] = relationship(
        back_populates="applications",
        foreign_keys=[request_type_version_id],
    )


class ApplicationStatusHistory(Base):
    __tablename__ = "application_status_history"
    __table_args__ = (
        CheckConstraint(
            "event_type IN "
            "('submitted', 'review_started', 'review_note', "
            "'recommend_approval', 'recommend_rejection', 'information_requested', "
            "'information_response', 'review_resumed', 'approved', 'rejected')",
            name="ck_history_event_type",
        ),
        CheckConstraint(
            "from_status IS NULL OR from_status IN "
            "('submitted', 'under_review', 'information_requested', 'approved', 'rejected')",
            name="ck_history_from_status",
        ),
        CheckConstraint(
            "to_status IN ('submitted', 'under_review', 'information_requested', 'approved', 'rejected')",
            name="ck_history_to_status",
        ),
        Index("ix_history_application_created", "application_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    actor_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(24))
    to_status: Mapped[str] = mapped_column(String(24), nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    application: Mapped[Application] = relationship(back_populates="status_history")
    actor: Mapped[User] = relationship(
        back_populates="history_events", foreign_keys=[actor_user_id]
    )


class Certificate(Base):
    __tablename__ = "certificates"
    __table_args__ = (
        CheckConstraint("is_demo IS TRUE", name="ck_certificates_demo_only"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    certificate_number: Mapped[str] = mapped_column(
        String(48), unique=True, nullable=False
    )
    verification_code: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    issued_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    application: Mapped[Application] = relationship(back_populates="certificate")
    issuer: Mapped[User] = relationship(
        back_populates="issued_certificates",
        foreign_keys=[issued_by_user_id],
    )


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        CheckConstraint(
            "category IN ('character_certificate', 'leave', 'document_request', "
            "'academic_administration', 'student_services')",
            name="ck_knowledge_documents_category",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(
        String(100), unique=True, index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    chunks: Mapped[list[KnowledgeChunk]] = relationship(
        back_populates="document", order_by="KnowledgeChunk.chunk_index"
    )


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_chunks_document_index"),
        CheckConstraint("chunk_index >= 0", name="ck_chunks_index_nonnegative"),
        CheckConstraint(
            "start_offset IS NULL OR start_offset >= 0",
            name="ck_chunks_start_offset",
        ),
        CheckConstraint(
            "end_offset IS NULL OR start_offset IS NULL OR end_offset >= start_offset",
            name="ck_chunks_end_offset",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_documents.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    start_offset: Mapped[int | None] = mapped_column(Integer)
    end_offset: Mapped[int | None] = mapped_column(Integer)

    document: Mapped[KnowledgeDocument] = relationship(back_populates="chunks")


class SessionRecord(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        Index("ix_sessions_user_expiry", "user_id", "expires_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    csrf_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="sessions")


class Notification(Base):
    """User-scoped persistent in-app notification record."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "(is_read IS FALSE AND read_at IS NULL) OR (is_read IS TRUE AND read_at IS NOT NULL)",
            name="ck_notifications_read_state",
        ),
        UniqueConstraint(
            "recipient_user_id",
            "dedupe_key",
            name="uq_notifications_recipient_dedupe",
        ),
        Index(
            "ix_notifications_recipient_read_created",
            "recipient_user_id",
            "is_read",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    recipient_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    notification_type: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    related_application_id: Mapped[int | None] = mapped_column(
        ForeignKey("applications.id", ondelete="RESTRICT"), index=True, nullable=True
    )
    internal_link: Mapped[str | None] = mapped_column(String(255), nullable=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_read: Mapped[bool] = mapped_column(
        Boolean, default=False, index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    recipient: Mapped[User] = relationship(
        back_populates="notifications", foreign_keys=[recipient_user_id]
    )
    related_application: Mapped[Application | None] = relationship(
        foreign_keys=[related_application_id]
    )


class AttendanceGroup(Base):
    __tablename__ = "attendance_groups"
    __table_args__ = (
        UniqueConstraint("department_id", "code", name="uq_attendance_group_department_code"),
        CheckConstraint("length(trim(code)) >= 2", name="ck_attendance_group_code"),
        Index("ix_attendance_groups_department_active", "department_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    owner_reviewer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    department: Mapped[Department] = relationship(
        back_populates="attendance_groups",
        foreign_keys=[department_id],
    )
    owner: Mapped[User] = relationship(
        back_populates="owned_attendance_groups",
        foreign_keys=[owner_reviewer_id],
    )
    memberships: Mapped[list[AttendanceMembership]] = relationship(
        back_populates="group",
        foreign_keys="AttendanceMembership.group_id",
    )
    sessions: Mapped[list[AttendanceSession]] = relationship(
        back_populates="group",
        foreign_keys="AttendanceSession.group_id",
    )


class AttendanceMembership(Base):
    __tablename__ = "attendance_memberships"
    __table_args__ = (
        UniqueConstraint("group_id", "student_id", name="uq_attendance_membership"),
        Index("ix_attendance_membership_student", "student_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(
        ForeignKey("attendance_groups.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    group: Mapped[AttendanceGroup] = relationship(
        back_populates="memberships",
        foreign_keys=[group_id],
    )
    student: Mapped[User] = relationship(foreign_keys=[student_id])


class AttendanceSession(Base):
    __tablename__ = "attendance_sessions"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'closed')", name="ck_attendance_session_status"),
        Index("ix_attendance_sessions_group_date", "group_id", "session_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(
        ForeignKey("attendance_groups.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    created_by_reviewer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    session_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="open", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    group: Mapped[AttendanceGroup] = relationship(
        back_populates="sessions",
        foreign_keys=[group_id],
    )
    creator: Mapped[User] = relationship(foreign_keys=[created_by_reviewer_id])
    records: Mapped[list[AttendanceRecord]] = relationship(
        back_populates="session",
        foreign_keys="AttendanceRecord.session_id",
    )


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint("session_id", "student_id", name="uq_attendance_session_student"),
        CheckConstraint("status IN ('present', 'absent', 'late')", name="ck_attendance_record_status"),
        Index("ix_attendance_records_student_session", "student_id", "session_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("attendance_sessions.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    recorded_by_reviewer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    session: Mapped[AttendanceSession] = relationship(
        back_populates="records",
        foreign_keys=[session_id],
    )
    student: Mapped[User] = relationship(foreign_keys=[student_id])
    recorder: Mapped[User] = relationship(foreign_keys=[recorded_by_reviewer_id])
    history: Mapped[list[AttendanceRecordHistory]] = relationship(
        back_populates="record",
        foreign_keys="AttendanceRecordHistory.record_id",
        order_by="AttendanceRecordHistory.id",
    )


class AttendanceRecordHistory(Base):
    __tablename__ = "attendance_record_history"
    __table_args__ = (
        CheckConstraint("status IN ('present', 'absent', 'late')", name="ck_attendance_history_status"),
        Index("ix_attendance_history_record_created", "record_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(
        ForeignKey("attendance_records.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    changed_by_reviewer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    record: Mapped[AttendanceRecord] = relationship(
        back_populates="history",
        foreign_keys=[record_id],
    )
    changer: Mapped[User] = relationship(foreign_keys=[changed_by_reviewer_id])


@event.listens_for(AttendanceRecordHistory, "before_update")
def _prevent_attendance_history_update(_mapper, _connection, _target) -> None:
    raise RuntimeError("Attendance history is append-only.")


@event.listens_for(AttendanceRecordHistory, "before_delete")
def _prevent_attendance_history_delete(_mapper, _connection, _target) -> None:
    raise RuntimeError("Attendance history cannot be deleted.")


class AuditEvent(Base):
    """Append-only administrative and workflow audit event record."""

    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('success', 'failure', 'denied')",
            name="ck_audit_events_outcome",
        ),
        Index("ix_audit_events_actor_created", "actor_user_id", "created_at"),
        Index("ix_audit_events_event_created", "event_type", "created_at"),
        Index("ix_audit_events_entity", "entity_type", "entity_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[str] = mapped_column(
        String(24), default="success", nullable=False
    )
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )

    actor: Mapped[User | None] = relationship(
        back_populates="audit_events", foreign_keys=[actor_user_id]
    )


@event.listens_for(AuditEvent, "before_update")
def _prevent_audit_event_update(_mapper, _connection, _target) -> None:
    raise RuntimeError("Audit events are append-only and cannot be updated.")


@event.listens_for(AuditEvent, "before_delete")
def _prevent_audit_event_delete(_mapper, _connection, _target) -> None:
    raise RuntimeError("Audit events are append-only and cannot be deleted.")
