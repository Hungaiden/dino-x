from datetime import datetime
from typing import Any

from pydantic import UUID4, BaseModel, ConfigDict

from app.models.enums import PostStatusEnum, PostTypeEnum


class PostResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID4
    title: str
    description: str | None = None
    post_type: PostTypeEnum
    category_id: UUID4 | None = None
    location_name: str | None = None
    event_time: datetime | None = None
    status: PostStatusEnum
    created_at: datetime
    pipeline_results: list[dict[str, Any]] | None = None
