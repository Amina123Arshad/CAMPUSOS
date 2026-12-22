from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

load_dotenv()

MAX_AI_OUTPUT_CHARS = 4000


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./campusos.db"
    environment: str = "development"
    allowed_origins: frozenset[str] = frozenset(
        {"http://127.0.0.1:8000", "http://localhost:8000"}
    )
    session_ttl_seconds: int = 8 * 60 * 60
    cookie_secure: bool = False
    max_request_bytes: int = 64 * 1024
    ai_provider: str = "local"
    gemini_api_key: str = ""
    gemini_model: str = ""
    ai_retrieval_threshold: float = 0.18
    ai_top_k: int = 4
    ai_provider_timeout_seconds: float = 15.0
    ai_max_output_chars: int = MAX_AI_OUTPUT_CHARS
    ai_assistant_rate_limit_requests: int = 10
    ai_assistant_rate_limit_window_seconds: int = 60
    registration_rate_limit_requests: int = 5
    registration_rate_limit_window_seconds: int = 60
    certificate_verification_rate_limit_requests: int = 30
    certificate_verification_rate_limit_window_seconds: int = 60
    export_rate_limit_requests: int = 10
    export_rate_limit_window_seconds: int = 60
    application_submission_rate_limit_requests: int = 10
    application_submission_rate_limit_window_seconds: int = 60
    login_attempts: int = 5
    login_attempt_window_seconds: int = 60

    @classmethod
    def from_environment(cls) -> "Settings":
        environment = os.getenv("CAMPUSOS_ENVIRONMENT", "development").strip().lower()
        if environment not in {"development", "test", "production"}:
            raise ValueError(
                "CAMPUSOS_ENVIRONMENT must be development, test, or production"
            )
        configured_database_url = os.getenv("CAMPUSOS_DATABASE_URL") or os.getenv(
            "DATABASE_URL"
        )
        configured_origins = os.getenv("CAMPUSOS_ALLOWED_ORIGINS")
        if environment == "production":
            if not configured_database_url:
                raise ValueError(
                    "CAMPUSOS_DATABASE_URL or DATABASE_URL is required when "
                    "CAMPUSOS_ENVIRONMENT=production"
                )
            if not configured_origins:
                raise ValueError(
                    "CAMPUSOS_ALLOWED_ORIGINS is required when CAMPUSOS_ENVIRONMENT=production"
                )
            if not _boolean("CAMPUSOS_COOKIE_SECURE", False):
                raise ValueError(
                    "CAMPUSOS_COOKIE_SECURE=true is required when CAMPUSOS_ENVIRONMENT=production"
                )
        database_url = _normalize_database_url(
            configured_database_url or "sqlite:///./campusos.db"
        )
        origins = configured_origins or "http://127.0.0.1:8000,http://localhost:8000"
        ai_max_output_chars = _positive_int(
            "AI_MAX_OUTPUT_CHARS", MAX_AI_OUTPUT_CHARS
        )
        if ai_max_output_chars > MAX_AI_OUTPUT_CHARS:
            raise ValueError(
                f"AI_MAX_OUTPUT_CHARS must not exceed {MAX_AI_OUTPUT_CHARS}"
            )
        return cls(
            database_url=database_url,
            environment=environment,
            allowed_origins=frozenset(
                origin.strip().rstrip("/")
                for origin in origins.split(",")
                if origin.strip()
            ),
            session_ttl_seconds=_positive_int(
                "CAMPUSOS_SESSION_TTL_SECONDS", 8 * 60 * 60
            ),
            cookie_secure=_boolean("CAMPUSOS_COOKIE_SECURE", False),
            max_request_bytes=_positive_int(
                "CAMPUSOS_MAX_REQUEST_BYTES", 64 * 1024
            ),
            ai_provider=_provider("AI_PROVIDER", "local"),
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "").strip(),
            ai_retrieval_threshold=_positive_float(
                "AI_RETRIEVAL_THRESHOLD", 0.18
            ),
            ai_top_k=_positive_int("AI_TOP_K", 4),
            ai_provider_timeout_seconds=_positive_float(
                "AI_PROVIDER_TIMEOUT_SECONDS", 15.0
            ),
            ai_max_output_chars=ai_max_output_chars,
            ai_assistant_rate_limit_requests=_positive_int(
                "AI_ASSISTANT_RATE_LIMIT_REQUESTS", 10
            ),
            ai_assistant_rate_limit_window_seconds=_positive_int(
                "AI_ASSISTANT_RATE_LIMIT_WINDOW_SECONDS", 60
            ),
            registration_rate_limit_requests=_positive_int(
                "REGISTRATION_RATE_LIMIT_REQUESTS", 5
            ),
            registration_rate_limit_window_seconds=_positive_int(
                "REGISTRATION_RATE_LIMIT_WINDOW_SECONDS", 60
            ),
            certificate_verification_rate_limit_requests=_positive_int(
                "CERTIFICATE_VERIFICATION_RATE_LIMIT_REQUESTS", 30
            ),
            certificate_verification_rate_limit_window_seconds=_positive_int(
                "CERTIFICATE_VERIFICATION_RATE_LIMIT_WINDOW_SECONDS", 60
            ),
            export_rate_limit_requests=_positive_int(
                "EXPORT_RATE_LIMIT_REQUESTS", 10
            ),
            export_rate_limit_window_seconds=_positive_int(
                "EXPORT_RATE_LIMIT_WINDOW_SECONDS", 60
            ),
            application_submission_rate_limit_requests=_positive_int(
                "APPLICATION_SUBMISSION_RATE_LIMIT_REQUESTS", 10
            ),
            application_submission_rate_limit_window_seconds=_positive_int(
                "APPLICATION_SUBMISSION_RATE_LIMIT_WINDOW_SECONDS", 60
            ),
            login_attempts=_positive_int("LOGIN_ATTEMPT_MAXIMUM", 5),
            login_attempt_window_seconds=_positive_int(
                "LOGIN_ATTEMPT_WINDOW_SECONDS", 60
            ),
        )


def _normalize_database_url(database_url: str) -> str:
    try:
        parsed_url = make_url(database_url)
    except ArgumentError:
        raise ValueError("Invalid database URL") from None

    if parsed_url.drivername in {"postgres", "postgresql"}:
        return parsed_url.set(drivername="postgresql+psycopg").render_as_string(
            hide_password=False
        )
    return database_url


def _positive_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if parsed <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return parsed


def _boolean(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"true", "1", "yes"}:
        return True
    if normalized in {"false", "0", "no"}:
        return False
    raise ValueError(f"{name} must be true or false")


def _positive_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive number") from exc
    if parsed <= 0:
        raise ValueError(f"{name} must be a positive number")
    return parsed


def _provider(name: str, default: str) -> str:
    value = os.getenv(name, default).strip().lower()
    if value not in {"local", "gemini"}:
        raise ValueError(f"{name} must be local or gemini")
    return value
