from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import MatchStatusEnum
from app.schemas.auth import UserContactSummary, UserPublicSummary


class MatchScoreBreakdown(BaseModel):
    total_score: float
    image_score: float
    selected_algorithm: str = "greedy_bipartite"
    algo_scores: dict[str, float] = {}
    best_pair_image_score: float | None = None
    matched_views_count: int = 1
    category_score: float | None = None
    location_score: float | None = None
    distance_meters: float | None = None
    radius_meters: float | None = None
    is_location_matched: bool | None = None
    time_score: float | None = None
    ocr_score: float | None = None
    ocr_identity_status: str = "neutral"
    raw_total_score: float | None = None
    semantic_mismatch: bool = False
    active_weights_sum: float = 1.0
    canonical_lost_group: str | None = None
    canonical_found_group: str | None = None


class MatchedObjectSummary(BaseModel):
    id: str
    label: str
    confidence: float
    crop_image_url: str | None = None


class CandidatePostSummary(BaseModel):
    id: str
    title: str
    description: str | None = None
    post_type: str
    status: str | None = None
    category_id: str | None = None
    category_name: str | None = None
    canonical_group: str | None = None
    author: UserPublicSummary | None = None
    location_name: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    radius_meters: float | None = None
    route_points: list[dict[str, Any]] = []
    event_time: datetime | None = None
    created_at: datetime | None = None
    primary_image_url: str | None = None
    image_urls: list[str] = []


class MatchingSuggestionItem(BaseModel):
    match_id: str
    status: MatchStatusEnum
    is_resolved: bool = False
    lost_confirmed: bool = False
    found_confirmed: bool = False
    confirmed_at: datetime | None = None
    verification_note: str | None = None
    contact_unlocked: bool = False
    counterpart_contact: UserContactSummary | None = None
    created_at: datetime | None = None
    scores: MatchScoreBreakdown
    source_object: MatchedObjectSummary | None = None
    candidate_object: MatchedObjectSummary | None = None
    candidate_post: CandidatePostSummary


class PostMatchesResponse(BaseModel):
    post_id: str
    post_type: str
    total: int
    items: list[MatchingSuggestionItem]


class MatchStatusUpdateRequest(BaseModel):
    status: MatchStatusEnum
    verification_note: str | None = Field(None, max_length=1000)


class MatchConfirmRequest(BaseModel):
    verification_note: str | None = Field(None, max_length=1000)


class MatchConfirmResponse(BaseModel):
    match_id: str
    status: MatchStatusEnum
    lost_confirmed: bool
    found_confirmed: bool
    confirmed_at: datetime | None = None
    verification_note: str | None = None
    contact_unlocked: bool
    counterpart_contact: UserContactSummary | None = None


class MatchResolveResponse(BaseModel):
    match_id: str
    resolved: bool = True
    lost_post_id: str
    found_post_id: str
    closed_pending_matches: int = 0


class MyMatchItem(BaseModel):
    match_id: str
    status: MatchStatusEnum
    is_resolved: bool = False
    my_post_id: str
    my_post_title: str
    my_post_type: str
    my_post_status: str | None = None
    my_confirmed: bool
    counterpart_confirmed: bool
    lost_confirmed: bool
    found_confirmed: bool
    confirmed_at: datetime | None = None
    verification_note: str | None = None
    contact_unlocked: bool
    counterpart_contact: UserContactSummary | None = None
    total_score: float
    image_score: float
    category_score: float | None = None
    created_at: datetime | None = None
    counterpart_post: CandidatePostSummary


class MyMatchesResponse(BaseModel):
    user_id: str
    total: int
    items: list[MyMatchItem]


class MatchingStatsResponse(BaseModel):
    total_matches: int
    pending: int
    confirmed: int
    rejected: int


MatchStatsResponse = MatchingStatsResponse
