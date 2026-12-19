from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import api_error
from app.models import (
    Application,
    ApplicationStatusHistory,
    Department,
    RequestType,
    RequestTypeVersion,
    utc_now,
)
from app.services.audit_service import record_audit_event

_FIELD_TYPES = {"text", "textarea", "date", "number", "select", "boolean"}


def list_request_types(db: Session, *, active_only: bool) -> list[RequestType]:
    query = select(RequestType).order_by(RequestType.name)
    if active_only:
        query = query.where(RequestType.is_active.is_(True))
    return list(db.scalars(query).all())


def get_request_type(db: Session, code: str) -> RequestType | None:
    return db.scalar(select(RequestType).where(RequestType.code == code.strip().lower()))


def validate_field_definitions(fields: list[dict[str, Any]]) -> None:
    keys: set[str] = set()
    for index, field in enumerate(fields):
        if not isinstance(field, dict):
            raise ValueError("Field definition must be an object")
        key = str(field.get("key", "")).strip()
        label = str(field.get("label", "")).strip()
        field_type = field.get("type")
        if not key or len(key) > 64 or not key.replace("_", "").isalnum():
            raise ValueError(f"Field {index + 1} has an invalid key")
        if key in keys:
            raise ValueError(f"Duplicate field key: {key}")
        keys.add(key)
        if not label or len(label) > 160:
            raise ValueError(f"Field {key} has an invalid label")
        if field_type not in _FIELD_TYPES:
            raise ValueError(f"Field {key} has an unsupported type")
        if field_type in {"text", "textarea"}:
            max_length = field.get("max_length")
            if max_length is not None and (not isinstance(max_length, int) or max_length < 1 or max_length > 2000):
                raise ValueError(f"Field {key} has invalid max_length")
        if field_type == "select":
            values = field.get("allowed_values")
            if not isinstance(values, list) or not values:
                raise ValueError(f"Field {key} requires allowed_values")
            if len(values) > 100 or any(not isinstance(v, str) or not v.strip() for v in values):
                raise ValueError(f"Field {key} has invalid allowed_values")
        if field_type == "number":
            minimum = field.get("min_value")
            maximum = field.get("max_value")
            if minimum is not None and not isinstance(minimum, (int, float)):
                raise ValueError(f"Field {key} has invalid min_value")
            if maximum is not None and not isinstance(maximum, (int, float)):
                raise ValueError(f"Field {key} has invalid max_value")
            if minimum is not None and maximum is not None and minimum > maximum:
                raise ValueError(f"Field {key} has invalid number range")


def validate_dynamic_form(request_type: RequestType, form_data: dict[str, Any]) -> dict[str, Any]:
    fields = request_type.form_fields or []
    validate_field_definitions(fields)
    allowed = {str(field["key"]) for field in fields}
    if set(form_data) - allowed:
        raise ValueError("Application contains unsupported fields")
    if len(form_data) > 40:
        raise ValueError("Application contains too many fields")
    normalized: dict[str, Any] = {}
    for field in fields:
        key = field["key"]
        value = form_data.get(key)
        required = bool(field.get("required"))
        if value is None or value == "":
            if required:
                raise ValueError(f"{field['label']} is required")
            normalized[key] = None if value is None else ""
            continue
        field_type = field["type"]
        if field_type in {"text", "textarea"}:
            if not isinstance(value, str):
                raise ValueError(f"{field['label']} must be text")
            value = value.strip()
            if not value and required:
                raise ValueError(f"{field['label']} is required")
            max_length = field.get("max_length") or (2000 if field_type == "textarea" else 160)
            if len(value) > max_length:
                raise ValueError(f"{field['label']} must be at most {max_length} characters")
            normalized[key] = value
        elif field_type == "date":
            if not isinstance(value, str):
                raise ValueError(f"{field['label']} must use YYYY-MM-DD")
            try:
                date.fromisoformat(value.strip())
            except ValueError as exc:
                raise ValueError(f"{field['label']} must use YYYY-MM-DD") from exc
            normalized[key] = value.strip()
        elif field_type == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{field['label']} must be a number")
            minimum = field.get("min_value")
            maximum = field.get("max_value")
            if minimum is not None and value < minimum:
                raise ValueError(f"{field['label']} is below the allowed minimum")
            if maximum is not None and value > maximum:
                raise ValueError(f"{field['label']} is above the allowed maximum")
            normalized[key] = value
        elif field_type == "select":
            if not isinstance(value, str) or value not in field["allowed_values"]:
                raise ValueError(f"{field['label']} contains an unsupported value")
            normalized[key] = value
        elif field_type == "boolean":
            if not isinstance(value, bool):
                raise ValueError(f"{field['label']} must be true or false")
            normalized[key] = value
    return normalized


