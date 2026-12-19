from __future__ import annotations

import hashlib

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.auth import (
    AuthContext,
    LoginAttemptGuard,
    api_error,
    create_session,
    hash_password,
    hash_token,
    make_csrf_token,
    verify_password,
)
from app.config import Settings
from app.models import Department, SessionRecord, User, utc_now
from app.schemas import StudentRegistration
from app.services.audit_service import record_audit_event

_DUMMY_PASSWORD_HASH = hash_password("CAMPUSOS-non-account-password-check")


def register_student(db: Session, payload: StudentRegistration) -> User:
    """Validate department/uniqueness and create a student user account."""
    department = db.get(Department, payload.department_id)
    if department is None or not department.is_active:
        raise api_error(422, "invalid_department", "Select an active department.")
    if db.scalar(select(User.id).where(User.email == payload.email)):
        raise api_error(409, "email_in_use", "An account already uses that email.")
    if db.scalar(select(User.id).where(User.student_number == payload.student_number)):
        raise api_error(
            409, "student_number_in_use", "That student number is already registered."
        )

    user = User(
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role="student",
        department_id=department.id,
        student_number=payload.student_number,
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise api_error(
            409, "registration_conflict", "Email or student number is already registered."
        ) from exc
    db.refresh(user)
    return user


def authenticate_user(
    db: Session,
    guard: LoginAttemptGuard,
    client_address: str,
    email: str,
    password: str,
    settings: Settings,
    *,
    expected_role: str | None = None,
) -> tuple[User, str, str]:
    """Authenticate credentials with throttling/timing protection and open a session."""
    key = hashlib.sha256(f"{client_address}:{email}".encode("utf-8")).hexdigest()
    guard.check(key)
    user = db.scalar(
        select(User)
        .options(joinedload(User.department))
        .where(User.email == email)
    )
    is_valid = False
    if user is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
    else:
        is_valid = verify_password(password, user.password_hash)
    if (
        user is None
        or not user.is_active
        or not is_valid
        or (expected_role is not None and user.role != expected_role)
    ):
        guard.failed(key)
        raise api_error(
            401,
            "invalid_credentials",
            "Email or password is incorrect, or does not match the selected portal.",
        )

    guard.succeeded(key)
    _, raw_token, csrf_token = create_session(db, user, settings)
    db.commit()
    return user, raw_token, csrf_token


def rotate_session_csrf(db: Session, auth: AuthContext) -> str:
    """Issue and persist a fresh CSRF token for the active session."""
    csrf_token = make_csrf_token()
    auth.session.csrf_token_hash = hash_token(csrf_token)
    db.commit()
    return csrf_token


def revoke_current_session(db: Session, auth: AuthContext) -> None:
    """Revoke the caller's active session record."""
    auth.session.revoked_at = utc_now()
    db.commit()


def change_user_password(
    db: Session, auth: AuthContext, current_password: str, new_password: str
) -> None:
    """Verify current password, update hash, and revoke all active sessions."""
    if not verify_password(current_password, auth.user.password_hash):
        raise api_error(401, "invalid_credentials", "Current password is incorrect.")
    now = utc_now()
    auth.user.password_hash = hash_password(new_password)
    db.execute(
        update(SessionRecord)
        .where(
            SessionRecord.user_id == auth.user.id,
            SessionRecord.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    record_audit_event(
        db,
        actor_user_id=auth.user.id,
        event_type="user_password_changed",
        entity_type="user",
        entity_id=str(auth.user.id),
        outcome="success",
        metadata={"revoked_sessions": True},
    )
    db.commit()


def update_user_profile(
    db: Session,
    auth: AuthContext,
    full_name: str | None = None,
    contact_number: str | None = None,
) -> User:
    """Update student-permitted display/contact fields only."""
    changed_fields: list[str] = []
    if full_name is not None and auth.user.full_name != full_name:
        auth.user.full_name = full_name
        changed_fields.append("full_name")
    if auth.user.role == "student" and contact_number is not None:
        normalized = contact_number.strip() or None
        if auth.user.contact_number != normalized:
            auth.user.contact_number = normalized
            changed_fields.append("contact_number")
    if auth.user.role != "student" and contact_number is not None:
        raise api_error(403, "field_permission_denied", "This field is not editable.")
    if changed_fields:
        record_audit_event(
            db,
            actor_user_id=auth.user.id,
            event_type="user_profile_updated",
            entity_type="user",
            entity_id=str(auth.user.id),
            outcome="success",
            metadata={"changed_fields": changed_fields},
        )
    db.commit()
    db.refresh(auth.user)
    return auth.user
