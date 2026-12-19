from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.auth import AuthContext, api_error, require_csrf, require_roles
from app.database import get_db
from app.schemas import ApplicationStatus, ApplicationType, ReviewerNote, ReviewerStart
from app.services.application_service import (
    add_reviewer_note,
    list_reviewer_applications,
    request_information,
    start_review,
)
from app.schemas import InformationRequest
from app.services.serializers import (
    application_data,
    paginated_applications,
    reviewer_event_data,
)
from app.services.analytics_service import (
    application_report_row,
    generate_application_csv,
    list_application_report,
    parse_analytics_range,
    calculate_application_analytics,
    calculate_application_workload_forecast,
)

router = APIRouter(prefix="/reviewer", tags=["reviewer"])


@router.get("/forecast/application-workload")
def reviewer_application_forecast(
    horizon_days: int = Query(default=7, ge=1, le=31),
    lookback_days: int = Query(default=28, ge=14, le=366),
    auth: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    return calculate_application_workload_forecast(
        db,
        department_id=auth.user.department_id,
        horizon_days=horizon_days,
        lookback_days=lookback_days,
    )


@router.get("/applications")
def reviewer_queue(
    status: ApplicationStatus | None = None,
    application_type: ApplicationType | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    items, total = list_reviewer_applications(
        db, auth.user.department_id, status, application_type, page, page_size
    )
    return paginated_applications(items, total, page, page_size)


@router.get("/analytics/overview")
def reviewer_analytics(
    start: str | None = None,
    end: str | None = None,
    application_type: str | None = None,
    status: ApplicationStatus | None = None,
    auth: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    start_date, end_date = parse_analytics_range(start, end)
    return calculate_application_analytics(
        db,
        start_date=start_date,
        end_date=end_date,
        department_id=auth.user.department_id,
        application_type=application_type,
        status=status,
    )


@router.get("/reports/applications")
def reviewer_application_report(
    start: str | None = None,
    end: str | None = None,
    application_type: str | None = None,
    status: ApplicationStatus | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    start_date, end_date = parse_analytics_range(start, end)
    items, total, meta = list_application_report(
        db,
        start_date=start_date,
        end_date=end_date,
        department_id=auth.user.department_id,
        application_type=application_type,
        status=status,
        page=page,
        page_size=page_size,
    )
    return {
        **meta,
        "total": total,
        "items": [application_report_row(item) for item in items],
    }


@router.get("/reports/applications.csv")
def reviewer_application_report_csv(
    request: Request,
    start: str | None = None,
    end: str | None = None,
    application_type: str | None = None,
    status: ApplicationStatus | None = None,
    auth: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    client_address = request.client.host if request.client else "unknown"
    if not request.app.state.export_limiter.allow(client_address):
        raise api_error(
            429,
            "export_rate_limited",
            "Too many export requests. Try again later.",
        )
    start_date, end_date = parse_analytics_range(start, end)
    items, total, _meta = list_application_report(
        db,
        start_date=start_date,
        end_date=end_date,
        department_id=auth.user.department_id,
        application_type=application_type,
        status=status,
        page=1,
        page_size=10000,
    )
    if total > 10000:
        raise api_error(
            422,
            "export_too_large",
            "Narrow the report filters before exporting more than 10000 rows.",
        )
    filename = f"campusos_department_application_report_{start_date.isoformat()}_{end_date.isoformat()}.csv"
    return Response(
        content="\ufeff" + generate_application_csv(items),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/applications/{public_id}/start")
def start_application_review(
    public_id: str,
    payload: ReviewerStart,
    auth: AuthContext = Depends(require_csrf),
    _reviewer: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    application = start_review(db, auth, public_id, payload.remarks)
    return application_data(application)


@router.post("/applications/{public_id}/review", status_code=201)
def add_application_review(
    public_id: str,
    payload: ReviewerNote,
    auth: AuthContext = Depends(require_csrf),
    _reviewer: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    event = add_reviewer_note(
        db,
        auth,
        public_id,
        payload.remarks,
        payload.recommendation,
    )
    return reviewer_event_data(event)


@router.post("/applications/{public_id}/information-request")
def request_application_information(
    public_id: str,
    payload: InformationRequest,
    auth: AuthContext = Depends(require_csrf),
    _reviewer: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    application = request_information(db, auth, public_id, payload.message)
    return application_data(application)
