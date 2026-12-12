import io
import sys
import urllib.error
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.ai.detection.dino_client import DinoClient
from app.ai.matching.scorer import compute_card_ocr_score, compute_match_scores
from app.ai.ocr.ocr_engine import crop_text_polygon as local_crop_text_polygon
from app.api import dependencies
from app.infrastructure.queue.redis_queue import AIJobQueue
from app.infrastructure.queue.tasks import run_post_ai_pipeline_job
from app.infrastructure.storage.s3 import S3Storage
from app.main import app
from app.models.enums import PostStatusEnum, PostTypeEnum, ProcessingStatusEnum
from app.services.detection_service import detection_service
from app.services.ocr_service import ocr_service
from app.services.post_service import resolve_post_ai_processing_status


def _make_jpeg_bytes(size: tuple[int, int] = (80, 60)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=(120, 160, 200)).save(buf, format="JPEG")
    return buf.getvalue()


def test_redis_queue_reuses_connection_pool_and_skips_active_job_and_cancels():
    q = AIJobQueue(backend="redis", redis_url="redis://127.0.0.1:6379/0")
    fake_pool = MagicMock()
    fake_redis = MagicMock()

    with (
        patch(
            "app.infrastructure.queue.redis_queue.ConnectionPool.from_url", return_value=fake_pool
        ) as mock_pool,
        patch(
            "app.infrastructure.queue.redis_queue.Redis", return_value=fake_redis
        ) as mock_redis_cls,
    ):
        c1 = q._get_connection()
        c2 = q._get_connection()
        assert c1 is c2
        assert mock_pool.call_count == 1
        assert mock_redis_cls.call_count == 1

    # Không ghi đè job đang queued/started khi force_reprocess=False
    post_id = uuid.uuid4()
    active_job = MagicMock()
    active_job.id = q.build_post_job_id(post_id)
    active_job.get_status.return_value = "started"
    fake_queue = MagicMock()

    with (
        patch.object(q, "_get_connection", return_value=fake_redis),
        patch.object(q, "_get_queue", return_value=fake_queue),
        patch("app.infrastructure.queue.redis_queue.Job.fetch", return_value=active_job),
    ):
        res = q._enqueue_via_redis(post_id, force_reprocess=False, run_matching=True)
        assert res["status"] == "already_queued"
        assert res["job_id"] == active_job.id
        fake_queue.enqueue.assert_not_called()

        # cancel_post_job hủy & xóa job tồn tại
        cancelled = q.cancel_post_job(post_id)
        assert cancelled is True
        assert active_job.cancel.called or active_job.delete.called


def test_run_post_ai_pipeline_job_raises_when_all_failed_and_on_failure_and_status_map():
    from app.infrastructure.queue.tasks import mark_post_ai_pipeline_failed

    post_id = uuid.uuid4()
    with patch.object(
        detection_service,
        "process_post_images",
        return_value=[{"image_id": str(uuid.uuid4()), "status": "failed", "error": "boom"}],
    ):
        with pytest.raises(RuntimeError):
            run_post_ai_pipeline_job(str(post_id))

    # Callback on_failure đánh dấu ảnh chưa completed sang failed
    pending_img = SimpleNamespace(
        id=uuid.uuid4(), post_id=post_id, processing_status=ProcessingStatusEnum.processing
    )
    completed_img = SimpleNamespace(
        id=uuid.uuid4(), post_id=post_id, processing_status=ProcessingStatusEnum.completed
    )
    mock_session = MagicMock()
    mock_session.query.return_value.filter.return_value.all.return_value = [
        pending_img,
        completed_img,
    ]
    fake_job = SimpleNamespace(args=(str(post_id),), id=f"post-ai-{post_id}")

    with patch("app.infrastructure.queue.tasks.SessionLocal", return_value=mock_session):
        mark_post_ai_pipeline_failed(fake_job, None, RuntimeError, RuntimeError("err"), None)

    assert pending_img.processing_status == ProcessingStatusEnum.failed
    assert completed_img.processing_status == ProcessingStatusEnum.completed
    mock_session.commit.assert_called_once()
    mock_session.close.assert_called_once()

    # resolve_post_ai_processing_status map stopped/canceled -> failed
    assert resolve_post_ai_processing_status([], job_status="stopped") == "failed"
    assert resolve_post_ai_processing_status([], job_status="canceled") == "failed"


