from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(Path(__file__).parent.parent / "templates"))


@router.get("/")
def dashboard_page(request: Request):
    return templates.TemplateResponse(
        request=request, name="dashboard.html", context={"page": "dashboard"}
    )


@router.get("/login")
def login_page(request: Request):
    return templates.TemplateResponse(
        request=request, name="login.html", context={"page": "login"}
    )


@router.get("/register")
def register_page(request: Request):
    return templates.TemplateResponse(
        request=request, name="register.html", context={"page": "register"}
    )


@router.get("/profile")
def profile_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="profile.html",
        context={"page": "profile"},
    )


@router.get("/applications/new")
def new_application_page(request: Request):
    return templates.TemplateResponse(
        request=request, name="application_form.html", context={"page": "new-application"}
    )


@router.get("/applications/{public_id}")
def application_detail_page(request: Request, public_id: str):
    return templates.TemplateResponse(
        request=request,
        name="application_detail.html",
        context={"page": "application-detail", "public_id": public_id},
    )


@router.get("/verify")
def verify_page(request: Request):
    return templates.TemplateResponse(
        request=request, name="verify.html", context={"page": "verify"}
    )


@router.get("/audit")
def audit_page(request: Request):
    return templates.TemplateResponse(
        request=request, name="audit.html", context={"page": "audit"}
    )


@router.get("/departments/{department_id}")
def department_detail_page(request: Request, department_id: int):
    return templates.TemplateResponse(
        request=request,
        name="department_detail.html",
        context={"page": "department-detail", "department_id": department_id},
    )


@router.get("/staff-directory")
def staff_directory_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="staff_directory.html",
        context={"page": "staff-directory"},
    )


@router.get("/resources")
def resources_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="resources.html",
        context={"page": "resources"},
    )


@router.get("/resources/{resource_id}")
def resource_detail_page(request: Request, resource_id: int):
    return templates.TemplateResponse(
        request=request,
        name="resource_detail.html",
        context={"page": "resource-detail", "resource_id": resource_id},
    )


@router.get("/reviewer/resource-bookings")
def reviewer_resource_bookings_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="reviewer_resource_bookings.html",
        context={"page": "reviewer-bookings"},
    )


@router.get("/resources/bookings/{public_id}")
def booking_detail_page(request: Request, public_id: str):
    return templates.TemplateResponse(
        request=request,
        name="booking_detail.html",
        context={"page": "booking-detail", "public_id": public_id},
    )


@router.get("/attendance")
def attendance_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="attendance.html",
        context={"page": "attendance"},
    )
