from datetime import datetime
from typing import Any, Literal

from pydantic import UUID4, BaseModel, ConfigDict, Field, model_validator

from app.ai.ocr.card_parser import (
    sanitize_auto_description,
    sanitize_extracted_metadata,
    sanitize_raw_ocr_text,
)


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
    is_quality_valid: bool = True
    quality_reason_code: str | None = None
    quality_message: str | None = None

    @model_validator(mode="after")
    def _sanitize_public_pii(self) -> "CardOCRExtractResponse":
        if self.card_type == "bank_card":
            self.birth_or_expiry = None
        if self.raw_ocr_text:
            self.raw_ocr_text = sanitize_raw_ocr_text(self.raw_ocr_text, self.card_type)
        if self.auto_description:
            self.auto_description = (
                sanitize_auto_description(self.auto_description, self.card_type) or ""
            )
        if self.extracted_metadata is not None:
            self.extracted_metadata = sanitize_extracted_metadata(
                self.extracted_metadata, self.card_type
            )
        return self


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

    @model_validator(mode="after")
    def _sanitize_public_pii(self) -> "CardOCRRecordResponse":
        if self.card_type == "bank_card":
            self.birth_or_expiry = None
        if self.raw_ocr_text:
            self.raw_ocr_text = sanitize_raw_ocr_text(self.raw_ocr_text, self.card_type)
        if self.extracted_metadata is not None:
            self.extracted_metadata = sanitize_extracted_metadata(
                self.extracted_metadata, self.card_type
            )
        return self


class PostCardOCRListResponse(BaseModel):
    post_id: UUID4
    total: int
    items: list[CardOCRRecordResponse]


CardTypeLiteral = Literal["cccd", "student_card", "bank_card", "driver_license", "other_card"]


class CardOCRUpdateRequest(BaseModel):
    card_type: CardTypeLiteral | None = Field(
        default=None,
        description="Loại thẻ/giấy tờ: cccd, student_card, bank_card, driver_license, other_card",
    )
    holder_name: str | None = Field(
        default=None,
        max_length=160,
        description="Họ tên chủ thẻ (truyền chuỗi rỗng để xóa)",
    )
    issuer_org: str | None = Field(
        default=None,
        max_length=255,
        description="Đơn vị cấp / tên trường / ngân hàng (truyền chuỗi rỗng để xóa)",
    )
    birth_or_expiry: str | None = Field(
        default=None,
        max_length=64,
        description="Ngày sinh / niên khóa (tự động ẩn về None với thẻ ngân hàng)",
    )
    card_number: str | None = Field(
        default=None,
        max_length=64,
        description="Số thẻ / MSSV mới (để trống hoặc bỏ qua để giữ nguyên số & mã băm cũ)",
    )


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