def test_redis_down_create_post_defers_pending_and_manual_detection_returns_503():
    user = SimpleNamespace(
        id=uuid.uuid4(),
        email="u@example.com",
        full_name="User",
        role="user",
        is_active=True,
    )
    created_post = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=user.id,
        title="Mất ví da",
        description="Ví đen",
        post_type=PostTypeEnum.lost,
        category_id=uuid.uuid4(),
        location_name="Quận 1",
        latitude=10.77,
        longitude=106.70,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        status=PostStatusEnum.active,
        created_at=datetime.now(timezone.utc),
    )

    mock_db = MagicMock()
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: user
    try:
        client = TestClient(app)
        with (
            patch("app.api.routes.posts.post_service.create_post", return_value=created_post),
            patch(
                "app.api.routes.posts.ai_job_queue.enqueue_post_pipeline",
                side_effect=RuntimeError("Redis offline"),
            ),
        ):
            r_post = client.post(
                "/api/posts?run_async=true",
                data={
                    "post_type": "lost",
                    "title": "Mất ví da",
                    "category_id": str(created_post.category_id),
                },
                files=[("files", ("test.jpg", _make_jpeg_bytes(), "image/jpeg"))],
            )
            assert r_post.status_code == 201
            body = r_post.json()
            assert body["ai_queue_backend"] == "deferred_pending"

        with (
            patch(
                "app.api.routes.detection.detection_service.assert_can_access_post_detection",
                return_value=created_post,
            ),
            patch(
                "app.api.routes.detection.ai_job_queue.enqueue_post_pipeline",
                side_effect=RuntimeError("Redis offline"),
            ),
        ):
            r_det = client.post(f"/api/detection/process-post/{created_post.id}?run_async=true")
            assert r_det.status_code == 503
    finally:
        app.dependency_overrides.clear()


def test_detection_skips_processing_cleans_crops_on_rollback_and_after_commit():
    img_processing = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=uuid.uuid4(),
        processing_status=ProcessingStatusEnum.processing,
        original_url="private://a.jpg",
    )
    mock_db = MagicMock()
    skip_res = detection_service.process_single_image(
        mock_db, img_processing, force_reprocess=False
    )
    assert skip_res["status"] == "skipped"

    # Khi db.commit thất bại sau khi upload crop mới -> dọn crop mới vừa tạo
    post_id = uuid.uuid4()
    img_err = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post_id,
        original_url="private://orig.jpg",
        blurred_url=None,
        thumbnail_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    fake_post = SimpleNamespace(
        id=post_id,
        title="Mất ví da đen",
        description="Ví da",
        category_id=None,
    )
    db_err = MagicMock()
    db_err.query.return_value.filter.return_value.first.return_value = fake_post
    db_err.query.return_value.filter.return_value.all.return_value = []
    # Lần commit 1 (processing) OK, lần 2 (sau khi tạo detected_object + crop) lỗi!
    db_err.commit.side_effect = [None, RuntimeError("DB write failed"), None]
    fake_det = SimpleNamespace(category="wallet", score=0.9, bbox=[10, 10, 50, 50])

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=_make_jpeg_bytes(),
        ),
        patch(
            "app.services.detection_service.storage_client.upload_bytes",
            return_value="new_crop.jpg",
        ),
        patch("app.services.detection_service.storage_client.delete_file") as mock_delete,
        patch("app.services.detection_service.dino_client.detect_objects", return_value=[fake_det]),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=SimpleNamespace(id=uuid.uuid4()),
        ),
    ):
        res_err = detection_service.process_single_image(db_err, img_err)
    assert res_err["status"] == "failed"
    mock_delete.assert_called_with("private://new_crop.jpg")


