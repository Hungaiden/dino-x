import io
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api import dependencies
from app.main import app
from app.services.detection_service import detection_service


def _fake_user(*, role: str = "user", user_id: uuid.UUID | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=user_id or uuid.uuid4(),
        email=f"{role}@example.com",
        full_name=f"Test {role}",
        role=role,
        is_active=True,
    )


def _make_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (64, 64), color=(220, 220, 220))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


ADMIN_ONLY_ENDPOINTS = [
    ("POST", f"/api/detection/process-image/{uuid.uuid4()}"),
    ("POST", "/api/detection/backfill"),
    ("GET", "/api/detection/stats"),
    ("GET", "/api/detection/feed"),
    ("GET", "/api/embeddings/stats"),
    ("POST", f"/api/embeddings/generate/{uuid.uuid4()}"),
    ("POST", "/api/embeddings/backfill"),
    ("GET", f"/api/embeddings/object/{uuid.uuid4()}"),
    ("POST", "/api/ocr/backfill"),
    ("POST", "/api/ocr/backfill-blur"),
    ("GET", "/api/matching/evaluate"),
    ("GET", "/api/matching/stats"),
    ("POST", "/api/matching/backfill"),
]


@pytest.mark.parametrize(("method", "path"), ADMIN_ONLY_ENDPOINTS)
def test_admin_only_ai_endpoints_require_auth_and_forbid_normal_user(method: str, path: str):
    mock_db = MagicMock()
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)

        # 1. Không token -> 401
        resp_unauth = client.request(method, path)
        assert resp_unauth.status_code == 401, (
            f"{method} {path} expected 401, got {resp_unauth.status_code}"
        )

        # 2. Đăng nhập với role='user' -> 403
        normal_user = _fake_user(role="user")
        app.dependency_overrides[dependencies.get_current_user] = lambda: normal_user
        resp_user = client.request(method, path)
        assert resp_user.status_code == 403, (
            f"{method} {path} expected 403 for user, got {resp_user.status_code}"
        )
    finally:
        app.dependency_overrides.clear()


def test_extract_card_ocr_requires_authenticated_user():
    app.dependency_overrides.clear()
    client = TestClient(app)
    resp = client.post(
        "/api/ocr/extract-card",
        files={"file": ("card.jpg", _make_jpeg_bytes(), "image/jpeg")},
    )
    assert resp.status_code == 401


def test_post_detection_routes_enforce_owner_or_admin_and_clamp_force_reprocess():
    post_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    stranger_id = uuid.uuid4()

    owner = _fake_user(role="user", user_id=owner_id)
    stranger = _fake_user(role="user", user_id=stranger_id)
    admin = _fake_user(role="admin")

    post_row = SimpleNamespace(
        id=post_id, user_id=owner_id, title="Mất ví", description=None, category_id=None
    )

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = post_row
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)

        # 1. Chưa đăng nhập -> 401 cho cả process-post và status
        assert client.post(f"/api/detection/process-post/{post_id}").status_code == 401
        assert client.get(f"/api/detection/status/{post_id}").status_code == 401

        # 2. Người lạ -> 403 cho cả process-post và status
        app.dependency_overrides[dependencies.get_current_user] = lambda: stranger
        assert client.post(f"/api/detection/process-post/{post_id}").status_code == 403
        assert client.get(f"/api/detection/status/{post_id}").status_code == 403

        # 3. Chủ bài gọi process-post?force_reprocess=true -> 200, NHƯNG bị ép force_reprocess=False
        app.dependency_overrides[dependencies.get_current_user] = lambda: owner
        with patch(
            "app.api.routes.detection.ai_job_queue.enqueue_post_pipeline",
            return_value={"job_id": "j1", "backend": "redis"},
        ) as mock_enq:
            resp_owner = client.post(f"/api/detection/process-post/{post_id}?force_reprocess=true")
        assert resp_owner.status_code == 200
        assert mock_enq.call_args.kwargs["force_reprocess"] is False

        # 4. Admin gọi process-post?force_reprocess=true -> 200 và giữ nguyên force_reprocess=True
        app.dependency_overrides[dependencies.get_current_user] = lambda: admin
        with patch(
            "app.api.routes.detection.ai_job_queue.enqueue_post_pipeline",
            return_value={"job_id": "j2", "backend": "redis"},
        ) as mock_enq_admin:
            resp_admin = client.post(f"/api/detection/process-post/{post_id}?force_reprocess=true")
        assert resp_admin.status_code == 200
        assert mock_enq_admin.call_args.kwargs["force_reprocess"] is True

        # 5. Chủ bài gọi status -> 200
        app.dependency_overrides[dependencies.get_current_user] = lambda: owner
        with patch(
            "app.api.routes.detection.detection_service.get_post_detection_status",
            return_value={
                "post_id": str(post_id),
                "post_title": "Mất ví",
                "images": [],
                "detected_objects": [],
            },
        ):
            assert client.get(f"/api/detection/status/{post_id}").status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_detection_feed_filters_active_posts_and_applies_status_filter_before_pagination():
    mock_db = MagicMock()
    q = MagicMock()
    q.filter.return_value = q
    q.order_by.return_value = q
    q.offset.return_value = q
    q.limit.return_value = q
    q.all.return_value = []
    mock_db.query.return_value = q

    res = detection_service.get_detection_feed(
        mock_db, status_filter="failed_only", skip=10, limit=5
    )
    assert res == []
    # Phải gọi `.filter(...)` ít nhất 2 lần TRƯỚC `.offset().limit()`:
    # 1) Post.status == PostStatusEnum.active
    # 2) EXISTS filter cho status_filter="failed_only"
    assert q.filter.call_count >= 2
    q.offset.assert_called_once_with(10)
    q.limit.assert_called_once_with(5)
