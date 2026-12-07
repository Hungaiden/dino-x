from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import func, text

from app.models.base import Base


class DetectedObject(Base):
    __tablename__ = "detected_objects"

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    post_id = Column(UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    image_id = Column(
        UUID(as_uuid=True), ForeignKey("post_images.id", ondelete="CASCADE"), index=True
    )
    category_id = Column(UUID(as_uuid=True), ForeignKey("categories.id", ondelete="SET NULL"))
    label = Column(String)
    confidence = Column(Float)
    bbox = Column(JSONB)
    crop_image_url = Column(Text)
    dominant_color = Column(String)
    auto_description = Column(Text)
    is_primary = Column(Boolean, server_default="false")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
