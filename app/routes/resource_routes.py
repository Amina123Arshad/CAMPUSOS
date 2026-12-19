from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import AuthContext, api_error, get_auth_context, require_csrf, require_roles
from app.database import get_db
from app.models import CampusResource, ResourceBooking, ResourceMaintenance
from app.schemas import (
    BookingCreate,
    BookingDecision,
    MaintenanceCreate,
    ResourceCreate,
    ResourceUpdate,
)
from app.services.resource_service import (
    cancel_booking,
    create_booking,
    create_maintenance,
    create_resource,
    decide_booking,
    get_resource_availability,
    list_maintenance,
    list_reviewer_bookings,
    list_resources,
    update_resource,
)

router = APIRouter(prefix="/resources", tags=["campus-resources"])


def _resource_data(resource: CampusResource) -> dict:
    return {
        "id": resource.id,
        "code": resource.code,
        "name": resource.name,
        "resource_type": resource.resource_type,
        "description": resource.description,
        "department_id": resource.department_id,
        "building": resource.building,
        "room_number": resource.room_number,
        "capacity": resource.capacity,
        "facilities": resource.facilities or [],
        "opening_time": resource.opening_time,
        "closing_time": resource.closing_time,
        "is_active": resource.is_active,
        "is_maintenance": resource.is_maintenance,
    }


def _booking_data(booking: ResourceBooking) -> dict:
    return {
        "public_id": booking.public_id,
        "resource_id": booking.resource_id,
        "start_at": booking.start_at.isoformat(),
        "end_at": booking.end_at.isoformat(),
        "purpose": booking.purpose,
        "attendee_count": booking.attendee_count,
        "additional_information": booking.additional_information,
        "status": booking.status,
        "decision_remarks": booking.decision_remarks,
        "cancelled_at": booking.cancelled_at.isoformat() if booking.cancelled_at else None,
        "created_at": booking.created_at.isoformat(),
    }


def _schedule_data(booking: ResourceBooking) -> dict:
    return {
        "public_id": booking.public_id,
        "resource_id": booking.resource_id,
        "start_at": booking.start_at.isoformat(),
        "end_at": booking.end_at.isoformat(),
        "status": booking.status,
    }


@router.get("")
def resources(
    query: str | None = None,
    resource_type: str | None = None,
    department_id: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    items, total = list_resources(
        db,
        query=query,
        resource_type=resource_type,
        department_id=department_id,
        active_only=auth.user.role != "administrator",
        page=page,
        page_size=page_size,
    )
    return {
        "items": [_resource_data(item) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", status_code=201)
def create_resource_route(
    payload: ResourceCreate,
    auth: AuthContext = Depends(require_csrf),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    resource = create_resource(db, auth.user.id, payload.model_dump())
    return _resource_data(resource)


@router.patch("/{resource_id}")
def update_resource_route(
    resource_id: int,
    payload: ResourceUpdate,
    auth: AuthContext = Depends(require_csrf),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    resource = update_resource(
        db,
        auth.user.id,
        resource_id,
        payload.model_dump(exclude_unset=True),
    )
    return _resource_data(resource)


@router.get("/{resource_id}/availability")
def availability(
    resource_id: int,
    booking_date: str,
    start_time: str,
    end_time: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    return get_resource_availability(
        db,
        resource_id,
        booking_date,
        start_time,
        end_time,
    )


@router.post("/bookings")
def submit_booking(
    payload: BookingCreate,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    booking = create_booking(db, auth.user.id, payload.model_dump())
    return _booking_data(booking)


@router.get("/bookings/me")
def my_bookings(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    items = db.scalars(
        select(ResourceBooking)
        .where(ResourceBooking.user_id == auth.user.id)
        .order_by(ResourceBooking.start_at.desc())
    ).all()
    return {"items": [_booking_data(item) for item in items]}


@router.get("/schedule")
def resource_schedule(
    resource_id: int | None = Query(default=None, gt=0),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    filters = []
    if resource_id is not None:
        filters.append(ResourceBooking.resource_id == resource_id)
    if auth.user.role == "student":
        filters.append(ResourceBooking.user_id == auth.user.id)
    elif auth.user.role == "reviewer":
        filters.append(
            CampusResource.department_id == auth.user.department_id
        )
    if auth.user.role == "reviewer":
        items = db.scalars(
            select(ResourceBooking)
            .join(CampusResource, CampusResource.id == ResourceBooking.resource_id)
            .where(*filters)
            .order_by(ResourceBooking.start_at)
        ).all()
    else:
        items = db.scalars(
            select(ResourceBooking)
            .where(*filters)
            .order_by(ResourceBooking.start_at)
        ).all()
    return {"items": [_schedule_data(item) for item in items]}


@router.get("/reviewer/bookings")
def reviewer_bookings(
    resource_id: int | None = Query(default=None, gt=0),
    status: str | None = None,
    booking_date: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(require_roles("reviewer")),
    db: Session = Depends(get_db),
):
    parsed_date = None
    if booking_date:
        try:
            parsed_date = date.fromisoformat(booking_date)
        except ValueError:
            raise api_error(422, "invalid_date", "booking_date must use YYYY-MM-DD.")
    items, total = list_reviewer_bookings(
        db,
        department_id=auth.user.department_id,
        resource_id=resource_id,
        status=status,
        booking_date=parsed_date,
        page=page,
        page_size=page_size,
    )
    return {
        "items": [_booking_data(item) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/maintenance")
def maintenance_history(
    resource_id: int | None = Query(default=None, gt=0),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    rows, total = list_maintenance(
        db,
        resource_id=resource_id,
        page=page,
        page_size=page_size,
    )
    return {
        "items": [
            {
                "id": period.id,
                "resource_id": period.resource_id,
                "start_at": period.start_at.isoformat(),
                "end_at": period.end_at.isoformat(),
                "reason": period.reason,
                "affected_confirmed_bookings": affected,
            }
            for period, affected in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/bookings/{public_id}")
def booking_detail(
    public_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    booking = db.scalar(
        select(ResourceBooking).where(ResourceBooking.public_id == public_id)
    )
    if booking is None:
        raise api_error(404, "booking_not_found", "Booking not found.")
    if auth.user.role == "student" and booking.user_id != auth.user.id:
        raise api_error(404, "booking_not_found", "Booking not found.")
    if auth.user.role == "reviewer":
        resource = db.get(CampusResource, booking.resource_id)
        if resource is None or resource.department_id != auth.user.department_id:
            raise api_error(404, "booking_not_found", "Booking not found.")
    return _booking_data(booking)


@router.post("/bookings/{public_id}/cancel")
def cancel(
    public_id: str,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    booking = cancel_booking(db, auth.user.id, public_id)
    return _booking_data(booking)


@router.post("/bookings/{public_id}/decision")
def booking_decision(
    public_id: str,
    payload: BookingDecision,
    auth: AuthContext = Depends(require_csrf),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    booking = decide_booking(
        db,
        auth.user.id,
        public_id,
        payload.decision,
        payload.remarks,
    )
    return _booking_data(booking)


@router.post("/maintenance")
def maintenance(
    payload: MaintenanceCreate,
    auth: AuthContext = Depends(require_csrf),
    _admin: AuthContext = Depends(require_roles("administrator")),
    db: Session = Depends(get_db),
):
    period, affected_count = create_maintenance(db, auth.user.id, payload.model_dump())
    return {
        "id": period.id,
        "resource_id": period.resource_id,
        "start_at": period.start_at.isoformat(),
        "end_at": period.end_at.isoformat(),
        "reason": period.reason,
        "affected_confirmed_bookings": affected_count,
    }