def create_request_type(
    db: Session,
    *,
    actor_user_id: int,
    code: str,
    name: str,
    description: str,
    category: str,
    routing_department_id: int | None,
    requires_recommendation: bool,
    requires_final_approval: bool,
    generates_document: bool,
    form_fields: list[dict[str, Any]],
) -> RequestType:
    validate_field_definitions(form_fields)
    code = code.strip().lower()
    if get_request_type(db, code) is not None:
        raise api_error(409, "request_type_exists", "A request type with that code already exists.")
    if routing_department_id is not None:
        department = db.get(Department, routing_department_id)
        if department is None or not department.is_active:
            raise api_error(422, "invalid_routing_department", "Routing department is invalid or inactive.")
    request_type = RequestType(
        code=code,
        name=name.strip(),
        description=description.strip(),
        category=category,
        is_active=True,
        routing_department_id=routing_department_id,
        requires_recommendation=requires_recommendation,
        requires_final_approval=requires_final_approval,
        generates_document=generates_document,
        form_fields=form_fields,
    )
    try:
        db.add(request_type)
        db.flush()
        db.add(RequestTypeVersion(
            request_type_id=request_type.id,
            version=1,
            name=request_type.name,
            description=request_type.description,
            category=request_type.category,
            routing_department_id=request_type.routing_department_id,
            requires_recommendation=request_type.requires_recommendation,
            requires_final_approval=request_type.requires_final_approval,
            generates_document=request_type.generates_document,
            form_fields=form_fields,
        ))
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            event_type="request_type_created",
            entity_type="request_type",
            entity_id=request_type.code,
            outcome="success",
            metadata={"category": category, "is_active": True},
        )
        db.commit()
        db.refresh(request_type)
        return request_type
    except Exception:
        db.rollback()
        raise


def update_request_type(
    db: Session,
    *,
    code: str,
    actor_user_id: int,
    changes: dict[str, Any],
) -> RequestType:
    request_type = get_request_type(db, code)
    if request_type is None:
        raise api_error(404, "request_type_not_found", "Request type not found.")
    if "routing_department_id" in changes and changes["routing_department_id"] is not None:
        department = db.get(Department, changes["routing_department_id"])
        if department is None or not department.is_active:
            raise api_error(422, "invalid_routing_department", "Routing department is invalid or inactive.")
    if "form_fields" in changes:
        validate_field_definitions([field.model_dump() if hasattr(field, "model_dump") else field for field in changes["form_fields"]])
        changes["form_fields"] = [field.model_dump() if hasattr(field, "model_dump") else field for field in changes["form_fields"]]
    changed_fields = []
    for key, value in changes.items():
        if value is None:
            continue
        if getattr(request_type, key) != value:
            setattr(request_type, key, value)
            changed_fields.append(key)
    if not changed_fields:
        return request_type
    try:
        highest = db.scalar(
            select(func.max(RequestTypeVersion.version)).where(
                RequestTypeVersion.request_type_id == request_type.id
            )
        ) or 0
        db.flush()
        db.add(RequestTypeVersion(
            request_type_id=request_type.id,
            version=int(highest) + 1,
            name=request_type.name,
            description=request_type.description,
            category=request_type.category,
            routing_department_id=request_type.routing_department_id,
            requires_recommendation=request_type.requires_recommendation,
            requires_final_approval=request_type.requires_final_approval,
            generates_document=request_type.generates_document,
            form_fields=request_type.form_fields,
        ))
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            event_type="request_type_updated",
            entity_type="request_type",
            entity_id=request_type.code,
            outcome="success",
            metadata={"changed_fields": changed_fields},
        )
        db.commit()
        db.refresh(request_type)
        return request_type
    except Exception:
        db.rollback()
        raise


def resolve_request_submission(db: Session, code: str, auth_department_id: int | None) -> tuple[RequestType, RequestTypeVersion, Department]:
    request_type = get_request_type(db, code)
    if request_type is None:
        raise api_error(404, "request_type_not_found", "Request type not found.")
    if not request_type.is_active:
        raise api_error(409, "request_type_inactive", "This request type is inactive.")
    department_id = request_type.routing_department_id or auth_department_id
    if department_id is None:
        raise api_error(409, "department_required", "A department is required.")
    department = db.get(Department, department_id)
    if department is None or not department.is_active:
        raise api_error(409, "department_unavailable", "Your department is unavailable.")
    version = db.scalar(
        select(RequestTypeVersion)
        .where(RequestTypeVersion.request_type_id == request_type.id)
        .order_by(RequestTypeVersion.version.desc())
    )
    if version is None:
        raise RuntimeError("Request type has no version snapshot.")
    return request_type, version, department
