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


def test_get_post_matches_visibility_only_lost_owner_and_admin():
    """
    Phân quyền xem chi tiết Matching trên từng bài đăng:
    - Khách / người lạ bị chặn (PermissionError -> HTTP 403) trên CẢ bài lost lẫn bài found.
    - Chủ bài Báo mất (lost) hoặc Admin xem được toàn bộ gợi ý khớp AI trên bài lost.
    - Chủ bài Nhặt được (found) hoặc Admin xem bài found CHỈ nhận các yêu cầu đã được chủ đồ gửi xác minh
      (lost_confirmed=True hoặc status=confirmed); gợi ý AI thô chưa claim bị lọc sạch.
    """
    cat_id = uuid.uuid4()
    lost_owner = _fake_user(role="user", name="Chu Mat")
    found_owner = _fake_user(role="user", name="Chu Nhat")
    stranger = _fake_user(role="user", name="Nguoi La")
    admin_user = _fake_user(role="admin", name="Admin")

    lost_post = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=lost_owner.id,
        title="Mất ví da",
        category_id=cat_id,
    )
    found_post = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=found_owner.id,
        title="Nhặt được ví da",
        category_id=cat_id,
    )

    unclaimed_rec = MagicMock()
    unclaimed_rec.id = uuid.uuid4()
    unclaimed_rec.lost_post_id = lost_post.id
    unclaimed_rec.found_post_id = found_post.id
    unclaimed_rec.status = MatchStatusEnum.pending
    unclaimed_rec.lost_confirmed = False
    unclaimed_rec.found_confirmed = False

    def _make_db(post_obj, match_records=None):
        db = MagicMock()

        def _q(model):
            q = MagicMock()
            if model.__name__ == "Post":
                q.filter.return_value.first.return_value = post_obj
                q.filter.return_value.all.return_value = [lost_post, found_post]
            elif model.__name__ == "MatchResult":
                q.filter.return_value.order_by.return_value.all.return_value = match_records or []
            elif model.__name__ == "Category":
                q.filter.return_value.all.return_value = []
            elif model.__name__ == "PostImage":
                q.filter.return_value.order_by.return_value.all.return_value = []
            return q

        db.query.side_effect = _q
        return db

    # 1. Guest & non-owners cannot view lost post matches
    for actor in (None, stranger, found_owner):
        with pytest.raises(PermissionError):
            matching_service.get_post_matches(_make_db(lost_post), lost_post.id, current_user=actor)

    # 2. Guest & non-owners cannot view found post claims
    for actor in (None, stranger, lost_owner):
        with pytest.raises(PermissionError):
            matching_service.get_post_matches(
                _make_db(found_post), found_post.id, current_user=actor
            )

    # 3. Lost owner & admin CAN view lost post matches
    res_owner = matching_service.get_post_matches(
        _make_db(lost_post), lost_post.id, current_user=lost_owner
    )
    assert res_owner["post_id"] == str(lost_post.id)
    assert res_owner["items"] == []

    res_admin = matching_service.get_post_matches(
        _make_db(lost_post), lost_post.id, current_user=admin_user
    )
    assert res_admin["post_id"] == str(lost_post.id)
    assert res_admin["items"] == []

    # 4. Found owner & admin viewing found post ONLY see claimed/confirmed matches (unclaimed AI suggestions filtered out)
    res_found_owner = matching_service.get_post_matches(
        _make_db(found_post, match_records=[unclaimed_rec]),
        found_post.id,
        current_user=found_owner,
    )
    assert res_found_owner["post_id"] == str(found_post.id)
    assert res_found_owner["total"] == 0
    assert res_found_owner["items"] == []

    res_found_admin = matching_service.get_post_matches(
        _make_db(found_post, match_records=[unclaimed_rec]),
        found_post.id,
        current_user=admin_user,
    )
    assert res_found_admin["total"] == 0
    assert res_found_admin["items"] == []


