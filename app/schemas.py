from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import MAX_AI_OUTPUT_CHARS

ApplicationStatus = Literal["submitted", "under_review", "information_requested", "approved", "rejected"]
ApplicationType = Literal["character_certificate", "leave", "document_request", "profile_correction"]
AuditEventType = Literal[
    "application_submitted",
    "application_review_started",
    "application_review_note",
    "application_recommendation_added",
    "application_approved",
    "application_rejected",
    "certificate_generated",
    "department_created",
    "department_updated",
    "user_profile_updated",
    "user_password_changed",
    "request_type_created",
    "request_type_updated",
    "application_information_requested",
    "application_information_response",
    "profile_correction_requested",
    "profile_correction_approved",
    "profile_correction_rejected",
    "profile_information_updated",
    "staff_directory_created",
    "staff_directory_updated",
    "resource_created",
    "resource_updated",
    "resource_maintenance_created",
    "resource_booking_submitted",
    "resource_booking_decided",
    "resource_booking_cancelled",
    "attendance_group_created",
    "attendance_members_added",
    "attendance_session_created",
    "attendance_records_saved",
    "attendance_session_closed",
]
AuditEntityType = Literal[
    "application",
    "certificate",
    "department",
    "user",
    "request_type",
    "staff_directory",
    "resource",
    "resource_booking",
    "attendance_group",
    "attendance_session",
]
AuditOutcome = Literal["success", "failure", "denied"]

