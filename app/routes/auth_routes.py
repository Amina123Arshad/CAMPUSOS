from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.auth import (
    SESSION_COOKIE,
    AuthContext,
    api_error,
    ensure_origin,
    get_auth_context,
    require_csrf,
)
from app.database import get_db
from app.schemas import LoginRequest, PasswordChange, StudentRegistration
from app.services.auth_service import (
    authenticate_user,
    change_user_password,
    register_student as register_student_account,
    revoke_current_session,
    rotate_session_csrf,
)
from app.services.serializers import public_user

router = APIRouter(prefix="/auth", tags=["authentication"])


def _clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=request.app.state.settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


@router.post("/register", status_code=201)
def register_student(
    payload: StudentRegistration,
    request: Request,
    db: Session = Depends(get_db),
):
    ensure_origin(request, request.app.state.settings)
    client_address = request.client.host if request.client else "unknown"
    if not request.app.state.registration_limiter.allow(client_address):
        raise api_error(
            429,
            "registration_rate_limited",
            "Too many registration requests. Try again later.",
        )
    user = register_student_account(db, payload)
    return {"user": public_user(user)}


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    ensure_origin(request, request.app.state.settings)
    client_address = request.client.host if request.client else "unknown"
    user, raw_token, csrf_token = authenticate_user(
        db,
        request.app.state.login_guard,
        client_address,
        payload.email,
        payload.password,
        request.app.state.settings,
        expected_role=payload.expected_role,
    )
    response.set_cookie(
        key=SESSION_COOKIE,
        value=raw_token,
        max_age=request.app.state.settings.session_ttl_seconds,
        httponly=True,
        secure=request.app.state.settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return {"user": public_user(user), "csrf_token": csrf_token}


@router.get("/session")
def current_session(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    csrf_token = rotate_session_csrf(db, auth)
    return {"user": public_user(auth.user), "csrf_token": csrf_token}


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    revoke_current_session(db, auth)
    _clear_session_cookie(response, request)
    response.status_code = 204
    return response


@router.post("/password", status_code=204)
def change_password(
    payload: PasswordChange,
    request: Request,
    response: Response,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    change_user_password(db, auth, payload.current_password, payload.new_password)
    _clear_session_cookie(response, request)
    response.status_code = 204
    return response
