import base64
import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.ai.crop.cropper import crop_image_bbox
from app.ai.detection.dino_client import dino_client
from app.ai.detection.prompt_builder import build_detection_prompt
from app.ai.ocr.card_parser import (
    ParsedCardInfo,
    build_auto_description,
    hash_card_number,
    is_card_candidate,
    mask_card_number,
    normalize_vn_text,
)
from app.ai.ocr.ocr_engine import card_ocr_engine
from app.ai.privacy.card_redactor import (
    classify_sensitive_ocr_boxes,
    is_card_post_context,
    ocr_lines_from_metadata,
    redact_card_on_full_image,
)
from app.core.config import settings
from app.infrastructure.storage.s3 import storage_client
from app.models.card_ocr_result import CardOCRResult
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.enums import PostStatusEnum, PostTypeEnum
from app.models.post import Post
from app.models.post_image import PostImage
from app.models.user import User
from app.repositories.card_ocr_repo import card_ocr_repo
from app.repositories.post_repo import can_view_closed_post, can_view_post_ocr

logger = logging.getLogger(__name__)

SPECIFIC_CARD_TYPES = {"cccd", "student_card", "bank_card", "driver_license"}
_CARD_RETAKE_TIP = (
    "Vui lòng chụp lại ảnh thẻ thẳng góc, đủ sáng, đưa máy lại gần để rõ số thẻ/MSSV "
    "và tránh chói bóng vỏ nhựa."
)


