from __future__ import annotations

import secrets
from datetime import timezone
from html import escape
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.auth import AuthContext, api_error
from app.models import Application, Certificate


def build_certificate_record(
    application_id: int, issuer_user_id: int
) -> Certificate:
    """Construct an unsaved demonstration certificate record for an approved request."""
    return Certificate(
        application_id=application_id,
        certificate_number=f"CAMPUSOS-DEMO-{secrets.token_hex(6).upper()}",
        verification_code=secrets.token_urlsafe(32),
        issued_by_user_id=issuer_user_id,
        is_demo=True,
    )


def get_downloadable_certificate(
    db: Session, public_id: str, auth: AuthContext
) -> tuple[Application, Certificate]:
    """Load and authorize an approved demonstration certificate for download."""
    application = db.scalar(
        select(Application)
        .options(
            joinedload(Application.student),
            joinedload(Application.certificate),
        )
        .where(Application.public_id == public_id)
    )
    if application is None:
        raise api_error(404, "application_not_found", "Application not found.")
    if auth.user.role == "student" and application.student_id != auth.user.id:
        raise api_error(404, "application_not_found", "Application not found.")
    if auth.user.role not in {"student", "administrator"}:
        raise api_error(403, "forbidden", "You cannot download this certificate.")
    if (
        application.application_type != "character_certificate"
        or application.status != "approved"
        or application.certificate is None
    ):
        raise api_error(
            404, "certificate_not_found", "An approved certificate is not available."
        )
    return application, application.certificate


def render_certificate_html(
    application: Application, certificate: Certificate
) -> str:
    """Render an HTML-escaped demonstration character certificate document."""
    student_name = escape(application.student.full_name)
    student_number = escape(application.student.student_number or "")
    purpose = escape(application.form_data.get("purpose", ""))
    certificate_number = escape(certificate.certificate_number)
    verification_code = escape(certificate.verification_code)
    issued_at = certificate.issued_at
    if issued_at.tzinfo is None:
        issued_at = issued_at.replace(tzinfo=timezone.utc)
    issued_text = escape(
        issued_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Demonstration Character Certificate</title>
  <style>
    body{{font-family:Arial,sans-serif;color:#14243a;margin:0;padding:2rem;background:#f4f7fa}}
    main{{max-width:760px;margin:2rem auto;padding:3rem;background:#fff;border:4px double #167d87}}
    h1{{text-align:center;color:#14243a}} .notice{{text-align:center;color:#a22;font-weight:bold;font-size:1.15rem}}
    .meta{{border-top:1px solid #ccd5de;margin-top:2rem;padding-top:1rem;font-size:.95rem}}
    @media print{{body{{background:#fff;padding:0}}main{{margin:0 auto;border:4px double #167d87}}}}
  </style>
</head>
<body>
<main>
  <p class="notice">DEMONSTRATION ONLY — NOT AN OFFICIAL UNIVERSITY CERTIFICATE</p>
  <h1>Character Certificate</h1>
  <p>This demonstration document records that <strong>{student_name}</strong>
  (student number <strong>{student_number}</strong>) submitted a character
  certificate request for: <strong>{purpose}</strong>.</p>
  <p>This document is a software demonstration and does not attest to any
  real person's conduct or represent institutional authorization.</p>
  <section class="meta">
    <p>Certificate number: <strong>{certificate_number}</strong></p>
    <p>Issued: {issued_text}</p>
    <p>Verification code: <strong>{verification_code}</strong></p>
    <p>Verify this code using the CAMPUSOS certificate verification page.</p>
  </section>
</main>
</body>
</html>"""


def verify_certificate_by_code(
    db: Session, verification_code: str
) -> dict[str, Any]:
    """Return minimal public verification metadata for a certificate code."""
    if len(verification_code) > 64 or not verification_code:
        return {"valid": False, "is_demo": True}
    certificate = db.scalar(
        select(Certificate)
        .options(joinedload(Certificate.application))
        .where(Certificate.verification_code == verification_code)
    )
    if certificate is None:
        return {"valid": False, "is_demo": True}
    return {
        "valid": True,
        "is_demo": True,
        "certificate_number": certificate.certificate_number,
        "certificate_type": "character_certificate",
        "issued_at": certificate.issued_at.isoformat(),
    }
