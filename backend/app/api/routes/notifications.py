import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api import dependencies
from app.models.user import User
from app.schemas.notification import (
    MarkAllReadResponse,
    NotificationItemResponse,
    NotificationListResponse,
    UnreadCountResponse,
)
from app.services.notification_service import notification_service

router = APIRouter()


@router.get("/", response_model=NotificationListResponse)
def list_notifications(
    unread_only: bool = Query(False, description="Chỉ lấy các thông báo chưa đọc"),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Lấy danh sách thông báo của người dùng hiện tại kèm số lượng chưa đọc."""
    return notification_service.list_notifications(
        db,
        current_user,
        unread_only=unread_only,
        skip=skip,
        limit=limit,
    )


@router.get("/unread-count", response_model=UnreadCountResponse)
def get_unread_count(
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Đếm số thông báo chưa đọc của người dùng hiện tại."""
    return notification_service.get_unread_count(db, current_user)


@router.patch("/{notification_id}/read", response_model=NotificationItemResponse)
def mark_notification_as_read(
    notification_id: uuid.UUID,
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Đánh dấu 1 thông báo thuộc về người dùng hiện tại là đã đọc."""
    try:
        return notification_service.mark_as_read(db, current_user, notification_id)
    except LookupError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err


@router.post("/read-all", response_model=MarkAllReadResponse)
def mark_all_notifications_as_read(
    current_user: User = Depends(dependencies.get_current_user),
    db: Session = Depends(dependencies.get_db),
):
    """Đánh dấu tất cả thông báo chưa đọc của người dùng hiện tại là đã đọc."""
    return notification_service.mark_all_as_read(db, current_user)
