from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.api import dependencies
from app.main import app
from app.models.enums import MatchStatusEnum, NotificationTypeEnum, PostStatusEnum, PostTypeEnum
from app.models.notification import Notification
from app.services.admin_service import admin_service
from app.services.matching_service import matching_service
from app.services.notification_service import notification_service
from app.services.post_service import post_service


class _CapturingDB:
    def __init__(self):
        self.added: list[object] = []
        self.committed = False

    def add(self, obj):
        self.added.append(obj)

    def commit(self):
        self.committed = True

    def refresh(self, obj):
        return obj


def _make_user(name: str = "User", role: str = "user") -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        full_name=name,
        email=f"{name.lower().replace(' ', '')}@example.com",
        phone="0901234567",
        role=role,
        is_active=True,
    )


def _make_post(
    *,
    user_id: uuid.UUID,
    post_type: PostTypeEnum,
    title: str,
    status: PostStatusEnum = PostStatusEnum.active,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        user_id=user_id,
        post_type=post_type,
        title=title,
        status=status,
    )


def test_notify_match_suggested_only_notifies_lost_owner_and_skips_self():
    db = _CapturingDB()
    lost_owner = _make_user("Lost Owner")
    found_owner = _make_user("Found Owner")
    lost_post = _make_post(user_id=lost_owner.id, post_type=PostTypeEnum.lost, title="Ví da nâu")
    found_post = _make_post(
        user_id=found_owner.id, post_type=PostTypeEnum.found, title="Nhặt được ví da"
    )
    match_id = uuid.uuid4()

    notif = notification_service.notify_match_suggested(
        db,
        lost_post=lost_post,
        found_post=found_post,
        match_id=match_id,
        total_score=0.82,
    )

    assert notif is not None
    assert notif.user_id == lost_owner.id
    assert notif.type == NotificationTypeEnum.match_suggested.value
    assert notif.link == f"/posts/{lost_post.id}"
    assert notif.dedupe_key == f"match_suggested:{lost_post.id}:{found_post.id}"
    assert "82%" in notif.message

    # Same owner -> skip self-notification
    self_found = _make_post(
        user_id=lost_owner.id, post_type=PostTypeEnum.found, title="Bài nhặt tự đăng"
    )
    skipped = notification_service.notify_match_suggested(
        db,
        lost_post=lost_post,
        found_post=self_found,
        match_id=uuid.uuid4(),
        total_score=0.91,
    )
    assert skipped is None


def test_confirm_match_sends_claim_received_then_match_confirmed_without_duplicate():
    lost_owner = _make_user("Người Mất")
    found_owner = _make_user("Người Nhặt")
    lost_post = _make_post(user_id=lost_owner.id, post_type=PostTypeEnum.lost, title="Mất laptop")
    found_post = _make_post(
        user_id=found_owner.id, post_type=PostTypeEnum.found, title="Nhặt được laptop"
    )
    match_rec = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lost_post.id,
        found_post_id=found_post.id,
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        found_confirmed=False,
        confirmed_at=None,
        verification_note=None,
    )
    db = _CapturingDB()

    with (
        patch.object(
            matching_service,
            "_load_match_and_posts",
            return_value=(match_rec, lost_post, found_post),
        ),
        patch("app.services.matching_service.user_repo.get_by_ids", return_value={}),
    ):
        # 1. Lost owner sends claim with verification note -> notifies found owner
        matching_service.confirm_match(
            db,
            match_rec.id,
            current_user=lost_owner,
            verification_note="Có sticker mèo màu vàng dưới đáy máy",
        )
        assert len(db.added) == 1
        first_notif = db.added[0]
        assert isinstance(first_notif, Notification)
        assert first_notif.user_id == found_owner.id
        assert first_notif.type == NotificationTypeEnum.claim_received.value
        assert "sticker mèo màu vàng" in first_notif.message
        assert first_notif.link == f"/my-posts?tab=matches&match={match_rec.id}"

        # 2. Lost owner clicks confirm again -> NO duplicate claim_received
        matching_service.confirm_match(db, match_rec.id, current_user=lost_owner)
        assert len(db.added) == 1

        # 3. Found owner approves -> match becomes confirmed and notifies lost owner
        matching_service.confirm_match(db, match_rec.id, current_user=found_owner)
        assert len(db.added) == 2
        second_notif = db.added[1]
        assert isinstance(second_notif, Notification)
        assert second_notif.user_id == lost_owner.id
        assert second_notif.type == NotificationTypeEnum.match_confirmed.value
        assert second_notif.link == f"/my-posts?tab=matches&match={match_rec.id}"


