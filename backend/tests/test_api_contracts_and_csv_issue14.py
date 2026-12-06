import csv
import io
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api import dependencies
from app.main import app
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum
from app.schemas.admin import AdminReportPostSummary
from app.services.admin_service import admin_service
from app.services.matching_service import matching_service
from app.services.post_service import normalize_location_payload, post_service


def _make_jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (60, 60), color=(100, 120, 140)).save(buf, format="JPEG")
    return buf.getvalue()


def test_export_posts_csv_sanitizes_formula_injection():
    author_id = uuid.uuid4()
    fake_post = SimpleNamespace(
        id=uuid.uuid4(),
        post_type=PostTypeEnum.lost,
        status=PostStatusEnum.active,
        title="=CMD|' /C calc'!A0",
        category_id=None,
        location_name="+SUM(1,1)",
        user_id=author_id,
        event_time=None,
        created_at=datetime.now(timezone.utc),
    )
    fake_author = SimpleNamespace(
        id=author_id,
        full_name="@evil_user",
        email="-bad@example.com",
    )
    mock_db = MagicMock()
    mock_db.query.return_value.order_by.return_value.all.return_value = [fake_post]

    with patch(
        "app.services.admin_service.user_repo.get_by_ids", return_value={author_id: fake_author}
    ):
        csv_text = admin_service.export_posts_csv(mock_db)

    rows = list(csv.reader(io.StringIO(csv_text.lstrip("\ufeff"))))
    assert len(rows) == 2
    data_row = rows[1]
    assert data_row[3].startswith("'=CMD")
    assert data_row[5].startswith("'+SUM")
    assert data_row[6].startswith("'@evil_user")
    assert data_row[7].startswith("'-bad@example.com")


def test_admin_report_post_summary_preserves_raw_and_blurred_image_urls():
    summary = AdminReportPostSummary.model_validate(
        {
            "id": str(uuid.uuid4()),
            "title": "CCCD",
            "post_type": "found",
            "status": "active",
            "raw_image_urls": ["https://presigned.example/raw.jpg"],
            "blurred_image_urls": ["https://public.example/blur.jpg"],
        }
    )
    assert summary.raw_image_urls == ["https://presigned.example/raw.jpg"]
    assert summary.blurred_image_urls == ["https://public.example/blur.jpg"]


def test_get_post_matches_requires_auth_401_excludes_rejected_and_counts_total_before_limit():
    # 1. Chưa đăng nhập -> 401 (không phải 403)
    client = TestClient(app)
    resp = client.get(f"/api/matching/post/{uuid.uuid4()}")
    assert resp.status_code == 401

    # 2. Lọc bỏ match rejected và tính total TRƯỚC khi cắt [:limit]
    owner_id = uuid.uuid4()
    owner = SimpleNamespace(id=owner_id, role="user", is_active=True)
    src_post = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=owner_id,
        post_type=PostTypeEnum.lost,
        status=PostStatusEnum.active,
        title="Mất ví da",
        description="Ví đen",
        category_id=None,
        location_name="Quận 1",
        latitude=None,
        longitude=None,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=None,
    )
    cp1 = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        title="Nhặt ví da 1",
        description="Ví 1",
        category_id=None,
        location_name="Q1",
        latitude=None,
        longitude=None,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=None,
    )
    cp2 = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        title="Nhặt ví da 2",
        description="Ví 2",
        category_id=None,
        location_name="Q1",
        latitude=None,
        longitude=None,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=None,
    )
    cp_rej = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        title="Ví bị từ chối",
        description="",
        category_id=None,
        location_name="Q1",
        latitude=None,
        longitude=None,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=None,
    )

    m1 = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=src_post.id,
        found_post_id=cp1.id,
        lost_object_id=None,
        found_object_id=None,
        total_score=0.9,
        image_score=0.9,
        category_score=1.0,
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        found_confirmed=False,
        confirmed_at=None,
        verification_note=None,
        created_at=None,
    )
    m2 = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=src_post.id,
        found_post_id=cp2.id,
        lost_object_id=None,
        found_object_id=None,
        total_score=0.8,
        image_score=0.8,
        category_score=1.0,
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        found_confirmed=False,
        confirmed_at=None,
        verification_note=None,
        created_at=None,
    )
    m_rej = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=src_post.id,
        found_post_id=cp_rej.id,
        lost_object_id=None,
        found_object_id=None,
        total_score=0.95,
        image_score=0.95,
        category_score=1.0,
        status=MatchStatusEnum.rejected,
        lost_confirmed=False,
        found_confirmed=False,
        confirmed_at=None,
        verification_note=None,
        created_at=None,
    )

    mock_db = MagicMock()
    q_post = MagicMock()
    q_post.filter.return_value.first.return_value = src_post
    q_matches = MagicMock()
    q_matches.filter.return_value.filter.return_value.order_by.return_value.all.return_value = [
        m1,
        m2,
        m_rej,
    ]
    q_matches.filter.return_value.order_by.return_value.all.return_value = [m1, m2, m_rej]
    q_cand_posts = MagicMock()
    q_cand_posts.filter.return_value.all.return_value = [cp1, cp2, cp_rej]
    q_imgs = MagicMock()
    q_imgs.filter.return_value.order_by.return_value.all.return_value = []
    q_objs = MagicMock()
    q_objs.outerjoin.return_value.filter.return_value.all.return_value = []
    mock_db.query.side_effect = [q_post, q_matches, q_cand_posts, q_imgs, q_objs]

    with (
        patch("app.services.matching_service.user_repo.get_by_ids", return_value={}),
        patch("app.services.matching_service.card_ocr_repo.get_by_post_ids", return_value={}),
    ):
        res = matching_service.get_post_matches(
            mock_db, src_post.id, min_score=0.5, limit=1, current_user=owner
        )

    assert res["total"] == 2
    assert len(res["items"]) == 1
    assert res["items"][0]["match_id"] == str(m1.id)


