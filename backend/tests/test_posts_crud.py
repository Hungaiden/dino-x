import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.api import dependencies
from app.main import app
from app.models.enums import PostStatusEnum, PostTypeEnum
from app.services.post_service import post_service


def _fake_user(role: str = "user", uid: uuid.UUID | None = None) -> MagicMock:
    u = MagicMock()
    u.id = uid or uuid.uuid4()
    u.email = f"{role}@hust.edu.vn"
    u.full_name = "Test User"
    u.phone = "0912345678"
    u.role = role
    u.is_active = True
    return u


def _fake_post(
    user_id: uuid.UUID | None = None, post_type: PostTypeEnum = PostTypeEnum.lost
) -> MagicMock:
    p = MagicMock()
    p.id = uuid.uuid4()
    p.user_id = user_id
    p.category_id = uuid.uuid4()
    p.post_type = post_type
    p.title = "Mất ví da màu đen"
    p.description = "Rơi gần thư viện"
    p.location_name = "Thư viện Tạ Quang Bửu"
    p.latitude = 21.0045
    p.longitude = 105.8431
    p.radius_meters = 300.0
    p.route_points = [{"order": 1, "latitude": 21.0045, "longitude": 105.8431}]
    p.event_time = datetime.now(timezone.utc)
    p.status = PostStatusEnum.active
    p.created_at = datetime.now(timezone.utc)
    p.updated_at = datetime.now(timezone.utc)
    return p


def test_list_posts_and_my_posts_endpoints():
    mock_db = MagicMock()
    owner = _fake_user()
    sample_response = {
        "total": 1,
        "skip": 0,
        "limit": 20,
        "items": [
            {
                "id": str(uuid.uuid4()),
                "user_id": str(owner.id),
                "title": "Mất ví da màu đen",
                "description": "Rơi gần thư viện",
                "post_type": PostTypeEnum.lost,
                "status": PostStatusEnum.active,
                "category": None,
                "author": {"id": str(owner.id), "full_name": "Test User"},
                "location_name": "Thư viện Tạ Quang Bửu",
                "latitude": 21.0045,
                "longitude": 105.8431,
                "radius_meters": 300.0,
                "route_points": [],
                "primary_image_url": None,
                "image_urls": [],
                "detected_objects_count": 1,
                "has_card_ocr": False,
                "event_time": None,
                "created_at": datetime.now(timezone.utc),
            }
        ],
    }

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: owner
    try:
        client = TestClient(app)
        with patch(
            "app.api.routes.posts.post_service.list_posts", return_value=sample_response
        ) as mock_list:
            resp = client.get("/api/posts?post_type=lost&search=ví")
            assert resp.status_code == 200
            assert resp.json()["total"] == 1
            assert mock_list.call_args.kwargs["post_type"] == PostTypeEnum.lost

            me_resp = client.get("/api/posts/me")
            assert me_resp.status_code == 200
            assert mock_list.call_args.kwargs["user_id"] == owner.id
    finally:
        app.dependency_overrides.clear()


def test_get_post_detail_returns_404_when_missing():
    mock_db = MagicMock()
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        with patch(
            "app.api.routes.posts.post_service.get_post_detail",
            side_effect=LookupError("not found"),
        ):
            resp = client.get(f"/api/posts/{uuid.uuid4()}")
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_update_and_delete_post_enforces_owner_or_admin():
    mock_db = MagicMock()
    owner = _fake_user(role="user")
    stranger = _fake_user(role="user")
    admin = _fake_user(role="admin")
    post = _fake_post(user_id=owner.id)

    mock_db.query.return_value.filter.return_value.first.return_value = post

    # Stranger cannot update post
    try:
        post_service.update_post(mock_db, post.id, current_user=stranger, title="Hacked")
        raise AssertionError("Expected PermissionError for stranger")
    except PermissionError:
        pass

    # Owner can update title and status
    updated = post_service.update_post(mock_db, post.id, current_user=owner, title="Ví da nâu")
    assert updated.title == "Ví da nâu"

    updated_status = post_service.update_post_status(
        mock_db, post.id, current_user=owner, status=PostStatusEnum.resolved
    )
    assert updated_status.status == PostStatusEnum.resolved

    # Admin can delete post and cleans up storage files safely
    mock_img = MagicMock()
    mock_img.original_url = "http://localhost:9000/lost-and-found/orig.jpg"
    mock_img.thumbnail_url = None
    mock_obj = MagicMock()
    mock_obj.crop_image_url = "http://localhost:9000/lost-and-found/crop.jpg"

    mock_db.query.return_value.filter.return_value.all.side_effect = [[mock_img], [mock_obj]]
    with patch("app.services.post_service.storage_client.delete_file") as mock_del:
        res = post_service.delete_post(mock_db, post.id, current_user=admin)
    assert res["deleted"] is True
    assert mock_del.call_count == 2
    mock_db.delete.assert_called_once_with(post)


def test_update_status_endpoint_forbids_non_owner():
    mock_db = MagicMock()
    stranger = _fake_user(role="user")
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: stranger
    try:
        client = TestClient(app)
        with patch(
            "app.api.routes.posts.post_service.update_post_status",
            side_effect=PermissionError("Không có quyền."),
        ):
            resp = client.patch(
                f"/api/posts/{uuid.uuid4()}/status",
                json={"status": "resolved"},
            )
        assert resp.status_code == 403
    finally:
        app.dependency_overrides.clear()
