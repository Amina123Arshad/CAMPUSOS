from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Path, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.auth import AuthContext, api_error, get_auth_context
from app.database import get_db
from app.services.certificate_service import (
    get_downloadable_certificate,
    render_certificate_html,
    verify_certificate_by_code,
)

router = APIRouter(tags=["certificates"])


@router.get("/certificates/{public_id}/download")
def download_certificate(
    public_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    application, certificate = get_downloadable_certificate(db, public_id, auth)
    html = render_certificate_html(application, certificate)
    response = HTMLResponse(content=html)
    safe_number = re.sub(r"[^A-Za-z0-9_-]", "_", certificate.certificate_number)[:48]
    response.headers["Content-Disposition"] = (
        f'attachment; filename="{safe_number}.html"'
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@router.get("/public/certificates/verify/{verification_code}")
def verify_certificate(
    request: Request,
    verification_code: str = Path(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    db: Session = Depends(get_db),
):
    client_address = request.client.host if request.client else "unknown"
    limiter = request.app.state.certificate_verification_limiter
    if not limiter.allow(client_address):
        raise api_error(
            429,
            "certificate_verification_rate_limited",
            "Too many verification requests. Try again later.",
        )
    return verify_certificate_by_code(db, verification_code)
