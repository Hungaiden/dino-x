from geoalchemy2 import Geometry
from sqlalchemy import Column, DateTime, Float, ForeignKey, Index, String, Text
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import func, text

from app.models.base import Base
from app.models.enums import PostStatusEnum, PostTypeEnum


class Post(Base):
    __tablename__ = "posts"
    __table_args__ = (
        Index("ix_posts_lat_lng", "latitude", "longitude"),
        Index("ix_posts_status_type_created_at", "status", "post_type", "created_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category_id = Column(
        UUID(as_uuid=True), ForeignKey("categories.id", ondelete="SET NULL"), index=True
    )
    post_type = Column(SQLEnum(PostTypeEnum, name="post_type_enum"), nullable=False, index=True)
    title = Column(String, nullable=False)
    description = Column(Text)
    location_name = Column(String)
    location_coords = Column(Geometry("POINT"))
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    radius_meters = Column(Float, nullable=False, server_default=text("300.0"), default=300.0)
    route_points = Column(JSONB, nullable=True)
    event_time = Column(DateTime(timezone=True))
    status = Column(
        SQLEnum(PostStatusEnum, name="post_status_enum"), server_default="active", index=True
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
