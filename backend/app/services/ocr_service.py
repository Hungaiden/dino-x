import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.ai.crop.cropper import crop_image_bbox
from app.ai.ocr.card_parser import ParsedCardInfo, is_card_candidate
from app.ai.ocr.ocr_engine import card_ocr_engine
from app.ai.privacy.card_redactor import (
    is_card_post_context,
    ocr_lines_from_metadata,
    redact_card_on_full_image,
)
from app.core.config import settings
from app.infrastructure.storage.s3 import storage_client
from app.models.card_ocr_result import CardOCRResult
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.enums import PostStatusEnum
from app.models.post import Post
from app.models.post_image import PostImage
from app.models.user import User
from app.repositories.card_ocr_repo import card_ocr_repo
from app.repositories.post_repo import can_view_closed_post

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
            return storage_client.get_file_bytes(obj.crop_image_url)

        image = db.query(PostImage).filter(PostImage.id == obj.image_id).first()
        if not image or not image.original_url:
            raise ValueError(f"Object {obj.id} has no crop_image_url and no original image.")

        original_bytes = storage_client.get_file_bytes(image.original_url)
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
        original_bytes: bytes | None = None,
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
            if original_bytes is not None:
                if obj.bbox and len(obj.bbox) == 4:
                    crop_bytes = crop_image_bbox(original_bytes, obj.bbox)
                else:
                    crop_bytes = original_bytes
            else:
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
                resolved_cat = category_name
                if resolved_cat is None and post is not None and getattr(post, "category_id", None):
                    cat_row = db.query(Category).filter(Category.id == post.category_id).first()
                    resolved_cat = cat_row.name if cat_row else None

                if not is_card_candidate(
                    label=obj.label,
                    title=post.title if post else None,
                    description=post.description if post else None,
                    category_name=resolved_cat,
                ):
                    summary["non_card_skipped"] += 1
                    continue

                crop_bytes = None
                if original_bytes is not None:
                    if obj.bbox and len(obj.bbox) == 4:
                        crop_bytes = crop_image_bbox(original_bytes, obj.bbox)
                    else:
                        crop_bytes = original_bytes

                _, status = self.process_detected_object(
                    db,
                    obj,
                    post=post,
                    category_name=resolved_cat,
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

    def get_post_ocr_results(
        self,
        db: Session,
        post_id: uuid.UUID,
        *,
        current_user: User | None = None,
    ) -> dict[str, Any]:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None or (
            post.status == PostStatusEnum.closed and not can_view_closed_post(post, current_user)
        ):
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

    def redact_post_image_cards(
        self,
        db: Session,
        image: PostImage,
        *,
        original_bytes: bytes | None = None,
        force_recompute: bool = False,
    ) -> tuple[str | None, str, int]:
        """
        Tạo ảnh làm mờ thông tin nhạy cảm (số CCCD/16 số thẻ/MSSV, CVV/MM-YY/MRZ, QR/Barcode)
        cho 1 `PostImage` nếu ảnh đó chứa thẻ/giấy tờ. Lưu file `blurred_*.jpg` lên S3 Storage
        và cập nhật `image.blurred_url`.
        """
        if image.blurred_url and not force_recompute:
            return image.blurred_url, "skipped", 0

        if not image.original_url:
            return None, "no_card", 0

        objs = db.query(DetectedObject).filter(DetectedObject.image_id == image.id).all()
        if not objs:
            return None, "no_card", 0

        post = db.query(Post).filter(Post.id == image.post_id).first()
        cat_name: str | None = None
        if post is not None and post.category_id is not None:
            cat = db.query(Category).filter(Category.id == post.category_id).first()
            cat_name = cat.name if cat else None

        obj_ids = [o.id for o in objs]
        ocr_rows = db.query(CardOCRResult).filter(CardOCRResult.object_id.in_(obj_ids)).all()
        ocr_by_obj = {r.object_id: r for r in ocr_rows}

        card_items: list[dict[str, Any]] = []
        for obj in objs:
            ocr_rec = ocr_by_obj.get(obj.id)
            is_card = ocr_rec is not None or is_card_candidate(
                label=obj.label,
                title=post.title if post else None,
                description=post.description if post else None,
                category_name=cat_name,
            )
            if not is_card:
                continue

            ocr_lines = ocr_lines_from_metadata(ocr_rec.extracted_metadata) if ocr_rec else []
            card_items.append(
                {
                    "bbox": obj.bbox,
                    "ocr_lines": ocr_lines,
                    "parsed_card": ocr_rec,
                    "card_type": ocr_rec.card_type if ocr_rec else "other_card",
                }
            )

        if not card_items:
            return None, "no_card", 0

        raw_bytes = (
            original_bytes
            if original_bytes is not None
            else storage_client.get_file_bytes(image.original_url)
        )
        blurred_bytes, redacted_count = redact_card_on_full_image(raw_bytes, card_items)
        if not blurred_bytes or redacted_count <= 0:
            if force_recompute and image.blurred_url:
                image.blurred_url = None
            return None, "no_sensitive_regions", 0

        saved_key = storage_client.upload_bytes(
            blurred_bytes,
            f"blurred_{image.id}.jpg",
            content_type="image/jpeg",
        )
        new_blurred_url = storage_client.get_file_url(saved_key)
        image.blurred_url = new_blurred_url
        if getattr(image, "thumbnail_url", None):
            image.thumbnail_url = None

        return new_blurred_url, "blurred", redacted_count

    def redact_image_safely(
        self,
        db: Session,
        image: PostImage,
        *,
        original_bytes: bytes | None = None,
        force_recompute: bool = False,
    ) -> dict[str, Any]:
        """Chạy làm mờ ảnh thẻ an toàn, không bao giờ ném ngoại lệ ra ngoài làm gãy luồng AI chính."""
        old_blurred_url = image.blurred_url
        old_thumbnail_url = getattr(image, "thumbnail_url", None)
        uploaded_new_url: str | None = None
        try:
            blurred_url, status, redacted_count = self.redact_post_image_cards(
                db,
                image,
                original_bytes=original_bytes,
                force_recompute=force_recompute,
            )
            if status == "blurred" and blurred_url and blurred_url != old_blurred_url:
                uploaded_new_url = blurred_url

            if status == "blurred" or force_recompute:
                db.commit()

            # Chỉ xóa bản ảnh làm mờ / thumbnail cũ SAU KHI db.commit() đã thành công
            if force_recompute and old_blurred_url and old_blurred_url != image.blurred_url:
                try:
                    storage_client.delete_file(old_blurred_url)
                except Exception as del_err:
                    logger.debug(
                        "Failed to delete old blurred image %s: %s", old_blurred_url, del_err
                    )
            if (
                status == "blurred"
                and old_thumbnail_url
                and old_thumbnail_url != image.blurred_url
                and getattr(image, "thumbnail_url", None) is None
            ):
                try:
                    if not storage_client.delete_file(old_thumbnail_url):
                        logger.warning(
                            "Storage delete_file returned False for superseded unredacted thumbnail %s (image %s)",
                            old_thumbnail_url,
                            image.id,
                        )
                except Exception as del_err:
                    logger.warning(
                        "Failed to delete superseded unredacted thumbnail %s (image %s): %s",
                        old_thumbnail_url,
                        image.id,
                        del_err,
                    )

            return {
                "image_id": str(image.id),
                "status": status,
                "blurred_url": blurred_url,
                "redacted_regions": redacted_count,
            }
        except Exception as err:
            db.rollback()
            image.blurred_url = old_blurred_url
            if hasattr(image, "thumbnail_url"):
                image.thumbnail_url = old_thumbnail_url
            if uploaded_new_url:
                try:
                    storage_client.delete_file(uploaded_new_url)
                except Exception:
                    pass
            logger.warning("Card privacy blur failed for PostImage %s: %s", image.id, err)
            return {
                "image_id": str(image.id),
                "status": "failed",
                "blurred_url": image.blurred_url,
                "redacted_regions": 0,
                "error": str(err),
            }

    def backfill_card_blur(
        self,
        db: Session,
        *,
        limit: int = 100,
        force_recompute: bool = False,
    ) -> dict[str, Any]:
        """Tạo hàng loạt ảnh làm mờ (`blurred_url`) cho toàn bộ ảnh thẻ đã có kết quả OCR trong DB."""
        safe_limit = max(1, min(int(limit), 300))

        image_ids_subq = (
            db.query(DetectedObject.image_id)
            .join(CardOCRResult, CardOCRResult.object_id == DetectedObject.id)
            .filter(DetectedObject.image_id.isnot(None))
            .distinct()
        )
        query = db.query(PostImage).filter(PostImage.id.in_(image_ids_subq))
        if not force_recompute:
            query = query.filter(PostImage.blurred_url.is_(None))

        ocr_images = query.order_by(PostImage.created_at.desc()).limit(safe_limit).all()
        seen_ids = {img.id for img in ocr_images}
        images = list(ocr_images)

        # Mở rộng quét cả ảnh thuộc bài thẻ/giấy tờ chưa có bản ghi CardOCRResult
        if len(images) < safe_limit:
            rem_limit = safe_limit - len(images)
            extra_q = (
                db.query(PostImage, Post, Category)
                .join(Post, Post.id == PostImage.post_id)
                .outerjoin(Category, Category.id == Post.category_id)
            )
            if not force_recompute:
                extra_q = extra_q.filter(PostImage.blurred_url.is_(None))
            for img, post_row, cat_row in (
                extra_q.order_by(PostImage.created_at.desc()).limit(rem_limit * 4).all()
            ):
                if img.id in seen_ids:
                    continue
                if is_card_post_context(
                    post_row.title, post_row.description, cat_row.name if cat_row else None
                ):
                    seen_ids.add(img.id)
                    images.append(img)
                    if len(images) >= safe_limit:
                        break

        summary: dict[str, Any] = {
            "total": len(images),
            "blurred": 0,
            "skipped": 0,
            "no_sensitive_regions": 0,
            "failed": 0,
            "limit": safe_limit,
            "errors": [],
        }

        for img in images:
            res = self.redact_image_safely(db, img, force_recompute=force_recompute)
            st = res["status"]
            if st == "blurred":
                summary["blurred"] += 1
            elif st == "skipped":
                summary["skipped"] += 1
            elif st in {"no_sensitive_regions", "no_card"}:
                summary["no_sensitive_regions"] += 1
            else:
                summary["failed"] += 1
                summary["errors"].append(
                    {"image_id": str(img.id), "error": str(res.get("error") or "Unknown error")}
                )

        return summary


ocr_service = OCRService()
