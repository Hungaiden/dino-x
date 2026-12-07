import logging
import time
import uuid
from typing import Any

from app.core.database import SessionLocal
from app.models.enums import ProcessingStatusEnum
from app.models.post_image import PostImage
from app.services.detection_service import detection_service

logger = logging.getLogger(__name__)


def mark_post_ai_pipeline_failed(
    job: Any,
    connection: Any,
    exc_type: Any,
    exc_value: Any,
    traceback: Any,
) -> None:
    """RQ on_failure callback: chỉ đánh dấu ảnh sang `failed` khi job đã hết toàn bộ lượt retry."""
    _ = (connection, exc_type, traceback)
    args = getattr(job, "args", None) or ()
    if not args:
        return
    try:
        post_id = uuid.UUID(str(args[0]))
    except (ValueError, TypeError):
        return

    # RQ gọi `on_failure` TRƯỚC `handle_job_failure()` (nơi kiểm tra `retries_left` để lên lịch retry).
    # Nếu job vẫn còn lượt thử (`retries_left > 0`), KHÔNG được đánh dấu thất bại cuối.
    raw_retries_left = getattr(job, "retries_left", None)
    retries_left = int(raw_retries_left) if isinstance(raw_retries_left, int) else 0
    if retries_left > 0:
        logger.warning(
            "[AI Worker] Job %s failed for post %s with %d retry(ies) remaining: %s",
            getattr(job, "id", "unknown"),
            post_id,
            retries_left,
            exc_value,
        )
        return

    session = SessionLocal()
    try:
        images = session.query(PostImage).filter(PostImage.post_id == post_id).all()
        changed = False
        for img in images:
            if img.processing_status != ProcessingStatusEnum.completed:
                img.processing_status = ProcessingStatusEnum.failed
                changed = True
        if changed:
            session.commit()
        logger.error(
            "[AI Worker] Job %s exhausted retries for post %s: %s",
            getattr(job, "id", "unknown"),
            post_id,
            exc_value,
        )
    except Exception as err:
        session.rollback()
        logger.exception("[AI Worker] Failed to update DB status on job failure: %s", err)
    finally:
        session.close()


def run_post_ai_pipeline_job(
    post_id_str: str,
    *,
    force_reprocess: bool = False,
    run_matching: bool = True,
) -> dict[str, Any]:
    """
    RQ background task entrypoint:
    Runs Grounding DINO -> Crop -> CLIP 512D -> Card OCR -> Matching for all images of a post.
    Raises RuntimeError when any image failed so RQ's Retry(max=3) is triggered (completed images are skipped).
    """
    started = time.perf_counter()
    post_id = uuid.UUID(post_id_str)
    logger.info(
        "[AI Worker] Starting pipeline for post %s (force_reprocess=%s, run_matching=%s)",
        post_id,
        force_reprocess,
        run_matching,
    )

    results = detection_service.process_post_images(
        post_id,
        force_reprocess=force_reprocess,
        run_matching=run_matching,
    )

    failed_results = [
        r for r in (results or []) if isinstance(r, dict) and r.get("status") == "failed"
    ]
    if failed_results:
        first_err = failed_results[0].get("error") or "Image failed AI processing"
        raise RuntimeError(
            f"AI pipeline failed for {len(failed_results)}/{len(results)} image(s) of post {post_id}: {first_err}"
        )

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    matches_summary = (
        results[-1].get("matching", {}) if results and isinstance(results[-1], dict) else {}
    )
    logger.info(
        "[AI Worker] Completed post %s in %.1f ms (%d image(s), matches_created=%s)",
        post_id,
        elapsed_ms,
        len(results),
        matches_summary.get("matches_created", 0),
    )
    return {
        "post_id": post_id_str,
        "images_processed": len(results),
        "elapsed_ms": elapsed_ms,
        "results": results,
    }
