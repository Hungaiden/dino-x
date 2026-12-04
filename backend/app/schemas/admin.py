from datetime import datetime
from typing import Literal

from pydantic import UUID4, BaseModel, ConfigDict, Field

from app.models.enums import PostStatusEnum
from app.schemas.ocr import CardOCRRecordResponse


class PostReportCreateRequest(BaseModel):
    reason: Literal["pii_exposure", "spam", "false_info", "inappropriate", "other"] = "other"
    details: str | None = Field(None, max_length=1000)


class PostReportCreateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID4
    post_id: UUID4
    reporter_id: UUID4 | None = None
    reason: str
    details: str | None = None
    status: str
    created_at: datetime | None = None


class ReportReviewRequest(BaseModel):
    action: Literal["hide_post", "dismiss"]


class ReportReviewResponse(BaseModel):
    report_id: str
    post_id: str
    status: str
    post_status: PostStatusEnum


class BulkPostStatusRequest(BaseModel):
    post_ids: list[UUID4] = Field(..., min_length=1, max_length=100)
    status: PostStatusEnum


class BulkPostStatusResponse(BaseModel):
    updated_count: int
    status: PostStatusEnum


class AdminUserUpdateRequest(BaseModel):
    role: Literal["user", "admin"] | None = None
    is_active: bool | None = None


class AdminUserItem(BaseModel):
    id: str
    email: str
    full_name: str | None = None
    phone: str | None = None
    role: str
    is_active: bool
    posts_count: int = 0
    resolved_count: int = 0
    created_at: datetime | None = None


class AdminUsersResponse(BaseModel):
    total: int
    active_count: int
    locked_count: int
    skip: int
    limit: int
    items: list[AdminUserItem]


class AdminReportPostSummary(BaseModel):
    id: str
    title: str
    post_type: str
    status: str
    category_name: str | None = None
    location_name: str | None = None
    author_name: str | None = None
    primary_image_url: str | None = None
    image_urls: list[str] = []
    raw_image_urls: list[str] = []
    blurred_image_urls: list[str] = []
    card_ocr_results: list[CardOCRRecordResponse] = []
    created_at: datetime | None = None


class AdminReportItem(BaseModel):
    id: str
    reason: str
    details: str | None = None
    status: str
    reporter_name: str | None = None
    reporter_email: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime | None = None
    post: AdminReportPostSummary | None = None


class AdminReportsResponse(BaseModel):
    total: int
    pending_count: int
    skip: int
    limit: int
    items: list[AdminReportItem]


class AdminDailyActivityPoint(BaseModel):
    date: str
    lost: int = 0
    found: int = 0
    resolved: int = 0


class AdminCategoryDistributionItem(BaseModel):
    category_id: str | None = None
    name: str
    count: int
    percentage: float


class AdminOverviewResponse(BaseModel):
    active_posts: int
    active_lost: int
    active_found: int
    resolved_posts: int
    closed_posts: int
    pending_matches: int
    confirmed_matches: int
    pending_reports: int
    total_users: int
    active_users: int
    total_categories: int
    daily_activity: list[AdminDailyActivityPoint]
    category_distribution: list[AdminCategoryDistributionItem]
    recent_pending_reports: list[AdminReportItem]
