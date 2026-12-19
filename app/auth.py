from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from pwdlib import PasswordHash
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import get_db
from app.models import SessionRecord, User, utc_now

SESSION_COOKIE = "campusos_session"
password_hash = PasswordHash.recommended()


def hash_password(raw_password: str) -> str:
    return password_hash.hash(raw_password)


def verify_password(raw_password: str, encoded_hash: str) -> bool:
    return password_hash.verify(raw_password, encoded_hash)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def make_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def create_session(
    db: Session, user: User, settings: Settings
) -> tuple[SessionRecord, str, str]:
    raw_token = secrets.token_urlsafe(32)
    csrf_token = make_csrf_token()
    now = utc_now()
    session = SessionRecord(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        csrf_token_hash=hash_token(csrf_token),
        created_at=now,
        expires_at=now + timedelta(seconds=settings.session_ttl_seconds),
    )
    db.add(session)
    db.flush()
    return session, raw_token, csrf_token


@dataclass(frozen=True)
class AuthContext:
    user: User
    session: SessionRecord


def _resolve_session_auth(
    request: Request, db: Session
) -> tuple[AuthContext | None, str | None]:
    raw_token = request.cookies.get(SESSION_COOKIE)
    if not raw_token:
        return None, "missing"

    session = db.scalar(
        select(SessionRecord).where(
            SessionRecord.token_hash == hash_token(raw_token),
            SessionRecord.revoked_at.is_(None),
        )
    )
    if session is None or _as_utc(session.expires_at) <= datetime.now(timezone.utc):
        return None, "expired"

    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        return None, "inactive"
    return AuthContext(user=user, session=session), None


def get_auth_context(
    request: Request, db: Session = Depends(get_db)
) -> AuthContext:
    auth, reason = _resolve_session_auth(request, db)
    if auth is not None:
        return auth
    if reason == "expired":
        raise api_error(401, "session_expired", "Please sign in again.")
    raise api_error(401, "authentication_required", "Please sign in.")


def get_optional_auth_context(
    request: Request, db: Session = Depends(get_db)
) -> AuthContext | None:
    auth, _reason = _resolve_session_auth(request, db)
    return auth


def require_roles(*roles: str):
    def dependency(auth: AuthContext = Depends(get_auth_context)) -> AuthContext:
        if auth.user.role not in roles:
            raise api_error(403, "forbidden", "You are not allowed to do that.")
        return auth

    return dependency


def require_csrf(
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
) -> AuthContext:
    ensure_origin(request, request.app.state.settings)
    supplied = request.headers.get("x-csrf-token", "")
    if not supplied or not hmac.compare_digest(
        hash_token(supplied), auth.session.csrf_token_hash
    ):
        raise api_error(403, "csrf_invalid", "The security token is missing or invalid.")
    return auth


def ensure_origin(request: Request, settings: Settings) -> None:
    value = request.headers.get("origin")
    if not value:
        value = request.headers.get("referer")
    if not value:
        raise api_error(403, "origin_required", "A valid same-origin request is required.")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise api_error(403, "origin_invalid", "A valid same-origin request is required.")
    origin = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
    allowed = {item.rstrip("/").lower() for item in settings.allowed_origins}
    if origin not in allowed:
        raise api_error(403, "origin_invalid", "A valid same-origin request is required.")


def api_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
    )


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


class LoginAttemptGuard:
    def __init__(self, maximum_attempts: int = 5, window_seconds: int = 60):
        self.maximum_attempts = maximum_attempts
        self.window = timedelta(seconds=window_seconds)
        self._failures: dict[str, tuple[int, datetime, datetime | None]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = datetime.now(timezone.utc)
        with self._lock:
            value = self._failures.get(key)
            if value is None:
                return
            count, window_start, blocked_until = value
            if blocked_until and blocked_until > now:
                raise api_error(
                    429, "login_throttled", "Too many login attempts. Try again later."
                )
            if now - window_start >= self.window:
                self._failures.pop(key, None)

    def failed(self, key: str) -> None:
        now = datetime.now(timezone.utc)
        with self._lock:
            stale = [
                stored_key
                for stored_key, (_, start, blocked_until) in self._failures.items()
                if now - start >= self.window
                and (blocked_until is None or blocked_until <= now)
            ]
            for stored_key in stale:
                self._failures.pop(stored_key, None)
            if len(self._failures) >= 10_000 and key not in self._failures:
                self._failures.pop(next(iter(self._failures)))
            count, start, blocked_until = self._failures.get(
                key, (0, now, None)
            )
            if now - start >= self.window:
                count, start = 0, now
            count += 1
            if count >= self.maximum_attempts:
                blocked_until = now + self.window
            self._failures[key] = (count, start, blocked_until)

    def succeeded(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


class InMemoryRateLimiter:
    def __init__(
        self,
        maximum_requests: int,
        window_seconds: int,
        maximum_keys: int = 10_000,
    ) -> None:
        self.maximum_requests = maximum_requests
        self.window = timedelta(seconds=window_seconds)
        self.maximum_keys = maximum_keys
        self._requests: dict[str, tuple[int, datetime]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = datetime.now(timezone.utc)
        with self._lock:
            stale = [
                stored_key
                for stored_key, (_, window_start) in self._requests.items()
                if now - window_start >= self.window
            ]
            for stored_key in stale:
                self._requests.pop(stored_key, None)

            if len(self._requests) >= self.maximum_keys and key not in self._requests:
                self._requests.pop(next(iter(self._requests)))

            count, window_start = self._requests.get(key, (0, now))
            if now - window_start >= self.window:
                count, window_start = 0, now
            if count >= self.maximum_requests:
                return False

            self._requests[key] = (count + 1, window_start)
            return True


def cleanup_expired_sessions(
    db: Session,
    *,
    now: datetime | None = None,
    retention_days: int = 30,
    max_rows: int = 1000,
) -> int:
    """Delete a bounded batch of expired/revoked sessions without touching active sessions."""
    if retention_days < 1:
        raise ValueError("retention_days must be at least 1")
    if max_rows < 1:
        raise ValueError("max_rows must be at least 1")
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=retention_days)
    expired_ids = db.scalars(
        select(SessionRecord.id)
        .where(
            (
                (SessionRecord.revoked_at.is_not(None))
                & (SessionRecord.revoked_at < cutoff)
            )
            | (
                (SessionRecord.revoked_at.is_(None))
                & (SessionRecord.expires_at < cutoff)
            )
        )
        .order_by(SessionRecord.id)
        .limit(max_rows)
    ).all()
    if not expired_ids:
        return 0
    result = db.execute(
        delete(SessionRecord).where(SessionRecord.id.in_(expired_ids))
    )
    return int(result.rowcount or 0)
