import uuid

from sqlalchemy.orm import Session

from app.models.detected_object import DetectedObject
from app.repositories.base_repo import CRUDBase


class DetectedObjectRepository(CRUDBase[DetectedObject]):
    def get_by_image_id(self, db: Session, image_id: uuid.UUID) -> list[DetectedObject]:
        return (
            db.query(DetectedObject)
            .filter(DetectedObject.image_id == image_id)
            .all()
        )

    def get_by_post_id(self, db: Session, post_id: uuid.UUID) -> list[DetectedObject]:
        return (
            db.query(DetectedObject)
            .filter(DetectedObject.post_id == post_id)
            .all()
        )

    def delete_by_image_id(self, db: Session, image_id: uuid.UUID) -> int:
        deleted_count = (
            db.query(DetectedObject)
            .filter(DetectedObject.image_id == image_id)
            .delete(synchronize_session=False)
        )
        db.flush()
        return deleted_count

    def create_detected_object(
        self,
        db: Session,
        *,
        post_id: uuid.UUID,
        image_id: uuid.UUID,
        category_id: uuid.UUID | None,
        label: str,
        confidence: float,
        bbox: list[float],
        crop_image_url: str | None = None,
        is_primary: bool = False,
    ) -> DetectedObject:
        detected_obj = DetectedObject(
            post_id=post_id,
            image_id=image_id,
            category_id=category_id,
            label=label,
            confidence=confidence,
            bbox=bbox,
            crop_image_url=crop_image_url,
            is_primary=is_primary,
            dominant_color=None,
            auto_description=None,
        )
        db.add(detected_obj)
        db.flush()
        return detected_obj


detected_object_repo = DetectedObjectRepository(DetectedObject)
