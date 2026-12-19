from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import AuditEvent

_VALID_OUTCOMES = frozenset({"success", "failure", "denied"})
_SENSITIVE_KEY_TOKENS = (
    "password",
    "token",
    "csrf",
    "secret",
    "api_key",
    "apikey",
    "cookie",
    "authorization",
    "session",
    "form_data",
    "payload",
    "remarks",
    "reason",
    "email",
    "phone",
    "address",
    "student_number",
    "guardian",
    "verification_code",
)
_ALLOWED_RESPONSE_DETAIL_KEYS = frozenset(
    {
        "application_type",
        "department_id",
        "department_code",
        "from_status",
        "to_status",
        "event_type",
        "recommendation",
        "has_remarks",
        "application_public_id",
        "certificate_number",
        "is_demo",
        "changed_fields",
        "is_active",
        "revoked_sessions",
        "status",
        "is_active",
        "changed_fields",
    }
)
_MAX_METADATA_KEYS = 16
_MAX_STRING_LENGTH = 160
_MAX_DEPTH = 2


def _is_sensitive_key(key: str) -> bool:
    normalized = key.strip().lower()
    return any(token in normalized for token in _SENSITIVE_KEY_TOKENS)


def _sanitize_value(value: Any, *, depth: int) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        cleaned = "".join(ch if ord(ch) >= 32 else " " for ch in value).strip()
        return cleaned[:_MAX_STRING_LENGTH]
    if depth >= _MAX_DEPTH:
        return None
    if isinstance(value, (list, tuple)):
        sanitized_list: list[Any] = []
        for item in value[:_MAX_METADATA_KEYS]:
            if isinstance(item, (str, int, float, bool)) or item is None:
                sanitized_list.append(_sanitize_value(item, depth=depth + 1))
        return sanitized_list
    if isinstance(value, dict):
        return _sanitize_dict(value, depth=depth + 1)
    return None


def _sanitize_dict(data: dict[str, Any], *, depth: int) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for raw_key, raw_value in data.items():
        if len(sanitized) >= _MAX_METADATA_KEYS:
            break
        key = str(raw_key).strip()[:64]
        if not key or _is_sensitive_key(key):
            continue
        cleaned = _sanitize_value(raw_value, depth=depth)
        if cleaned is not None:
            sanitized[key] = cleaned
    return sanitized


def sanitize_audit_metadata(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    """Strip sensitive fields and bound size/depth before persisting audit metadata."""
    if not metadata:
        return None
    if not isinstance(metadata, dict):
        raise ValueError("Audit metadata must be a mapping.")
    cleaned = _sanitize_dict(metadata, depth=0)
    return cleaned or None


def safe_audit_details(metadata_json: dict[str, Any] | None) -> dict[str, Any]:
    """Return only strictly allowlisted non-sensitive context for API responses."""
    if not isinstance(metadata_json, dict):
        return {}
    details: dict[str, Any] = {}
    for key, value in metadata_json.items():
        if key not in _ALLOWED_RESPONSE_DETAIL_KEYS or _is_sensitive_key(str(key)):
            continue
        if isinstance(value, (str, int, float, bool)):
            details[key] = value
        elif isinstance(value, list) and all(
            isinstance(item, (str, int, float, bool)) for item in value
        ):
            details[key] = list(value)
    return details


def record_audit_event(
    db: Session,
    *,
    actor_user_id: int | None,
    event_type: str,
    entity_type: str,
    entity_id: str,
    outcome: str = "success",
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    """Append an immutable audit event within the caller's active transaction."""
    if outcome not in _VALID_OUTCOMES:
        raise ValueError(f"Unsupported audit outcome: {outcome}")
    normalized_event = event_type.strip()
    normalized_entity_type = entity_type.strip()
    normalized_entity_id = str(entity_id).strip()[:64]
    if not normalized_event or len(normalized_event) > 64:
        raise ValueError("Invalid audit event_type.")
    if not normalized_entity_type or len(normalized_entity_type) > 48:
        raise ValueError("Invalid audit entity_type.")
    if not normalized_entity_id:
        raise ValueError("Invalid audit entity_id.")

    entry = AuditEvent(
        actor_user_id=actor_user_id,
        event_type=normalized_event,
        entity_type=normalized_entity_type,
        entity_id=normalized_entity_id,
        outcome=outcome,
        metadata_json=sanitize_audit_metadata(metadata),
    )
    db.add(entry)
    return entry


def list_audit_events(
    db: Session,
    *,
    event_type: str | None = None,
    entity_type: str | None = None,
    actor_user_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[AuditEvent], int]:
    """Query audit events in reverse-chronological order with bounded pagination."""
    filters: list[Any] = []
    if event_type:
        filters.append(AuditEvent.event_type == event_type)
    if entity_type:
        filters.append(AuditEvent.entity_type == entity_type)
    if actor_user_id is not None:
        filters.append(AuditEvent.actor_user_id == actor_user_id)
    if start_date:
        filters.append(
            AuditEvent.created_at >= datetime.combine(start_date, time.min, timezone.utc)
        )
    if end_date:
        filters.append(
            AuditEvent.created_at
            < datetime.combine(end_date + timedelta(days=1), time.min, timezone.utc)
        )

    total = db.scalar(select(func.count()).select_from(AuditEvent).where(*filters)) or 0
    items = (
        db.scalars(
            select(AuditEvent)
            .options(joinedload(AuditEvent.actor))
            .where(*filters)
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return items, int(total)
