from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.auth import AuthContext, api_error, get_auth_context, require_csrf, require_roles
from app.database import get_db
from app.schemas import ApplicationCreate, ApplicationStatus, ApplicationType, InformationResponse
from app.services.application_service import (
    create_application,
    find_accessible_application,
    list_student_applications,
)
from app.services.serializers import (
    application_data,
    application_detail_data,
    paginated_applications,
)
from app.services.workflow_service import list_request_types, resolve_request_submission, validate_dynamic_form
from app.services.application_service import respond_to_information_request

router = APIRouter(prefix="/applications", tags=["applications"])


@router.get("/request-types")
def active_request_types(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    items = list_request_types(db, active_only=True)
    return {
        "items": [
            {
                "code": item.code,
                "name": item.name,
                "description": item.description,
                "category": item.category,
                "form_fields": item.form_fields,
                "requires_recommendation": item.requires_recommendation,
                "generates_document": item.generates_document,
            }
            for item in items
        ]
    }


@router.post("", status_code=201)
def submit_application(
    payload: ApplicationCreate,
    request: Request,
    auth: AuthContext = Depends(require_csrf),
    _student: AuthContext = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    client_address = request.client.host if request.client else "unknown"
    if not request.app.state.application_submission_limiter.allow(client_address):
        raise api_error(
            429,
            "application_submission_rate_limited",
            "Too many application submissions. Try again later.",
        )
    application = create_application(
        db, auth, payload.application_type, payload.form_data
    )
    return application_data(application)


@router.get("")
def my_applications(
    status: ApplicationStatus | None = None,
    application_type: ApplicationType | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    items, total = list_student_applications(
        db, auth.user.id, status, application_type, page, page_size
    )
    return paginated_applications(items, total, page, page_size)


@router.post("/{public_id}/information-response")
def submit_information_response(
    public_id: str,
    payload: InformationResponse,
    auth: AuthContext = Depends(require_csrf),
    _student: AuthContext = Depends(require_roles("student")),
    db: Session = Depends(get_db),
):
    application = respond_to_information_request(
        db,
        auth,
        public_id,
        payload.response_data,
    )
    return application_data(application)


@router.get("/{public_id}")
def application_detail(
    public_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    if auth.user.role not in {"student", "reviewer", "administrator"}:
        raise api_error(404, "application_not_found", "Application not found.")
    application = find_accessible_application(db, public_id, auth)
    return application_detail_data(application)
