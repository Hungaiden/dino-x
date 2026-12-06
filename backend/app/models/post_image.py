from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, Text
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func, text

from app.models.base import Base
from app.models.enums import ProcessingStatusEnum


class PostImage(Base):
    __tablename__ = "post_images"

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    post_id = Column(UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), index=True)
    original_url = Column(Text, nullable=False)
    blurred_url = Column(Text)
    thumbnail_url = Column(Text)
    display_order = Column(Integer, server_default="0")
    is_primary = Column(Boolean, server_default="false")
    processing_status = Column(
        SQLEnum(ProcessingStatusEnum, name="processing_status_enum"),
        server_default="pending",
        index=True,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now())
