import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import dependencies
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum
from app.services.admin_service import admin_service
from app.services.auth_service import EmailAlreadyRegisteredError, auth_service
from app.services.category_service import CategoryAlreadyExistsError, category_service
from app.services.matching_service import matching_service


def _fake_user(
    *, role: str = "user", user_id: uuid.UUID | None = None, tv: int = 1
) -> SimpleNamespace:
    return SimpleNamespace(
        id=user_id or uuid.uuid4(),
        email=f"{role}@example.com",
        full_name=f"User {role}",
        phone="0901234567",
        role=role,
        is_active=True,
        token_version=tv,
        password_hash=hash_password("OldPass123!"),
        created_at=None,
    )


def _fake_post(
    *,
    user_id: uuid.UUID,
    post_type: PostTypeEnum = PostTypeEnum.lost,
    status: PostStatusEnum = PostStatusEnum.active,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        user_id=user_id,
        title="Ví da đen",
        description="Ví da",
        post_type=post_type,
        status=status,
        category_id=None,
        latitude=None,
        longitude=None,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=None,
    )


def test_confirm_match_rejects_inactive_posts_and_protects_verification_note_from_finder():
    lost_uid = uuid.uuid4()
    found_uid = uuid.uuid4()
    lost_user = _fake_user(user_id=lost_uid)
    found_user = _fake_user(user_id=found_uid)

    # 1. Bài đã resolved/closed -> không cho confirm
    closed_lost = _fake_post(
        user_id=lost_uid, post_type=PostTypeEnum.lost, status=PostStatusEnum.closed
    )
    active_found = _fake_post(
        user_id=found_uid, post_type=PostTypeEnum.found, status=PostStatusEnum.active
    )
    rec_closed = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=closed_lost.id,
        found_post_id=active_found.id,
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        found_confirmed=False,
        confirmed_at=None,
        verification_note=None,
    )
    mock_db = MagicMock()
    with patch.object(
        matching_service,
        "_load_match_and_posts",
        return_value=(rec_closed, closed_lost, active_found),
    ):
        with pytest.raises(ValueError):
            matching_service.confirm_match(mock_db, rec_closed.id, current_user=lost_user)

    # 2. Người mất gửi ghi chú -> người nhặt bấm đồng ý kèm note khác KHÔNG ĐƯỢC ghi đè note của người mất
    active_lost = _fake_post(
        user_id=lost_uid, post_type=PostTypeEnum.lost, status=PostStatusEnum.active
    )
    rec_active = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=active_lost.id,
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
            return_value=(rec_active, active_lost, active_found),
        ),
        patch(
            "app.services.matching_service.user_repo.get_by_ids",
            return_value={lost_uid: lost_user, found_uid: found_user},
        ),
    ):
        r1 = matching_service.confirm_match(
            mock_db,
            rec_active.id,
            current_user=lost_user,
            verification_note="Trong ví có tấm ảnh nhỏ",
        )
        assert r1["verification_note"] == "Trong ví có tấm ảnh nhỏ"
        assert r1["status"] == MatchStatusEnum.pending

        r2 = matching_service.confirm_match(
            mock_db,
            rec_active.id,
            current_user=found_user,
            verification_note="Ghi đè từ người nhặt",
        )
        assert r2["status"] == MatchStatusEnum.confirmed
        assert r2["verification_note"] == "Trong ví có tấm ảnh nhỏ"
        assert rec_active.verification_note == "Trong ví có tấm ảnh nhỏ"


def test_resolve_match_blocks_double_resolve_and_rejects_competing_confirmed_matches():
    lost_uid = uuid.uuid4()
    found_uid = uuid.uuid4()
    lost_user = _fake_user(user_id=lost_uid)

    # 1. Double-resolve: bài found đã resolved trước đó -> phải raise ValueError
    lost_p2 = _fake_post(
        user_id=lost_uid, post_type=PostTypeEnum.lost, status=PostStatusEnum.active
    )
    found_already_resolved = _fake_post(
        user_id=found_uid, post_type=PostTypeEnum.found, status=PostStatusEnum.resolved
    )
    rec_double = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lost_p2.id,
        found_post_id=found_already_resolved.id,
        status=MatchStatusEnum.confirmed,
        lost_confirmed=True,
        found_confirmed=True,
        confirmed_at=None,
    )
    mock_db = MagicMock()
    with patch.object(
        matching_service,
        "_load_match_and_posts",
        return_value=(rec_double, lost_p2, found_already_resolved),
    ):
        with pytest.raises(ValueError):
            matching_service.resolve_match(mock_db, rec_double.id, current_user=lost_user)

    # 2. Resolve thành công: đóng TẤT CẢ match cạnh tranh khác (kể cả match đang confirmed với người khác!)
    lost_p1 = _fake_post(
        user_id=lost_uid, post_type=PostTypeEnum.lost, status=PostStatusEnum.active
    )
    found_p1 = _fake_post(
        user_id=found_uid, post_type=PostTypeEnum.found, status=PostStatusEnum.active
    )
    rec_winner = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lost_p1.id,
        found_post_id=found_p1.id,
        status=MatchStatusEnum.confirmed,
        lost_confirmed=True,
        found_confirmed=True,
        confirmed_at=None,
    )
    competing_confirmed = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=uuid.uuid4(),
        found_post_id=found_p1.id,
        status=MatchStatusEnum.confirmed,
        lost_confirmed=True,
        found_confirmed=True,
        confirmed_at="2026-12-01",
    )
    mock_db_ok = MagicMock()
    mock_db_ok.query.return_value.filter.return_value.all.return_value = [competing_confirmed]
    with patch.object(
        matching_service, "_load_match_and_posts", return_value=(rec_winner, lost_p1, found_p1)
    ):
        res = matching_service.resolve_match(mock_db_ok, rec_winner.id, current_user=lost_user)

    assert res["resolved"] is True
    assert lost_p1.status == PostStatusEnum.resolved
    assert found_p1.status == PostStatusEnum.resolved
    assert competing_confirmed.status == MatchStatusEnum.rejected
    assert competing_confirmed.lost_confirmed is False
    assert competing_confirmed.found_confirmed is False
    assert competing_confirmed.confirmed_at is None
    # Kiểm chứng điều kiện query đóng match cạnh tranh lọc `status != rejected` (không chỉ `== pending`)
    filter_exprs = " ".join(str(a) for a in mock_db_ok.query.return_value.filter.call_args[0])
    assert "!=" in filter_exprs