def test_post_validation_rejects_blank_title_missing_category_bad_route_json_and_coords():
    # 1. JSON lộ trình sai định dạng -> raise ValueError (không phải JSONDecodeError)
    with pytest.raises(ValueError):
        normalize_location_payload(PostTypeEnum.lost, route_points="{not valid json")

    # 2. Tọa độ ngoài phạm vi hoặc bán kính âm -> raise ValueError
    with pytest.raises(ValueError):
        normalize_location_payload(PostTypeEnum.lost, latitude=95.0, longitude=105.0)
    with pytest.raises(ValueError):
        normalize_location_payload(
            PostTypeEnum.lost, latitude=21.0, longitude=105.0, radius_meters=-10
        )

    # 3. Tiêu đề toàn dấu cách -> raise ValueError
    fake_file = SimpleNamespace(
        filename="a.jpg",
        content_type="image/jpeg",
        file=io.BytesIO(_make_jpeg_bytes()),
    )
    mock_db = MagicMock()
    with pytest.raises(ValueError):
        post_service.create_post(
            mock_db,
            post_type=PostTypeEnum.lost,
            title="   ",
            category_id=uuid.uuid4(),
            files=[fake_file],
        )

    # 4. Danh mục không tồn tại -> raise ValueError
    mock_db_cat = MagicMock()
    mock_db_cat.query.return_value.filter.return_value.first.return_value = None
    with pytest.raises(ValueError):
        post_service.create_post(
            mock_db_cat,
            post_type=PostTypeEnum.lost,
            title="Mất ví da nâu",
            category_id=uuid.uuid4(),
            files=[fake_file],
        )


def test_update_post_clears_location_name_and_triggers_rematching_on_active_post():
    owner_id = uuid.uuid4()
    owner = SimpleNamespace(id=owner_id, role="user", is_active=True)
    post = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=owner_id,
        title="Mất ví da",
        description="Ví đen",
        post_type=PostTypeEnum.lost,
        status=PostStatusEnum.active,
        category_id=uuid.uuid4(),
        location_name="Cổng Parabol",
        latitude=21.0,
        longitude=105.84,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=datetime.now(timezone.utc),
    )

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = post
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: owner
    try:
        client = TestClient(app)
        with patch("app.api.routes.posts.matching_service.match_post_safely") as mock_rematch:
            r_upd = client.patch(
                f"/api/posts/{post.id}",
                json={"title": "Mất ví da màu đen", "location_name": ""},
            )
            assert r_upd.status_code == 200
            assert post.location_name is None
            assert mock_rematch.called

        post.location_name = "Địa điểm cũ"
        with patch("app.api.routes.posts.matching_service.match_post_safely") as mock_rematch_loc:
            r_loc = client.put(
                f"/api/posts/{post.id}/location",
                json={"location_name": "", "latitude": 21.01, "longitude": 105.85},
            )
            assert r_loc.status_code == 200
            assert post.location_name is None
            assert mock_rematch_loc.called
    finally:
        app.dependency_overrides.clear()


def test_map_posts_enforces_limit_and_evaluation_uses_neutral_tie_breaker():
    # 1. GET /api/posts/map?limit=600 -> 422 (vượt trần 500)
    client = TestClient(app)
    r_bad = client.get("/api/posts/map?limit=600")
    assert r_bad.status_code == 422

    # 2. post_service.get_map_posts mặc định giới hạn 300
    mock_db = MagicMock()
    q = mock_db.query.return_value.filter.return_value.filter.return_value.order_by.return_value
    q.limit.return_value.all.return_value = []
    post_service.get_map_posts(mock_db)
    q.limit.assert_called_once_with(300)

    # 3. evaluation_service.py không còn tie-breaker thiên vị ground-truth
    eval_src = (
        Path(__file__).resolve().parents[1] / "app" / "services" / "evaluation_service.py"
    ).read_text(encoding="utf-8")
    assert "1 if x[0].id == found_p.id else 0" not in eval_src
    assert "1 if x[0].id == lost_p.id else 0" not in eval_src