def test_ocr_deletes_old_blurred_after_commit_and_reuses_original_bytes_and_empty_crop():
    # 1. Nếu db.commit() fail trong redact_image_safely -> KHÔNG xóa old_blurred_url cũ
    img = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=uuid.uuid4(),
        original_url="private://card.jpg",
        blurred_url="https://example.supabase.co/storage/v1/object/public/lost-and-found/old_blur.jpg",
    )
    obj = SimpleNamespace(id=uuid.uuid4(), image_id=img.id, label="id card", bbox=None)
    post = SimpleNamespace(id=img.post_id, title="CCCD", description="CCCD", category_id=None)

    mock_db = MagicMock()
    q_objs = MagicMock()
    q_objs.filter.return_value.all.return_value = [obj]
    q_post = MagicMock()
    q_post.filter.return_value.first.return_value = post
    q_ocr = MagicMock()
    q_ocr.filter.return_value.all.return_value = []
    mock_db.query.side_effect = [q_objs, q_post, q_ocr]
    mock_db.commit.side_effect = RuntimeError("DB down")

    with (
        patch("app.services.ocr_service.redact_card_on_full_image", return_value=(b"blurbytes", 1)),
        patch("app.services.ocr_service.storage_client.upload_bytes", return_value="new_blur.jpg"),
        patch(
            "app.services.ocr_service.storage_client.get_file_url",
            return_value="https://example.supabase.co/storage/v1/object/public/lost-and-found/new_blur.jpg",
        ),
        patch("app.services.ocr_service.storage_client.delete_file") as mock_del,
    ):
        res = ocr_service.redact_image_safely(
            mock_db, img, original_bytes=_make_jpeg_bytes(), force_recompute=True
        )
    assert res["status"] == "failed"
    deleted_targets = [c.args[0] for c in mock_del.call_args_list]
    assert all("old_blur.jpg" not in t for t in deleted_targets)

    # 2. process_objects_safely truyền original_bytes cho full-frame object (bbox=None)
    ff_obj = SimpleNamespace(id=uuid.uuid4(), post_id=post.id, label="id card", bbox=None)
    raw = _make_jpeg_bytes()
    with patch.object(
        ocr_service, "process_detected_object", return_value=(None, "empty_text")
    ) as mock_pdo:
        ocr_service.process_objects_safely(
            MagicMock(), [ff_obj], post=post, category_name="documents", original_bytes=raw
        )
    assert mock_pdo.call_args.kwargs["crop_bytes"] == raw

    # 3. crop_text_polygon từ chối polygon cắt rỗng thay vì crash OpenCV
    blank = np.zeros((50, 50, 3), dtype=np.uint8)
    with pytest.raises(ValueError):
        local_crop_text_polygon(blank, [[100.0, 100.0], [110.0, 100.0], [110.0, 110.0]], pad=0)


def test_s3_lazy_init_no_network_on_construct_and_sets_timeouts():
    with patch("app.infrastructure.storage.s3.boto3.client") as mock_boto:
        store = S3Storage()
        # Không gọi boto3.client / head_bucket khi mới khởi tạo
        mock_boto.assert_not_called()

        # Chỉ khởi tạo khi truy cập .client lần đầu, kèm connect_timeout & read_timeout
        _ = store.client
        mock_boto.assert_called_once()
        cfg = mock_boto.call_args.kwargs["config"]
        assert cfg.connect_timeout == 5
        assert cfg.read_timeout == 15


