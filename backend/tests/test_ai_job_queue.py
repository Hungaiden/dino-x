import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.api.routes.posts import create_post
from app.models.enums import PostStatusEnum, PostTypeEnum, ProcessingStatusEnum


def test_config_exposes_redis_queue_settings():
    from app.core.config import settings

    assert settings.QUEUE_BACKEND in {"redis", "background_tasks", "auto"}
    assert settings.REDIS_URL.startswith("redis://")
    assert settings.AI_QUEUE_NAME
    assert settings.AI_JOB_TIMEOUT_SECONDS > 0
    assert settings.AI_JOB_MAX_RETRIES >= 1


def test_ai_job_queue_enqueues_to_redis_rq_when_configured():
    from app.infrastructure.queue.redis_queue import AIJobQueue
    from app.infrastructure.queue.tasks import run_post_ai_pipeline_job

    post_id = uuid.uuid4()
    fake_job = MagicMock()
    fake_job.id = f"post-ai-{post_id}"
    fake_queue = MagicMock()
    fake_queue.enqueue.return_value = fake_job
    fake_conn = MagicMock()

    manager = AIJobQueue(backend="redis", redis_url="redis://127.0.0.1:6379/0")

    with (
        patch.object(manager, "_get_connection", return_value=fake_conn),
        patch.object(manager, "_get_queue", return_value=fake_queue),
    ):
        result = manager.enqueue_post_pipeline(post_id, run_matching=True, force_reprocess=False)

    fake_conn.ping.assert_called_once()
    fake_queue.enqueue.assert_called_once()
    enqueue_args = fake_queue.enqueue.call_args
    assert enqueue_args.args[0] is run_post_ai_pipeline_job
    assert enqueue_args.args[1] == str(post_id)
    assert enqueue_args.kwargs["job_id"] == f"post-ai-{post_id}"
    assert enqueue_args.kwargs["force_reprocess"] is False
    assert enqueue_args.kwargs["run_matching"] is True
    assert enqueue_args.kwargs["retry"].max >= 1
    assert result == {"job_id": f"post-ai-{post_id}", "backend": "redis"}


def test_ai_job_queue_raises_in_strict_redis_mode_when_redis_offline():
    from app.infrastructure.queue.redis_queue import AIJobQueue

    post_id = uuid.uuid4()
    manager = AIJobQueue(backend="redis", redis_url="redis://127.0.0.1:6379/0")
    fake_conn = MagicMock()
    fake_conn.ping.side_effect = ConnectionError("Redis offline")

    with (
        patch.object(manager, "_get_connection", return_value=fake_conn),
        pytest.raises(RuntimeError, match="Redis"),
    ):
        manager.enqueue_post_pipeline(post_id, background_tasks=MagicMock())


def test_ai_job_queue_auto_mode_falls_back_to_background_tasks_when_redis_offline():
    from app.infrastructure.queue.redis_queue import AIJobQueue

    post_id = uuid.uuid4()
    mock_bg = MagicMock()
    manager = AIJobQueue(backend="auto", redis_url="redis://127.0.0.1:6379/0")
    fake_conn = MagicMock()
    fake_conn.ping.side_effect = ConnectionError("Connection refused")

    with patch.object(manager, "_get_connection", return_value=fake_conn):
        result = manager.enqueue_post_pipeline(
            post_id,
            background_tasks=mock_bg,
            force_reprocess=True,
            run_matching=True,
        )

    mock_bg.add_task.assert_called_once()
    assert result["backend"] == "background_tasks"
    assert result["job_id"] == f"bg-{post_id}"


def test_ai_job_queue_background_tasks_mode_skips_redis():
    from app.infrastructure.queue.redis_queue import AIJobQueue

    post_id = uuid.uuid4()
    mock_bg = MagicMock()
    manager = AIJobQueue(backend="background_tasks")

    with patch.object(manager, "_get_connection") as mock_conn:
        result = manager.enqueue_post_pipeline(post_id, background_tasks=mock_bg)

    mock_conn.assert_not_called()
    mock_bg.add_task.assert_called_once()
    assert result["backend"] == "background_tasks"


