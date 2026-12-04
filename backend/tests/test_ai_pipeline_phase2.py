import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.ai.detection.dino_client import DinoClient, DinoDetectionResult
from app.ai.matching.scorer import compute_card_ocr_score, compute_match_scores
from app.infrastructure.queue.redis_queue import AIJobQueue
from app.infrastructure.queue.tasks import run_post_ai_pipeline_job
from app.models.enums import ProcessingStatusEnum
from app.services.detection_service import detection_service
from app.services.post_service import resolve_post_ai_processing_status


def test_ai_job_queue_reuses_single_redis_connection_pool():
    manager = AIJobQueue(backend="redis", redis_url="redis://127.0.0.1:6379/0")
    conn1 = manager._get_connection()
    conn2 = manager._get_connection()
    assert conn1 is conn2


def test_ai_job_queue_does_not_overwrite_active_in_flight_job():
    post_id = uuid.uuid4()
    manager = AIJobQueue(backend="redis", redis_url="redis://127.0.0.1:6379/0")

    fake_conn = MagicMock()
    fake_queue = MagicMock()
    active_job = MagicMock()
    active_job.id = f"post-ai-{post_id}"
    active_job.get_status.return_value = "started"

    with (
        patch.object(manager, "_get_connection", return_value=fake_conn),
        patch.object(manager, "_get_queue", return_value=fake_queue),
        patch("app.infrastructure.queue.redis_queue.Job.fetch", return_value=active_job),
    ):
        res = manager.enqueue_post_pipeline(post_id, force_reprocess=False, run_matching=True)

    fake_queue.enqueue.assert_not_called()
    assert res["job_id"] == f"post-ai-{post_id}"
    assert res["backend"] == "redis"


def test_resolve_post_ai_status_handles_stopped_and_canceled_rq_jobs():
    completed_imgs = [SimpleNamespace(processing_status=ProcessingStatusEnum.completed)]
    assert resolve_post_ai_processing_status(completed_imgs, job_status="stopped") == "failed"
    assert resolve_post_ai_processing_status(completed_imgs, job_status="canceled") == "failed"


def test_detection_service_commits_completed_only_after_embedding_ocr_and_blur():
    mock_db = MagicMock()
    post_id = uuid.uuid4()
    image_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    obj_id = uuid.uuid4()

    mock_post = SimpleNamespace(
        id=post_id, title="Nhặt được CCCD", description=None, category_id=cat_id
    )
    mock_cat = SimpleNamespace(id=cat_id, name="id_card", name_vi="Giấy tờ")
    mock_db.query.return_value.filter.return_value.first.side_effect = [mock_post, mock_cat]
    mock_db.query.return_value.filter.return_value.all.return_value = []

    mock_image = SimpleNamespace(
        id=image_id,
        post_id=post_id,
        original_url="https://cdn.example.com/cccd.jpg",
        blurred_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    fake_obj = SimpleNamespace(
        id=obj_id,
        label="id card",
        confidence=0.9,
        bbox=None,
        crop_image_url=mock_image.original_url,
        auto_description=None,
        is_primary=True,
    )

    observed_statuses: list[ProcessingStatusEnum] = []

    def _capture_embed(*args, **kwargs):
        observed_statuses.append(mock_image.processing_status)
        return {"total": 1, "embedded": 1, "skipped": 0, "failed": 0, "errors": []}

    def _capture_ocr(*args, **kwargs):
        observed_statuses.append(mock_image.processing_status)
        return {
            "total": 1,
            "processed": 1,
            "skipped": 0,
            "empty_skipped": 0,
            "non_card_skipped": 0,
            "failed": 0,
            "errors": [],
        }

    def _capture_blur(*args, **kwargs):
        observed_statuses.append(mock_image.processing_status)
        return {
            "image_id": str(image_id),
            "status": "blurred",
            "blurred_url": "https://cdn.example.com/blurred.jpg",
            "redacted_regions": 1,
        }

    with (
        patch("app.services.detection_service.storage_client.get_file_bytes", return_value=b"jpeg"),
        patch("app.services.detection_service.dino_client.detect_objects", return_value=[]),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=fake_obj,
        ),
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            side_effect=_capture_embed,
        ),
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            side_effect=_capture_ocr,
        ),
        patch(
            "app.services.detection_service.ocr_service.redact_image_safely",
            side_effect=_capture_blur,
        ),
    ):
        result = detection_service.process_single_image(mock_db, mock_image)

    assert observed_statuses == [
        ProcessingStatusEnum.processing,
        ProcessingStatusEnum.processing,
        ProcessingStatusEnum.processing,
    ]
    assert mock_image.processing_status == ProcessingStatusEnum.completed
    assert result["status"] == "completed"