def test_matching_post_http_endpoints_enforce_403_and_401():
    """
    - GET /api/matching/post/{id} trả 403 khi PermissionError.
    - POST /api/matching/post/{id} yêu cầu đăng nhập (401 nếu chưa login) và trả 403 cho bài found hoặc người lạ.
    """
    mock_db = MagicMock()
    cat_id = uuid.uuid4()
    lost_owner = _fake_user(role="user", name="Chu Mat")
    found_owner = _fake_user(role="user", name="Chu Nhat")
    stranger = _fake_user(role="user", name="Nguoi La")

    lost_post = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=lost_owner.id,
        title="Mất ví da",
        category_id=cat_id,
    )
    found_post = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=found_owner.id,
        title="Nhặt được ví da",
        category_id=cat_id,
    )

    client = TestClient(app)

    # 1a. GET without auth -> 401
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        resp_get_unauth = client.get(f"/api/matching/post/{lost_post.id}")
        assert resp_get_unauth.status_code == 401
    finally:
        app.dependency_overrides.clear()

    # 1b. GET returns 403 when authenticated user lacks permission
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: stranger
    try:
        with patch(
            "app.api.routes.matching.matching_service.get_post_matches",
            side_effect=PermissionError("Không có quyền xem gợi ý khớp."),
        ):
            resp_get = client.get(f"/api/matching/post/{lost_post.id}")
        assert resp_get.status_code == 403
    finally:
        app.dependency_overrides.clear()

    # 2. POST without auth -> 401
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        resp_unauth = client.post(f"/api/matching/post/{lost_post.id}")
        assert resp_unauth.status_code == 401
    finally:
        app.dependency_overrides.clear()

    # 3. POST by found owner on found post -> 403
    mock_db.query.return_value.filter.return_value.first.return_value = found_post
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: found_owner
    try:
        resp_found = client.post(f"/api/matching/post/{found_post.id}")
        assert resp_found.status_code == 403
    finally:
        app.dependency_overrides.clear()

    # 4. POST by stranger on lost post -> 403
    mock_db.query.return_value.filter.return_value.first.return_value = lost_post
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: stranger
    try:
        resp_stranger = client.post(f"/api/matching/post/{lost_post.id}")
        assert resp_stranger.status_code == 403
    finally:
        app.dependency_overrides.clear()

    # 5. POST by lost owner on lost post -> 200
    mock_db.query.return_value.filter.return_value.first.return_value = lost_post
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: lost_owner
    try:
        with patch(
            "app.api.routes.matching.matching_service.match_post",
            return_value={
                "post_id": str(lost_post.id),
                "post_type": PostTypeEnum.lost,
                "matches_created": 1,
                "matches_updated": 0,
            },
        ) as mock_run:
            resp_ok = client.post(f"/api/matching/post/{lost_post.id}")
        assert resp_ok.status_code == 200
        mock_run.assert_called_once()
    finally:
        app.dependency_overrides.clear()


