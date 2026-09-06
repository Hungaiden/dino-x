from pydantic import BaseModel, UUID4
from typing import Optional
from datetime import datetime
from app.models.enums import PostTypeEnum, PostStatusEnum

class PostResponse(BaseModel):
    id: UUID4
    title: str
    description: Optional[str] = None
    post_type: PostTypeEnum
    category_id: Optional[UUID4] = None
    location_name: Optional[str] = None
    event_time: Optional[datetime] = None
    status: PostStatusEnum
    created_at: datetime

    class Config:
        from_attributes = True