class CardImageValidationError(ValueError):
    """Lỗi khi ảnh giấy tờ/thẻ tải lên không đạt chuẩn OCR để định danh và tự động che mờ."""

    def __init__(
        self,
        message: str,
        *,
        reason_code: str = "ocr_unreadable",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.details = details or {}


class CardValidationServiceUnavailableError(RuntimeError):
    """Lỗi khi dịch vụ OCR tạm thời không phản hồi trong lúc xác thực ảnh thẻ trước khi đăng."""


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

    def should_validate_card_upload(
        self,
        post_type: PostTypeEnum | str,
        *,
        category_name: str | None = None,
        category_name_vi: str | None = None,
        title: str | None = None,
        description: str | None = None,
    ) -> bool:
        """Xác định bài đăng có thuộc diện kiểm tra chất lượng OCR thẻ trước khi lưu hay không."""
        if not settings.OCR_ENABLED or not settings.CARD_UPLOAD_VALIDATION_ENABLED:
            return False

        scope = (settings.CARD_UPLOAD_VALIDATION_SCOPE or "found").strip().lower()
        if scope in {"off", "none", "false", "0"}:
            return False

        post_type_str = str(getattr(post_type, "value", post_type)).strip().lower()
        if scope == "found" and post_type_str != PostTypeEnum.found.value:
            return False
        if scope not in {"found", "all"}:
            return False

        return is_card_post_context(
            category_name=category_name,
            category_name_vi=category_name_vi,
            title=title,
            description=description,
        )

    def evaluate_card_ocr_quality(
        self,
        parsed: ParsedCardInfo | None,
        *,
        min_confidence: float | None = None,
    ) -> dict[str, Any]:
        """
        Đánh giá chất lượng OCR ảnh thẻ theo Mục 4:
        1. Phải có tín hiệu OCR (không trống).
        2. `ocr_confidence >= min_confidence` (mặc định 0.70).
        3. Đọc được trường định danh tối thiểu theo `card_type`:
           - cccd / student_card / bank_card / driver_license: bắt buộc có `card_number_hash`,
             và nếu có danh sách bbox OCR thì phải định vị được ít nhất 1 vùng nhạy cảm để che mờ.
           - other_card: có ít nhất 1 trong 2 (`card_number_hash` hoặc `holder_name_norm`).
        """
        threshold = (
            float(min_confidence)
            if min_confidence is not None
            else float(settings.CARD_UPLOAD_MIN_OCR_CONFIDENCE)
        )
        min_pct = int(round(threshold * 100))

        if parsed is None:
            return {
                "is_valid": False,
                "reason_code": "ocr_unreadable",
                "message": (
                    "Không thể nhận diện chữ trên ảnh thẻ để tự động che thông tin nhạy cảm. "
                    f"{_CARD_RETAKE_TIP}"
                ),
                "ocr_confidence": 0.0,
                "card_type": "other_card",
                "has_card_number": False,
                "has_holder_name": False,
            }

        card_type = (parsed.card_type or "other_card").strip().lower()
        conf = float(parsed.ocr_confidence or 0.0)
        conf_pct = int(round(conf * 100))
        has_number = bool(parsed.card_number_hash)
        has_name = bool(parsed.holder_name_norm)
        has_signal = bool(
            (parsed.raw_ocr_text or "").strip()
            or parsed.holder_name
            or parsed.card_number_masked
            or parsed.card_number_hash
            or parsed.issuer_org
        )

        if not has_signal:
            return {
                "is_valid": False,
                "reason_code": "ocr_unreadable",
                "message": (
                    f"Ảnh thẻ quá mờ hoặc không đọc được thông tin chữ trên thẻ. {_CARD_RETAKE_TIP}"
                ),
                "ocr_confidence": round(conf, 4),
                "card_type": card_type,
                "has_card_number": has_number,
                "has_holder_name": has_name,
            }

        if conf < threshold:
            return {
                "is_valid": False,
                "reason_code": "low_ocr_confidence",
                "message": (
                    f"Ảnh thẻ chưa đủ rõ nét (độ tin cậy OCR {conf_pct}%, yêu cầu tối thiểu {min_pct}%). "
                    f"{_CARD_RETAKE_TIP}"
                ),
                "ocr_confidence": round(conf, 4),
                "card_type": card_type,
                "has_card_number": has_number,
                "has_holder_name": has_name,
            }

        if card_type in SPECIFIC_CARD_TYPES:
            if not has_number:
                return {
                    "is_valid": False,
                    "reason_code": "missing_card_number",
                    "message": (
                        "Ảnh thẻ bị mờ nên AI chưa đọc được số thẻ / MSSV để đối chiếu và tự động che mờ bảo mật. "
                        f"{_CARD_RETAKE_TIP}"
                    ),
                    "ocr_confidence": round(conf, 4),
                    "card_type": card_type,
                    "has_card_number": has_number,
                    "has_holder_name": has_name,
                }

            meta = parsed.extracted_metadata if isinstance(parsed.extracted_metadata, dict) else {}
            if "lines" in meta:
                ocr_lines = ocr_lines_from_metadata(meta)
                sensitive_boxes = classify_sensitive_ocr_boxes(ocr_lines, parsed)
                if not sensitive_boxes:
                    return {
                        "is_valid": False,
                        "reason_code": "no_sensitive_region_to_redact",
                        "message": (
                            "AI chưa định vị được vùng số nhạy cảm trên ảnh để tự động che mờ an toàn. "
                            f"{_CARD_RETAKE_TIP}"
                        ),
                        "ocr_confidence": round(conf, 4),
                        "card_type": card_type,
                        "has_card_number": has_number,
                        "has_holder_name": has_name,
                    }
        else:
            if not has_number and not has_name:
                return {
                    "is_valid": False,
                    "reason_code": "missing_card_identity",
                    "message": (
                        f"Ảnh thẻ chưa đọc rõ số thẻ hoặc họ tên chủ thẻ. {_CARD_RETAKE_TIP}"
                    ),
                    "ocr_confidence": round(conf, 4),
                    "card_type": card_type,
                    "has_card_number": has_number,
                    "has_holder_name": has_name,
                }

        return {
            "is_valid": True,
            "reason_code": None,
            "message": None,
            "ocr_confidence": round(conf, 4),
            "card_type": card_type,
            "has_card_number": has_number,
            "has_holder_name": has_name,
        }

    def validate_card_images_before_upload(
        self,
        images_bytes: list[bytes],
        *,
        post_type: PostTypeEnum | str,
        title: str | None = None,
        description: str | None = None,
        category: Category | None = None,
    ) -> dict[str, Any] | None:
        """
        Cổng kiểm tra chất lượng ảnh thẻ trước khi upload Storage & tạo Post (Cách 1).
        - Bỏ qua ngay nếu không phải ngữ cảnh thẻ hoặc ngoài phạm vi cấu hình.
        - Với nhiều ảnh trong cùng bài, chỉ cần ít nhất 1 ảnh đạt chuẩn OCR & che mờ.
        - Nếu tất cả ảnh đều không đạt, ném `CardImageValidationError` (422) hoặc
          `CardValidationServiceUnavailableError` (503) nếu dịch vụ OCR tạm lỗi.
        """
        cat_name = getattr(category, "name", None) if category is not None else None
        cat_name_vi = getattr(category, "name_vi", None) if category is not None else None
        if not self.should_validate_card_upload(
            post_type,
            category_name=cat_name,
            category_name_vi=cat_name_vi,
            title=title,
            description=description,
        ):
            return None

        prompt_text, _ = build_detection_prompt(
            category,
            title=title,
            description=description,
        )

        best_failure: dict[str, Any] | None = None
        had_service_error = False
        had_any_ocr_result = False

        for raw_bytes in images_bytes:
            crops: list[bytes] = []
            try:
                b64_str = base64.b64encode(raw_bytes).decode("ascii")
                detections = dino_client.detect_objects(
                    image_url_or_base64=f"data:image/jpeg;base64,{b64_str}",
                    prompt_text=prompt_text,
                    max_retries=1,
                    local_only=True,
                )
                if detections:
                    card_detections = [
                        d
                        for d in detections
                        if is_card_candidate(
                            label=getattr(d, "category", None) or getattr(d, "label", None),
                            title=title,
                            description=description,
                            category_name=cat_name,
                            category_name_vi=cat_name_vi,
                        )
                    ]
                    chosen = card_detections or detections
                    for det in chosen:
                        if det.bbox and len(det.bbox) == 4:
                            crops.append(crop_image_bbox(raw_bytes, det.bbox))
            except Exception as det_err:
                logger.warning(
                    "Pre-upload detector unavailable while validating card image; using full frame: %s",
                    det_err,
                )

            if not crops:
                crops = [raw_bytes]

            for crop_bytes in crops:
                try:
                    parsed = card_ocr_engine.extract_card(
                        crop_bytes,
                        post_title=title,
                        post_description=description,
                    )
                    had_any_ocr_result = True
                except Exception as ocr_err:
                    had_service_error = True
                    logger.warning(
                        "Pre-upload OCR engine error during card quality validation: %s",
                        ocr_err,
                    )
                    continue

                quality = self.evaluate_card_ocr_quality(parsed)
                if quality["is_valid"]:
                    return quality

                if best_failure is None or float(quality.get("ocr_confidence", 0.0)) >= float(
                    best_failure.get("ocr_confidence", 0.0)
                ):
                    best_failure = quality

        if had_service_error and not had_any_ocr_result:
            raise CardValidationServiceUnavailableError(
                "Dịch vụ kiểm tra OCR ảnh thẻ đang tạm gián đoạn. Vui lòng thử lại sau ít giây."
            )

        failure = best_failure or self.evaluate_card_ocr_quality(None)
        raise CardImageValidationError(
            failure["message"] or f"Ảnh thẻ chưa đạt độ rõ để đọc OCR. {_CARD_RETAKE_TIP}",
            reason_code=str(failure.get("reason_code") or "ocr_unreadable"),
            details=failure,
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
        category_name_vi: str | None = None,
        crop_bytes: bytes | None = None,
        original_bytes: bytes | None = None,
        force_recompute: bool = False,
    ) -> tuple[CardOCRResult | None, str]:
        """
        Chạy OCR cho 1 detected_object nếu thuộc nhóm thẻ/giấy tờ.
        Trả về (record | None, status) với status thuộc:
        - "processed": Đã chạy OCR và upsert vào `card_ocr_results` (gồm cả thẻ rõ lẫn thẻ mờ gắn cờ `needs_manual_update`)
        - "skipped": Đã có bản ghi OCR trước đó (và force_recompute=False)
        - "non_card": Không phải nhóm thẻ/giấy tờ -> bỏ qua ngay
        """
        if not settings.OCR_ENABLED:
            return None, "skipped"

        resolved_post = post
        if resolved_post is None and obj.post_id is not None:
            resolved_post = db.query(Post).filter(Post.id == obj.post_id).first()

        resolved_cat_name = category_name
        resolved_cat_name_vi = category_name_vi
        post_cat_id = (
            getattr(resolved_post, "category_id", None) if resolved_post is not None else None
        )
        if resolved_cat_name is None and resolved_cat_name_vi is None and post_cat_id:
            cat = db.query(Category).filter(Category.id == post_cat_id).first()
            resolved_cat_name = cat.name if cat else None
            resolved_cat_name_vi = cat.name_vi if cat else None

        if not is_card_candidate(
            label=obj.label,
            title=resolved_post.title if resolved_post else None,
            description=resolved_post.description if resolved_post else None,
            category_name=resolved_cat_name,
            category_name_vi=resolved_cat_name_vi,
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
        has_identity = bool(
            parsed.holder_name
            or parsed.card_number_hash
            or parsed.card_number_masked
            or parsed.issuer_org
        )
        is_low_conf = float(parsed.ocr_confidence or 0.0) < float(
            settings.CARD_UPLOAD_MIN_OCR_CONFIDENCE
        )
        is_unusable_junk = not has_signal or (not has_identity and is_low_conf)
        quality = self.evaluate_card_ocr_quality(None if not has_signal else parsed)

        metadata = (
            dict(parsed.extracted_metadata) if isinstance(parsed.extracted_metadata, dict) else {}
        )
        needs_manual = is_unusable_junk or not bool(quality.get("is_valid"))
        metadata["needs_manual_update"] = needs_manual
        metadata["ocr_status"] = "needs_manual_update" if needs_manual else "ok"
        if needs_manual:
            metadata["quality_reason_code"] = quality.get("reason_code") or "ocr_unreadable"
            metadata["quality_message"] = quality.get("message") or (
                f"Ảnh thẻ chưa đạt độ rõ để đọc OCR. {_CARD_RETAKE_TIP}"
            )
        else:
            metadata.pop("quality_reason_code", None)
            metadata.pop("quality_message", None)

        if is_unusable_junk:
            obj.auto_description = None
            record = card_ocr_repo.upsert_ocr_result(
                db,
                object_id=obj.id,
                post_id=obj.post_id,
                card_type=parsed.card_type if has_signal and parsed.card_type else "other_card",
                holder_name=None,
                holder_name_norm=None,
                card_number_masked=None,
                card_number_last4=None,
                card_number_hash=None,
                issuer_org=None,
                issuer_org_norm=None,
                birth_or_expiry=None,
                raw_ocr_text=parsed.raw_ocr_text if has_signal else "",
                ocr_confidence=parsed.ocr_confidence,
                extracted_metadata=metadata,
            )
            return record, "processed"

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
            extracted_metadata=metadata,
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
        category_name_vi: str | None = None,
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
                resolved_cat_vi = category_name_vi
                if (
                    resolved_cat is None
                    and resolved_cat_vi is None
                    and post is not None
                    and getattr(post, "category_id", None)
                ):
                    cat_row = db.query(Category).filter(Category.id == post.category_id).first()
                    resolved_cat = cat_row.name if cat_row else None
                    resolved_cat_vi = cat_row.name_vi if cat_row else None

                if not is_card_candidate(
                    label=obj.label,
                    title=post.title if post else None,
                    description=post.description if post else None,
                    category_name=resolved_cat,
                    category_name_vi=resolved_cat_vi,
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
                    category_name_vi=resolved_cat_vi,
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
        if not can_view_post_ocr(post, current_user):
            raise PermissionError(
                "Chỉ chủ bài đăng hoặc quản trị viên mới có quyền xem thông tin OCR thẻ."
            )
        records = card_ocr_repo.get_by_post_id(db, post_id)
        return {
            "post_id": post.id,
            "total": len(records),
            "items": records,
        }

    def update_card_ocr_record(
        self,
        db: Session,
        post_id: uuid.UUID,
        ocr_id: uuid.UUID,
        payload: Any,
        *,
        current_user: User,
    ) -> CardOCRResult:
        """
        Cho phép chủ bài đăng hoặc Admin chỉnh sửa thủ công thông tin định danh OCR của 1 thẻ:
        - Kiểm soát RBAC (chủ bài hoặc Admin; người dùng thường không sửa được bài đã resolved/closed).
        - Tự chuẩn hóa `holder_name_norm`, `issuer_org_norm`, che mờ & băm SHA-256 lại số thẻ mới
          (giữ nguyên số/mã băm cũ nếu `card_number` để trống).
        - Cập nhật `detected_objects.auto_description` và kích hoạt làm mới gợi ý AI nếu bài đang active.
        """
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")
        if not can_view_post_ocr(post, current_user):
            raise PermissionError(
                "Chỉ chủ bài đăng hoặc quản trị viên mới có quyền chỉnh sửa thông tin OCR thẻ."
            )

        is_admin = str(getattr(current_user, "role", "")).strip().lower() == "admin"
        post_status = getattr(post, "status", None)
        if not is_admin and post_status in {PostStatusEnum.resolved, PostStatusEnum.closed}:
            raise ValueError(
                "Không thể chỉnh sửa thông tin OCR khi bài đăng đã hoàn tất hoặc bị ẩn."
            )

        record = (
            db.query(CardOCRResult)
            .filter(CardOCRResult.id == ocr_id, CardOCRResult.post_id == post_id)
            .first()
        )
        if record is None:
            raise LookupError(f"CardOCRResult {ocr_id} not found for post {post_id}.")

        fields_set = set(getattr(payload, "model_fields_set", set()) or set())

        if "card_type" in fields_set and payload.card_type is not None:
            record.card_type = str(payload.card_type).strip().lower()

        if "holder_name" in fields_set:
            cleaned_name = " ".join((payload.holder_name or "").split()).strip()
            record.holder_name = cleaned_name or None
            record.holder_name_norm = normalize_vn_text(cleaned_name) or None

        if "issuer_org" in fields_set:
            cleaned_org = " ".join((payload.issuer_org or "").split()).strip()
            record.issuer_org = cleaned_org or None
            record.issuer_org_norm = normalize_vn_text(cleaned_org) or None

        if record.card_type == "bank_card":
            record.birth_or_expiry = None
        elif "birth_or_expiry" in fields_set:
            cleaned_dob = " ".join((payload.birth_or_expiry or "").split()).strip()
            record.birth_or_expiry = cleaned_dob or None

        if "card_number" in fields_set and payload.card_number is not None:
            raw_number = payload.card_number.strip()
            if raw_number:
                alnum_only = "".join(ch for ch in raw_number if ch.isalnum()).upper()
                if len(alnum_only) < 4:
                    raise ValueError("Mã / số thẻ phải có ít nhất 4 ký tự chữ hoặc số.")
                record.card_number_masked = mask_card_number(raw_number, record.card_type)
                record.card_number_last4 = alnum_only[-4:]
                record.card_number_hash = hash_card_number(raw_number, record.card_type)

        existing_meta = (
            dict(record.extracted_metadata) if isinstance(record.extracted_metadata, dict) else {}
        )
        was_pending_manual = bool(existing_meta.get("needs_manual_update"))
        has_minimum_identity = bool(
            record.holder_name or record.card_number_hash or record.card_number_masked
        )
        if was_pending_manual and not has_minimum_identity:
            raise ValueError(
                "Vui lòng nhập ít nhất Họ tên chủ thẻ hoặc Mã / Số thẻ để hoàn tất cập nhật thông tin OCR."
            )

        existing_meta["needs_manual_update"] = False
        existing_meta["manually_edited"] = True
        existing_meta["ocr_status"] = "manually_verified"
        existing_meta.pop("quality_reason_code", None)
        existing_meta.pop("quality_message", None)
        record.extracted_metadata = existing_meta
        record.ocr_confidence = max(float(record.ocr_confidence or 0.0), 0.98)

        detected_obj = (
            db.query(DetectedObject).filter(DetectedObject.id == record.object_id).first()
            if record.object_id is not None
            else None
        )
        if detected_obj is not None:
            parsed_summary = ParsedCardInfo(
                card_type=record.card_type,
                holder_name=record.holder_name,
                holder_name_norm=record.holder_name_norm,
                card_number_masked=record.card_number_masked,
                card_number_last4=record.card_number_last4,
                card_number_hash=record.card_number_hash,
                issuer_org=record.issuer_org,
                issuer_org_norm=record.issuer_org_norm,
                birth_or_expiry=record.birth_or_expiry,
                raw_ocr_text=record.raw_ocr_text or "",
                ocr_confidence=float(record.ocr_confidence or 0.98),
                extracted_metadata=existing_meta,
            )
            detected_obj.auto_description = build_auto_description(parsed_summary)

        db.commit()
        db.refresh(record)

        if post_status == PostStatusEnum.active:
            try:
                from app.services.matching_service import matching_service

                matching_service.match_post_safely(db, post.id)
            except Exception as match_err:
                logger.warning(
                    "Post-edit matching refresh failed for post %s: %s",
                    post.id,
                    match_err,
                )

        return record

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
            (obj, post, cat.name if cat else None, cat.name_vi if cat else None)
            for obj, post, cat in rows
            if is_card_candidate(
                label=obj.label,
                title=post.title,
                description=post.description,
                category_name=cat.name if cat else None,
                category_name_vi=cat.name_vi if cat else None,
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

        for obj, post, cat_name, cat_name_vi in card_candidates:
            res = self.process_objects_safely(
                db,
                [obj],
                post=post,
                category_name=cat_name,
                category_name_vi=cat_name_vi,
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
        cat_name_vi: str | None = None
        if post is not None and post.category_id is not None:
            cat = db.query(Category).filter(Category.id == post.category_id).first()
            cat_name = cat.name if cat else None
            cat_name_vi = cat.name_vi if cat else None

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
                category_name_vi=cat_name_vi,
            )
            if not is_card:
                continue

            ocr_lines = ocr_lines_from_metadata(ocr_rec.extracted_metadata) if ocr_rec else []
            ocr_meta = (
                ocr_rec.extracted_metadata
                if ocr_rec and isinstance(ocr_rec.extracted_metadata, dict)
                else {}
            )
            card_items.append(
                {
                    "bbox": obj.bbox,
                    "ocr_lines": ocr_lines,
                    "parsed_card": ocr_rec,
                    "card_type": ocr_rec.card_type if ocr_rec else "other_card",
                    "rotation_deg": ocr_meta.get("rotation_deg"),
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
                    post_row.title,
                    post_row.description,
                    cat_row.name if cat_row else None,
                    cat_row.name_vi if cat_row else None,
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