def test_run_post_ai_pipeline_job_raises_when_all_images_fail_so_rq_can_retry():
    post_id = uuid.uuid4()
    with (
        patch(
            "app.infrastructure.queue.tasks.detection_service.process_post_images",
            return_value=[
                {"image_id": str(uuid.uuid4()), "status": "failed", "error": "S3 timeout"}
            ],
        ),
        pytest.raises(RuntimeError, match="failed"),
    ):
        run_post_ai_pipeline_job(str(post_id))


def test_dino_client_retries_grounding_dino_on_transient_timeout():
    client = DinoClient(
        provider="grounding_dino",
        gdino_service_url="http://127.0.0.1:8001",
        bbox_threshold=0.25,
    )
    mock_ctx = MagicMock()
    mock_ctx.read.return_value = b'{"status": "success", "objects": [{"category": "wallet", "score": 0.8, "bbox": [1,2,3,4]}]}'
    mock_resp_cm = MagicMock()
    mock_resp_cm.__enter__.return_value = mock_ctx

    with (
        patch(
            "urllib.request.urlopen", side_effect=[TimeoutError("timed out"), mock_resp_cm]
        ) as m_open,
        patch("time.sleep"),
    ):
        res = client.detect_objects("data:image/jpeg;base64,abc", "wallet", max_retries=2)

    assert m_open.call_count == 2
    assert len(res) == 1
    assert isinstance(res[0], DinoDetectionResult)


def test_card_ocr_score_rejects_cross_card_type_and_does_not_override_semantic_mismatch():
    cccd = {
        "card_type": "cccd",
        "holder_name_norm": "nguyen van an",
        "card_number_last4": "1234",
        "ocr_confidence": 0.92,
    }
    student_card = {
        "card_type": "student_card",
        "holder_name_norm": "nguyen van an",
        "card_number_last4": "1234",
        "ocr_confidence": 0.92,
    }
    res_cross = compute_card_ocr_score(cccd, student_card)
    assert res_cross["identity_status"] == "neutral"
    assert res_cross["ocr_score"] is None

    # Semantic mismatch (phone vs wallet) must NOT be boosted above gated score by OCR
    scores = compute_match_scores(
        aggregated_image_score=0.80,
        lost_label="smartphone",
        found_label="wallet",
        lost_title="Mất điện thoại iPhone",
        found_title="Nhặt được ví da",
        lost_card_ocr=cccd,
        found_card_ocr=cccd,
    )
    assert scores["semantic_mismatch"] is True
    assert scores["total_score"] <= scores["raw_total_score"] * 0.35 + 1e-6


def test_ocr_engine_and_microservices_have_inference_locks():
    from app.ai.ocr.ocr_engine import CardOCREngine
    from gdino_service import server as gdino_srv
    from ocr_service import server as ocr_srv

    engine = CardOCREngine(provider="local", use_vietocr=False)
    assert hasattr(engine, "_load_lock")
    assert hasattr(engine, "_infer_lock")
    assert hasattr(gdino_srv, "_infer_lock")
    assert hasattr(ocr_srv, "_infer_lock")