def test_reject_match_only_notifies_when_previously_claimed():
    lost_owner = _make_user("Người Mất")
    found_owner = _make_user("Người Nhặt")
    lost_post = _make_post(
        user_id=lost_owner.id, post_type=PostTypeEnum.lost, title="Mất chìa khóa"
    )
    found_post = _make_post(
        user_id=found_owner.id, post_type=PostTypeEnum.found, title="Nhặt chìa khóa"
    )

    # Case A: Unclaimed AI suggestion rejected by lost owner -> NO notification
    raw_rec = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lost_post.id,
        found_post_id=found_post.id,
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        found_confirmed=False,
        confirmed_at=None,
    )
    db_raw = _CapturingDB()
    with patch.object(
        matching_service,
        "_load_match_and_posts",
        return_value=(raw_rec, lost_post, found_post),
    ):
        matching_service.reject_match(db_raw, raw_rec.id, current_user=lost_owner)
    assert db_raw.added == []

    # Case B: Claimed match rejected by found owner -> notifies lost owner
    claimed_rec = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lost_post.id,
        found_post_id=found_post.id,
        status=MatchStatusEnum.pending,
        lost_confirmed=True,
        found_confirmed=False,
        confirmed_at=None,
    )
    db_claimed = _CapturingDB()
    with patch.object(
        matching_service,
        "_load_match_and_posts",
        return_value=(claimed_rec, lost_post, found_post),
    ):
        matching_service.reject_match(db_claimed, claimed_rec.id, current_user=found_owner)
    assert len(db_claimed.added) == 1
    rej_notif = db_claimed.added[0]
    assert isinstance(rej_notif, Notification)
    assert rej_notif.user_id == lost_owner.id
    assert rej_notif.type == NotificationTypeEnum.claim_rejected.value


def test_resolve_match_notifies_counterpart():
    lost_owner = _make_user("Người Mất")
    found_owner = _make_user("Người Nhặt")
    lost_post = _make_post(user_id=lost_owner.id, post_type=PostTypeEnum.lost, title="Mất tai nghe")
    found_post = _make_post(
        user_id=found_owner.id, post_type=PostTypeEnum.found, title="Nhặt tai nghe"
    )
    match_rec = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lost_post.id,
        found_post_id=found_post.id,
        status=MatchStatusEnum.confirmed,
        lost_confirmed=True,
        found_confirmed=True,
        confirmed_at=datetime.now(timezone.utc),
    )

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.all.return_value = []
    added: list[object] = []
    mock_db.add.side_effect = added.append

    with patch.object(
        matching_service,
        "_load_match_and_posts",
        return_value=(match_rec, lost_post, found_post),
    ):
        res = matching_service.resolve_match(mock_db, match_rec.id, current_user=lost_owner)

    assert res["resolved"] is True
    assert len(added) == 1
    notif = added[0]
    assert isinstance(notif, Notification)
    assert notif.user_id == found_owner.id
    assert notif.type == NotificationTypeEnum.handover_resolved.value
    assert notif.link == f"/posts/{found_post.id}"