def test_dino_client_retries_gdino_and_rotates_dinox_tokens():
    # 1. Grounding DINO retry khi lỗi tạm thời
    client_gdino = DinoClient(provider="grounding_dino", gdino_service_url="http://127.0.0.1:8001")
    fake_resp = MagicMock()
    fake_resp.__enter__.return_value.read.return_value = (
        b'{"objects":[{"category":"wallet","score":0.9,"bbox":[0,0,10,10]}]}'
    )
    with (
        patch(
            "app.ai.detection.dino_client.urllib.request.urlopen",
            side_effect=[urllib.error.URLError("temp fail"), fake_resp],
        ) as mock_open,
        patch("app.ai.detection.dino_client.time.sleep"),
    ):
        objs = client_gdino.detect_objects("data:image/jpeg;base64,AA==", "wallet", max_retries=2)
    assert len(objs) == 1
    assert mock_open.call_count == 2

    # 2. DINO-X xoay vòng token khi retry
    client_dx = DinoClient(provider="dinox")
    client_dx.tokens = ["tok_1", "tok_2"]
    client_dx.token = "tok_1"
    used_tokens: list[str] = []

    class _FakeConfig:
        def __init__(self, tok: str):
            self.token = tok
            used_tokens.append(tok)

    class _FakeTaskStatus:
        Success = "success"

    class _FakeTask:
        def __init__(self, api_path, api_body):
            self.status = _FakeTaskStatus.Success
            self.result = {"objects": [{"category": "wallet", "score": 0.9, "bbox": [1, 2, 3, 4]}]}

    call_idx = {"n": 0}

    class _FakeClient:
        def __init__(self, cfg):
            self.cfg = cfg

        def run_task(self, task):
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                raise RuntimeError("rate limit")

    fake_sdk = SimpleNamespace(Client=_FakeClient, Config=_FakeConfig)
    fake_base = SimpleNamespace(TaskStatus=_FakeTaskStatus)
    fake_v2 = SimpleNamespace(V2Task=_FakeTask)
    with (
        patch.dict(
            sys.modules,
            {
                "dds_cloudapi_sdk": fake_sdk,
                "dds_cloudapi_sdk.tasks": SimpleNamespace(base=fake_base, v2_task=fake_v2),
                "dds_cloudapi_sdk.tasks.base": fake_base,
                "dds_cloudapi_sdk.tasks.v2_task": fake_v2,
            },
        ),
        patch("app.ai.detection.dino_client.time.sleep"),
    ):
        res_dx = client_dx._detect_via_dinox("data:image/jpeg;base64,AA==", "wallet", max_retries=2)
    assert len(res_dx) == 1
    assert used_tokens == ["tok_1", "tok_2"]


def test_scorer_card_type_compatibility_and_semantic_gate_blocks_ocr_boost():
    # 1. Hai loại thẻ xung đột (cccd vs bank_card) -> KHÔNG được cộng điểm OCR
    cccd_ocr = {
        "card_type": "cccd",
        "holder_name_norm": "nguyen van a",
        "card_number_hash": "samehash",
        "card_number_last4": "1234",
        "ocr_confidence": 0.95,
    }
    bank_ocr = {
        "card_type": "bank_card",
        "holder_name_norm": "nguyen van a",
        "card_number_hash": "samehash",
        "card_number_last4": "1234",
        "ocr_confidence": 0.95,
    }
    ocr_eval = compute_card_ocr_score(cccd_ocr, bank_ocr)
    assert ocr_eval["identity_status"] == "neutral"
    assert ocr_eval["ocr_score"] is None

    # 2. Semantic mismatch (ví vs điện thoại) -> OCR boost KHÔNG ĐƯỢC đẩy vượt Semantic Gate
    scores = compute_match_scores(
        aggregated_image_score=0.80,
        lost_label="wallet",
        found_label="phone",
        lost_title="Mất ví da",
        found_title="Nhặt được điện thoại iPhone",
        lost_card_ocr={
            "card_type": "cccd",
            "holder_name_norm": "nguyen van a",
            "card_number_hash": "samehash",
            "ocr_confidence": 0.95,
        },
        found_card_ocr={
            "card_type": "cccd",
            "holder_name_norm": "nguyen van a",
            "card_number_hash": "samehash",
            "ocr_confidence": 0.95,
        },
    )
    assert scores["semantic_mismatch"] is True
    assert scores["total_score"] <= scores["raw_total_score"] * 0.35 + 1e-6
