from datetime import datetime

from pydantic import BaseModel

from app.models.enums import MatchStatusEnum


class MatchScoreBreakdown(BaseModel):
    total_score: float
    image_score: float
    best_pair_image_score: float | None = None
    matched_views_count: int = 1
    category_score: float
    location_score: float | None = None
    time_score: float | None = None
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
    category_id: str | None = None
    category_name: str | None = None
    canonical_group: str | None = None
    location_name: str | None = None
    event_time: datetime | None = None
    created_at: datetime | None = None
    primary_image_url: str | None = None
    image_urls: list[str] = []


class MatchingSuggestionItem(BaseModel):
    match_id: str
    status: MatchStatusEnum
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


class MatchRunResponse(BaseModel):
    post_id: str
    post_type: str
    source_objects_total: int
    source_objects_embedded: int
    matches_created: int
    matches_updated: int


class MatchBackfillResponse(BaseModel):
    posts_processed: int
    matches_created: int
    matches_updated: int


class MatchStatusUpdateRequest(BaseModel):
    status: MatchStatusEnum


class MatchingStatsResponse(BaseModel):
    total_matches: int
    pending: int
    confirmed: int
    rejected: int


MatchStatsResponse = MatchingStatsResponse
