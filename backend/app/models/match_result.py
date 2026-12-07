from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Text, UniqueConstraint
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func, text

from app.models.base import Base
from app.models.enums import MatchStatusEnum


class MatchResult(Base):
    __tablename__ = "match_results"
    __table_args__ = (
        UniqueConstraint("lost_post_id", "found_post_id", name="uq_match_results_lost_found_post"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    lost_post_id = Column(
        UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), index=True
    )
    found_post_id = Column(
        UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), index=True
    )
    lost_object_id = Column(
        UUID(as_uuid=True), ForeignKey("detected_objects.id", ondelete="CASCADE")
    )
    found_object_id = Column(
        UUID(as_uuid=True), ForeignKey("detected_objects.id", ondelete="CASCADE")
    )
    total_score = Column(Float)
    image_score = Column(Float)
    category_score = Column(Float)
    status = Column(
        SQLEnum(MatchStatusEnum, name="match_status_enum"),
        server_default="pending",
        index=True,
    )
    lost_confirmed = Column(Boolean, nullable=False, server_default=text("false"), default=False)
    found_confirmed = Column(Boolean, nullable=False, server_default=text("false"), default=False)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    verification_note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