def test_backfill_matches_preserves_claimed_and_out_of_scope_matches_and_match_post_skips_inactive():
    # 1. match_post() bỏ qua bài đã closed/resolved
    closed_post = _fake_post(user_id=uuid.uuid4(), status=PostStatusEnum.closed)
    mock_db_skip = MagicMock()
    mock_db_skip.query.return_value.filter.return_value.first.return_value = closed_post
    skip_res = matching_service.match_post(mock_db_skip, closed_post.id)
    assert skip_res["matches_created"] == 0
    assert skip_res["matches_updated"] == 0

    # 2. backfill_matches(limit_posts=1) KHÔNG xóa:
    #    - match pending đã có lost_confirmed=True (trong phạm vi)
    #    - match pending thuộc bài nằm ngoài phạm vi limit_posts=1
    #    CHỈ xóa match pending chưa ai confirm nằm trong phạm vi!
    lp1 = _fake_post(user_id=uuid.uuid4(), post_type=PostTypeEnum.lost)
    lp2 = _fake_post(user_id=uuid.uuid4(), post_type=PostTypeEnum.lost)
    fp1 = _fake_post(user_id=uuid.uuid4(), post_type=PostTypeEnum.found)
    fp2 = _fake_post(user_id=uuid.uuid4(), post_type=PostTypeEnum.found)

    rec_claimed_in_scope = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lp1.id,
        found_post_id=fp1.id,
        status=MatchStatusEnum.pending,
        lost_confirmed=True,
        found_confirmed=False,
    )
    rec_out_of_scope = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lp2.id,
        found_post_id=fp2.id,
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        found_confirmed=False,
    )
    rec_stale_in_scope = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lp1.id,
        found_post_id=fp2.id,
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        found_confirmed=False,
    )

    mock_db_bf = MagicMock()
    q_rows = MagicMock()
    q_rows.join.return_value.join.return_value.filter.return_value.all.return_value = [
        (
            SimpleNamespace(id=uuid.uuid4(), label="wallet", is_primary=True),
            lp1,
            SimpleNamespace(image_embedding=[1.0, 0.0]),
        ),
        (
            SimpleNamespace(id=uuid.uuid4(), label="wallet", is_primary=True),
            lp2,
            SimpleNamespace(image_embedding=[1.0, 0.0]),
        ),
        (
            SimpleNamespace(id=uuid.uuid4(), label="wallet", is_primary=True),
            fp1,
            SimpleNamespace(image_embedding=[0.0, 1.0]),
        ),
        (
            SimpleNamespace(id=uuid.uuid4(), label="wallet", is_primary=True),
            fp2,
            SimpleNamespace(image_embedding=[0.0, 1.0]),
        ),
    ]
    q_existing = MagicMock()
    q_existing.all.return_value = [rec_claimed_in_scope, rec_out_of_scope, rec_stale_in_scope]
    mock_db_bf.query.side_effect = [q_rows, q_existing]

    with (
        patch("app.services.matching_service.card_ocr_repo.get_by_post_ids", return_value={}),
        patch.object(matching_service, "_evaluate_pair", return_value=None),
    ):
        matching_service.backfill_matches(mock_db_bf, limit_posts=1)

    deleted_recs = [c.args[0] for c in mock_db_bf.delete.call_args_list]
    assert rec_stale_in_scope in deleted_recs
    assert rec_claimed_in_scope not in deleted_recs
    assert rec_out_of_scope not in deleted_recs


