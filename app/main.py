from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.ai import AiRuntime, LocalRetrievalEngine, ingest_knowledge_base
from app.auth import InMemoryRateLimiter, LoginAttemptGuard
from app.config import Settings
from app.database import initialize_database, make_engine, make_session_factory
from app.middleware import (
    RequestSizeLimitMiddleware,
    register_exception_handlers,
    register_security_headers,
)
from app.routes.admin_routes import router as admin_router
from app.routes.ai_routes import router as ai_router
from app.routes.attendance_routes import router as attendance_router
from app.routes.application_routes import router as applications_router
from app.routes.auth_routes import router as auth_router
from app.routes.certificate_routes import router as certificates_router
from app.routes.department_routes import router as departments_router
from app.routes.notification_routes import router as notifications_router
from app.routes.page_routes import router as pages_router
from app.routes.reviewer_routes import router as reviewer_router
from app.routes.resource_routes import router as resource_router
from app.routes.staff_directory_routes import router as staff_directory_router
from app.routes.user_routes import router as users_router


def create_app(
    settings: Settings | None = None,
    *,
    engine=None,
    initialize_schema: bool = True,
) -> FastAPI:
    """Create and wire the FastAPI application instance."""
    settings = settings or Settings.from_environment()
    owns_engine = engine is None
    engine = engine or make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    retrieval = LocalRetrievalEngine()
    ai_runtime = AiRuntime(settings, retrieval)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if initialize_schema:
            initialize_database(
                engine,
                session_factory,
                environment=settings.environment,
                allow_demo_departments=settings.environment != "production",
            )
            ingest_knowledge_base(session_factory)
            with session_factory() as db:
                retrieval.refresh(db)
        yield
        if owns_engine:
            engine.dispose()

    application = FastAPI(
        title="CAMPUSOS",
        description="Local university administrative workflow demonstration.",
        version="0.4.0",
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.state.login_guard = LoginAttemptGuard(
        settings.login_attempts,
        settings.login_attempt_window_seconds,
    )
    application.state.ai_assistant_limiter = InMemoryRateLimiter(
        settings.ai_assistant_rate_limit_requests,
        settings.ai_assistant_rate_limit_window_seconds,
    )
    application.state.registration_limiter = InMemoryRateLimiter(
        settings.registration_rate_limit_requests,
        settings.registration_rate_limit_window_seconds,
    )
    application.state.certificate_verification_limiter = InMemoryRateLimiter(
        settings.certificate_verification_rate_limit_requests,
        settings.certificate_verification_rate_limit_window_seconds,
    )
    application.state.export_limiter = InMemoryRateLimiter(
        settings.export_rate_limit_requests,
        settings.export_rate_limit_window_seconds,
    )
    application.state.application_submission_limiter = InMemoryRateLimiter(
        settings.application_submission_rate_limit_requests,
        settings.application_submission_rate_limit_window_seconds,
    )
    application.state.ai_runtime = ai_runtime
    application.add_middleware(
        RequestSizeLimitMiddleware, max_bytes=settings.max_request_bytes
    )
    application.mount(
        "/static",
        StaticFiles(directory=str(Path(__file__).parent / "static")),
        name="static",
    )

    register_security_headers(application, settings)
    register_exception_handlers(application)

    api_routers = (
        auth_router,
        users_router,
        departments_router,
        applications_router,
        reviewer_router,
        admin_router,
        certificates_router,
        notifications_router,
        resource_router,
        staff_directory_router,
        ai_router,
        attendance_router,
    )
    for router in api_routers:
        application.include_router(router, prefix="/api/v1")
    application.include_router(pages_router)
    return application


app = create_app()
