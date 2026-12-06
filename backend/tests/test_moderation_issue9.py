import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api import dependencies
from app.main import app
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum
from app.services.admin_service import admin_service
from app.services.post_service import post_service


def _fake_user(*, role: str = "user", user_id: uuid.UUID | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=user_id or uuid.uuid4(),
        email=f"{role}@example.com",
        full_name=f"Test {role}",
        role=role,
        is_active=True,
    )


def _fake_post(
    *, user_id: uuid.UUID, status: PostStatusEnum = PostStatusEnum.closed
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        user_id=user_id,
        title="Bài bị ẩn",
        description="Mô tả",
        post_type=PostTypeEnum.found,
        status=status,
        category_id=None,
        location_name="Hà Nội",
        latitude=21.0,
        longitude=105.8,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=None,
        updated_at=None,
    )


def test_list_posts_forbids_status_closed_for_non_admin():
    mock_db = MagicMock()
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)

        # 1. Khách vãng lai hỏi ?status=closed -> 403
        assert client.get("/api/posts?status=closed").status_code == 403

        # 2. User thường hỏi ?status=closed -> 403
        app.dependency_overrides[dependencies.get_current_user] = lambda: _fake_user(role="user")
        app.dependency_overrides[dependencies.get_optional_current_user] = lambda: _fake_user(
            role="user"
        )
        assert client.get("/api/posts?status=closed").status_code == 403

        # 3. Admin hỏi ?status=closed -> 200
        admin = _fake_user(role="admin")
        app.dependency_overrides[dependencies.get_optional_current_user] = lambda: admin
        with patch(
            "app.api.routes.posts.post_service.list_posts",
            return_value={"total": 0, "skip": 0, "limit": 20, "items": []},
        ):
            assert client.get("/api/posts?status=closed").status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_closed_post_detail_returns_404_for_stranger_and_200_for_owner_or_admin():
    owner_id = uuid.uuid4()
    owner = _fake_user(role="user", user_id=owner_id)
    stranger = _fake_user(role="user")
    admin = _fake_user(role="admin")
    closed_post = _fake_post(user_id=owner_id, status=PostStatusEnum.closed)

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = closed_post

    # 1. Khách chưa đăng nhập -> LookupError (404)
    with pytest.raises(LookupError):
        post_service.get_post_detail(mock_db, closed_post.id, current_user=None)

    # 2. Người lạ -> LookupError (404)
    with pytest.raises(LookupError):
        post_service.get_post_detail(mock_db, closed_post.id, current_user=stranger)

    # 3. Route matches cho bài closed với người lạ -> LookupError (404)
    with pytest.raises(LookupError):
        post_service.get_post_route_matches(mock_db, closed_post.id, current_user=stranger)

    # 4. Chủ bài & Admin vẫn xem được chi tiết bài closed
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        app.dependency_overrides[dependencies.get_optional_current_user] = lambda: stranger
        assert client.get(f"/api/posts/{closed_post.id}").status_code == 404

        for viewer in (owner, admin):
            mock_db_ok = MagicMock()
            mock_db_ok.query.return_value.filter.return_value.first.return_value = closed_post
            mock_db_ok.query.return_value.filter.return_value.order_by.return_value.all.return_value = []
            with (
                patch(
                    "app.services.post_service.detected_object_repo.get_by_post_id", return_value=[]
                ),
                patch("app.services.post_service.card_ocr_repo.get_by_post_id", return_value=[]),
                patch("app.services.post_service.user_repo.get", return_value=owner),
                patch(
                    "app.services.post_service.ai_job_queue.get_post_job_status", return_value=None
                ),
            ):
                detail = post_service.get_post_detail(
                    mock_db_ok, closed_post.id, current_user=viewer
                )
            assert detail["status"] == PostStatusEnum.closed
    finally:
        app.dependency_overrides.clear()


def test_owner_cannot_reopen_edit_relocate_or_delete_closed_post_but_admin_can():
    owner_id = uuid.uuid4()
    owner = _fake_user(role="user", user_id=owner_id)
    admin = _fake_user(role="admin")
    closed_post = _fake_post(user_id=owner_id, status=PostStatusEnum.closed)

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = closed_post

    # Chủ bài KHÔNG được mở lại, sửa, đổi vị trí, hoặc xóa bài closed -> PermissionError (403)
    with pytest.raises(PermissionError):
        post_service.update_post_status(
            mock_db, closed_post.id, current_user=owner, status=PostStatusEnum.active
        )
    with pytest.raises(PermissionError):
        post_service.update_post(mock_db, closed_post.id, current_user=owner, title="Sửa tiêu đề")
    with pytest.raises(PermissionError):
        post_service.update_post_location(
            mock_db, closed_post.id, current_user=owner, location_name="Nơi khác"
        )
    with pytest.raises(PermissionError):
        post_service.delete_post(mock_db, closed_post.id, current_user=owner)

    # Admin ĐƯỢC PHÉP mở lại bài closed
    reopened = post_service.update_post_status(
        mock_db, closed_post.id, current_user=admin, status=PostStatusEnum.active
    )
    assert reopened.status == PostStatusEnum.active