def test_get_my_matches_for_found_owner_shows_only_claimed_or_confirmed_requests():
    """
    Trong MyPostsPage (get_my_matches):
    - Chủ bài Nhặt (found) KHÔNG thấy gợi ý AI tự động khi chủ bài Mất chưa gửi xác minh (lost_confirmed=False, status=pending).
    - Chủ bài Nhặt CHỈ thấy các yêu cầu mà chủ bài Mất đã xác nhận (lost_confirmed=True) hoặc đã confirmed.
    - Chủ bài Mất (lost) vẫn thấy đầy đủ gợi ý AI tự động (lost_confirmed=False, status=pending).
    """
    cat_id = uuid.uuid4()
    found_owner = _fake_user(role="user", name="Chi Nhat")
    lost_owner_1 = _fake_user(role="user", name="Anh Mat 1")
    lost_owner_2 = _fake_user(role="user", name="Anh Mat 2")

    found_post = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=found_owner.id,
        title="Nhặt được ví da đen",
        category_id=cat_id,
    )
    lost_post_unclaimed = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=lost_owner_1.id,
        title="Mất ví da đen (chưa claim)",
        category_id=cat_id,
    )
    lost_post_claimed = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=lost_owner_2.id,
        title="Mất ví da đen (đã gửi xác minh)",
        category_id=cat_id,
    )

    # Match 1: AI tự động gợi ý, người mất CHƯA bấm xác nhận -> phải ẨN với chủ bài found
    rec_unclaimed = MagicMock()
    rec_unclaimed.id = uuid.uuid4()
    rec_unclaimed.lost_post_id = lost_post_unclaimed.id
    rec_unclaimed.found_post_id = found_post.id
    rec_unclaimed.status = MatchStatusEnum.pending
    rec_unclaimed.lost_confirmed = False
    rec_unclaimed.found_confirmed = False
    rec_unclaimed.total_score = 0.88
    rec_unclaimed.image_score = 0.85
    rec_unclaimed.category_score = 1.0
    rec_unclaimed.verification_note = None
    rec_unclaimed.confirmed_at = None
    rec_unclaimed.created_at = datetime.now(timezone.utc)

    # Match 2: Người mất ĐÃ gửi xác minh -> phải HIỆN với chủ bài found
    rec_claimed = MagicMock()
    rec_claimed.id = uuid.uuid4()
    rec_claimed.lost_post_id = lost_post_claimed.id
    rec_claimed.found_post_id = found_post.id
    rec_claimed.status = MatchStatusEnum.pending
    rec_claimed.lost_confirmed = True
    rec_claimed.found_confirmed = False
    rec_claimed.total_score = 0.91
    rec_claimed.image_score = 0.90
    rec_claimed.category_score = 1.0
    rec_claimed.verification_note = "Bên trong có thẻ thư viện Bách Khoa"
    rec_claimed.confirmed_at = None
    rec_claimed.created_at = datetime.now(timezone.utc)

    mock_db = MagicMock()
    post_call_idx = {"n": 0}

    def _q(model):
        q = MagicMock()
        if model.__name__ == "Post":
            post_call_idx["n"] += 1
            if post_call_idx["n"] == 1:
                q.filter.return_value.all.return_value = [found_post]
            else:
                q.filter.return_value.all.return_value = [lost_post_unclaimed, lost_post_claimed]
        elif model.__name__ == "MatchResult":
            q.filter.return_value.order_by.return_value.limit.return_value.all.return_value = [
                rec_claimed,
                rec_unclaimed,
            ]
        elif model.__name__ == "Category":
            q.filter.return_value.all.return_value = []
        elif model.__name__ == "PostImage":
            q.filter.return_value.order_by.return_value.all.return_value = []
        return q

    mock_db.query.side_effect = _q

    with patch(
        "app.services.matching_service.user_repo.get_by_ids",
        return_value={lost_owner_1.id: lost_owner_1, lost_owner_2.id: lost_owner_2},
    ):
        res = matching_service.get_my_matches(mock_db, found_owner)

    assert res["total"] == 1
    assert len(res["items"]) == 1
    assert res["items"][0]["match_id"] == str(rec_claimed.id)
    assert res["items"][0]["verification_note"] == "Bên trong có thẻ thư viện Bách Khoa"


