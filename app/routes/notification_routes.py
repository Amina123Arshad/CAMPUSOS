from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.auth import AuthContext, get_auth_context, require_csrf
from app.database import get_db
from app.services.notification_service import (
    get_unread_notification_count,
    list_user_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)
from app.services.serializers import notification_data, paginated_notifications

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
def get_notifications(
    unread_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    items, total, unread_count = list_user_notifications(
        db,
        user_id=auth.user.id,
        unread_only=unread_only,
        page=page,
        page_size=page_size,
    )
    return paginated_notifications(items, total, unread_count, page, page_size)


@router.get("/unread-count")
def get_unread_count(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    return {"unread_count": get_unread_notification_count(db, user_id=auth.user.id)}


@router.post("/{notification_id}/read")
def read_notification(
    notification_id: int = Path(..., gt=0),
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    notification, unread_count = mark_notification_read(
        db, user_id=auth.user.id, notification_id=notification_id
    )
    return {
        "notification": notification_data(notification),
        "unread_count": unread_count,
    }


@router.post("/read-all")
def read_all_notifications(
    auth: AuthContext = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    marked_read = mark_all_notifications_read(db, user_id=auth.user.id)
    return {"marked_read": marked_read, "unread_count": 0}
