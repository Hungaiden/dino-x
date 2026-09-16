from datetime import datetime

from pydantic import UUID4, BaseModel

from app.models.enums import PostStatusEnum, PostTypeEnum


class PostResponse(BaseModel):
    id: UUID4
    title: str
    description: str | None = None
    post_type: PostTypeEnum
    category_id: UUID4 | None = None
    location_name: str | None = None
    event_time: datetime | None = None
    status: PostStatusEnum
    created_at: datetime

    class Config:
        from_attributes = True