def test_admin_owner_can_reset_match_to_pending_and_for_update_locks_real_session():
    admin_id = uuid.uuid4()
    admin_owner = _fake_user(role="admin", user_id=admin_id)
    lost_p = _fake_post(user_id=admin_id, post_type=PostTypeEnum.lost)
    found_p = _fake_post(user_id=uuid.uuid4(), post_type=PostTypeEnum.found)
    rec = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lost_p.id,
        found_post_id=found_p.id,
        status=MatchStatusEnum.confirmed,
        lost_confirmed=True,
        found_confirmed=True,
        confirmed_at="2026-12-01",
    )

    mock_db = MagicMock()
    with patch.object(
        matching_service, "_load_match_and_posts", return_value=(rec, lost_p, found_p)
    ):
        res = matching_service.update_match_status(
            mock_db, rec.id, MatchStatusEnum.pending, current_user=admin_owner
        )
    assert res["status"] == MatchStatusEnum.pending

    # Kiểm chứng _load_match_and_posts(..., for_update=True) trên Session thật tuân thủ thứ tự khóa
    # chống deadlock: đọc cặp post_id không khóa -> khóa Post (ORDER BY id ASC FOR UPDATE) -> khóa MatchResult (FOR UPDATE)
    lock_events: list[str] = []
    real_like_session = MagicMock(spec=Session)
    q_pair = MagicMock()
    q_pair.filter.return_value.first.return_value = (lost_p.id, found_p.id)

    q_posts = MagicMock()

    def _lock_posts():
        lock_events.append("posts")
        res_mock = MagicMock()
        res_mock.all.return_value = [lost_p, found_p]
        return res_mock

    q_posts.filter.return_value.order_by.return_value.with_for_update.side_effect = _lock_posts

    q_match = MagicMock()

    def _lock_match():
        lock_events.append("match")
        res_mock = MagicMock()
        res_mock.first.return_value = rec
        return res_mock

    q_match.filter.return_value.with_for_update.side_effect = _lock_match

    real_like_session.query.side_effect = [q_pair, q_posts, q_match]

    loaded_rec, loaded_lost, loaded_found = matching_service._load_match_and_posts(
        real_like_session, rec.id, for_update=True
    )
    assert loaded_rec is rec
    assert loaded_lost is lost_p
    assert loaded_found is found_p
    assert lock_events == ["posts", "match"]
    q_pair.filter.return_value.with_for_update.assert_not_called()
    q_posts.filter.return_value.order_by.return_value.with_for_update.assert_called_once()
    q_match.filter.return_value.with_for_update.assert_called_once()


def test_jwt_token_version_revokes_old_tokens_after_password_change_and_admin_lock():
    user = _fake_user(role="user", tv=1)
    token_v1 = create_access_token(subject=str(user.id), role="user", token_version=1)

    mock_db = MagicMock()
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        with patch("app.api.dependencies.user_repo.get", return_value=user):
            # Token v1 hợp lệ khi user.token_version == 1
            r_ok = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_v1}"})
            assert r_ok.status_code == 200

            # Đổi mật khẩu -> tăng token_version lên 2
            auth_service.change_password(
                mock_db, user, current_password="OldPass123!", new_password="NewPass456!"
            )
            assert user.token_version == 2

            # Token v1 cũ bị từ chối 401 ngay lập tức
            r_revoked = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_v1}"})
            assert r_revoked.status_code == 401

            # Token v2 mới hoạt động bình thường
            token_v2 = create_access_token(subject=str(user.id), role="user", token_version=2)
            r_new = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_v2}"})
            assert r_new.status_code == 200
    finally:
        app.dependency_overrides.clear()

    # Admin khóa user -> cũng tăng token_version
    admin = _fake_user(role="admin")
    target = _fake_user(role="user", tv=3)
    mock_db_lock = MagicMock()
    mock_db_lock.query.return_value.filter.return_value.first.return_value = target
    admin_service.update_user(mock_db_lock, target.id, admin_user=admin, is_active=False)
    assert target.token_version == 4


def test_integrity_error_in_register_and_create_category_returns_conflict():
    # 1. auth_service.register gặp IntegrityError khi commit -> rollback & raise EmailAlreadyRegisteredError
    mock_db_reg = MagicMock()
    mock_db_reg.commit.side_effect = IntegrityError("INSERT", {}, Exception("duplicate key"))
    with (
        patch("app.services.auth_service.user_repo.get_by_email", return_value=None),
        patch("app.services.auth_service.user_repo.create_user", return_value=_fake_user()),
    ):
        with pytest.raises(EmailAlreadyRegisteredError):
            auth_service.register(
                mock_db_reg,
                email="dup@example.com",
                password="Password123!",
                full_name="Test Dup",
            )
    mock_db_reg.rollback.assert_called_once()

    # 2. category_service.create_category gặp IntegrityError khi commit -> rollback & raise CategoryAlreadyExistsError
    mock_db_cat = MagicMock()
    mock_db_cat.query.return_value.filter.return_value.first.return_value = None
    mock_db_cat.commit.side_effect = IntegrityError("INSERT", {}, Exception("duplicate key"))
    with pytest.raises(CategoryAlreadyExistsError):
        category_service.create_category(mock_db_cat, name="wallet", name_vi="Ví")
    mock_db_cat.rollback.assert_called_once()
