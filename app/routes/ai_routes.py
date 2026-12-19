from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.ai import application_context
from app.auth import AuthContext, api_error, require_csrf, require_roles
from app.database import get_db
from app.schemas import AssistantRequest, AssistantResponse
from app.services.analytics_service import calculate_dashboard_stats
from app.services.application_service import find_accessible_application

router = APIRouter(prefix="/ai", tags=["ai"])


@router.post("/assistant")
def campus_assistant(
    payload: AssistantRequest,
    request: Request,
):
    client_address = request.client.host if request.client else "unknown"
    if not request.app.state.ai_assistant_limiter.allow(client_address):
        raise api_error(
            429,
            "assistant_rate_limited",
            "Too many assistant requests. Try again later.",
        )
    result = request.app.state.ai_runtime.assistant(payload.question)
    return AssistantResponse.model_validate(result).model_dump()


@router.post("/applications/{public_id}/summary")
def application_summary(
    public_id: str,
    request: Request,
    _auth: AuthContext = Depends(require_csrf),
    staff: AuthContext = Depends(
        require_roles("reviewer", "administrator")
    ),
    db: Session = Depends(get_db),
):
    application = find_accessible_application(db, public_id, staff)
    return request.app.state.ai_runtime.application_summary(
        application_context(application)
    )


@router.post("/reviewer/applications/{public_id}/assistance")
def reviewer_assistance(
    public_id: str,
    request: Request,
    _auth: AuthContext = Depends(require_csrf),
    staff: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    application = find_accessible_application(db, public_id, staff)
    return request.app.state.ai_runtime.reviewer_assistance(
        application_context(application)
    )


@router.get("/management-insights")
def management_insights(
    request: Request,
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    metrics = calculate_dashboard_stats(db, None, None)
    return request.app.state.ai_runtime.management_insights(metrics)
