from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo
from typing import Any
import csv
import io
import re

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, joinedload

from app.auth import api_error
from app.models import (
    Application,
    ApplicationStatusHistory,
    AuditEvent,
    CampusResource,
    Department,
    ResourceBooking,
    ResourceMaintenance,
)
from app.schemas import ALLOWED_APPLICATION_TYPES, APPLICATION_STATUSES

KARACHI = ZoneInfo("Asia/Karachi")
UTC = timezone.utc
MAX_ANALYTICS_RANGE_DAYS = 366


def parse_date_filter(value: str | None, field_name: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise api_error(
            422, "invalid_date", f"{field_name} must use YYYY-MM-DD."
        ) from exc


def parse_date_range(
    start: str | None, end: str | None
) -> tuple[date | None, date | None]:
    """Parse optional start/end YYYY-MM-DD query parameters and validate ordering."""
    start_date = parse_date_filter(start, "start")
    end_date = parse_date_filter(end, "end")
    if start_date and end_date and start_date > end_date:
        raise api_error(
            422, "invalid_date_range", "start must be on or before end."
        )
    return start_date, end_date


def calculate_dashboard_stats(
    db: Session, start_date: date | None, end_date: date | None
) -> dict[str, Any]:
    """Compute database-backed application counts, pending age buckets, and daily series."""
    today_utc = datetime.now(timezone.utc).date()
    start_date = start_date or (today_utc - timedelta(days=29))
    end_date = end_date or today_utc
    start_dt = datetime.combine(start_date, time.min, timezone.utc)
    end_dt = datetime.combine(end_date + timedelta(days=1), time.min, timezone.utc)
    base = select(Application).where(
        Application.created_at >= start_dt,
        Application.created_at < end_dt,
    )

    status_rows = db.execute(
        select(Application.status, func.count(Application.id))
        .where(Application.id.in_(base.with_only_columns(Application.id)))
        .group_by(Application.status)
    ).all()
    type_rows = db.execute(
        select(Application.application_type, func.count(Application.id))
        .where(Application.id.in_(base.with_only_columns(Application.id)))
        .group_by(Application.application_type)
    ).all()
    status_counts = {status: int(count) for status, count in status_rows}
    type_counts = {
        application_type: int(count) for application_type, count in type_rows
    }
    for status in APPLICATION_STATUSES:
        status_counts.setdefault(status, 0)
    for application_type in ALLOWED_APPLICATION_TYPES:
        type_counts.setdefault(application_type, 0)

    pending_base = select(Application).where(
        Application.status.in_(("submitted", "under_review")),
        Application.created_at >= start_dt,
        Application.created_at < end_dt,
    )
    pending_created_at_rows = db.scalars(
        select(Application.created_at).where(
            Application.id.in_(pending_base.with_only_columns(Application.id))
        )
    ).all()
    age_bucket_counts = [0, 0, 0]
    now_utc = datetime.now(UTC)
    for created_at in pending_created_at_rows:
        age_days = (now_utc - _as_utc(created_at)).total_seconds() / 86400
        if age_days < 3:
            age_bucket_counts[0] += 1
        elif age_days < 8:
            age_bucket_counts[1] += 1
        else:
            age_bucket_counts[2] += 1

    daily_created_at_rows = db.scalars(
        select(Application.created_at).where(
            Application.created_at >= start_dt,
            Application.created_at < end_dt,
        )
    ).all()
    daily_counts: dict[str, int] = {}
    for created_at in daily_created_at_rows:
        utc_day = _as_utc(created_at).date().isoformat()
        daily_counts[utc_day] = daily_counts.get(utc_day, 0) + 1
    daily_rows = sorted(daily_counts.items())
    total = sum(status_counts.values())
    return {
        "from": start_date.isoformat(),
        "to": end_date.isoformat(),
        "total_applications": total,
        "by_status": status_counts,
        "by_type": type_counts,
        "pending_applications": status_counts["submitted"]
        + status_counts["under_review"],
        "pending_age_buckets": {
            "under_3_days": age_bucket_counts[0],
            "3_to_7_days": age_bucket_counts[1],
            "8_days_or_more": age_bucket_counts[2],
        },
        "submissions_over_time": [
            {"date": day, "count": int(count)} for day, count in daily_rows
        ],
    }


def parse_analytics_range(
    start: str | None,
    end: str | None,
    *,
    default_days: int = 29,
) -> tuple[date, date]:
    today_karachi = datetime.now(KARACHI).date()
    try:
        start_date = (
            date.fromisoformat(start)
            if start is not None
            else today_karachi - timedelta(days=default_days)
        )
        end_date = (
            date.fromisoformat(end)
            if end is not None
            else today_karachi
        )
    except ValueError as exc:
        raise api_error(422, "invalid_date", "start/end must use YYYY-MM-DD.") from exc
    if start_date > end_date:
        raise api_error(422, "invalid_date_range", "start must be on or before end.")
    if (end_date - start_date).days + 1 > MAX_ANALYTICS_RANGE_DAYS:
        raise api_error(
            422,
            "date_range_too_large",
            "Analytics date ranges are limited to 366 calendar days.",
        )
    return start_date, end_date


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _utc_boundaries(start_date: date, end_date: date) -> tuple[datetime, datetime]:
    start_local = datetime.combine(start_date, time.min, tzinfo=KARACHI)
    end_local = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=KARACHI)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def _processing_duration_hours(application: Application) -> float | None:
    if application.status not in {"approved", "rejected"}:
        return None
    submission = min(
        (
            _as_utc(item.created_at)
            for item in application.status_history
            if item.event_type == "submitted"
        ),
        default=None,
    )
    if submission is None:
        submission = _as_utc(application.created_at)
    final_events = [
        _as_utc(item.created_at)
        for item in application.status_history
        if item.event_type in {"approved", "rejected"}
        or item.to_status in {"approved", "rejected"}
    ]
    if not final_events:
        return None
    final = max(final_events)
    if final < submission:
        return None
    return (final - submission).total_seconds() / 3600


