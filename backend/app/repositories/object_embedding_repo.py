import uuid

from sqlalchemy.orm import Session

from app.models.object_embedding import ObjectEmbedding
from app.repositories.base_repo import CRUDBase


class ObjectEmbeddingRepository(CRUDBase[ObjectEmbedding]):
    def get_by_object_id(self, db: Session, object_id: uuid.UUID) -> ObjectEmbedding | None:
        return (
            db.query(ObjectEmbedding)
            .filter(ObjectEmbedding.object_id == object_id)
            .first()
        )

    def upsert_embedding(
        self,
        db: Session,
        *,
        object_id: uuid.UUID,
        embedding: list[float],
        model_name: str,
    ) -> ObjectEmbedding:
        """Tạo mới hoặc cập nhật embedding của một detected_object (mỗi object chỉ giữ 1 bản ghi)."""
        record = self.get_by_object_id(db, object_id)
        if record:
            record.image_embedding = embedding
            record.model_name = model_name
        else:
            record = ObjectEmbedding(
                object_id=object_id,
                image_embedding=embedding,
                model_name=model_name,
            )
            db.add(record)
        db.flush()
        return record

    def delete_by_object_id(self, db: Session, object_id: uuid.UUID) -> int:
        deleted_count = (
            db.query(ObjectEmbedding)
            .filter(ObjectEmbedding.object_id == object_id)
            .delete(synchronize_session=False)
        )
        db.flush()
        return deleted_count


object_embedding_repo = ObjectEmbeddingRepository(ObjectEmbedding)
