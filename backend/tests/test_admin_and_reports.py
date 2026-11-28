import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api import dependencies
from app.main import app
from app.models.enums import PostStatusEnum
from app.services.admin_service import admin_service


def _fake_user(role: str = "user") -> MagicMock:
    u = MagicMock()
    u.id = uuid.uuid4()
    u.email = f"{role}@hust.edu.vn"
    u.full_name = "Admin User" if role == "admin" else "Normal User"
    u.phone = "0912345678"
    u.role = role
    u.is_active = True
    u.created_at = datetime.now(timezone.utc)
    return u


def test_admin_endpoints_forbid_non_admin_user():
    mock_db = MagicMock()
    normal_user = _fake_user(role="user")
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: normal_user
    try:
        client = TestClient(app)
        assert client.get("/api/admin/overview").status_code == 403
        assert client.get("/api/admin/users").status_code == 403
        assert client.get("/api/admin/reports").status_code == 403
        assert (
            client.post("/api/categories", json={"name": "test_cat", "name_vi": "Thử"}).status_code
            == 403
        )
    finally:
        app.dependency_overrides.clear()


def test_create_post_report_endpoint_and_admin_review_hides_post():
    mock_db = MagicMock()
    reporter = _fake_user(role="user")
    admin = _fake_user(role="admin")
    post_id = uuid.uuid4()
    report_id = uuid.uuid4()

    fake_report = MagicMock()
    fake_report.id = report_id
    fake_report.post_id = post_id
    fake_report.reporter_id = reporter.id
    fake_report.reason = "pii_exposure"
    fake_report.details = "Lộ số CCCD trên ảnh"
    fake_report.status = "pending"
    fake_report.created_at = datetime.now(timezone.utc)

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: reporter
    try:
        client = TestClient(app)
        with patch(
            "app.api.routes.posts.admin_service.create_post_report", return_value=fake_report
        ):
            resp = client.post(
                f"/api/posts/{post_id}/report",
                json={"reason": "pii_exposure", "details": "Lộ số CCCD trên ảnh"},
            )
        assert resp.status_code == 201
        assert resp.json()["reason"] == "pii_exposure"
        assert resp.json()["status"] == "pending"
    finally:
        app.dependency_overrides.clear()

    # Admin reviews report with action=hide_post -> closes post and marks report resolved_hidden
    fake_post = MagicMock()
    fake_post.id = post_id
    fake_post.status = PostStatusEnum.active
    mock_db.query.return_value.filter.return_value.first.side_effect = [fake_report, fake_post]
    res = admin_service.review_report(mock_db, report_id, admin_user=admin, action="hide_post")
    assert res["status"] == "resolved_hidden"
    assert fake_post.status == PostStatusEnum.closed
    assert fake_report.reviewed_by == admin.id


def test_admin_update_user_prevents_self_lock_and_updates_target_user():
    mock_db = MagicMock()
    admin = _fake_user(role="admin")
    target = _fake_user(role="user")

    mock_db.query.return_value.filter.return_value.first.return_value = admin
    with pytest.raises(ValueError):
        admin_service.update_user(mock_db, admin.id, admin_user=admin, is_active=False)

    mock_db.query.return_value.filter.return_value.first.return_value = target
    updated = admin_service.update_user(
        mock_db, target.id, admin_user=admin, role="admin", is_active=False
    )
    assert updated.role == "admin"
    assert updated.is_active is False


def test_admin_category_crud_endpoints():
    mock_db = MagicMock()
    admin = _fake_user(role="admin")
    cat = MagicMock()
    cat.id = uuid.uuid4()
    cat.name = "pet"
    cat.name_vi = "Thú cưng"
    cat.icon = "paw-print"

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: admin
    try:
        client = TestClient(app)
        with patch("app.api.routes.categories.category_service.create_category", return_value=cat):
            c_resp = client.post(
                "/api/categories",
                json={"name": "pet", "name_vi": "Thú cưng", "icon": "paw-print"},
            )
        assert c_resp.status_code == 201
        assert c_resp.json()["name"] == "pet"

        with patch("app.api.routes.categories.category_service.update_category", return_value=cat):
            u_resp = client.patch(f"/api/categories/{cat.id}", json={"name_vi": "Thú cưng nhỏ"})
        assert u_resp.status_code == 200

        with patch("app.api.routes.categories.category_service.delete_category", return_value=True):
            d_resp = client.delete(f"/api/categories/{cat.id}")
        assert d_resp.status_code == 200
        assert d_resp.json()["deleted"] is True
    finally:
        app.dependency_overrides.clear()


def test_admin_export_posts_csv_endpoint():
    mock_db = MagicMock()
    admin = _fake_user(role="admin")
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: admin
    try:
        client = TestClient(app)
        with patch(
            "app.api.routes.admin.admin_service.export_posts_csv",
            return_value="\ufeffid,title,post_type,status\n1,Vi da,lost,active\n",
        ):
            resp = client.get("/api/admin/export/posts.csv")
        assert resp.status_code == 200
        assert "text/csv" in resp.headers["content-type"]
        assert "Vi da" in resp.text
    finally:
        app.dependency_overrides.clear()