def _duration_stats(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {
            "count": 0,
            "average_hours": None,
            "median_hours": None,
            "minimum_hours": None,
            "maximum_hours": None,
        }
    return {
        "count": len(values),
        "average_hours": round(sum(values) / len(values), 2),
        "median_hours": round(float(median(values)), 2),
        "minimum_hours": round(min(values), 2),
        "maximum_hours": round(max(values), 2),
    }


def _aging_bucket(application: Application, now: datetime) -> str:
    age = now - _as_utc(application.created_at)
    days = max(0, age.days)
    if days <= 2:
        return "0-2_days"
    if days <= 7:
        return "3-7_days"
    if days <= 14:
        return "8-14_days"
    return "over_14_days"


def _application_filters(
    start_dt: datetime,
    end_dt: datetime,
    *,
    department_id: int | None = None,
    application_type: str | None = None,
    status: str | None = None,
) -> list[Any]:
    filters: list[Any] = [
        Application.created_at >= start_dt,
        Application.created_at < end_dt,
    ]
    if department_id is not None:
        filters.append(Application.department_id == department_id)
    if application_type:
        filters.append(Application.application_type == application_type)
    if status:
        filters.append(Application.status == status)
    return filters


def calculate_application_analytics(
    db: Session,
    *,
    start_date: date,
    end_date: date,
    department_id: int | None = None,
    application_type: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    start_dt, end_dt = _utc_boundaries(start_date, end_date)
    filters = _application_filters(
        start_dt,
        end_dt,
        department_id=department_id,
        application_type=application_type,
        status=status,
    )
    applications = db.scalars(
        select(Application)
        .options(
            joinedload(Application.department),
            joinedload(Application.status_history),
        )
        .where(*filters)
        .order_by(Application.created_at.desc(), Application.id.desc())
    ).unique().all()
    now = datetime.now(UTC)

    status_counts = {item: 0 for item in APPLICATION_STATUSES}
    status_counts["cancelled"] = 0
    type_counts: dict[str, int] = {}
    department_counts: dict[str, int] = {}
    durations: list[float] = []
    durations_by_type: dict[str, list[float]] = {}
    durations_by_department: dict[str, list[float]] = {}
    aging = {
        "0-2_days": 0,
        "3-7_days": 0,
        "8-14_days": 0,
        "over_14_days": 0,
    }
    pending_statuses = {"submitted", "under_review", "information_requested"}
    backlog_department: dict[str, int] = {}
    backlog_awaiting_reviewer = 0
    backlog_awaiting_administrator = 0
    backlog_awaiting_student = 0

    for application in applications:
        if application.status in status_counts:
            status_counts[application.status] += 1
        type_counts[application.application_type] = (
            type_counts.get(application.application_type, 0) + 1
        )
        department_name = (
            application.department.name
            if application.department
            else "Unknown department"
        )
        department_counts[department_name] = department_counts.get(department_name, 0) + 1

        duration = _processing_duration_hours(application)
        if duration is not None:
            durations.append(duration)
            durations_by_type.setdefault(application.application_type, []).append(duration)
            durations_by_department.setdefault(department_name, []).append(duration)

        if application.status in pending_statuses:
            aging[_aging_bucket(application, now)] += 1
            backlog_department[department_name] = backlog_department.get(department_name, 0) + 1
            if application.status == "submitted":
                backlog_awaiting_reviewer += 1
            elif application.status == "under_review":
                backlog_awaiting_administrator += 1
            elif application.status == "information_requested":
                backlog_awaiting_student += 1

    daily: dict[str, int] = {}
    current = start_date
    while current <= end_date:
        daily[current.isoformat()] = 0
        current += timedelta(days=1)
    for application in applications:
        karachi_day = _as_utc(application.created_at).astimezone(KARACHI).date()
        key = karachi_day.isoformat()
        if key in daily:
            daily[key] += 1

    return {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "timezone": "UTC storage / Asia/Karachi user date interpretation",
        "from": start_date.isoformat(),
        "to": end_date.isoformat(),
        "total_applications": len(applications),
        "status_counts": status_counts,
        "pending_applications": (
            status_counts["submitted"]
            + status_counts["under_review"]
            + status_counts["information_requested"]
        ),
        "pending_applications_excluding_information_requested": (
            status_counts["submitted"] + status_counts["under_review"]
        ),
        "applications_awaiting_information": status_counts["information_requested"],
        "applications_by_type": type_counts,
        "applications_by_department": department_counts,
        "processing_time": _duration_stats(durations),
        "processing_time_by_type": {
            name: _duration_stats(values)
            for name, values in sorted(durations_by_type.items())
        },
        "processing_time_by_department": {
            name: _duration_stats(values)
            for name, values in sorted(durations_by_department.items())
        },
        "processing_time_definition": (
            "Submission-to-final-decision elapsed hours. Submission uses the first "
            "submitted history event or application created_at. Final decision uses "
            "the latest approved/rejected history event. Pending and reopened applications "
            "have no completed processing duration."
        ),
        "backlog": {
            "current_pending": sum(1 for application in applications if application.status in pending_statuses),
            "by_department": backlog_department,
            "awaiting_reviewer": backlog_awaiting_reviewer,
            "awaiting_administrator": backlog_awaiting_administrator,
            "awaiting_student_information": backlog_awaiting_student,
            "aging": aging,
        },
        "trends": [
            {"date": day, "count": count}
            for day, count in daily.items()
        ],
        "limitations": [
            "Calendar elapsed duration is reported; no business-day calendar is implemented.",
            "Application status cancelled is not a supported application status in the current schema.",
            "Awaiting-review and awaiting-administrator queues are inferred from the current status.",
        ],
    }


def calculate_department_analytics(
    db: Session,
    *,
    start_date: date,
    end_date: date,
    department_id: int | None = None,
) -> dict[str, Any]:
    start_dt, end_dt = _utc_boundaries(start_date, end_date)
    department_filters: list[Any] = []
    if department_id is not None:
        department_filters.append(Department.id == department_id)
    departments = db.scalars(
        select(Department)
        .where(*department_filters)
        .order_by(Department.name, Department.id)
    ).all()

    rows: list[dict[str, Any]] = []
    for department in departments:
        metrics = calculate_application_analytics(
            db,
            start_date=start_date,
            end_date=end_date,
            department_id=department.id,
        )
        rows.append(
            {
                "department": {
                    "id": department.id,
                    "code": department.code,
                    "name": department.name,
                },
                "total_applications": metrics["total_applications"],
                "pending_applications": metrics["pending_applications"],
                "approved": metrics["status_counts"]["approved"],
                "rejected": metrics["status_counts"]["rejected"],
                "information_requested": metrics["status_counts"]["information_requested"],
                "processing_time": metrics["processing_time"],
                "applications_by_type": metrics["applications_by_type"],
                "backlog": metrics["backlog"],
            }
        )
    return {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "timezone": "UTC storage / Asia/Karachi user date interpretation",
        "from": start_date.isoformat(),
        "to": end_date.isoformat(),
        "items": rows,
    }


def _merge_intervals(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    if not intervals:
        return []
    ordered = sorted((start, end) for start, end in intervals if end > start)
    merged: list[list[datetime]] = []
    for start, end in ordered:
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        elif end > merged[-1][1]:
            merged[-1][1] = end
    return [(start, end) for start, end in merged]


def _subtract_intervals(
    base_start: datetime,
    base_end: datetime,
    exclusions: list[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    remaining = [(base_start, base_end)]
    for exclusion_start, exclusion_end in _merge_intervals(exclusions):
        next_remaining: list[tuple[datetime, datetime]] = []
        for start, end in remaining:
            overlap_start = max(start, exclusion_start)
            overlap_end = min(end, exclusion_end)
            if overlap_start >= overlap_end:
                next_remaining.append((start, end))
                continue
            if start < overlap_start:
                next_remaining.append((start, overlap_start))
            if overlap_end < end:
                next_remaining.append((overlap_end, end))
        remaining = next_remaining
    return remaining


def _interval_duration_seconds(intervals: list[tuple[datetime, datetime]]) -> float:
    return sum(
        (end - start).total_seconds()
        for start, end in _merge_intervals(intervals)
    )


def calculate_resource_analytics(
    db: Session,
    *,
    start_date: date,
    end_date: date,
    department_id: int | None = None,
    resource_id: int | None = None,
) -> dict[str, Any]:
    start_dt, end_dt = _utc_boundaries(start_date, end_date)
    resource_filters: list[Any] = [CampusResource.is_active.is_(True)]
    if department_id is not None:
        resource_filters.append(CampusResource.department_id == department_id)
    if resource_id is not None:
        resource_filters.append(CampusResource.id == resource_id)
    resources = db.scalars(
        select(CampusResource)
        .where(*resource_filters)
        .order_by(CampusResource.name, CampusResource.id)
    ).all()

    booking_filters: list[Any] = [
        ResourceBooking.start_at < end_dt,
        ResourceBooking.end_at > start_dt,
    ]
    if resource_id is not None:
        booking_filters.append(ResourceBooking.resource_id == resource_id)
    if department_id is not None:
        booking_filters.append(CampusResource.department_id == department_id)
    booking_query = select(ResourceBooking).join(
        CampusResource,
        CampusResource.id == ResourceBooking.resource_id,
    ).where(*booking_filters)
    bookings = db.scalars(booking_query).all()
    lookup_filters: list[Any] = []
    if resource_id is not None:
        lookup_filters.append(CampusResource.id == resource_id)
    if department_id is not None:
        lookup_filters.append(CampusResource.department_id == department_id)
    looked_up_resources = db.scalars(
        select(CampusResource).where(*lookup_filters)
    ).all()
    resource_by_id = {resource.id: resource for resource in looked_up_resources}

    status_counts = {
        status: 0
        for status in (
            "requested",
            "under_review",
            "information_requested",
            "approved",
            "rejected",
            "cancelled",
        )
    }
    category_counts: dict[str, int] = {}
    demand_counts: dict[str, int] = {}
    for booking in bookings:
        if booking.status in status_counts:
            status_counts[booking.status] += 1
        resource = resource_by_id.get(booking.resource_id)
        if resource is None:
            continue
        category_counts[resource.resource_type] = category_counts.get(resource.resource_type, 0) + 1
        if booking.status in {"requested", "under_review", "information_requested", "approved"}:
            demand_counts[resource.resource_type] = demand_counts.get(resource.resource_type, 0) + 1

    active_resource_types: dict[str, int] = {}
    for resource in resources:
        active_resource_types[resource.resource_type] = (
            active_resource_types.get(resource.resource_type, 0) + 1
        )

    available_seconds = 0.0
    approved_booked_seconds = 0.0
    for resource in resources:
        try:
            opening_hour, opening_minute = map(int, resource.opening_time.split(":"))
            closing_hour, closing_minute = map(int, resource.closing_time.split(":"))
        except (AttributeError, ValueError):
            continue
        maintenance_periods = db.scalars(
            select(ResourceMaintenance).where(
                ResourceMaintenance.resource_id == resource.id,
                ResourceMaintenance.start_at < end_dt,
                ResourceMaintenance.end_at > start_dt,
            )
        ).all()
        maintenance_intervals = [
            (_as_utc(period.start_at), _as_utc(period.end_at))
            for period in maintenance_periods
        ]
        approved_intervals: list[tuple[datetime, datetime]] = []
        current = start_date
        while current <= end_date:
            opening = datetime.combine(
                current,
                time(opening_hour, opening_minute),
                tzinfo=KARACHI,
            ).astimezone(UTC)
            closing = datetime.combine(
                current,
                time(closing_hour, closing_minute),
                tzinfo=KARACHI,
            ).astimezone(UTC)
            if closing <= opening:
                current += timedelta(days=1)
                continue
            usable = _subtract_intervals(opening, closing, maintenance_intervals)
            available_seconds += _interval_duration_seconds(usable)
            current += timedelta(days=1)

        for booking in bookings:
            if booking.resource_id != resource.id or booking.status != "approved":
                continue
            booked_start = max(_as_utc(booking.start_at), start_dt)
            booked_end = min(_as_utc(booking.end_at), end_dt)
            if booked_end <= booked_start:
                continue
            # Intersect approved booking with resource operating hours and subtract maintenance.
            current = start_date
            while current <= end_date:
                opening = datetime.combine(
                    current,
                    time(opening_hour, opening_minute),
                    tzinfo=KARACHI,
                ).astimezone(UTC)
                closing = datetime.combine(
                    current,
                    time(closing_hour, closing_minute),
                    tzinfo=KARACHI,
                ).astimezone(UTC)
                overlap_start = max(booked_start, opening)
                overlap_end = min(booked_end, closing)
                if overlap_end > overlap_start:
                    approved_intervals.append((overlap_start, overlap_end))
                current += timedelta(days=1)
        approved_usable: list[tuple[datetime, datetime]] = []
        for start, end in _merge_intervals(approved_intervals):
            approved_usable.extend(_subtract_intervals(start, end, maintenance_intervals))
        approved_booked_seconds += _interval_duration_seconds(approved_usable)

    utilization = (
        round((approved_booked_seconds / available_seconds) * 100, 2)
        if available_seconds > 0
        else None
    )

    maintenance_periods = db.scalars(
        select(ResourceMaintenance)
        .join(CampusResource, CampusResource.id == ResourceMaintenance.resource_id)
        .where(
            ResourceMaintenance.start_at < end_dt,
            ResourceMaintenance.end_at > start_dt,
            *([CampusResource.department_id == department_id] if department_id is not None else []),
            *([ResourceMaintenance.resource_id == resource_id] if resource_id is not None else []),
        )
    ).all()
    maintenance_duration_hours = sum(
        (_as_utc(period.end_at) - _as_utc(period.start_at)).total_seconds() / 3600
        for period in maintenance_periods
    )

    return {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "timezone": "UTC storage / Asia/Karachi operating-hour and date interpretation",
        "from": start_date.isoformat(),
        "to": end_date.isoformat(),
        "active_resources": len(resources),
        "resource_count_by_category": active_resource_types,
        "booking_status_counts": status_counts,
        "booking_category_counts": category_counts,
        "booking_demand_by_category": demand_counts,
        "approved_booked_hours": round(approved_booked_seconds / 3600, 2),
        "available_operating_hours_excluding_maintenance": round(available_seconds / 3600, 2),
        "utilization_percent": utilization,
        "maintenance_period_count": len(maintenance_periods),
        "maintenance_duration_hours": round(maintenance_duration_hours, 2),
        "limitations": [
            "Utilization is approved booked hours divided by active-resource operating hours excluding maintenance.",
            "Overlapping approved bookings are merged so they are not counted twice.",
            "Resources with invalid or missing operating-hour boundaries are excluded.",
            "Pending bookings are demand signals, not confirmed reservations.",
        ],
    }


def calculate_audit_analytics(
    db: Session,
    *,
    start_date: date,
    end_date: date,
) -> dict[str, Any]:
    start_dt, end_dt = _utc_boundaries(start_date, end_date)
    events = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.created_at >= start_dt, AuditEvent.created_at < end_dt)
        .order_by(AuditEvent.created_at)
    ).all()
    event_counts: dict[str, int] = {}
    outcome_counts = {"success": 0, "failure": 0, "denied": 0}
    for event in events:
        event_counts[event.event_type] = event_counts.get(event.event_type, 0) + 1
        if event.outcome in outcome_counts:
            outcome_counts[event.outcome] += 1
    return {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "timezone": "UTC storage / Asia/Karachi user date interpretation",
        "from": start_date.isoformat(),
        "to": end_date.isoformat(),
        "total_events": len(events),
        "event_counts": dict(sorted(event_counts.items())),
        "outcome_counts": outcome_counts,
        "limitations": [
            "Sensitive audit metadata is not included.",
            "Event volume reflects append-only audit records and may not represent external activity.",
        ],
    }


def list_application_report(
    db: Session,
    *,
    start_date: date,
    end_date: date,
    department_id: int | None,
    application_type: str | None,
    status: str | None,
    page: int,
    page_size: int,
) -> tuple[list[Application], int, dict[str, Any]]:
    start_dt, end_dt = _utc_boundaries(start_date, end_date)
    filters = _application_filters(
        start_dt,
        end_dt,
        department_id=department_id,
        application_type=application_type,
        status=status,
    )
    total = db.scalar(
        select(func.count()).select_from(Application).where(*filters)
    ) or 0
    items = db.scalars(
        select(Application)
        .options(
            joinedload(Application.department),
            joinedload(Application.status_history),
        )
        .where(*filters)
        .order_by(Application.created_at.desc(), Application.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).unique().all()
    report_meta = {
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "timezone": "UTC storage / Asia/Karachi date interpretation",
        "from": start_date.isoformat(),
        "to": end_date.isoformat(),
        "department_id": department_id,
        "application_type": application_type,
        "status": status,
        "total": int(total),
        "page": page,
        "page_size": page_size,
    }
    return items, int(total), report_meta


def application_report_row(application: Application) -> dict[str, Any]:
    duration = _processing_duration_hours(application)
    return {
        "public_id": application.public_id,
        "application_type": application.application_type,
        "status": application.status,
        "department": application.department.name if application.department else "",
        "submitted_at": _as_utc(application.created_at).isoformat().replace("+00:00", "Z"),
        "updated_at": _as_utc(application.updated_at).isoformat().replace("+00:00", "Z"),
        "processing_hours": (
            f"{duration:.2f}" if duration is not None else ""
        ),
    }


def csv_formula_safe(value: Any) -> str:
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + text
    return text


def generate_application_csv(rows: list[Application]) -> str:
    output = io.StringIO(newline="")
    fieldnames = [
        "public_id",
        "application_type",
        "status",
        "department",
        "submitted_at",
        "updated_at",
        "processing_hours",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for application in rows:
        writer.writerow(
            {
                key: csv_formula_safe(value)
                for key, value in application_report_row(application).items()
            }
        )
    return output.getvalue()


def calculate_application_workload_forecast(
    db: Session,
    *,
    department_id: int | None,
    horizon_days: int = 7,
    lookback_days: int = 28,
) -> dict[str, Any]:
    """Create an explainable rolling-average estimate from database history.

    This is descriptive statistical estimation, not calibrated ML prediction.
    """
    horizon_days = max(1, min(horizon_days, 31))
    lookback_days = max(14, min(lookback_days, 366))
    today = datetime.now(KARACHI).date()
    start_date = today - timedelta(days=lookback_days - 1)
    start_dt, end_dt = _utc_boundaries(start_date, today)
    filters = [
        Application.created_at >= start_dt,
        Application.created_at < end_dt,
    ]
    if department_id is not None:
        filters.append(Application.department_id == department_id)
    created_at_rows = db.scalars(
        select(Application.created_at).where(*filters)
    ).all()
    counts_by_local_day: dict[str, int] = {}
    for created_at in created_at_rows:
        local_day = _as_utc(created_at).astimezone(KARACHI).date().isoformat()
        counts_by_local_day[local_day] = counts_by_local_day.get(local_day, 0) + 1
    observations: list[dict[str, Any]] = []
    for offset in range(lookback_days):
        day = start_date + timedelta(days=offset)
        key = day.isoformat()
        count = counts_by_local_day.get(key, 0)
        observations.append({"date": day.isoformat(), "count": count})
    valid_observation_count = len(observations)
    populated_observation_count = sum(1 for item in observations if item["count"] > 0)
    if populated_observation_count < 14:
        return {
            "estimate_available": False,
            "reason": "At least 14 daily observations are required.",
            "data_source": "database_history_mixed_or_unknown",
            "historical_period": {"from": start_date.isoformat(), "to": today.isoformat()},
            "lookback_days": lookback_days,
            "horizon_days": horizon_days,
            "observation_count": valid_observation_count,
            "populated_observation_count": populated_observation_count,
            "method": "7-day rolling average",
            "department_id": department_id,
            "forecasts": [],
            "limitations": [
                "Insufficient valid daily observations.",
                "Database history does not include source provenance.",
                "This is an estimate, not a calibrated forecast.",
            ],
        }
    rolling_window = 7
    recent = [item["count"] for item in observations[-rolling_window:]]
    baseline = sum(recent) / rolling_window
    forecast_rows = []
    for offset in range(1, horizon_days + 1):
        forecast_date = today + timedelta(days=offset)
        estimate = round(baseline, 2)
        forecast_rows.append(
            {
                "date": forecast_date.isoformat(),
                "estimated_application_count": estimate,
                "reliability": "low" if valid_observation_count < 28 else "medium",
            }
        )
    return {
        "estimate_available": True,
        "reason": None,
        "data_source": "database_history_mixed_or_unknown",
        "historical_period": {"from": start_date.isoformat(), "to": today.isoformat()},
        "lookback_days": lookback_days,
        "horizon_days": horizon_days,
        "observation_count": valid_observation_count,
        "populated_observation_count": populated_observation_count,
        "method": "7-day rolling average of daily application submissions",
        "department_id": department_id,
        "forecasts": forecast_rows,
        "recent_observations": observations,
        "limitations": [
            "Database history does not identify which records are synthetic or operational.",
            "Missing historical periods are counted as zero submissions.",
            "No calibrated uncertainty interval or accuracy metric is claimed.",
            "Seasonal, academic-calendar, and one-off event effects are not modeled.",
        ],
    }
