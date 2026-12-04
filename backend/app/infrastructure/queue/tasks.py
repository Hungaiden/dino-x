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
    traceback_obj: Any,
) -> None:
    """RQ on_failure callback: chuyển các ảnh còn pending/processing của bài đăng sang failed khi hết retry."""
    if not job or not getattr(job, "args", None):
        return
    try:
        post_id = uuid.UUID(str(job.args[0]))
    except (ValueError, TypeError):
        return

    session = SessionLocal()
    try:
        images = (
            session.query(PostImage)
            .filter(
                PostImage.post_id == post_id,
                PostImage.processing_status.in_(
                    [ProcessingStatusEnum.pending, ProcessingStatusEnum.processing]
                ),
            )
            .all()
        )
        for img in images:
            img.processing_status = ProcessingStatusEnum.failed
        if images:
            session.commit()
        logger.error(
            "[AI Worker] Exhausted retries for post %s (%s: %s); marked %d image(s) failed.",
            post_id,
            getattr(exc_type, "__name__", exc_type),
            exc_value,
            len(images),
        )
    except Exception:
        session.rollback()
        logger.exception("[AI Worker] Failed to persist failed state for post %s", post_id)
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
    Runs Grounding DINO -> Crop -> CLIP 512D -> Card OCR -> Privacy Blur -> Matching for all images of a post.
    Raises RuntimeError if all images failed so RQ's Retry policy actually triggers.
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

    failed_results = [r for r in results if isinstance(r, dict) and r.get("status") == "failed"]
    if results and len(failed_results) == len(results):
        first_err = failed_results[0].get("error") or "Unknown pipeline failure"
        raise RuntimeError(f"AI pipeline failed for post {post_id}: {first_err}")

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
