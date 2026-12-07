from datetime import datetime
from typing import Any

from pydantic import UUID4, BaseModel, ConfigDict, Field, field_validator

from app.ai.ocr.card_parser import sanitize_auto_description
from app.models.enums import PostStatusEnum, PostTypeEnum, ProcessingStatusEnum
from app.schemas.auth import UserPublicSummary
from app.schemas.ocr import CardOCRRecordResponse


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


class PostUpdateRequest(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=255)
    description: str | None = None
    category_id: UUID4 | None = None
    location_name: str | None = None
    address_text: str | None = None
    event_time: datetime | None = None

    @field_validator("title", mode="before")
    @classmethod
    def _strip_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            return value.strip()
        return value


class PostStatusUpdateRequest(BaseModel):
    status: PostStatusEnum


class PostCategorySummary(BaseModel):
    id: str
    name: str
    name_vi: str | None = None
    icon: str | None = None


class PostImageSummary(BaseModel):
    id: str
    original_url: str
    thumbnail_url: str | None = None
    is_blurred: bool = False
    display_order: int = 0
    is_primary: bool = False
    processing_status: ProcessingStatusEnum = ProcessingStatusEnum.pending


class PostDetectedObjectSummary(BaseModel):
    id: str
    image_id: str | None = None
    label: str | None = None
    confidence: float | None = None
    bbox: list[float] | None = None
    crop_image_url: str | None = None
    auto_description: str | None = None
    is_primary: bool = False
    has_embedding: bool = False
    created_at: datetime | None = None

    @field_validator("auto_description", mode="after")
    @classmethod
    def _sanitize_auto_description(cls, value: str | None) -> str | None:
        return sanitize_auto_description(value)


class PostListItemResponse(BaseModel):
    id: str
    user_id: str | None = None
    title: str
    description: str | None = None
    post_type: PostTypeEnum
    status: PostStatusEnum
    category: PostCategorySummary | None = None
    author: UserPublicSummary | None = None
    location_name: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    radius_meters: float = 300.0
    route_points: list[dict[str, Any]] = []
    primary_image_url: str | None = None
    image_urls: list[str] = []
    image_count: int = 0
    ai_processing_status: str = "completed"
    detected_objects_count: int = 0
    has_card_ocr: bool = False
    ai_match_count: int = 0
    claim_request_count: int = 0
    has_confirmed_handover: bool = False
    event_time: datetime | None = None
    created_at: datetime | None = None


class PostListResponse(BaseModel):
    total: int
    skip: int
    limit: int
    items: list[PostListItemResponse]


class PostDetailResponse(BaseModel):
    id: str
    user_id: str | None = None
    title: str
    description: str | None = None
    post_type: PostTypeEnum
    status: PostStatusEnum
    ai_processing_status: str = "completed"
    category: PostCategorySummary | None = None
    author: UserPublicSummary | None = None
    location_name: str | None = None
    address_text: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    radius_meters: float = 300.0
    route_points: list[dict[str, Any]] = []
    event_time: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    images: list[PostImageSummary] = []
    detected_objects: list[PostDetectedObjectSummary] = []
    has_card_ocr: bool = False
    card_ocr_results: list[CardOCRRecordResponse] = []


class PostDeleteResponse(BaseModel):
    deleted: bool = True
    post_id: str


class PostResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID4
    user_id: UUID4 | None = None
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
    ai_job_id: str | None = None
    ai_queue_backend: str | None = None
