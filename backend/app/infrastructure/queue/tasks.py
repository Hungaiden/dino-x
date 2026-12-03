import logging
import time
import uuid
from typing import Any

from app.services.detection_service import detection_service

logger = logging.getLogger(__name__)


def run_post_ai_pipeline_job(
    post_id_str: str,
    *,
    force_reprocess: bool = False,
    run_matching: bool = True,
) -> dict[str, Any]:
    """
    RQ background task entrypoint:
    Runs Grounding DINO -> Crop -> CLIP 512D -> Card OCR -> Matching for all images of a post.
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
