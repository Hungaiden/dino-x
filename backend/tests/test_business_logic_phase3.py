import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.api import dependencies
from app.core.security import create_access_token
from app.main import app
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum
from app.schemas.admin import AdminReportPostSummary
from app.services.admin_service import admin_service
from app.services.auth_service import EmailAlreadyRegisteredError, auth_service
from app.services.category_service import CategoryAlreadyExistsError, category_service
from app.services.matching_service import matching_service
from app.services.post_service import post_service


def test_admin_report_post_summary_preserves_raw_and_blurred_image_urls():
    summary = AdminReportPostSummary(
        id=str(uuid.uuid4()),
        title="Nhặt được CCCD",
        post_type="found",
        status="active",
        raw_image_urls=["https://cdn.example.com/raw.jpg"],
        blurred_image_urls=["https://cdn.example.com/blur.jpg"],
    )
    dumped = summary.model_dump()
    assert dumped["raw_image_urls"] == ["https://cdn.example.com/raw.jpg"]
    assert dumped["blurred_image_urls"] == ["https://cdn.example.com/blur.jpg"]


def test_csv_export_neutralizes_excel_formula_injection():
    db = MagicMock()
    post = SimpleNamespace(
        id=uuid.uuid4(),
        post_type=PostTypeEnum.lost,
        status=PostStatusEnum.active,
        title='=HYPERLINK("http://evil.com","Click")',
        category_id=None,
        location_name="+SUM(A1:A2)",
        user_id=None,
        event_time=None,
        created_at=datetime.now(timezone.utc),
    )
    db.query.return_value.order_by.return_value.all.return_value = [post]
    with patch("app.services.admin_service.user_repo.get_by_ids", return_value={}):
        csv_text = admin_service.export_posts_csv(db)

    assert "'=HYPERLINK" in csv_text
    assert "'+SUM(A1:A2)" in csv_text


def test_regular_owner_cannot_reopen_closed_post():
    db = MagicMock()
    owner_id = uuid.uuid4()
    owner = SimpleNamespace(id=owner_id, role="user")
    post = SimpleNamespace(id=uuid.uuid4(), user_id=owner_id, status=PostStatusEnum.closed)
    db.query.return_value.filter.return_value.first.return_value = post

    with pytest.raises(PermissionError):
        post_service.update_post_status(
            db, post.id, current_user=owner, status=PostStatusEnum.active
        )


def test_public_cannot_query_closed_posts_list_or_detail():
    mock_db = MagicMock()
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        resp = client.get("/api/posts?status=closed")
        assert resp.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_get_post_matches_returns_401_when_unauthenticated():
    client = TestClient(app)
    resp = client.get(f"/api/matching/post/{uuid.uuid4()}")
    assert resp.status_code == 401


def test_confirm_match_rejects_inactive_posts_and_resolve_closes_other_confirmed_matches():
    db = MagicMock()
    lost_uid = uuid.uuid4()
    found_uid = uuid.uuid4()
    lost_user = SimpleNamespace(id=lost_uid, role="user")
    match_id = uuid.uuid4()

    closed_lost = SimpleNamespace(id=uuid.uuid4(), user_id=lost_uid, status=PostStatusEnum.closed)
    active_found = SimpleNamespace(id=uuid.uuid4(), user_id=found_uid, status=PostStatusEnum.active)
    rec = SimpleNamespace(
        id=match_id,
        lost_post_id=closed_lost.id,
        found_post_id=active_found.id,
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        found_confirmed=False,
        confirmed_at=None,
        verification_note=None,
    )

    with (
        patch.object(
            matching_service,
            "_load_match_and_posts",
            return_value=(rec, closed_lost, active_found),
        ),
        pytest.raises(ValueError),
    ):
        matching_service.confirm_match(db, match_id, current_user=lost_user)

    # Now test resolve_match closes BOTH other pending AND other confirmed matches
    active_lost = SimpleNamespace(id=uuid.uuid4(), user_id=lost_uid, status=PostStatusEnum.active)
    confirmed_rec = SimpleNamespace(
        id=match_id,
        lost_post_id=active_lost.id,
        found_post_id=active_found.id,
        status=MatchStatusEnum.confirmed,
        lost_confirmed=True,
        found_confirmed=True,
    )
    other_confirmed = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=uuid.uuid4(),
        found_post_id=active_found.id,
        status=MatchStatusEnum.confirmed,
        lost_confirmed=True,
        found_confirmed=True,
    )
    db.query.return_value.filter.return_value.all.return_value = [other_confirmed]

    with patch.object(
        matching_service,
        "_load_match_and_posts",
        return_value=(confirmed_rec, active_lost, active_found),
    ):
        res = matching_service.resolve_match(db, match_id, current_user=lost_user)

    assert res["resolved"] is True
    assert other_confirmed.status == MatchStatusEnum.rejected
    assert other_confirmed.lost_confirmed is False
    assert other_confirmed.found_confirmed is False


def test_admin_owner_can_reset_match_to_pending():
    db = MagicMock()
    admin_uid = uuid.uuid4()
    admin_user = SimpleNamespace(id=admin_uid, role="admin")
    lost_post = SimpleNamespace(id=uuid.uuid4(), user_id=admin_uid, status=PostStatusEnum.active)
    found_post = SimpleNamespace(
        id=uuid.uuid4(), user_id=uuid.uuid4(), status=PostStatusEnum.active
    )
    rec = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lost_post.id,
        found_post_id=found_post.id,
        status=MatchStatusEnum.confirmed,
        lost_confirmed=True,
        found_confirmed=True,
        confirmed_at=datetime.now(timezone.utc),
    )

    with patch.object(
        matching_service, "_load_match_and_posts", return_value=(rec, lost_post, found_post)
    ):
        res = matching_service.update_match_status(
            db, rec.id, MatchStatusEnum.pending, current_user=admin_user
        )

    assert res["status"] == MatchStatusEnum.pending
    assert rec.lost_confirmed is False
    assert rec.found_confirmed is False


def test_change_password_increments_token_version_and_invalidates_old_jwt():
    db = MagicMock()
    uid = uuid.uuid4()
    user = SimpleNamespace(
        id=uid,
        role="user",
        is_active=True,
        password_hash=None,
        token_version=1,
    )
    from app.core.security import hash_password

    user.password_hash = hash_password("oldpass123")
    old_token = create_access_token(subject=str(uid), role="user", token_version=1)

    auth_service.change_password(db, user, current_password="oldpass123", new_password="newpass456")
    assert user.token_version == 2

    app.dependency_overrides[dependencies.get_db] = lambda: db
    try:
        client = TestClient(app)
        with patch("app.api.dependencies.user_repo.get", return_value=user):
            resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"})
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_register_and_category_create_handle_integrity_error_as_conflict():
    db = MagicMock()
    db.commit.side_effect = IntegrityError("dup", {}, Exception("unique violation"))

    with (
        patch("app.services.auth_service.user_repo.get_by_email", return_value=None),
        patch("app.services.auth_service.user_repo.create_user", return_value=MagicMock()),
        pytest.raises(EmailAlreadyRegisteredError),
    ):
        auth_service.register(
            db, email="dup@hust.edu.vn", password="password123", full_name="Dup User"
        )

    db2 = MagicMock()
    db2.query.return_value.filter.return_value.first.return_value = None
    db2.commit.side_effect = IntegrityError("dup", {}, Exception("unique violation"))
    with pytest.raises(CategoryAlreadyExistsError):
        category_service.create_category(db2, name="wallet", name_vi="Ví")