def test_get_my_matches_for_lost_owner_also_excludes_unclaimed_raw_ai_suggestions():
    """
    Tab Yêu cầu nhận / trả (get_my_matches) CHỈ hiển thị các ca ĐÃ gửi xác minh (lost_confirmed=True hoặc confirmed),
    bỏ sạch gợi ý AI thô cho cả chủ bài Báo mất (lost) để tránh trùng lặp với trang chi tiết từng bài.
    """
    cat_id = uuid.uuid4()
    lost_owner = _fake_user(role="user", name="Anh Mat")
    found_owner_1 = _fake_user(role="user", name="Chi Nhat 1")
    found_owner_2 = _fake_user(role="user", name="Chi Nhat 2")

    lost_post = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=lost_owner.id,
        title="Mất tai nghe AirPods",
        category_id=cat_id,
    )
    found_1 = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=found_owner_1.id,
        title="Nhặt AirPods chưa bấm xác minh",
        category_id=cat_id,
    )
    found_2 = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=found_owner_2.id,
        title="Nhặt AirPods đã bấm xác minh",
        category_id=cat_id,
    )

    rec_raw_ai = MagicMock()
    rec_raw_ai.id = uuid.uuid4()
    rec_raw_ai.lost_post_id = lost_post.id
    rec_raw_ai.found_post_id = found_1.id
    rec_raw_ai.status = MatchStatusEnum.pending
    rec_raw_ai.lost_confirmed = False
    rec_raw_ai.found_confirmed = False
    rec_raw_ai.total_score = 0.85
    rec_raw_ai.image_score = 0.84
    rec_raw_ai.category_score = 1.0
    rec_raw_ai.verification_note = None
    rec_raw_ai.confirmed_at = None
    rec_raw_ai.created_at = datetime.now(timezone.utc)

    rec_sent_claim = MagicMock()
    rec_sent_claim.id = uuid.uuid4()
    rec_sent_claim.lost_post_id = lost_post.id
    rec_sent_claim.found_post_id = found_2.id
    rec_sent_claim.status = MatchStatusEnum.pending
    rec_sent_claim.lost_confirmed = True
    rec_sent_claim.found_confirmed = False
    rec_sent_claim.total_score = 0.92
    rec_sent_claim.image_score = 0.90
    rec_sent_claim.category_score = 1.0
    rec_sent_claim.verification_note = "Có vết trầy góc phải hộp sạc"
    rec_sent_claim.confirmed_at = None
    rec_sent_claim.created_at = datetime.now(timezone.utc)

    mock_db = MagicMock()
    post_call_idx = {"n": 0}

    def _q(model):
        q = MagicMock()
        if model.__name__ == "Post":
            post_call_idx["n"] += 1
            if post_call_idx["n"] == 1:
                q.filter.return_value.all.return_value = [lost_post]
            else:
                q.filter.return_value.all.return_value = [found_1, found_2]
        elif model.__name__ == "MatchResult":
            q.filter.return_value.order_by.return_value.limit.return_value.all.return_value = [
                rec_sent_claim,
                rec_raw_ai,
            ]
        elif model.__name__ == "Category":
            q.filter.return_value.all.return_value = []
        elif model.__name__ == "PostImage":
            q.filter.return_value.order_by.return_value.all.return_value = []
        return q

    mock_db.query.side_effect = _q

    with patch(
        "app.services.matching_service.user_repo.get_by_ids",
        return_value={found_owner_1.id: found_owner_1, found_owner_2.id: found_owner_2},
    ):
        res = matching_service.get_my_matches(mock_db, lost_owner)

    assert res["total"] == 1
    assert len(res["items"]) == 1
    assert res["items"][0]["match_id"] == str(rec_sent_claim.id)
    assert res["items"][0]["my_post_type"] == PostTypeEnum.lost


def test_match_post_for_found_post_pushes_to_all_qualifying_lost_posts_and_preserves_half_confirmed():
    """
    Khi chạy match_post cho bài found (tạo bài nhặt mới):
    - Vẫn đẩy cặp (lost_i, found) cho TẤT CẢ bài lost đạt ngưỡng min_score (không bị cắt bởi top_k=1 của bài found).
    - Không bao giờ xóa bản ghi pending đã được một bên xác nhận (lost_confirmed=True).
    """
    cat_id = uuid.uuid4()
    found_post = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=uuid.uuid4(),
        title="Nhặt được ví da đen",
        category_id=cat_id,
    )
    lost_1 = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=uuid.uuid4(),
        title="Mất ví da đen 1",
        category_id=cat_id,
    )
    lost_2 = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=uuid.uuid4(),
        title="Mất ví da đen 2",
        category_id=cat_id,
    )
    lost_old_claimed = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=uuid.uuid4(),
        title="Mất ví cũ đã claim",
        category_id=cat_id,
    )

    f_obj = MagicMock(id=uuid.uuid4(), label="wallet", is_primary=True)
    l1_obj = MagicMock(id=uuid.uuid4(), label="wallet", is_primary=True)
    l2_obj = MagicMock(id=uuid.uuid4(), label="wallet", is_primary=True)
    l1_emb = MagicMock(image_embedding=[1.0, 0.0])
    l2_emb = MagicMock(image_embedding=[0.95, 0.31])

    existing_claimed = MagicMock()
    existing_claimed.id = uuid.uuid4()
    existing_claimed.lost_post_id = lost_old_claimed.id
    existing_claimed.found_post_id = found_post.id
    existing_claimed.status = MatchStatusEnum.pending
    existing_claimed.lost_confirmed = True
    existing_claimed.found_confirmed = False

    mock_db = MagicMock()

    def _q(*models):
        q = MagicMock()
        if len(models) == 1 and models[0].__name__ == "Post":
            q.filter.return_value.first.return_value = found_post
        elif len(models) == 3:
            q.join.return_value.join.return_value.filter.return_value.all.return_value = [
                (l1_obj, lost_1, l1_emb),
                (l2_obj, lost_2, l2_emb),
            ]
        elif len(models) == 1 and models[0].__name__ == "MatchResult":
            q.filter.return_value.all.return_value = [existing_claimed]
        return q

    mock_db.query.side_effect = _q

    with (
        patch(
            "app.services.matching_service.detected_object_repo.get_by_post_id",
            return_value=[f_obj],
        ),
        patch.object(
            matching_service,
            "_get_post_embedded_objects",
            return_value=[(f_obj, [1.0, 0.0])],
        ),
        patch("app.services.matching_service.card_ocr_repo.get_by_post_ids", return_value={}),
    ):
        res = matching_service.match_post(mock_db, found_post.id, top_k=1, min_score=0.30)

    # Cả 2 bài lost đạt ngưỡng đều phải được tạo MatchResult dù top_k=1
    assert res["matches_created"] == 2
    # Bản ghi pending đã có lost_confirmed=True tuyệt đối không bị xóa
    mock_db.delete.assert_not_called()