def test_admin_moderation_notifies_post_owner():
    admin = _make_user("Admin", role="admin")
    owner = _make_user("Chủ Bài")
    post = _make_post(user_id=owner.id, post_type=PostTypeEnum.lost, title="Tin bị báo cáo")
    report = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post.id,
        reason="Nội dung spam",
        status="pending",
        reviewed_by=None,
        reviewed_at=None,
    )

    mock_db = MagicMock()
    query_report = MagicMock()
    query_report.filter.return_value.first.return_value = report
    query_post = MagicMock()
    query_post.filter.return_value.first.return_value = post
    mock_db.query.side_effect = [query_report, query_post]
    added: list[object] = []
    mock_db.add.side_effect = added.append

    with patch.object(admin_service, "_cascade_close_post_moderation"):
        admin_service.review_report(mock_db, report.id, admin_user=admin, action="hide_post")

    assert len(added) == 1
    notif = added[0]
    assert isinstance(notif, Notification)
    assert notif.user_id == owner.id
    assert notif.type == NotificationTypeEnum.post_moderated.value
    assert "Nội dung spam" in notif.message

    # Admin reopens post via update_post_status -> notifies owner
    mock_db2 = MagicMock()
    mock_db2.query.return_value.filter.return_value.first.return_value = post
    added2: list[object] = []
    mock_db2.add.side_effect = added2.append
    post.status = PostStatusEnum.closed
    post_service.update_post_status(
        mock_db2, post.id, current_user=admin, status=PostStatusEnum.active
    )
    assert len(added2) == 1
    assert added2[0].type == NotificationTypeEnum.post_moderated.value
    assert "mở lại" in added2[0].title.lower()


def test_notifications_api_requires_auth_and_supports_read_flows():
    client = TestClient(app)

    # 1. Unauthenticated -> 401
    assert client.get("/api/notifications/").status_code == 401
    assert client.get("/api/notifications/unread-count").status_code == 401

    user = _make_user("Alice")
    sample_notif = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=user.id,
        type=NotificationTypeEnum.claim_received.value,
        title="Có yêu cầu xác nhận đồ mới",
        message="Bob gửi yêu cầu xác nhận",
        post_id=uuid.uuid4(),
        match_id=uuid.uuid4(),
        link="/my-posts?tab=matches",
        is_read=False,
        read_at=None,
        created_at=datetime.now(timezone.utc),
    )

    app.dependency_overrides[dependencies.get_current_user] = lambda: user
    app.dependency_overrides[dependencies.get_db] = lambda: MagicMock()
    try:
        with patch.object(
            notification_service,
            "list_notifications",
            return_value={
                "total": 1,
                "unread_count": 1,
                "skip": 0,
                "limit": 20,
                "items": [sample_notif],
            },
        ):
            resp = client.get("/api/notifications/")
            assert resp.status_code == 200
            data = resp.json()
            assert data["total"] == 1
            assert data["unread_count"] == 1
            assert data["items"][0]["type"] == "claim_received"

        with patch.object(
            notification_service,
            "get_unread_count",
            return_value={"unread_count": 4},
        ):
            resp = client.get("/api/notifications/unread-count")
            assert resp.status_code == 200
            assert resp.json() == {"unread_count": 4}

        read_notif = SimpleNamespace(**{**sample_notif.__dict__, "is_read": True})
        with patch.object(notification_service, "mark_as_read", return_value=read_notif):
            resp = client.patch(f"/api/notifications/{sample_notif.id}/read")
            assert resp.status_code == 200
            assert resp.json()["is_read"] is True

        with patch.object(
            notification_service,
            "mark_as_read",
            side_effect=LookupError("Không tìm thấy thông báo."),
        ):
            resp = client.patch(f"/api/notifications/{uuid.uuid4()}/read")
            assert resp.status_code == 404

        with patch.object(
            notification_service,
            "mark_all_as_read",
            return_value={"updated_count": 3, "unread_count": 0},
        ):
            resp = client.post("/api/notifications/read-all")
            assert resp.status_code == 200
            assert resp.json() == {"updated_count": 3, "unread_count": 0}
    finally:
        app.dependency_overrides.clear()
