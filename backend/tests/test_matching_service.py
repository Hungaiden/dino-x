import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.ai.matching.scorer import compute_match_scores
from app.api import dependencies
from app.main import app
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum
from app.schemas.matching import MatchScoreBreakdown
from app.services.matching_service import DEFAULT_PRODUCTION_ALGORITHM, matching_service


def _fake_user(role: str = "user", name: str = "User", phone: str = "0912345678") -> MagicMock:
    u = MagicMock()
    u.id = uuid.uuid4()
    u.email = f"{name.lower().replace(' ', '')}@hust.edu.vn"
    u.full_name = name
    u.phone = phone
    u.role = role
    u.is_active = True
    return u


def _fake_post(
    *,
    post_type: PostTypeEnum,
    user_id: uuid.UUID | None,
    title: str,
    category_id: uuid.UUID,
    lat: float | None = 21.0045,
    lng: float | None = 105.8431,
    event_time: datetime | None = None,
) -> MagicMock:
    p = MagicMock()
    p.id = uuid.uuid4()
    p.user_id = user_id
    p.category_id = category_id
    p.post_type = post_type
    p.title = title
    p.description = title
    p.location_name = "Thư viện Tạ Quang Bửu"
    p.latitude = lat
    p.longitude = lng
    p.radius_meters = 300.0
    p.route_points = (
        [{"order": 1, "latitude": lat, "longitude": lng}]
        if lat is not None and lng is not None
        else None
    )
    p.event_time = event_time or datetime.now(timezone.utc)
    p.status = PostStatusEnum.active
    p.created_at = datetime.now(timezone.utc)
    return p


def test_default_production_algorithm_is_greedy_bipartite():
    assert DEFAULT_PRODUCTION_ALGORITHM == "greedy_bipartite"


def test_compute_match_scores_supports_gps_route_location_and_ocr():
    cat_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    scores = compute_match_scores(
        aggregated_image_score=0.80,
        lost_category_id=cat_id,
        found_category_id=cat_id,
        lost_label="wallet",
        found_label="wallet",
        lost_title="Rơi ví da màu đen",
        found_title="Nhặt được ví da đen",
        lost_location="Bách Khoa",
        found_location="Bách Khoa",
        found_lat=21.0046,
        found_lng=105.8431,
        lost_lat=21.0045,
        lost_lng=105.8431,
        radius_meters=300.0,
        lost_event_time=now,
        found_event_time=now + timedelta(hours=2),
    )
    assert scores["category_score"] == 1.0
    assert scores["location_score"] is not None and scores["location_score"] > 0.95
    assert scores["time_score"] is not None and scores["time_score"] > 0.99
    assert scores["active_weights_sum"] == 1.0
    # 0.55*0.80 + 0.25*1.0 + 0.12*~0.99 + 0.08*~0.99 >= 0.88
    assert scores["total_score"] >= 0.88
    assert scores["ocr_identity_status"] == "neutral"


def test_match_score_breakdown_schema_preserves_ocr_fields():
    breakdown = MatchScoreBreakdown(
        total_score=0.96,
        image_score=0.72,
        category_score=1.0,
        location_score=0.95,
        time_score=0.98,
        ocr_score=1.0,
        ocr_identity_status="exact_match",
    )
    dumped = breakdown.model_dump()
    assert dumped["ocr_score"] == 1.0
    assert dumped["ocr_identity_status"] == "exact_match"
    assert dumped["selected_algorithm"] == "greedy_bipartite"