def test_list_my_posts_returns_ai_match_count_for_lost_and_claim_count_for_found():
    """
    Khi gọi GET /api/posts/me (include_match_counts=True):
    - Bài Báo mất (lost): trả ai_match_count (mọi gợi ý chưa rejected) và claim_request_count (đã gửi xác minh).
    - Bài Nhặt được (found): ai_match_count LUÔN = 0; claim_request_count chỉ đếm yêu cầu có lost_confirmed=True hoặc confirmed.
    """
    from app.services.post_service import post_service

    owner_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    lost_post = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=owner_id,
        title="Mất ví da",
        category_id=cat_id,
    )
    found_post = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=owner_id,
        title="Nhặt được chìa khóa",
        category_id=cat_id,
    )

    m_lost_raw_low = MagicMock(
        lost_post_id=lost_post.id,
        found_post_id=uuid.uuid4(),
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        total_score=0.48,  # Dưới mốc UI 0.55 -> KHÔNG được đếm vào badge ai_match_count
    )
    m_lost_raw_high = MagicMock(
        lost_post_id=lost_post.id,
        found_post_id=uuid.uuid4(),
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        total_score=0.68,  # >= 0.55 -> được đếm vào ai_match_count
    )
    m_lost_claimed_low = MagicMock(
        lost_post_id=lost_post.id,
        found_post_id=uuid.uuid4(),
        status=MatchStatusEnum.pending,
        lost_confirmed=True,
        total_score=0.50,  # Đã claim -> luôn được đếm dù < 0.55
    )
    m_found_raw = MagicMock(
        lost_post_id=uuid.uuid4(),
        found_post_id=found_post.id,
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        total_score=0.90,
    )
    m_found_claimed = MagicMock(
        lost_post_id=uuid.uuid4(),
        found_post_id=found_post.id,
        status=MatchStatusEnum.pending,
        lost_confirmed=True,
        total_score=0.52,
    )

    mock_db = MagicMock()

    def _q(model):
        q = MagicMock()
        if model.__name__ == "Post":
            q.filter.return_value = q
            q.count.return_value = 2
            q.order_by.return_value.offset.return_value.limit.return_value.all.return_value = [
                lost_post,
                found_post,
            ]
        elif model.__name__ == "MatchResult":
            q.filter.return_value.all.return_value = [
                m_lost_raw_low,
                m_lost_raw_high,
                m_lost_claimed_low,
                m_found_raw,
                m_found_claimed,
            ]
        else:
            q.filter.return_value.all.return_value = []
            q.filter.return_value.order_by.return_value.all.return_value = []
        return q

    mock_db.query.side_effect = _q

    with (
        patch("app.services.post_service.user_repo.get_by_ids", return_value={}),
        patch("app.services.post_service.card_ocr_repo.get_by_post_ids", return_value={}),
    ):
        result = post_service.list_posts(
            mock_db,
            user_id=owner_id,
            status=None,
            include_match_counts=True,
        )

    by_id = {item["id"]: item for item in result["items"]}
    # Chỉ đếm m_lost_raw_high (0.68 >= 0.55) + m_lost_claimed_low (đã claim); bỏ m_lost_raw_low (0.48)
    assert by_id[str(lost_post.id)]["ai_match_count"] == 2
    assert by_id[str(lost_post.id)]["claim_request_count"] == 1
    assert by_id[str(found_post.id)]["ai_match_count"] == 0
    assert by_id[str(found_post.id)]["claim_request_count"] == 1


