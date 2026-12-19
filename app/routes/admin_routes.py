from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.auth import AuthContext, api_error, require_csrf, require_roles
from app.database import get_db
from app.schemas import (
    AdminDecision,
    ApplicationStatus,
    ApplicationType,
    AuditEntityType,
    AuditEventType,
    RequestTypeCreate,
    RequestTypeUpdate,
)
from app.services.analytics_service import (
    calculate_application_analytics,
    calculate_audit_analytics,
    calculate_dashboard_stats,
    calculate_department_analytics,
    calculate_resource_analytics,
    generate_application_csv,
    application_report_row,
    list_application_report,
    parse_analytics_range,
    parse_date_range,
    calculate_application_workload_forecast,
)
from app.services.application_service import decide_application, list_admin_applications
from app.services.audit_service import list_audit_events
from app.services.serializers import (
    application_data,
    certificate_summary_data,
    paginated_applications,
    paginated_audit_events,
)
from app.services.workflow_service import (
    create_request_type,
    list_request_types,
    update_request_type,
)

router = APIRouter(prefix="/admin", tags=["administrator"])


@router.get("/forecast/application-workload")
def administrator_application_forecast(
    department_id: int | None = Query(default=None, gt=0),
    horizon_days: int = Query(default=7, ge=1, le=31),
    lookback_days: int = Query(default=28, ge=14, le=366),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    return calculate_application_workload_forecast(
        db,
        department_id=department_id,
        horizon_days=horizon_days,
        lookback_days=lookback_days,
    )


@router.get("/request-types")
def admin_request_types(
    active_only: bool = False,
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    items = list_request_types(db, active_only=active_only)
    return {
        "items": [
            {
                "id": item.id,
                "code": item.code,
                "name": item.name,
                "description": item.description,
                "category": item.category,
                "is_active": item.is_active,
                "routing_department_id": item.routing_department_id,
                "requires_recommendation": item.requires_recommendation,
                "requires_final_approval": item.requires_final_approval,
                "generates_document": item.generates_document,
                "form_fields": item.form_fields,
            }
            for item in items
        ]
    }


@router.post("/request-types", status_code=201)
def admin_create_request_type(
    payload: RequestTypeCreate,
    auth: AuthContext = Depends(require_csrf),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    item = create_request_type(
        db,
        actor_user_id=auth.user.id,
        code=payload.code,
        name=payload.name,
        description=payload.description,
        category=payload.category,
        routing_department_id=payload.routing_department_id,
        requires_recommendation=payload.requires_recommendation,
        requires_final_approval=payload.requires_final_approval,
        generates_document=payload.generates_document,
        form_fields=[field.model_dump() for field in payload.form_fields],
    )
    return {
        "code": item.code,
        "name": item.name,
        "description": item.description,
        "category": item.category,
        "is_active": item.is_active,
        "routing_department_id": item.routing_department_id,
        "requires_recommendation": item.requires_recommendation,
        "requires_final_approval": item.requires_final_approval,
        "generates_document": item.generates_document,
        "form_fields": item.form_fields,
    }


@router.patch("/request-types/{code}")
def admin_update_request_type(
    code: str,
    payload: RequestTypeUpdate,
    auth: AuthContext = Depends(require_csrf),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    changes = payload.model_dump(exclude_unset=True)
    item = update_request_type(
        db,
        code=code,
        actor_user_id=auth.user.id,
        changes=changes,
    )
    return {
        "code": item.code,
        "name": item.name,
        "description": item.description,
        "category": item.category,
        "is_active": item.is_active,
        "routing_department_id": item.routing_department_id,
        "requires_recommendation": item.requires_recommendation,
        "requires_final_approval": item.requires_final_approval,
        "generates_document": item.generates_document,
        "form_fields": item.form_fields,
    }


@router.get("/applications")
def admin_applications(
    status: ApplicationStatus | None = None,
    application_type: ApplicationType | None = None,
    department_id: int | None = Query(default=None, gt=0),
    start: str | None = None,
    end: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    start_date, end_date = parse_date_range(start, end)
    items, total = list_admin_applications(
        db,
        status,
        application_type,
        department_id,
        start_date,
        end_date,
        page,
        page_size,
    )
    return paginated_applications(items, total, page, page_size)


@router.post("/applications/{public_id}/decision")
def make_final_decision(
    public_id: str,
    payload: AdminDecision,
    auth: AuthContext = Depends(require_csrf),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    application, certificate = decide_application(
        db, auth, public_id, payload.decision, payload.remarks
    )
    result = application_data(application)
    result["certificate"] = certificate_summary_data(certificate)
    return result


@router.get("/dashboard/stats")
def dashboard_stats(
    start: str | None = None,
    end: str | None = None,
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    start_date, end_date = parse_date_range(start, end)
    return calculate_dashboard_stats(db, start_date, end_date)


@router.get("/analytics/overview")
def application_analytics(
    start: str | None = None,
    end: str | None = None,
    department_id: int | None = Query(default=None, gt=0),
    application_type: ApplicationType | None = None,
    status: ApplicationStatus | None = None,
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    start_date, end_date = parse_analytics_range(start, end)
    applications = calculate_application_analytics(
        db,
        start_date=start_date,
        end_date=end_date,
        department_id=department_id,
        application_type=application_type,
        status=status,
    )
    departments = calculate_department_analytics(
        db,
        start_date=start_date,
        end_date=end_date,
        department_id=department_id,
    )
    applications["departments"] = departments["items"]
    return applications


@router.get("/analytics/resources")
def resource_analytics(
    start: str | None = None,
    end: str | None = None,
    department_id: int | None = Query(default=None, gt=0),
    resource_id: int | None = Query(default=None, gt=0),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    start_date, end_date = parse_analytics_range(start, end)
    return calculate_resource_analytics(
        db,
        start_date=start_date,
        end_date=end_date,
        department_id=department_id,
        resource_id=resource_id,
    )


@router.get("/analytics/audit")
def audit_analytics(
    start: str | None = None,
    end: str | None = None,
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    start_date, end_date = parse_analytics_range(start, end)
    return calculate_audit_analytics(db, start_date=start_date, end_date=end_date)


@router.get("/reports/applications")
def application_report(
    start: str | None = None,
    end: str | None = None,
    department_id: int | None = Query(default=None, gt=0),
    application_type: ApplicationType | None = None,
    status: ApplicationStatus | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    start_date, end_date = parse_analytics_range(start, end)
    items, total, meta = list_application_report(
        db,
        start_date=start_date,
        end_date=end_date,
        department_id=department_id,
        application_type=application_type,
        status=status,
        page=page,
        page_size=page_size,
    )
    return {
        **meta,
        "items": [
            application_report_row(item)
            for item in items
        ],
    }


@router.get("/reports/applications.csv")
def application_report_csv(
    request: Request,
    start: str | None = None,
    end: str | None = None,
    department_id: int | None = Query(default=None, gt=0),
    application_type: ApplicationType | None = None,
    status: ApplicationStatus | None = None,
    _admin: AuthContext = Depends(require_roles("administrator")),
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
        department_id=department_id,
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
    filename = f"campusos_application_report_{start_date.isoformat()}_{end_date.isoformat()}.csv"
    return Response(
        content="\ufeff" + generate_application_csv(items),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/audit-events")
def admin_audit_events(
    event_type: AuditEventType | None = None,
    entity_type: AuditEntityType | None = None,
    actor_user_id: int | None = Query(default=None, gt=0),
    start: str | None = None,
    end: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    start_date, end_date = parse_date_range(start, end)
    items, total = list_audit_events(
        db,
        event_type=event_type,
        entity_type=entity_type,
        actor_user_id=actor_user_id,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size,
    )
    return paginated_audit_events(items, total, page, page_size)
