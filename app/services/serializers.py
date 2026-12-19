from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.models import (
    Application,
    ApplicationStatusHistory,
    AuditEvent,
    Certificate,
    Department,
    Notification,
    User,
)
from app.schemas import AUDIT_ENTITY_TYPES, AUDIT_EVENT_TYPES
from app.services.audit_service import safe_audit_details


def iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def public_user(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "department": (
            {"id": user.department.id, "name": user.department.name}
            if user.department
            else None
        ),
        "student_number": user.student_number,
        "contact_number": user.contact_number,
        "degree_program": user.degree_program,
        "admission_year": user.admission_year,
        "current_semester": user.current_semester,
        "enrollment_status": user.enrollment_status,
        "is_active": user.is_active,
        "created_at": iso_utc(user.created_at),
    }


def department_data(department: Department) -> dict[str, Any]:
    return {
        "id": department.id,
        "code": department.code,
        "name": department.name,
        "is_active": department.is_active,
        "description": department.description,
        "office_location": department.office_location,
        "contact_email": department.contact_email,
        "contact_number": department.contact_number,
        "created_at": iso_utc(department.created_at),
        "updated_at": iso_utc(department.updated_at),
    }


def application_data(application: Application) -> dict[str, Any]:
    return {
        "public_id": application.public_id,
        "application_type": application.application_type,
        "status": application.status,
        "form_data": application.form_data,
        "department": {
            "id": application.department.id,
            "name": application.department.name,
        },
        "student": {
            "full_name": application.student.full_name,
            "student_number": application.student.student_number,
        },
        "created_at": iso_utc(application.created_at),
        "updated_at": iso_utc(application.updated_at),
        "certificate_available": application.certificate is not None,
    }


def application_detail_data(application: Application) -> dict[str, Any]:
    result = application_data(application)
    result["information_request_message"] = application.information_request_message
    result["response_data"] = application.response_data
    if application.request_type_version:
        result["request_type"] = {
            "code": application.application_type,
            "name": application.request_type_version.name,
            "description": application.request_type_version.description,
            "form_fields": application.request_type_version.form_fields,
            "version": application.request_type_version.version,
        }
    result["history"] = [
        {
            "event_type": item.event_type,
            "from_status": item.from_status,
            "to_status": item.to_status,
            "remarks": item.remarks,
            "actor_name": item.actor.full_name,
            "actor_role": item.actor.role,
            "created_at": iso_utc(item.created_at),
        }
        for item in application.status_history
    ]
    return result


def reviewer_event_data(event: ApplicationStatusHistory) -> dict[str, Any]:
    return {
        "event_type": event.event_type,
        "from_status": event.from_status,
        "to_status": event.to_status,
        "remarks": event.remarks,
        "created_at": event.created_at.isoformat(),
    }


def certificate_summary_data(certificate: Certificate | None) -> dict[str, str] | None:
    if certificate is None:
        return None
    return {
        "certificate_number": certificate.certificate_number,
        "verification_code": certificate.verification_code,
    }


def paginated_applications(
    items: list[Application], total: int, page: int, page_size: int
) -> dict[str, Any]:
    return {
        "items": [application_data(item) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def notification_data(notification: Notification) -> dict[str, Any]:
    return {
        "id": notification.id,
        "notification_type": notification.notification_type,
        "title": notification.title,
        "message": notification.message,
        "related_application_public_id": (
            notification.related_application.public_id
            if notification.related_application
            else None
        ),
        "internal_link": notification.internal_link,
        "is_read": bool(notification.is_read),
        "created_at": iso_utc(notification.created_at),
        "read_at": iso_utc(notification.read_at) if notification.read_at else None,
    }


def paginated_notifications(
    items: list[Notification],
    total: int,
    unread_count: int,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    return {
        "items": [notification_data(item) for item in items],
        "total": total,
        "unread_count": unread_count,
        "page": page,
        "page_size": page_size,
    }


def audit_event_data(event: AuditEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "actor": (
            {
                "id": event.actor.id,
                "full_name": event.actor.full_name,
                "role": event.actor.role,
            }
            if event.actor
            else None
        ),
        "event_type": event.event_type,
        "entity_type": event.entity_type,
        "entity_id": event.entity_id,
        "outcome": event.outcome,
        "details": safe_audit_details(event.metadata_json),
        "created_at": iso_utc(event.created_at),
    }


def paginated_audit_events(
    items: list[AuditEvent], total: int, page: int, page_size: int
) -> dict[str, Any]:
    return {
        "items": [audit_event_data(item) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "filters": {
            "event_types": list(AUDIT_EVENT_TYPES),
            "entity_types": list(AUDIT_ENTITY_TYPES),
        },
    }