def test_two_tier_min_score_defaults_and_confirmed_or_claimed_bypass():
    """
    Kiểm chứng bộ mốc 2 tầng:
    - Lưu DB mặc định DEFAULT_DB_MIN_SCORE = 0.45; Hiển thị UI mặc định DEFAULT_UI_MIN_SCORE = 0.55.
    - Trong get_post_matches (min_score=0.55):
      + Gợi ý chưa claim có điểm 0.48 -> bị lọc bỏ.
      + Gợi ý chưa claim có điểm 0.65 -> hiển thị.
      + Cặp đã confirmed hoặc đã lost_confirmed=True có điểm 0.48 (< 0.55) -> LUÔN hiển thị.
    """
    from app.services.matching_service import DEFAULT_DB_MIN_SCORE, DEFAULT_UI_MIN_SCORE

    assert DEFAULT_DB_MIN_SCORE == 0.45
    assert DEFAULT_UI_MIN_SCORE == 0.55

    cat_id = uuid.uuid4()
    lost_owner = _fake_user(role="user", name="Chu Mat")
    found_owner = _fake_user(role="user", name="Chu Nhat")
    lost_post = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=lost_owner.id,
        title="Mất ví da",
        category_id=cat_id,
    )
    found_low = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=found_owner.id,
        title="Nhặt ví thấp điểm",
        category_id=cat_id,
    )
    found_high = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=found_owner.id,
        title="Nhặt ví cao điểm",
        category_id=cat_id,
    )
    found_confirmed_low = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=found_owner.id,
        title="Nhặt ví đã confirmed dưới 55%",
        category_id=cat_id,
    )
    found_claimed_low = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=found_owner.id,
        title="Nhặt ví đã claim dưới 55%",
        category_id=cat_id,
    )

    def _make_rec(fp, score, status=MatchStatusEnum.pending, lost_conf=False, found_conf=False):
        r = MagicMock()
        r.id = uuid.uuid4()
        r.lost_post_id = lost_post.id
        r.found_post_id = fp.id
        r.lost_object_id = uuid.uuid4()
        r.found_object_id = uuid.uuid4()
        r.total_score = score
        r.image_score = score
        r.category_score = 1.0
        r.status = status
        r.lost_confirmed = lost_conf
        r.found_confirmed = found_conf
        r.confirmed_at = datetime.now(timezone.utc) if status == MatchStatusEnum.confirmed else None
        r.verification_note = None
        r.created_at = datetime.now(timezone.utc)
        return r

    rec_low = _make_rec(found_low, 0.48)
    rec_high = _make_rec(found_high, 0.65)
    rec_confirmed = _make_rec(
        found_confirmed_low,
        0.48,
        status=MatchStatusEnum.confirmed,
        lost_conf=True,
        found_conf=True,
    )
    rec_claimed = _make_rec(
        found_claimed_low,
        0.49,
        status=MatchStatusEnum.pending,
        lost_conf=True,
        found_conf=False,
    )

    mock_db = MagicMock()

    def _q(*models):
        q = MagicMock()
        if len(models) == 1 and models[0].__name__ == "Post":
            q.filter.return_value.first.return_value = lost_post
            q.filter.return_value.all.return_value = [
                found_low,
                found_high,
                found_confirmed_low,
                found_claimed_low,
            ]
        elif len(models) == 1 and models[0].__name__ == "MatchResult":
            q.filter.return_value.order_by.return_value.all.return_value = [
                rec_high,
                rec_claimed,
                rec_confirmed,
                rec_low,
            ]
        elif len(models) == 2:
            q.outerjoin.return_value.filter.return_value.all.return_value = []
        else:
            q.filter.return_value.all.return_value = []
            q.filter.return_value.order_by.return_value.all.return_value = []
        return q

    mock_db.query.side_effect = _q

    with (
        patch(
            "app.services.matching_service.user_repo.get_by_ids",
            return_value={lost_owner.id: lost_owner, found_owner.id: found_owner},
        ),
        patch("app.services.matching_service.card_ocr_repo.get_by_post_ids", return_value={}),
    ):
        res = matching_service.get_post_matches(mock_db, lost_post.id, current_user=lost_owner)

    returned_ids = {item["match_id"] for item in res["items"]}
    assert str(rec_high.id) in returned_ids
    assert str(rec_confirmed.id) in returned_ids
    assert str(rec_claimed.id) in returned_ids
    assert str(rec_low.id) not in returned_ids