def test_two_sided_confirmation_unlocks_contact_then_resolve_closes_posts():
    mock_db = MagicMock()
    lost_user = _fake_user(name="Anh A", phone="0901111111")
    found_user = _fake_user(name="Chi B", phone="0902222222")
    stranger = _fake_user(name="Nguoi La", phone="0909999999")
    cat_id = uuid.uuid4()

    lost_post = _fake_post(
        post_type=PostTypeEnum.lost, user_id=lost_user.id, title="Mất ví", category_id=cat_id
    )
    found_post = _fake_post(
        post_type=PostTypeEnum.found, user_id=found_user.id, title="Nhặt ví", category_id=cat_id
    )

    match_rec = MagicMock()
    match_rec.id = uuid.uuid4()
    match_rec.lost_post_id = lost_post.id
    match_rec.found_post_id = found_post.id
    match_rec.status = MatchStatusEnum.pending
    match_rec.lost_confirmed = False
    match_rec.found_confirmed = False
    match_rec.confirmed_at = None

    other_pending = MagicMock()
    other_pending.id = uuid.uuid4()
    other_pending.status = MatchStatusEnum.pending

    # Mock helper lookups
    def _post_lookup(model):
        q = MagicMock()
        if model.__name__ == "Post":
            q.filter.return_value.first.side_effect = lambda: None
            q.filter.return_value.all.return_value = [lost_post, found_post]
        elif model.__name__ == "MatchResult":
            q.filter.return_value.all.return_value = [other_pending]
        return q

    mock_db.query.side_effect = _post_lookup

    with (
        patch("app.services.matching_service.match_result_repo.get", return_value=match_rec),
        patch(
            "app.services.matching_service.user_repo.get_by_ids",
            return_value={lost_user.id: lost_user, found_user.id: found_user},
        ),
    ):
        # 1. Stranger forbidden
        with pytest.raises(PermissionError):
            matching_service.confirm_match(mock_db, match_rec.id, current_user=stranger)

        # 2. Lost owner confirms first -> still pending, contact still locked
        res_step1 = matching_service.confirm_match(mock_db, match_rec.id, current_user=lost_user)
        assert res_step1["status"] == MatchStatusEnum.pending
        assert res_step1["lost_confirmed"] is True
        assert res_step1["found_confirmed"] is False
        assert res_step1["contact_unlocked"] is False
        assert res_step1["counterpart_contact"] is None

        # Cannot resolve before both parties confirm
        with pytest.raises(ValueError):
            matching_service.resolve_match(mock_db, match_rec.id, current_user=lost_user)

        # 3. Found owner confirms second -> confirmed + contact unlocked
        res_step2 = matching_service.confirm_match(mock_db, match_rec.id, current_user=found_user)
        assert res_step2["status"] == MatchStatusEnum.confirmed
        assert res_step2["lost_confirmed"] is True
        assert res_step2["found_confirmed"] is True
        assert res_step2["contact_unlocked"] is True
        assert res_step2["counterpart_contact"]["phone"] == "0901111111"
        assert lost_post.status == PostStatusEnum.active
        assert found_post.status == PostStatusEnum.active

        # 4. Handover complete -> resolve closes both posts & rejects other pending matches
        res_resolve = matching_service.resolve_match(mock_db, match_rec.id, current_user=found_user)
        assert res_resolve["resolved"] is True
        assert lost_post.status == PostStatusEnum.resolved
        assert found_post.status == PostStatusEnum.resolved
        assert other_pending.status == MatchStatusEnum.rejected


def test_reject_match_resets_confirmation_flags_and_keeps_posts_active():
    mock_db = MagicMock()
    lost_user = _fake_user(name="Anh A")
    found_user = _fake_user(name="Chi B")
    cat_id = uuid.uuid4()

    lost_post = _fake_post(
        post_type=PostTypeEnum.lost, user_id=lost_user.id, title="Mất ví", category_id=cat_id
    )
    found_post = _fake_post(
        post_type=PostTypeEnum.found, user_id=found_user.id, title="Nhặt ví", category_id=cat_id
    )

    match_rec = MagicMock()
    match_rec.id = uuid.uuid4()
    match_rec.lost_post_id = lost_post.id
    match_rec.found_post_id = found_post.id
    match_rec.status = MatchStatusEnum.confirmed
    match_rec.lost_confirmed = True
    match_rec.found_confirmed = True
    match_rec.confirmed_at = datetime.now(timezone.utc)

    mock_db.query.return_value.filter.return_value.all.return_value = [lost_post, found_post]

    with patch("app.services.matching_service.match_result_repo.get", return_value=match_rec):
        res = matching_service.reject_match(mock_db, match_rec.id, current_user=lost_user)

    assert res["status"] == MatchStatusEnum.rejected
    assert match_rec.lost_confirmed is False
    assert match_rec.found_confirmed is False
    assert match_rec.confirmed_at is None
    assert lost_post.status == PostStatusEnum.active
    assert found_post.status == PostStatusEnum.active


def test_my_matches_endpoint_requires_auth_and_returns_list():
    mock_db = MagicMock()
    owner = _fake_user(name="Anh A")
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: owner
    try:
        client = TestClient(app)
        with patch(
            "app.api.routes.matching.matching_service.get_my_matches",
            return_value={"user_id": str(owner.id), "total": 0, "items": []},
        ) as mock_my:
            resp = client.get("/api/matching/my-matches")
        assert resp.status_code == 200
        assert resp.json()["total"] == 0
        mock_my.assert_called_once()
    finally:
        app.dependency_overrides.clear()


def test_evaluate_pair_uses_greedy_bipartite_and_semantic_gate():
    cat_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    lost_post = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=uuid.uuid4(),
        title="Mất ổ cứng SSD màu đen",
        category_id=cat_id,
        event_time=now,
    )
    found_post = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=uuid.uuid4(),
        title="Nhặt được sạc laptop màu đen",
        category_id=cat_id,
        event_time=now,
    )
    l_obj1, l_obj2 = (
        MagicMock(id=uuid.uuid4(), label="hard drive"),
        MagicMock(id=uuid.uuid4(), label="hard drive"),
    )
    f_obj1, f_obj2 = (
        MagicMock(id=uuid.uuid4(), label="charger"),
        MagicMock(id=uuid.uuid4(), label="charger"),
    )

    # 2 independent pairs: sim(l1,f1)=1.0, sim(l2,f2)=0.6 => greedy_bipartite = (1.0 + 0.6)/2 = 0.8
    eval_res = matching_service._evaluate_pair(
        lost_post=lost_post,
        found_post=found_post,
        lost_objs_vecs=[(l_obj1, [1.0, 0.0]), (l_obj2, [0.0, 1.0])],
        found_objs_vecs=[(f_obj1, [1.0, 0.0]), (f_obj2, [0.8, 0.6])],
        lost_card_ocr=None,
        found_card_ocr=None,
        algorithm=DEFAULT_PRODUCTION_ALGORITHM,
    )
    assert eval_res is not None
    assert abs(eval_res["scores"]["image_score"] - 0.8) < 1e-4
    # Semantic mismatch ("ổ cứng" != "sạc laptop") triggers x0.35 Semantic Gate
    assert eval_res["scores"]["semantic_mismatch"] is True
    assert eval_res["scores"]["total_score"] < 0.35