def test_resolve_post_ai_processing_status_prioritizes_active_job_and_image_states():
    from app.services.post_service import resolve_post_ai_processing_status

    completed_imgs = [SimpleNamespace(processing_status=ProcessingStatusEnum.completed)]
    pending_imgs = [SimpleNamespace(processing_status=ProcessingStatusEnum.pending)]
    failed_imgs = [SimpleNamespace(processing_status=ProcessingStatusEnum.failed)]

    # Job still queued/started in Redis even if images already marked completed (matching still running)
    assert resolve_post_ai_processing_status(completed_imgs, job_status="queued") == "pending"
    assert resolve_post_ai_processing_status(completed_imgs, job_status="started") == "processing"
    assert resolve_post_ai_processing_status(completed_imgs, job_status="failed") == "failed"
    assert resolve_post_ai_processing_status(completed_imgs, job_status="finished") == "completed"

    # When Redis has no active job record, derive from DB image statuses
    assert resolve_post_ai_processing_status(pending_imgs, job_status=None) == "pending"
    assert resolve_post_ai_processing_status(failed_imgs, job_status=None) == "failed"
    assert resolve_post_ai_processing_status(completed_imgs, job_status=None) == "completed"
    assert resolve_post_ai_processing_status([], job_status=None) == "completed"


def test_create_post_run_async_enqueues_via_ai_job_queue():
    mock_db = MagicMock()
    mock_bg = MagicMock()
    post_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    user_id = uuid.uuid4()

    fake_user = MagicMock(id=user_id, role="user")
    fake_post = MagicMock(
        id=post_id,
        user_id=user_id,
        title="Mất thẻ sinh viên PTIT",
        description="Rơi gần cổng trường",
        post_type=PostTypeEnum.lost,
        category_id=cat_id,
        location_name="PTIT Hà Đông",
        latitude=20.98,
        longitude=105.78,
        radius_meters=300.0,
        route_points=None,
        event_time=datetime.now(timezone.utc),
        status=PostStatusEnum.active,
        created_at=datetime.now(timezone.utc),
    )
    dummy_file = MagicMock()
    dummy_file.filename = "card.jpg"

    with (
        patch("app.api.routes.posts.post_service.create_post", return_value=fake_post),
        patch(
            "app.api.routes.posts.ai_job_queue.enqueue_post_pipeline",
            return_value={"job_id": f"post-ai-{post_id}", "backend": "redis"},
        ) as mock_enqueue,
        patch("app.api.routes.posts.detection_service.process_post_images") as mock_sync_proc,
    ):
        resp = create_post(
            background_tasks=mock_bg,
            post_type=PostTypeEnum.lost,
            title="Mất thẻ sinh viên PTIT",
            category_id=cat_id,
            description="Rơi gần cổng trường",
            location_name="PTIT Hà Đông",
            event_time=None,
            run_async=True,
            run_matching=True,
            files=[dummy_file],
            current_user=fake_user,
            db=mock_db,
        )

    mock_sync_proc.assert_not_called()
    mock_enqueue.assert_called_once_with(
        post_id,
        background_tasks=mock_bg,
        run_matching=True,
    )
    assert resp["ai_job_id"] == f"post-ai-{post_id}"
    assert resp["ai_queue_backend"] == "redis"
    assert resp["pipeline_results"] is None


def test_build_post_job_id_is_valid_for_real_rq_job_creation():
    from rq import Queue

    from app.infrastructure.queue.redis_queue import AIJobQueue
    from app.infrastructure.queue.tasks import run_post_ai_pipeline_job

    post_id = uuid.uuid4()
    job_id = AIJobQueue.build_post_job_id(post_id)
    queue = Queue(name="ai_pipeline", connection=MagicMock())
    job = queue.create_job(
        run_post_ai_pipeline_job,
        args=(str(post_id),),
        job_id=job_id,
    )
    assert job.id == f"post-ai-{post_id}"
