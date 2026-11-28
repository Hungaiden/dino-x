import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.ai.crop.cropper import crop_image_bbox
from app.ai.embedding.clip_embedder import CLIP_MODEL_NAME, clip_embedder
from app.infrastructure.storage.s3 import storage_client
from app.models.detected_object import DetectedObject
from app.models.object_embedding import ObjectEmbedding
from app.models.post_image import PostImage
from app.repositories.object_embedding_repo import object_embedding_repo

logger = logging.getLogger(__name__)


class EmbeddingService:
    """
    Bước 3 của pipeline: ảnh crop của detected_object -> vector 512 chiều (CLIP ViT-B/32)
    -> lưu vào bảng object_embeddings.
    """

    def _load_crop_bytes(self, db: Session, obj: DetectedObject) -> bytes:
        """
        Lấy bytes ảnh crop của object:
        1. Ưu tiên tải ảnh crop đã lưu trên Storage (crop_image_url).
        2. Nếu không có crop_image_url (crop/upload lỗi ở bước 2) -> tải ảnh gốc và crop lại theo bbox.
        """
        if obj.crop_image_url:
            return storage_client.get_file_bytes(obj.crop_image_url)

        image = db.query(PostImage).filter(PostImage.id == obj.image_id).first()
        if not image or not image.original_url:
            raise ValueError(f"Object {obj.id} has no crop_image_url and no original image.")
        if not obj.bbox or len(obj.bbox) != 4:
            raise ValueError(f"Object {obj.id} has no valid bbox to re-crop.")

        original_bytes = storage_client.get_file_bytes(image.original_url)
        return crop_image_bbox(original_bytes, obj.bbox)

    def embed_detected_object(
        self,
        db: Session,
        obj: DetectedObject,
        *,
        crop_bytes: bytes | None = None,
        force_recompute: bool = False,
    ) -> tuple[ObjectEmbedding, bool]:
        """
        Sinh và lưu embedding cho 1 detected_object.
        Trả về (record, created_now). Không commit - người gọi chịu trách nhiệm commit.
        """
        if not force_recompute:
            existing = object_embedding_repo.get_by_object_id(db, obj.id)
            if existing is not None:
                return existing, False

        if crop_bytes is None:
            crop_bytes = self._load_crop_bytes(db, obj)

        vector = clip_embedder.embed_image_bytes(crop_bytes)
        record = object_embedding_repo.upsert_embedding(
            db,
            object_id=obj.id,
            embedding=vector,
            model_name=CLIP_MODEL_NAME,
        )
        return record, True

    def embed_objects_safely(
        self,
        db: Session,
        objects: list[DetectedObject],
        *,
        original_bytes: bytes | None = None,
        force_recompute: bool = False,
    ) -> dict[str, Any]:
        """
        Sinh embedding cho danh sách object, commit từng object.
        Mọi lỗi đều được log + rollback và KHÔNG ném ra ngoài, để không ảnh hưởng tới kết quả detection.

        Nếu truyền original_bytes (ảnh gốc đã có sẵn trong RAM từ bước detection), ảnh crop được tạo lại
        bằng đúng hàm crop_image_bbox với cùng bbox -> giống hệt ảnh crop đã upload, không cần tải lại từ Storage.
        """
        summary: dict[str, Any] = {
            "total": len(objects),
            "embedded": 0,
            "skipped": 0,
            "failed": 0,
            "errors": [],
        }

        for obj in objects:
            object_id = obj.id
            try:
                crop_bytes = None
                if original_bytes is not None:
                    if obj.bbox and len(obj.bbox) == 4:
                        crop_bytes = crop_image_bbox(original_bytes, obj.bbox)
                    else:
                        crop_bytes = original_bytes

                _, created_now = self.embed_detected_object(
                    db, obj, crop_bytes=crop_bytes, force_recompute=force_recompute
                )
                db.commit()
                if created_now:
                    summary["embedded"] += 1
                else:
                    summary["skipped"] += 1
            except Exception as e:
                db.rollback()
                summary["failed"] += 1
                summary["errors"].append({"object_id": str(object_id), "error": str(e)})
                logger.warning("Embedding failed for detected_object %s: %s", object_id, e)

        if summary["total"]:
            logger.info(
                "Embedding summary: total=%d embedded=%d skipped=%d failed=%d",
                summary["total"],
                summary["embedded"],
                summary["skipped"],
                summary["failed"],
            )
        return summary

    def embed_by_object_id(
        self,
        db: Session,
        object_id: uuid.UUID,
        force_recompute: bool = False,
    ) -> dict[str, Any]:
        obj = db.query(DetectedObject).filter(DetectedObject.id == object_id).first()
        if obj is None:
            raise LookupError(f"Detected object {object_id} not found.")

        record, created_now = self.embed_detected_object(db, obj, force_recompute=force_recompute)
        db.commit()
        db.refresh(record)
        return {
            "object_id": str(obj.id),
            "embedding_id": str(record.id),
            "model_name": record.model_name,
            "dim": len(record.image_embedding) if record.image_embedding is not None else 0,
            "status": "created" if created_now else "already_exists",
        }

    def backfill_missing_embeddings(
        self,
        db: Session,
        limit: int = 50,
        force_recompute: bool = False,
    ) -> dict[str, Any]:
        """
        Sinh embedding cho các detected_objects đã có trước đây nhưng chưa có vector.
        Model chạy local (không tốn phí API) nhưng vẫn giới hạn số lượng mỗi lần để request không quá lâu.
        """
        safe_limit = max(1, min(limit, 500))

        query = db.query(DetectedObject)
        if not force_recompute:
            embedded_ids = db.query(ObjectEmbedding.object_id).filter(
                ObjectEmbedding.object_id.isnot(None)
            )
            query = query.filter(~DetectedObject.id.in_(embedded_ids))

        objects = query.order_by(DetectedObject.created_at.desc()).limit(safe_limit).all()
        logger.info(
            "Embedding backfill: %d objects (limit=%d, force=%s)",
            len(objects),
            safe_limit,
            force_recompute,
        )

        summary = self.embed_objects_safely(db, objects, force_recompute=force_recompute)
        summary["limit"] = safe_limit
        return summary

    def get_object_embedding(
        self,
        db: Session,
        object_id: uuid.UUID,
        *,
        include_vector: bool = False,
    ) -> dict[str, Any]:
        record = object_embedding_repo.get_by_object_id(db, object_id)
        if record is None:
            raise LookupError(f"Embedding for object {object_id} not found.")

        vector = (
            [float(x) for x in record.image_embedding] if record.image_embedding is not None else []
        )
        result: dict[str, Any] = {
            "embedding_id": str(record.id),
            "object_id": str(record.object_id),
            "model_name": record.model_name,
            "dim": len(vector),
            "created_at": record.created_at,
            "preview": vector[:8],
        }
        if include_vector:
            result["vector"] = vector
        return result

    def get_stats(self, db: Session) -> dict[str, Any]:
        total_objects = db.query(DetectedObject).count()
        embedded_objects = (
            db.query(ObjectEmbedding.object_id)
            .filter(ObjectEmbedding.object_id.isnot(None))
            .distinct()
            .count()
        )
        return {
            "model_name": CLIP_MODEL_NAME,
            "total_detected_objects": total_objects,
            "embedded_objects": embedded_objects,
            "missing_embeddings": max(0, total_objects - embedded_objects),
        }


embedding_service = EmbeddingService()
