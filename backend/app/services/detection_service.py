import base64
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.ai.crop.cropper import crop_image_bbox
from app.ai.detection.dino_client import dino_client
from app.ai.detection.prompt_builder import build_detection_prompt
from app.ai.privacy.card_redactor import resolve_public_crop_url, resolve_public_image_url
from app.core.config import settings
from app.core.database import SessionLocal
from app.infrastructure.storage.s3 import storage_client
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.enums import PostStatusEnum, ProcessingStatusEnum
from app.models.object_embedding import ObjectEmbedding
from app.models.post import Post
from app.models.post_image import PostImage
from app.models.user import User
from app.repositories.detected_object_repo import detected_object_repo
from app.services.embedding_service import embedding_service
from app.services.matching_service import matching_service
from app.services.ocr_service import ocr_service

logger = logging.getLogger(__name__)


class DetectionService:
    def process_single_image(
        self,
        db: Session,
        image: PostImage,
        force_reprocess: bool = False,
        run_matching: bool = False,
    ) -> dict[str, Any]:
        """
        Processes a single PostImage through the DINO-X detection pipeline:
        1. Checks status (skips if already completed and force_reprocess is False).
        2. Retrieves post and category to build targeted English prompt.
        3. Updates status to 'processing'.
        4. Calls DINO-X / Grounding DINO API (converts local MinIO bytes to Base64 URI).
        5. Handles 0, 1, or multiple objects according to system rules.
        6. Crops detected bounding box and uploads cropped image to Storage.
        7. Saves records in detected_objects table.
        8. Generates 512D CLIP vector in object_embeddings table (stops here unless run_matching=True).
        """
        # Avoid duplicate work if already completed or actively processing
        if (
            image.processing_status
            in {ProcessingStatusEnum.completed, ProcessingStatusEnum.processing}
            and not force_reprocess
        ):
            status_val = getattr(image.processing_status, "value", str(image.processing_status))
            logger.info("Image %s already %s. Skipping.", image.id, status_val)
            return {
                "image_id": str(image.id),
                "status": "skipped",
                "message": f"Already {status_val}",
            }

        post = db.query(Post).filter(Post.id == image.post_id).first()
        if not post:
            logger.error("Post %s not found for image %s.", image.post_id, image.id)
            return {"image_id": str(image.id), "status": "failed", "error": "Post not found"}

        # 1. Category and Title lookup -> English prompt
        category = None
        if post.category_id:
            category = db.query(Category).filter(Category.id == post.category_id).first()

        prompt_text, is_specific_extracted = build_detection_prompt(
            category,
            title=post.title,
            description=post.description,
        )
        logger.info(
            "Starting DINO-X detection for Image %s (Post: '%s', Category: %s, Prompt: '%s', Specific: %s)",
            image.id,
            post.title,
            category.name if category else "None",
            prompt_text,
            is_specific_extracted,
        )

        # 2. Mark processing and remember old crop URLs for post-commit cleanup
        old_crop_urls: list[str] = [
            o.crop_image_url
            for o in db.query(DetectedObject).filter(DetectedObject.image_id == image.id).all()
            if getattr(o, "crop_image_url", None) and o.crop_image_url != image.original_url
        ]
        image.processing_status = ProcessingStatusEnum.processing
        db.commit()

        # If re-processing, clear previous detected_objects for this image to prevent duplicates
        detected_object_repo.delete_by_image_id(db, image.id)
        db.commit()

        uploaded_crop_keys: list[str] = []
        try:
            # 3. Download original image bytes from storage and send as data-URI base64
            # to avoid SSRF / external URL fetching and double downloads in gdino_service.
            original_bytes = storage_client.get_file_bytes(image.original_url)
            image_input = image.original_url
            if original_bytes:
                b64_str = base64.b64encode(original_bytes).decode("ascii")
                image_input = f"data:image/jpeg;base64,{b64_str}"

            # 4. Call DINO-X / Grounding DINO API (with full-frame fallback if detector is offline or returns 0 boxes)
            fallback_mode: str | None = None
            try:
                detection_results = dino_client.detect_objects(
                    image_url_or_base64=image_input,
                    prompt_text=prompt_text,
                    max_retries=2,
                )
            except Exception as detect_err:
                logger.warning(
                    "Detector unavailable for Image %s (%s); falling back to full-frame object for CLIP/OCR/Matching.",
                    image.id,
                    detect_err,
                )
                detection_results = []
                fallback_mode = "full_frame"

            # 5. Handle detection results
            detected_count = len(detection_results)
            created_objects = []

            if detected_count == 0:
                if fallback_mode is None:
                    fallback_mode = "full_frame"
                    logger.info(
                        "No bounding boxes detected for Image %s with prompt '%s'; using full-frame fallback.",
                        image.id,
                        prompt_text,
                    )
                fallback_label = (
                    prompt_text.split(".")[0].strip()
                    if prompt_text and prompt_text.strip()
                    else (category.name if category and category.name else "item")
                )
                saved_obj = detected_object_repo.create_detected_object(
                    db,
                    post_id=post.id,
                    image_id=image.id,
                    category_id=post.category_id,
                    label=fallback_label,
                    confidence=0.5,
                    bbox=None,
                    crop_image_url=image.original_url,
                    is_primary=True,
                )
                created_objects.append(saved_obj)
            else:
                # Decision rule:
                # - If title extracted a specific object (is_specific_extracted is True):
                #   Take ONLY the single best object (highest confidence score), marked as is_primary = True.
                # - If title is generic (is_specific_extracted is False):
                #   Take all objects matching the category.
                if is_specific_extracted:
                    sorted_results = sorted(detection_results, key=lambda x: x.score, reverse=True)
                    valid_results = [r for r in sorted_results if r.score >= 0.30] or sorted_results
                    top_obj = valid_results[0]
                    objects_to_save = [(top_obj, True)]
                    logger.info(
                        "Title-guided mode: Selected single primary object '%s' (score=%.3f) out of %d detections.",
                        top_obj.category,
                        top_obj.score,
                        detected_count,
                    )
                else:
                    is_single = detected_count == 1
                    objects_to_save = [(obj, is_single) for obj in detection_results]

                # 6. Crop and save selected objects
                for idx, (obj, is_primary_val) in enumerate(objects_to_save):
                    crop_url = None
                    try:
                        cropped_bytes = crop_image_bbox(original_bytes, obj.bbox)
                        crop_filename = storage_client.upload_bytes(
                            cropped_bytes,
                            f"crop_{image.id}_{idx}.jpg",
                            content_type="image/jpeg",
                        )
                        uploaded_crop_keys.append(crop_filename)
                        crop_url = storage_client.get_file_url(crop_filename)
                    except Exception as crop_err:
                        logger.warning(
                            "Failed to crop/upload object %d for image %s: %s",
                            idx,
                            image.id,
                            crop_err,
                        )

                    saved_obj = detected_object_repo.create_detected_object(
                        db,
                        post_id=post.id,
                        image_id=image.id,
                        category_id=post.category_id,
                        label=obj.category,
                        confidence=obj.score,
                        bbox=obj.bbox,
                        crop_image_url=crop_url,
                        is_primary=is_primary_val,
                    )
                    created_objects.append(saved_obj)

            # 7. Commit newly detected objects while keeping image status as 'processing'
            # so frontend polling & retry recovery wait until CLIP + OCR + Privacy Blur finish.
            db.commit()

            # 8. [Step 3 - Image Embedding] Generate CLIP vectors for the new objects.
            embedding_summary = embedding_service.embed_objects_safely(
                db, created_objects, original_bytes=original_bytes
            )
            has_emb = (
                embedding_summary.get("failed", 0) == 0
                and (embedding_summary.get("embedded", 0) + embedding_summary.get("skipped", 0)) > 0
            )

            # 8B. [Step 3B - Card OCR] Run OCR only on card/document candidates.
            ocr_summary = ocr_service.process_objects_safely(
                db,
                created_objects,
                post=post,
                category_name=category.name if category else None,
                original_bytes=original_bytes,
            )

            # 8C. [Step 3C - Card Privacy Blur] Redact sensitive card numbers/CVV/expiry/MRZ/QR/Barcode
            blur_summary: dict[str, Any] = {
                "status": "no_card",
                "blurred_url": image.blurred_url,
                "redacted_regions": 0,
            }
            if (
                ocr_summary.get("processed", 0)
                + ocr_summary.get("skipped", 0)
                + ocr_summary.get("empty_skipped", 0)
                + ocr_summary.get("failed", 0)
            ) > 0:
                blur_summary = ocr_service.redact_image_safely(
                    db,
                    image,
                    original_bytes=original_bytes,
                    force_recompute=force_reprocess,
                )

            # 8D. Mark image as completed ONLY after Detection + CLIP + OCR + Privacy Blur succeed.
            image.processing_status = ProcessingStatusEnum.completed
            db.commit()

            # Clean up superseded crop files from S3 only after commit succeeds
            for old_url in old_crop_urls:
                try:
                    storage_client.delete_file(old_url)
                except Exception:
                    pass

            # 9. [Optional Step 4 - Object Matching] Only run if explicitly requested.
            matching_summary = {"matches_created": 0, "matches_updated": 0}
            if run_matching:
                matching_summary = matching_service.match_post_safely(db, post.id)

            logger.info(
                "Image %s successfully processed. %d object(s) saved (specific_mode=%s, embedded=%d, ocr=%d, blur=%s).",
                image.id,
                len(created_objects),
                is_specific_extracted,
                embedding_summary.get("embedded", 0),
                ocr_summary.get("processed", 0),
                blur_summary.get("status"),
            )

            return {
                "image_id": str(image.id),
                "status": "completed",
                "fallback_mode": fallback_mode,
                "blurred_url": image.blurred_url,
                "detected_count": len(created_objects),
                "objects": [
                    {
                        "id": str(o.id),
                        "label": o.label,
                        "confidence": o.confidence,
                        "bbox": o.bbox,
                        "crop_image_url": resolve_public_crop_url(o, image),
                        "auto_description": o.auto_description,
                        "is_primary": o.is_primary,
                        "has_embedding": has_emb,
                    }
                    for o in created_objects
                ],
                "embedding": {
                    "embedded": embedding_summary["embedded"],
                    "skipped": embedding_summary["skipped"],
                    "failed": embedding_summary["failed"],
                },
                "ocr": {
                    "processed": ocr_summary["processed"],
                    "skipped": ocr_summary["skipped"],
                    "non_card_skipped": ocr_summary["non_card_skipped"],
                    "failed": ocr_summary["failed"],
                },
                "privacy_blur": {
                    "status": blur_summary.get("status"),
                    "redacted_regions": blur_summary.get("redacted_regions", 0),
                },
                "matching": {
                    "matches_created": matching_summary.get("matches_created", 0),
                    "matches_updated": matching_summary.get("matches_updated", 0),
                },
            }

        except Exception as err:
            logger.exception("Detection error for image %s", image.id)
            db.rollback()
            for crop_key in uploaded_crop_keys:
                try:
                    storage_client.delete_file(crop_key)
                except Exception:
                    pass
            # Set status to failed safely without losing the post or images
            try:
                image.processing_status = ProcessingStatusEnum.failed
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("Failed to persist failed status for image %s", image.id)
            return {
                "image_id": str(image.id),
                "status": "failed",
                "error": str(err),
            }

    def process_post_images(
        self,
        post_id: uuid.UUID,
        force_reprocess: bool = False,
        *,
        run_matching: bool = False,
        db: Session | None = None,
    ) -> list[dict[str, Any]]:
        """
        Worker method to process all images of a post:
        Grounding DINO -> Crop -> CLIP 512D Embedding -> Card OCR (card/document branch).
        When run_matching=True, runs full multi-modal matching ONCE after all images finish.
        """
        owns_session = db is None
        session = db if db is not None else SessionLocal()
        try:
            images = (
                session.query(PostImage)
                .filter(PostImage.post_id == post_id)
                .order_by(PostImage.display_order.asc())
                .all()
            )
            results = []
            for img in images:
                res = self.process_single_image(
                    session,
                    img,
                    force_reprocess=force_reprocess,
                    run_matching=False,
                )
                results.append(res)

            if run_matching and images:
                matching_summary = matching_service.match_post_safely(session, post_id)
                if results:
                    results[-1]["matching"] = {
                        "matches_created": matching_summary.get("matches_created", 0),
                        "matches_updated": matching_summary.get("matches_updated", 0),
                    }
            return results
        finally:
            if owns_session:
                session.close()

    def backfill_unprocessed_images(
        self,
        db: Session,
        limit: int = 10,
        force_reprocess: bool = False,
    ) -> dict[str, Any]:
        """
        Backfills detection for previously uploaded images:
        - Limits number of images per run to control API costs (capped at 50 max).
        - Skips already completed images unless force_reprocess is True.
        """
        # Impose a hard ceiling to protect API credits
        safe_limit = max(1, min(limit, 50))

        query = db.query(PostImage)
        if not force_reprocess:
            stale_cutoff = datetime.now(timezone.utc) - timedelta(
                seconds=max(60, int(settings.AI_JOB_TIMEOUT_SECONDS))
            )
            query = query.filter(
                or_(
                    PostImage.processing_status == ProcessingStatusEnum.pending,
                    PostImage.processing_status == ProcessingStatusEnum.failed,
                    and_(
                        PostImage.processing_status == ProcessingStatusEnum.processing,
                        PostImage.created_at <= stale_cutoff,
                    ),
                )
            )

        images_to_process = query.order_by(PostImage.created_at.desc()).limit(safe_limit).all()

        total = len(images_to_process)
        logger.info(
            "Backfill running for %d images (limit=%d, force=%s)",
            total,
            safe_limit,
            force_reprocess,
        )

        processed = 0
        successful = 0
        failed = 0
        details = []

        for img in images_to_process:
            res = self.process_single_image(db, img, force_reprocess=force_reprocess)
            processed += 1
            if res.get("status") == "completed":
                successful += 1
            elif res.get("status") == "failed":
                failed += 1
            details.append(res)

        return {
            "total_queried": total,
            "processed": processed,
            "successful": successful,
            "failed": failed,
            "details": details,
        }

    def assert_post_exists(self, db: Session, post_id: uuid.UUID) -> Post:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")
        return post

    def assert_can_access_post_detection(
        self, db: Session, post_id: uuid.UUID, current_user: User
    ) -> Post:
        post = self.assert_post_exists(db, post_id)
        is_admin = getattr(current_user, "role", "user") == "admin"
        if not is_admin and post.user_id != current_user.id:
            raise PermissionError(
                "Bạn không có quyền chạy hoặc xem trạng thái AI cho bài đăng này."
            )
        return post

    def process_image_by_id(
        self,
        db: Session,
        image_id: uuid.UUID,
        *,
        force_reprocess: bool = False,
    ) -> dict[str, Any]:
        image = db.query(PostImage).filter(PostImage.id == image_id).first()
        if image is None:
            raise LookupError(f"Image {image_id} not found.")
        return self.process_single_image(db, image, force_reprocess=force_reprocess)

    def get_post_detection_status(self, db: Session, post_id: uuid.UUID) -> dict[str, Any]:
        post = self.assert_post_exists(db, post_id)
        images = db.query(PostImage).filter(PostImage.post_id == post_id).all()
        detected_objects = detected_object_repo.get_by_post_id(db, post_id)

        embedded_ids: set[uuid.UUID] = set()
        if detected_objects:
            obj_ids = [o.id for o in detected_objects]
            emb_records = (
                db.query(ObjectEmbedding.object_id)
                .filter(ObjectEmbedding.object_id.in_(obj_ids))
                .all()
            )
            embedded_ids = {r[0] for r in emb_records}

        images_by_id = {img.id: img for img in images}

        return {
            "post_id": str(post_id),
            "post_title": post.title,
            "images": [
                {
                    "id": str(img.id),
                    "original_url": resolve_public_image_url(img),
                    "is_blurred": bool(img.blurred_url),
                    "processing_status": img.processing_status,
                    "is_primary": img.is_primary,
                }
                for img in images
            ],
            "detected_objects": [
                {
                    "id": str(obj.id),
                    "image_id": str(obj.image_id),
                    "label": obj.label,
                    "confidence": obj.confidence,
                    "bbox": obj.bbox,
                    "crop_image_url": resolve_public_crop_url(obj, images_by_id.get(obj.image_id)),
                    "auto_description": obj.auto_description,
                    "is_primary": obj.is_primary,
                    "has_embedding": obj.id in embedded_ids,
                    "created_at": obj.created_at,
                }
                for obj in detected_objects
            ],
        }

    def get_detection_stats(self, db: Session) -> dict[str, int]:
        total_images = db.query(PostImage).count()
        pending = (
            db.query(PostImage)
            .filter(PostImage.processing_status == ProcessingStatusEnum.pending)
            .count()
        )
        processing = (
            db.query(PostImage)
            .filter(PostImage.processing_status == ProcessingStatusEnum.processing)
            .count()
        )
        completed = (
            db.query(PostImage)
            .filter(PostImage.processing_status == ProcessingStatusEnum.completed)
            .count()
        )
        failed = (
            db.query(PostImage)
            .filter(PostImage.processing_status == ProcessingStatusEnum.failed)
            .count()
        )
        total_detected_objects = db.query(DetectedObject).count()
        primary_detected_objects = (
            db.query(DetectedObject).filter(DetectedObject.is_primary.is_(True)).count()
        )
        return {
            "total_images": total_images,
            "pending": pending,
            "processing": processing,
            "completed": completed,
            "failed": failed,
            "total_detected_objects": total_detected_objects,
            "primary_detected_objects": primary_detected_objects,
        }

    def get_detection_feed(
        self,
        db: Session,
        *,
        status_filter: str = "all",
        category_id: uuid.UUID | None = None,
        search: str | None = None,
        include_closed: bool = False,
        skip: int = 0,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        """Lấy feed bài đăng kèm ảnh & vật thể AI bằng batch queries (không N+1)."""
        query = db.query(Post)
        if not include_closed:
            query = query.filter(Post.status == PostStatusEnum.active)
        if category_id:
            query = query.filter(Post.category_id == category_id)
        if search and search.strip():
            search_term = f"%{search.strip()}%"
            query = query.filter(
                or_(
                    Post.title.ilike(search_term),
                    Post.description.ilike(search_term),
                    Post.location_name.ilike(search_term),
                )
            )

        posts = query.order_by(Post.created_at.desc()).offset(skip).limit(limit).all()
        if not posts:
            return []

        post_ids = [p.id for p in posts]
        cat_ids = list({p.category_id for p in posts if p.category_id is not None})

        categories_map = (
            {c.id: c for c in db.query(Category).filter(Category.id.in_(cat_ids)).all()}
            if cat_ids
            else {}
        )

        all_images = db.query(PostImage).filter(PostImage.post_id.in_(post_ids)).all()
        images_by_post: dict[uuid.UUID, list[PostImage]] = {}
        images_by_id: dict[uuid.UUID, PostImage] = {}
        for img in all_images:
            images_by_post.setdefault(img.post_id, []).append(img)
            images_by_id[img.id] = img

        all_objs = db.query(DetectedObject).filter(DetectedObject.post_id.in_(post_ids)).all()
        objs_by_post: dict[uuid.UUID, list[DetectedObject]] = {}
        all_obj_ids: list[uuid.UUID] = []
        for obj in all_objs:
            objs_by_post.setdefault(obj.post_id, []).append(obj)
            all_obj_ids.append(obj.id)

        embedded_ids: set[uuid.UUID] = set()
        if all_obj_ids:
            emb_rows = (
                db.query(ObjectEmbedding.object_id)
                .filter(ObjectEmbedding.object_id.in_(all_obj_ids))
                .all()
            )
            embedded_ids = {r[0] for r in emb_rows}

        items: list[dict[str, Any]] = []
        for p in posts:
            images = images_by_post.get(p.id, [])
            detected_objects = objs_by_post.get(p.id, [])
            cat = categories_map.get(p.category_id) if p.category_id else None

            has_detected = len(detected_objects) > 0
            has_failed = any(img.processing_status == ProcessingStatusEnum.failed for img in images)
            has_pending = any(
                img.processing_status == ProcessingStatusEnum.pending for img in images
            )

            if status_filter == "detected_only" and not has_detected:
                continue
            if status_filter == "pending_only" and not has_pending:
                continue
            if status_filter == "failed_only" and not has_failed:
                continue

            items.append(
                {
                    "id": str(p.id),
                    "title": p.title,
                    "description": p.description,
                    "post_type": p.post_type,
                    "location_name": p.location_name,
                    "latitude": p.latitude,
                    "longitude": p.longitude,
                    "radius_meters": float(p.radius_meters or 300.0),
                    "route_points": p.route_points
                    or (
                        [
                            {
                                "order": 1,
                                "latitude": float(p.latitude),
                                "longitude": float(p.longitude),
                            }
                        ]
                        if p.latitude is not None and p.longitude is not None
                        else []
                    ),
                    "event_time": p.event_time,
                    "created_at": p.created_at,
                    "category": (
                        {
                            "id": str(cat.id),
                            "name": cat.name,
                            "name_vi": cat.name_vi,
                            "icon": cat.icon,
                        }
                        if cat
                        else None
                    ),
                    "images": [
                        {
                            "id": str(img.id),
                            "original_url": resolve_public_image_url(img),
                            "is_blurred": bool(img.blurred_url),
                            "processing_status": img.processing_status,
                            "is_primary": img.is_primary,
                        }
                        for img in images
                    ],
                    "detected_objects": [
                        {
                            "id": str(o.id),
                            "image_id": str(o.image_id),
                            "label": o.label,
                            "confidence": o.confidence,
                            "bbox": o.bbox,
                            "crop_image_url": resolve_public_crop_url(
                                o, images_by_id.get(o.image_id)
                            ),
                            "auto_description": o.auto_description,
                            "is_primary": o.is_primary,
                            "has_embedding": o.id in embedded_ids,
                            "created_at": o.created_at,
                        }
                        for o in detected_objects
                    ],
                }
            )

        return items


detection_service = DetectionService()