def test_confirm_and_resolve_http_endpoints():
    mock_db = MagicMock()
    owner = _fake_user(name="Anh A")
    match_id = uuid.uuid4()
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: owner
    try:
        client = TestClient(app)
        with patch(
            "app.api.routes.matching.matching_service.confirm_match",
            return_value={
                "match_id": str(match_id),
                "status": MatchStatusEnum.confirmed,
                "lost_confirmed": True,
                "found_confirmed": True,
                "confirmed_at": datetime.now(timezone.utc),
                "contact_unlocked": True,
                "counterpart_contact": {
                    "id": str(uuid.uuid4()),
                    "full_name": "Chi B",
                    "phone": "0902222222",
                    "email": "chib@hust.edu.vn",
                },
            },
        ):
            c_resp = client.post(f"/api/matching/{match_id}/confirm")
        assert c_resp.status_code == 200
        assert c_resp.json()["contact_unlocked"] is True
        assert c_resp.json()["counterpart_contact"]["phone"] == "0902222222"

        with patch(
            "app.api.routes.matching.matching_service.resolve_match",
            return_value={
                "match_id": str(match_id),
                "resolved": True,
                "lost_post_id": str(uuid.uuid4()),
                "found_post_id": str(uuid.uuid4()),
                "closed_pending_matches": 3,
            },
        ):
            r_resp = client.post(f"/api/matching/{match_id}/resolve")
        assert r_resp.status_code == 200
        assert r_resp.json()["resolved"] is True
        assert r_resp.json()["closed_pending_matches"] == 3
    finally:
        app.dependency_overrides.clear()


def test_admin_who_owns_found_post_must_wait_for_lost_owner_before_unlocking_contact():
    """
    Bug regression test:
    Khi chủ bài Nhặt có role='admin' bấm Xác nhận lần 1, KHÔNG được bỏ qua bước xác nhận
    của chủ bài Mất — phải giữ trạng thái pending và khóa SĐT/Email cho đến khi người thứ 2 xác nhận.
    """
    mock_db = MagicMock()
    lost_user = _fake_user(role="user", name="Nguoi Mat", phone="0901111111")
    found_admin = _fake_user(role="admin", name="Nguoi Nhat Admin", phone="0902222222")
    cat_id = uuid.uuid4()

    lost_post = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=lost_user.id,
        title="Mất CCCD",
        category_id=cat_id,
    )
    found_post = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=found_admin.id,
        title="Nhặt được CCCD",
        category_id=cat_id,
    )

    match_rec = MagicMock()
    match_rec.id = uuid.uuid4()
    match_rec.lost_post_id = lost_post.id
    match_rec.found_post_id = found_post.id
    match_rec.status = MatchStatusEnum.pending
    match_rec.lost_confirmed = False
    match_rec.found_confirmed = False
    match_rec.confirmed_at = None
    match_rec.verification_note = None

    mock_db.query.return_value.filter.return_value.all.return_value = [lost_post, found_post]

    with (
        patch("app.services.matching_service.match_result_repo.get", return_value=match_rec),
        patch(
            "app.services.matching_service.user_repo.get_by_ids",
            return_value={lost_user.id: lost_user, found_admin.id: found_admin},
        ),
    ):
        # Người 1 (chủ bài Nhặt, dù role='admin') xác nhận -> chỉ bật found_confirmed, CHƯA mở khóa liên hệ
        step1 = matching_service.confirm_match(mock_db, match_rec.id, current_user=found_admin)
        assert step1["status"] == MatchStatusEnum.pending
        assert step1["found_confirmed"] is True
        assert step1["lost_confirmed"] is False
        assert step1["contact_unlocked"] is False
        assert step1["counterpart_contact"] is None

        # Người 2 (chủ bài Mất) xác nhận -> lúc này mới confirmed và mở khóa SĐT/Email
        step2 = matching_service.confirm_match(mock_db, match_rec.id, current_user=lost_user)
        assert step2["status"] == MatchStatusEnum.confirmed
        assert step2["found_confirmed"] is True
        assert step2["lost_confirmed"] is True
        assert step2["contact_unlocked"] is True
        assert step2["counterpart_contact"]["phone"] == "0902222222"
