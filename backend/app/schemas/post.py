from datetime import datetime
from typing import Any

from pydantic import UUID4, BaseModel, ConfigDict, Field

from app.models.enums import PostStatusEnum, PostTypeEnum


class RoutePointSchema(BaseModel):
    order: int = Field(1, ge=1, le=5)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    note: str | None = None


class PostLocationUpdateRequest(BaseModel):
    location_name: str | None = None
    address_text: str | None = None
    latitude: float | None = Field(None, ge=-90.0, le=90.0)
    longitude: float | None = Field(None, ge=-180.0, le=180.0)
    radius_meters: float = Field(300.0, ge=10.0, le=10000.0)
    route_points: list[RoutePointSchema] | None = None


class PostResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID4
    title: str
    description: str | None = None
    post_type: PostTypeEnum
    category_id: UUID4 | None = None
    location_name: str | None = None
    address_text: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    radius_meters: float = 300.0
    route_points: list[dict[str, Any]] | None = None
    event_time: datetime | None = None
    status: PostStatusEnum
    created_at: datetime
    pipeline_results: list[dict[str, Any]] | None = None