APPLICATION_STATUSES: tuple[str, ...] = (
    "submitted",
    "under_review",
    "information_requested",
    "approved",
    "rejected",
)
ALLOWED_APPLICATION_TYPES: tuple[str, ...] = (
    "character_certificate",
    "leave",
    "document_request",
    "profile_correction",
)
AUDIT_EVENT_TYPES: tuple[str, ...] = (
    "application_submitted",
    "application_review_started",
    "application_review_note",
    "application_recommendation_added",
    "application_approved",
    "application_rejected",
    "certificate_generated",
    "department_created",
    "department_updated",
    "user_profile_updated",
    "user_password_changed",
    "request_type_created",
    "request_type_updated",
    "application_information_requested",
    "application_information_response",
    "profile_correction_requested",
    "profile_correction_approved",
    "profile_correction_rejected",
    "profile_information_updated",
    "staff_directory_created",
    "staff_directory_updated",
    "resource_created",
    "resource_updated",
    "resource_maintenance_created",
    "resource_booking_submitted",
    "resource_booking_decided",
    "resource_booking_cancelled",
    "attendance_group_created",
    "attendance_members_added",
    "attendance_session_created",
    "attendance_records_saved",
    "attendance_session_closed",
)
AUDIT_ENTITY_TYPES: tuple[str, ...] = (
    "application",
    "certificate",
    "department",
    "user",
    "request_type",
    "staff_directory",
    "resource",
    "resource_booking",
    "attendance_group",
    "attendance_session",
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StudentRegistration(StrictModel):
    full_name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)
    student_number: str = Field(min_length=1, max_length=40)
    department_id: int = Field(gt=0)

    @field_validator("full_name", "student_number")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field cannot be blank")
        return normalized

    @field_validator("student_number")
    @classmethod
    def normalize_student_number(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        local, separator, domain = normalized.partition("@")
        if (
            not separator
            or not local
            or not domain
            or "." not in domain
            or any(character.isspace() for character in normalized)
        ):
            raise ValueError("Enter a valid email address")
        return normalized


class LoginRequest(StrictModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)
    expected_role: Literal["student", "reviewer", "administrator"] | None = None

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class AttendanceGroupCreate(StrictModel):
    code: str = Field(min_length=2, max_length=32)
    title: str = Field(min_length=2, max_length=160)
    student_ids: list[int] = Field(default_factory=list, max_length=500)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Title cannot be blank")
        return normalized


class AttendanceMembershipCreate(StrictModel):
    student_ids: list[int] = Field(min_length=1, max_length=500)


class AttendanceSessionCreate(StrictModel):
    title: str = Field(min_length=2, max_length=160)
    session_date: datetime

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Title cannot be blank")
        return normalized


class AttendanceRecordUpdate(StrictModel):
    records: list[dict[str, Any]] = Field(min_length=1, max_length=500)
    reason: str | None = Field(default=None, max_length=500)


class PasswordChange(StrictModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class ProfileUpdate(StrictModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    contact_number: str | None = Field(default=None, max_length=40)

    @field_validator("full_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Name cannot be blank")
        return normalized

    @field_validator("contact_number")
    @classmethod
    def normalize_contact(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if len(normalized) > 40:
            raise ValueError("Contact number is too long")
        return normalized or None


class AssistantRequest(StrictModel):
    question: str = Field(min_length=3, max_length=1000)

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Question cannot be blank")
        return normalized


class AIReference(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=100)
    source_reference: str = Field(min_length=1, max_length=255)
    document_id: str | None = None
    chunk_id: str | None = None
    chunk_index: str | None = None
    category: str | None = None
    score: str | None = None


class AssistantResponse(StrictModel):
    answer: str = Field(min_length=1, max_length=MAX_AI_OUTPUT_CHARS)
    sources: list[AIReference] = Field(default_factory=list, max_length=20)
    evidence_found: bool
    evidence_strength: Literal["strong", "moderate", "limited", "insufficient"]
    abstained: bool
    limitations: list[str] = Field(default_factory=list, max_length=20)
    provider: Literal["local", "gemini"]
    intent: Literal["general", "policy", "application_policy"]


class GeminiAssistantResponse(StrictModel):
    answer: str = Field(min_length=1, max_length=MAX_AI_OUTPUT_CHARS)
    abstained: bool
    cited_chunk_ids: list[int] = Field(default_factory=list, max_length=20)


class DepartmentCreate(StrictModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    office_location: str | None = Field(default=None, max_length=160)
    contact_email: str | None = Field(default=None, max_length=254)
    contact_number: str | None = Field(default=None, max_length=40)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("Department code cannot be blank")
        return normalized

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Department name cannot be blank")
        return normalized


class DepartmentUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    is_active: bool | None = None
    description: str | None = Field(default=None, max_length=2000)
    office_location: str | None = Field(default=None, max_length=160)
    contact_email: str | None = Field(default=None, max_length=254)
    contact_number: str | None = Field(default=None, max_length=40)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Department name cannot be blank")
        return normalized


class StaffDirectoryCreate(StrictModel):
    display_name: str = Field(min_length=1, max_length=160)
    department_id: int = Field(gt=0)
    designation: str | None = Field(default=None, max_length=160)
    category: Literal["faculty", "staff", "administration"]
    office_location: str | None = Field(default=None, max_length=160)
    public_email: str | None = Field(default=None, max_length=254)
    public_phone: str | None = Field(default=None, max_length=40)
    user_id: int | None = Field(default=None, gt=0)
    is_active: bool = True

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Display name cannot be blank")
        return normalized


class StaffDirectoryUpdate(StrictModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    department_id: int | None = Field(default=None, gt=0)
    designation: str | None = Field(default=None, max_length=160)
    category: Literal["faculty", "staff", "administration"] | None = None
    office_location: str | None = Field(default=None, max_length=160)
    public_email: str | None = Field(default=None, max_length=254)
    public_phone: str | None = Field(default=None, max_length=40)
    user_id: int | None = Field(default=None, gt=0)
    is_active: bool | None = None


class ResourceCreate(StrictModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=160)
    resource_type: Literal["classroom", "computer_lab", "science_lab", "seminar_hall", "meeting_room", "other"]
    department_id: int = Field(gt=0)
    description: str | None = Field(default=None, max_length=2000)
    building: str | None = Field(default=None, max_length=160)
    room_number: str | None = Field(default=None, max_length=40)
    capacity: int = Field(ge=1, le=100000)
    facilities: list[str] = Field(default_factory=list, max_length=100)
    opening_time: str = Field(default="08:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    closing_time: str = Field(default="20:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    is_active: bool = True
    is_maintenance: bool = False

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("Resource code cannot be blank")
        return normalized


class ResourceUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    resource_type: Literal["classroom", "computer_lab", "science_lab", "seminar_hall", "meeting_room", "other"] | None = None
    department_id: int | None = Field(default=None, gt=0)
    description: str | None = Field(default=None, max_length=2000)
    building: str | None = Field(default=None, max_length=160)
    room_number: str | None = Field(default=None, max_length=40)
    capacity: int | None = Field(default=None, ge=1, le=100000)
    facilities: list[str] | None = Field(default=None, max_length=100)
    opening_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    closing_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    is_active: bool | None = None
    is_maintenance: bool | None = None


class BookingCreate(StrictModel):
    resource_id: int = Field(gt=0)
    booking_date: str = Field(min_length=10, max_length=10)
    start_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    purpose: str = Field(min_length=1, max_length=2000)
    attendee_count: int = Field(ge=1, le=100000)
    additional_information: str | None = Field(default=None, max_length=2000)


class BookingDecision(StrictModel):
    decision: Literal["approve", "reject"]
    remarks: str | None = Field(default=None, max_length=2000)


class MaintenanceCreate(StrictModel):
    resource_id: int = Field(gt=0)
    start_at: str = Field(min_length=1, max_length=32)
    end_at: str = Field(min_length=1, max_length=32)
    reason: str = Field(min_length=1, max_length=2000)


class ApplicationCreate(StrictModel):
    application_type: str = Field(min_length=1, max_length=64)
    form_data: dict[str, Any] = Field(min_length=1, max_length=12)

    @field_validator("application_type")
    @classmethod
    def normalize_application_type(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Application type cannot be blank")
        return normalized


class RequestTypeField(StrictModel):
    key: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=160)
    type: Literal["text", "textarea", "date", "number", "select", "boolean"]
    required: bool = False
    max_length: int | None = Field(default=None, ge=1, le=2000)
    min_value: float | None = None
    max_value: float | None = None
    allowed_values: list[str] | None = None


class RequestTypeCreate(StrictModel):
    code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=2000)
    category: Literal["certificate", "leave", "document", "administrative"]
    routing_department_id: int | None = Field(default=None, gt=0)
    requires_recommendation: bool = True
    requires_final_approval: bool = True
    generates_document: bool = False
    form_fields: list[RequestTypeField] = Field(default_factory=list, max_length=40)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        normalized = value.strip().lower().replace("-", "_")
        if not normalized.replace("_", "").isalnum():
            raise ValueError("Request type code must contain only letters, numbers, or underscores")
        return normalized


class RequestTypeUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    category: Literal["certificate", "leave", "document", "administrative"] | None = None
    routing_department_id: int | None = Field(default=None, gt=0)
    is_active: bool | None = None
    requires_recommendation: bool | None = None
    requires_final_approval: bool | None = None
    generates_document: bool | None = None
    form_fields: list[RequestTypeField] | None = Field(default=None, max_length=40)


class InformationRequest(StrictModel):
    message: str = Field(min_length=1, max_length=2000)

    @field_validator("message")
    @classmethod
    def normalize_message(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Information request message cannot be blank")
        return normalized


class InformationResponse(StrictModel):
    response_data: dict[str, Any] = Field(min_length=1, max_length=12)


class ReviewerNote(StrictModel):
    remarks: str = Field(min_length=1, max_length=2000)
    recommendation: Literal["recommend_approval", "recommend_rejection"] | None = None

    @field_validator("remarks")
    @classmethod
    def normalize_remarks(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Remarks cannot be blank")
        return normalized


class ReviewerStart(StrictModel):
    remarks: str | None = Field(default=None, max_length=2000)

    @field_validator("remarks")
    @classmethod
    def normalize_remarks(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class AdminDecision(StrictModel):
    decision: Literal["approve", "reject"]
    remarks: str | None = Field(default=None, max_length=2000)

    @field_validator("remarks")
    @classmethod
    def normalize_remarks(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("decision")
    @classmethod
    def rejection_has_reason(cls, value: str) -> str:
        return value


def validate_application_form(
    application_type: str, form_data: dict[str, Any]
) -> dict[str, str]:
    allowed: dict[str, set[str]] = {
        "character_certificate": {"purpose", "additional_information"},
        "leave": {"start_date", "end_date", "reason"},
        "document_request": {
            "document_type",
            "purpose",
            "additional_information",
        },
    }
    if application_type not in allowed:
        raise ValueError("Unsupported application type")
    if set(form_data) - allowed[application_type]:
        raise ValueError("Application contains unsupported fields")
    normalized: dict[str, str] = {}
    for key, value in form_data.items():
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        value = value.strip()
        if len(value) > 2000:
            raise ValueError(f"{key} is too long")
        normalized[key] = value

    if application_type == "character_certificate":
        _required_text(normalized, "purpose", 160)
        _optional_text(normalized, "additional_information", 1000)
    elif application_type == "leave":
        start = _required_text(normalized, "start_date", 10)
        end = _required_text(normalized, "end_date", 10)
        _required_text(normalized, "reason", 1000)
        try:
            if date.fromisoformat(start) > date.fromisoformat(end):
                raise ValueError("start_date must be on or before end_date")
        except ValueError as exc:
            if str(exc).startswith("start_date"):
                raise
            raise ValueError("Dates must use YYYY-MM-DD format") from exc
    elif application_type == "document_request":
        _required_text(normalized, "document_type", 100)
        _required_text(normalized, "purpose", 500)
        _optional_text(normalized, "additional_information", 1000)
    return normalized


def _required_text(data: dict[str, str], key: str, max_length: int) -> str:
    value = data.get(key, "").strip()
    if not value:
        raise ValueError(f"{key} is required")
    if len(value) > max_length:
        raise ValueError(f"{key} must be at most {max_length} characters")
    data[key] = value
    return value


def _optional_text(data: dict[str, str], key: str, max_length: int) -> None:
    value = data.get(key, "").strip()
    if len(value) > max_length:
        raise ValueError(f"{key} must be at most {max_length} characters")
    data[key] = value
