from sqlalchemy import Column, DateTime, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func, text

from app.models.base import Base


class GroundTruth(Base):
    __tablename__ = "ground_truths"

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    lost_post_id = Column(
        UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    found_post_id = Column(
        UUID(as_uuid=True), ForeignKey("posts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    lost_post = relationship("Post", foreign_keys=[lost_post_id], backref="ground_truths_lost")
    found_post = relationship("Post", foreign_keys=[found_post_id], backref="ground_truths_found")

    __table_args__ = (
        UniqueConstraint("lost_post_id", "found_post_id", name="uq_ground_truth_lost_found"),
    )
