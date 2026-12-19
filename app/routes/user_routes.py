from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import AuthContext, get_auth_context, require_csrf
from app.database import get_db
from app.schemas import ProfileUpdate
from app.services.auth_service import update_user_profile
from app.services.serializers import public_user

router = APIRouter(tags=["users"])


@router.get("/users/me")
def read_profile(
    auth: AuthContext = Depends(get_auth_context),
):
    return {"user": public_user(auth.user)}


@router.patch("/users/me")
def update_profile(
    payload: ProfileUpdate,
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    user = update_user_profile(
        db,
        auth,
        full_name=payload.full_name,
        contact_number=payload.contact_number,
    )
    return {"user": public_user(user)}
