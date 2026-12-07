import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import NotificationTypeEnum


class NotificationItemResponse(BaseModel):
    id: uuid.UUID
    type: NotificationTypeEnum | str
    title: str
    message: str
    post_id: uuid.UUID | None = None
    match_id: uuid.UUID | None = None
    link: str | None = None
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NotificationListResponse(BaseModel):
    total: int
    unread_count: int
    skip: int
    limit: int
    items: list[NotificationItemResponse]


class UnreadCountResponse(BaseModel):
    unread_count: int


class MarkAllReadResponse(BaseModel):
    updated_count: int
    unread_count: int
