import base64
import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.ai.crop.cropper import crop_image_bbox
from app.ai.detection.dino_client import dino_client
from app.ai.detection.prompt_builder import build_detection_prompt
from app.core.database import SessionLocal
from app.infrastructure.storage.minio import minio_storage
from app.models.category import Category
from app.models.enums import ProcessingStatusEnum
from app.models.post import Post
from app.models.post_image import PostImage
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
        # Avoid duplicate work if already completed
        if image.processing_status == ProcessingStatusEnum.completed and not force_reprocess:
            logger.info("Image %s already completed detection. Skipping.", image.id)
            return {
                "image_id": str(image.id),
                "status": "skipped",
                "message": "Already completed",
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

        # 2. Mark processing
        image.processing_status = ProcessingStatusEnum.processing
        db.commit()

        # If re-processing, clear previous detected_objects for this image to prevent duplicates
        detected_object_repo.delete_by_image_id(db, image.id)
        db.commit()

        try:
            # 3. Download original image bytes from storage
            original_bytes = minio_storage.get_file_bytes(image.original_url)
            image_input = image.original_url
            if original_bytes and any(
                host in (image.original_url or "") for host in ("localhost", "127.0.0.1")
            ):
                b64_str = base64.b64encode(original_bytes).decode("ascii")
                image_input = f"data:image/jpeg;base64,{b64_str}"

            # 4. Call DINO-X / Grounding DINO API
            detection_results = dino_client.detect_objects(
                image_url_or_base64=image_input,
                prompt_text=prompt_text,
                max_retries=2,
            )

            # 5. Handle detection results
            detected_count = len(detection_results)
            created_objects = []

            if detected_count == 0:
                logger.info(
                    "No objects detected for Image %s with prompt '%s'. No fake detections created.",
                    image.id,
                    prompt_text,
                )
                image.processing_status = ProcessingStatusEnum.completed
                db.commit()
                return {
                    "image_id": str(image.id),
                    "status": "completed",
                    "detected_count": 0,
                    "objects": [],
                    "embedding": {"embedded": 0, "skipped": 0, "failed": 0},
                }

            # Decision rule:
            # - If title extracted a specific object (is_specific_extracted is True):
            #   Take ONLY the single best object (highest confidence score), marked as is_primary = True.
            #   This eliminates background noise (like mousepads, desks, background items).
            # - If title is generic (is_specific_extracted is False):
            #   Take all objects matching the category.
            #   If count == 1: is_primary = True.
            #   If count > 1: is_primary = False (awaiting user verification).
            if is_specific_extracted:
                sorted_results = sorted(detection_results, key=lambda x: x.score, reverse=True)
                # Filter out detections with confidence < 0.30 if better ones exist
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
                    crop_filename = minio_storage.upload_bytes(
                        cropped_bytes,
                        f"crop_{image.id}_{idx}.jpg",
                        content_type="image/jpeg",
                    )
                    crop_url = minio_storage.get_file_url(crop_filename)
                except Exception as crop_err:
                    logger.warning(
                        "Failed to crop/upload object %d for image %s: %s", idx, image.id, crop_err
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

            # 7. Update status to completed
            image.processing_status = ProcessingStatusEnum.completed
            db.commit()

            # 8. [Step 3 - Image Embedding] Generate CLIP vectors for the new objects.
            # Runs after detection is committed; embed_objects_safely never raises,
            # so embedding errors cannot affect detection results or image status.
            embedding_summary = embedding_service.embed_objects_safely(
                db, created_objects, original_bytes=original_bytes
            )
            has_emb = (
                embedding_summary.get("failed", 0) == 0
                and (embedding_summary.get("embedded", 0) + embedding_summary.get("skipped", 0)) > 0
            )

            # 8B. [Step 3B - Card OCR] Run OCR only on card/document candidates.
            # Runs safely after detection & embedding; never raises.
            ocr_summary = ocr_service.process_objects_safely(
                db,
                created_objects,
                post=post,
                category_name=category.name if category else None,
                original_bytes=original_bytes,
            )

            # 9. [Optional Step 4 - Object Matching] Only run if explicitly requested.
            matching_summary = {"matches_created": 0, "matches_updated": 0}
            if run_matching:
                matching_summary = matching_service.match_post_safely(db, post.id)

            logger.info(
                "Image %s successfully processed. %d object(s) saved (specific_mode=%s, embedded=%d, ocr=%d).",
                image.id,
                len(created_objects),
                is_specific_extracted,
                embedding_summary.get("embedded", 0),
                ocr_summary.get("processed", 0),
            )

            return {
                "image_id": str(image.id),
                "status": "completed",
                "detected_count": len(created_objects),
                "objects": [
                    {
                        "id": str(o.id),
                        "label": o.label,
                        "confidence": o.confidence,
                        "bbox": o.bbox,
                        "crop_image_url": o.crop_image_url,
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
                "matching": {
                    "matches_created": matching_summary.get("matches_created", 0),
                    "matches_updated": matching_summary.get("matches_updated", 0),
                },
            }

        except Exception as err:
            logger.exception("Detection error for image %s", image.id)
            db.rollback()
            # Set status to failed without losing the post or images
            image.processing_status = ProcessingStatusEnum.failed
            db.commit()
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
        Worker method to process all images of a post up to 512D CLIP embedding.
        Uses provided db session when called synchronously, or creates a new SessionLocal() for background tasks.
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
                    run_matching=run_matching,
                )
                results.append(res)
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
            query = query.filter(
                (PostImage.processing_status == ProcessingStatusEnum.pending)
                | (PostImage.processing_status == ProcessingStatusEnum.failed)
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


detection_service = DetectionService()