def test_report_validation_blocks_closed_post_self_report_and_duplicate_pending():
    owner_id = uuid.uuid4()
    owner = _fake_user(role="user", user_id=owner_id)
    other = _fake_user(role="user")

    closed_post = _fake_post(user_id=owner_id, status=PostStatusEnum.closed)
    active_post = _fake_post(user_id=owner_id, status=PostStatusEnum.active)

    mock_db = MagicMock()
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)

        # 1. Báo cáo bài đã closed -> 404
        mock_db.query.return_value.filter.return_value.first.return_value = closed_post
        app.dependency_overrides[dependencies.get_current_user] = lambda: other
        resp_closed = client.post(
            f"/api/posts/{closed_post.id}/report",
            json={"reason": "spam"},
        )
        assert resp_closed.status_code == 404

        # 2. Tự báo cáo bài của chính mình -> 400
        mock_db.query.return_value.filter.return_value.first.return_value = active_post
        app.dependency_overrides[dependencies.get_current_user] = lambda: owner
        resp_self = client.post(
            f"/api/posts/{active_post.id}/report",
            json={"reason": "spam"},
        )
        assert resp_self.status_code == 400

        # 3. Báo cáo trùng khi đã có report pending của chính user đó -> 409
        existing_pending_report = SimpleNamespace(id=uuid.uuid4(), status="pending")
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            active_post,
            existing_pending_report,
        ]
        app.dependency_overrides[dependencies.get_current_user] = lambda: other
        resp_dup = client.post(
            f"/api/posts/{active_post.id}/report",
            json={"reason": "spam"},
        )
        assert resp_dup.status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_hide_post_and_bulk_close_reject_pending_matches_and_close_sibling_reports():
    admin = _fake_user(role="admin")
    post_id = uuid.uuid4()
    report_id = uuid.uuid4()

    report = SimpleNamespace(
        id=report_id,
        post_id=post_id,
        status="pending",
        reviewed_by=None,
        reviewed_at=None,
    )
    post = SimpleNamespace(id=post_id, status=PostStatusEnum.active)

    mock_db = MagicMock()
    q_report = MagicMock()
    q_report.filter.return_value.first.return_value = report

    q_post = MagicMock()
    q_post.filter.return_value.first.return_value = post

    q_matches = MagicMock()
    q_matches.filter.return_value.update.return_value = 2

    q_other_reports = MagicMock()
    q_other_reports.filter.return_value = q_other_reports
    q_other_reports.update.return_value = 3

    mock_db.query.side_effect = [q_report, q_post, q_matches, q_other_reports]

    res = admin_service.review_report(mock_db, report_id, admin_user=admin, action="hide_post")
    assert res["status"] == "resolved_hidden"
    assert post.status == PostStatusEnum.closed
    # Phải chuyển các MatchResult pending -> rejected & reset cờ confirm
    match_update_payload = q_matches.filter.return_value.update.call_args[0][0]
    assert MatchStatusEnum.rejected in match_update_payload.values()
    assert False in match_update_payload.values()
    # Phải đóng các PostReport pending khác của cùng bài đăng
    q_other_reports.update.assert_called_once()

    # Kiểm chứng bulk_update_post_status(..., closed) cũng cascade đóng match pending & report pending
    mock_db_bulk = MagicMock()
    q_bulk_affected = MagicMock()
    q_bulk_affected.filter.return_value.all.return_value = [post]
    q_bulk_posts = MagicMock()
    q_bulk_posts.filter.return_value.update.return_value = 1
    q_bulk_matches = MagicMock()
    q_bulk_reports = MagicMock()
    q_bulk_reports.filter.return_value = q_bulk_reports
    mock_db_bulk.query.side_effect = [
        q_bulk_affected,
        q_bulk_posts,
        q_bulk_matches,
        q_bulk_reports,
    ]

    bulk_res = admin_service.bulk_update_post_status(
        mock_db_bulk, post_ids=[post_id], status=PostStatusEnum.closed, admin_user=admin
    )
    assert bulk_res["updated_count"] == 1
    q_bulk_matches.filter.return_value.update.assert_called_once()
    q_bulk_reports.update.assert_called_once()


def test_closed_post_ocr_results_returns_404_for_stranger_and_200_for_owner_or_admin():
    from app.services.ocr_service import ocr_service

    owner_id = uuid.uuid4()
    owner = _fake_user(role="user", user_id=owner_id)
    stranger = _fake_user(role="user")
    admin = _fake_user(role="admin")
    closed_post = _fake_post(user_id=owner_id, status=PostStatusEnum.closed)

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = closed_post

    with pytest.raises(LookupError):
        ocr_service.get_post_ocr_results(mock_db, closed_post.id, current_user=None)

    with pytest.raises(LookupError):
        ocr_service.get_post_ocr_results(mock_db, closed_post.id, current_user=stranger)

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        app.dependency_overrides[dependencies.get_optional_current_user] = lambda: stranger
        assert client.get(f"/api/ocr/posts/{closed_post.id}").status_code == 404

        for viewer in (owner, admin):
            app.dependency_overrides[dependencies.get_optional_current_user] = lambda v=viewer: v
            with patch("app.services.ocr_service.card_ocr_repo.get_by_post_id", return_value=[]):
                resp = client.get(f"/api/ocr/posts/{closed_post.id}")
            assert resp.status_code == 200
            assert resp.json()["total"] == 0
    finally:
        app.dependency_overrides.clear()
