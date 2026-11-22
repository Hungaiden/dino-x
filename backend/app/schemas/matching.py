from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.models.enums import MatchStatusEnum


class MatchScoreBreakdown(BaseModel):
    total_score: float
    image_score: float
    selected_algorithm: str = "greedy_bipartite_bonus"
    algo_scores: dict[str, float] = {}
    best_pair_image_score: float | None = None
    matched_views_count: int = 1
    category_score: float | None = None
    location_score: float | None = None
    distance_meters: float | None = None
    radius_meters: float | None = None
    is_location_matched: bool | None = None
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


class MatchingStatsResponse(BaseModel):
    total_matches: int
    pending: int
    confirmed: int
    rejected: int


MatchStatsResponse = MatchingStatsResponse
