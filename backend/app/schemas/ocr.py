from datetime import datetime
from typing import Any

from pydantic import UUID4, BaseModel, ConfigDict


class CardOCRExtractResponse(BaseModel):
    card_type: str
    holder_name: str | None = None
    holder_name_norm: str | None = None
    card_number_masked: str | None = None
    card_number_last4: str | None = None
    issuer_org: str | None = None
    issuer_org_norm: str | None = None
    birth_or_expiry: str | None = None
    raw_ocr_text: str = ""
    ocr_confidence: float = 0.0
    auto_description: str = ""
    extracted_metadata: dict[str, Any] | None = None


class CardOCRRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID4
    object_id: UUID4
    post_id: UUID4
    card_type: str
    holder_name: str | None = None
    holder_name_norm: str | None = None
    card_number_masked: str | None = None
    card_number_last4: str | None = None
    issuer_org: str | None = None
    issuer_org_norm: str | None = None
    birth_or_expiry: str | None = None
    raw_ocr_text: str | None = None
    ocr_confidence: float = 0.0
    extracted_metadata: dict[str, Any] | None = None
    created_at: datetime | None = None


class PostCardOCRListResponse(BaseModel):
    post_id: UUID4
    total: int
    items: list[CardOCRRecordResponse]


class OCRBackfillResponse(BaseModel):
    total: int
    processed: int
    skipped: int
    empty_skipped: int
    non_card_skipped: int
    failed: int
    limit: int
    errors: list[dict[str, str]]


class OCRBlurBackfillResponse(BaseModel):
    total: int
    blurred: int
    skipped: int
    no_sensitive_regions: int
    failed: int
    limit: int
    errors: list[dict[str, str]]