def test_resolved_match_reports_is_resolved_and_cannot_be_rejected():
    """
    Sau khi resolve_match chuyển cả 2 bài sang resolved:
    - get_my_matches trả is_resolved=True và my_post_status='resolved'.
    - reject_match KHÔNG được phép hủy giao dịch đã bàn giao xong (raise ValueError).
    """
    cat_id = uuid.uuid4()
    lost_user = _fake_user(name="Anh Mat")
    found_user = _fake_user(name="Chi Nhat")

    lost_post = _fake_post(
        post_type=PostTypeEnum.lost,
        user_id=lost_user.id,
        title="Mất ổ SSD",
        category_id=cat_id,
    )
    found_post = _fake_post(
        post_type=PostTypeEnum.found,
        user_id=found_user.id,
        title="Nhặt ổ SSD",
        category_id=cat_id,
    )
    lost_post.status = PostStatusEnum.resolved
    found_post.status = PostStatusEnum.resolved

    rec = MagicMock()
    rec.id = uuid.uuid4()
    rec.lost_post_id = lost_post.id
    rec.found_post_id = found_post.id
    rec.status = MatchStatusEnum.confirmed
    rec.lost_confirmed = True
    rec.found_confirmed = True
    rec.total_score = 0.88
    rec.image_score = 0.85
    rec.category_score = 1.0
    rec.verification_note = "cái này màu đen"
    rec.confirmed_at = datetime.now(timezone.utc)
    rec.created_at = datetime.now(timezone.utc)

    # 1. reject_match bị chặn khi cả 2 bài đã resolved
    mock_db_reject = MagicMock()
    mock_db_reject.query.return_value.filter.return_value.all.return_value = [lost_post, found_post]
    with patch("app.services.matching_service.match_result_repo.get", return_value=rec):
        with pytest.raises(ValueError):
            matching_service.reject_match(mock_db_reject, rec.id, current_user=found_user)

    # 2. get_my_matches trả is_resolved=True và my_post_status=resolved
    mock_db_list = MagicMock()
    post_call = {"n": 0}

    def _q(model):
        q = MagicMock()
        if model.__name__ == "Post":
            post_call["n"] += 1
            if post_call["n"] == 1:
                q.filter.return_value.all.return_value = [found_post]
            else:
                q.filter.return_value.all.return_value = [lost_post]
        elif model.__name__ == "MatchResult":
            q.filter.return_value.order_by.return_value.limit.return_value.all.return_value = [rec]
        else:
            q.filter.return_value.all.return_value = []
            q.filter.return_value.order_by.return_value.all.return_value = []
        return q

    mock_db_list.query.side_effect = _q

    with patch(
        "app.services.matching_service.user_repo.get_by_ids",
        return_value={lost_user.id: lost_user},
    ):
        res = matching_service.get_my_matches(mock_db_list, found_user)

    assert res["total"] == 1
    assert res["items"][0]["is_resolved"] is True
    assert res["items"][0]["my_post_status"] == PostStatusEnum.resolved
