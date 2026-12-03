import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.ai.crop.cropper import crop_image_bbox
from app.ai.ocr.card_parser import ParsedCardInfo, is_card_candidate
from app.ai.ocr.ocr_engine import card_ocr_engine
from app.core.config import settings
from app.infrastructure.storage.minio import minio_storage
from app.models.card_ocr_result import CardOCRResult
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.post import Post
from app.models.post_image import PostImage
from app.repositories.card_ocr_repo import card_ocr_repo

logger = logging.getLogger(__name__)


class OCRService:
    """
    Bước 3B của pipeline: Ảnh crop của thẻ (CCCD, Thẻ sinh viên, Thẻ ngân hàng, GPLX)
    -> RapidOCR (PP-OCRv4 ONNX) + VietOCR (vgg_seq2seq) -> CardParser (bóc tách & che PII)
    -> lưu vào bảng card_ocr_results và cập nhật detected_objects.auto_description.
    """

    def extract_card_from_bytes(
        self,
        image_bytes: bytes,
        *,
        post_title: str | None = None,
        post_description: str | None = None,
    ) -> ParsedCardInfo:
        """Trích xuất nhanh thông tin thẻ từ bytes ảnh (phục vụ API upload test / auto-fill)."""
        return card_ocr_engine.extract_card(
            image_bytes,
            post_title=post_title,
            post_description=post_description,
        )

    def _load_crop_bytes(self, db: Session, obj: DetectedObject) -> bytes:
        if obj.crop_image_url:
            return minio_storage.get_file_bytes(obj.crop_image_url)

        image = db.query(PostImage).filter(PostImage.id == obj.image_id).first()
        if not image or not image.original_url:
            raise ValueError(f"Object {obj.id} has no crop_image_url and no original image.")

        original_bytes = minio_storage.get_file_bytes(image.original_url)
        if obj.bbox and len(obj.bbox) == 4:
            return crop_image_bbox(original_bytes, obj.bbox)
        return original_bytes

    def process_detected_object(
        self,
        db: Session,
        obj: DetectedObject,
        *,
        post: Post | None = None,
        category_name: str | None = None,
        crop_bytes: bytes | None = None,
        force_recompute: bool = False,
    ) -> tuple[CardOCRResult | None, str]:
        """
        Chạy OCR cho 1 detected_object nếu thuộc nhóm thẻ/giấy tờ.
        Trả về (record | None, status) với status thuộc:
        - "processed": Đọc được chữ và đã upsert vào card_ocr_results
        - "skipped": Đã có bản ghi OCR trước đó (và force_recompute=False)
        - "non_card": Không phải nhóm thẻ/giấy tờ -> bỏ qua ngay
        - "empty_text": Ảnh không đọc được chữ (VD: móc thẻ nhựa trơn) -> không ghi rác vào DB
        """
        if not settings.OCR_ENABLED:
            return None, "skipped"

        resolved_post = post
        if resolved_post is None and obj.post_id is not None:
            resolved_post = db.query(Post).filter(Post.id == obj.post_id).first()

        resolved_cat_name = category_name
        post_cat_id = (
            getattr(resolved_post, "category_id", None) if resolved_post is not None else None
        )
        if resolved_cat_name is None and post_cat_id:
            cat = db.query(Category).filter(Category.id == post_cat_id).first()
            resolved_cat_name = cat.name if cat else None

        if not is_card_candidate(
            label=obj.label,
            title=resolved_post.title if resolved_post else None,
            description=resolved_post.description if resolved_post else None,
            category_name=resolved_cat_name,
        ):
            return None, "non_card"

        if not force_recompute:
            existing = card_ocr_repo.get_by_object_id(db, obj.id)
            if existing is not None:
                return existing, "skipped"

        if crop_bytes is None:
            crop_bytes = self._load_crop_bytes(db, obj)

        parsed = card_ocr_engine.extract_card(
            crop_bytes,
            post_title=resolved_post.title if resolved_post else None,
            post_description=resolved_post.description if resolved_post else None,
        )

        has_signal = bool(
            parsed.raw_ocr_text.strip()
            or parsed.holder_name
            or parsed.card_number_masked
            or parsed.issuer_org
        )
        if not has_signal:
            return None, "empty_text"

        record = card_ocr_repo.upsert_ocr_result(
            db,
            object_id=obj.id,
            post_id=obj.post_id,
            card_type=parsed.card_type,
            holder_name=parsed.holder_name,
            holder_name_norm=parsed.holder_name_norm,
            card_number_masked=parsed.card_number_masked,
            card_number_last4=parsed.card_number_last4,
            card_number_hash=parsed.card_number_hash,
            issuer_org=parsed.issuer_org,
            issuer_org_norm=parsed.issuer_org_norm,
            birth_or_expiry=parsed.birth_or_expiry,
            raw_ocr_text=parsed.raw_ocr_text,
            ocr_confidence=parsed.ocr_confidence,
            extracted_metadata=parsed.extracted_metadata,
        )
        if parsed.auto_description:
            obj.auto_description = parsed.auto_description
        return record, "processed"

    def process_objects_safely(
        self,
        db: Session,
        objects: list[DetectedObject],
        *,
        post: Post | None = None,
        category_name: str | None = None,
        original_bytes: bytes | None = None,
        force_recompute: bool = False,
    ) -> dict[str, Any]:
        """
        Chạy OCR an toàn cho danh sách vật thể, commit từng vật thể.
        Mọi ngoại lệ đều được log + rollback và KHÔNG ném ra ngoài để bảo vệ luồng Detection/CLIP.
        """
        summary: dict[str, Any] = {
            "total": len(objects),
            "processed": 0,
            "skipped": 0,
            "empty_skipped": 0,
            "non_card_skipped": 0,
            "failed": 0,
            "errors": [],
        }

        for obj in objects:
            object_id = obj.id
            try:
                crop_bytes = None
                if original_bytes is not None and obj.bbox and len(obj.bbox) == 4:
                    crop_bytes = crop_image_bbox(original_bytes, obj.bbox)

                _, status = self.process_detected_object(
                    db,
                    obj,
                    post=post,
                    category_name=category_name,
                    crop_bytes=crop_bytes,
                    force_recompute=force_recompute,
                )
                if status == "processed":
                    db.commit()
                    summary["processed"] += 1
                elif status == "skipped":
                    summary["skipped"] += 1
                elif status == "empty_text":
                    summary["empty_skipped"] += 1
                else:
                    summary["non_card_skipped"] += 1
            except Exception as err:
                db.rollback()
                summary["failed"] += 1
                summary["errors"].append({"object_id": str(object_id), "error": str(err)})
                logger.warning("Card OCR failed for detected_object %s: %s", object_id, err)

        return summary

    def get_post_ocr_results(self, db: Session, post_id: uuid.UUID) -> dict[str, Any]:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")
        records = card_ocr_repo.get_by_post_id(db, post_id)
        return {
            "post_id": post.id,
            "total": len(records),
            "items": records,
        }

    def backfill_card_ocr(
        self,
        db: Session,
        *,
        limit: int = 50,
        force_recompute: bool = False,
    ) -> dict[str, Any]:
        """Quét và chạy OCR hàng loạt cho các vật thể nhóm thẻ hiện có trong DB."""
        safe_limit = max(1, min(int(limit), 200))

        query = (
            db.query(DetectedObject, Post, Category)
            .join(Post, Post.id == DetectedObject.post_id)
            .outerjoin(Category, Category.id == Post.category_id)
            .filter(DetectedObject.is_primary.is_(True))
        )
        if not force_recompute:
            existing_ids = db.query(CardOCRResult.object_id)
            query = query.filter(~DetectedObject.id.in_(existing_ids))

        rows = query.order_by(Post.created_at.desc()).all()

        card_candidates = [
            (obj, post, cat.name if cat else None)
            for obj, post, cat in rows
            if is_card_candidate(
                label=obj.label,
                title=post.title,
                description=post.description,
                category_name=cat.name if cat else None,
            )
        ][:safe_limit]

        summary: dict[str, Any] = {
            "total": len(card_candidates),
            "processed": 0,
            "skipped": 0,
            "empty_skipped": 0,
            "non_card_skipped": 0,
            "failed": 0,
            "limit": safe_limit,
            "errors": [],
        }

        for obj, post, cat_name in card_candidates:
            res = self.process_objects_safely(
                db,
                [obj],
                post=post,
                category_name=cat_name,
                force_recompute=force_recompute,
            )
            summary["processed"] += res["processed"]
            summary["skipped"] += res["skipped"]
            summary["empty_skipped"] += res["empty_skipped"]
            summary["non_card_skipped"] += res["non_card_skipped"]
            summary["failed"] += res["failed"]
            summary["errors"].extend(res["errors"])

        return summary


ocr_service = OCRService()
