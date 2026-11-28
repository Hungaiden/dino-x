from sqlalchemy import Column, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import func, text

from app.models.base import Base


class CardOCRResult(Base):
    __tablename__ = "card_ocr_results"

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    object_id = Column(
        UUID(as_uuid=True),
        ForeignKey("detected_objects.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    post_id = Column(
        UUID(as_uuid=True),
        ForeignKey("posts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    card_type = Column(String(32), index=True, nullable=False, server_default="other_card")
    holder_name = Column(String(128))
    holder_name_norm = Column(String(128), index=True)
    card_number_masked = Column(String(64))
    card_number_last4 = Column(String(16), index=True)
    card_number_hash = Column(String(64), index=True)
    issuer_org = Column(String(128))
    issuer_org_norm = Column(String(128), index=True)
    birth_or_expiry = Column(String(32))
    raw_ocr_text = Column(Text)
    ocr_confidence = Column(Float, server_default="0.0")
    extracted_metadata = Column(JSONB)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
