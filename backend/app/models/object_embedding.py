from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func, text

from app.models.base import Base


class ObjectEmbedding(Base):
    __tablename__ = "object_embeddings"
    __table_args__ = (UniqueConstraint("object_id", name="uq_object_embeddings_object_id"),)

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    object_id = Column(
        UUID(as_uuid=True), ForeignKey("detected_objects.id", ondelete="CASCADE"), index=True
    )
    image_embedding = Column(Vector(512))
    model_name = Column(String)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
