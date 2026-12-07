import uuid
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.api import dependencies
from app.main import app
from app.models.enums import PostStatusEnum


def _fake_user(role: str = "user") -> MagicMock:
    u = MagicMock()
    u.id = uuid.uuid4()
    u.email = f"{role}@hust.edu.vn"
    u.role = role
    u.is_active = True
    return u


def test_update_post_location_happy_path_errors_and_validation():
    mock_db = MagicMock()
    owner = _fake_user()
    post_id = uuid.uuid4()

    updated_post = MagicMock()
    updated_post.id = post_id
    updated_post.status = PostStatusEnum.active
    updated_post.location_name = "Cổng Parabol Bách Khoa"
    updated_post.latitude = 21.0045
    updated_post.longitude = 105.8431
    updated_post.radius_meters = 500.0
    updated_post.route_points = [
        {"order": 1, "latitude": 21.0045, "longitude": 105.8431, "note": "Cổng"},
        {"order": 2, "latitude": 21.0061, "longitude": 105.8452, "note": "Thư viện"},
    ]

    valid_payload = {
        "location_name": "Cổng Parabol Bách Khoa",
        "latitude": 21.0045,
        "longitude": 105.8431,
        "radius_meters": 500.0,
        "route_points": updated_post.route_points,
    }

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = lambda: owner
    try:
        client = TestClient(app)
        with (
            patch(
                "app.api.routes.posts.post_service.update_post_location",
                return_value=updated_post,
            ),
            patch("app.api.routes.posts._rematch_post_in_background") as mock_rematch,
        ):
            ok = client.put(f"/api/posts/{post_id}/location", json=valid_payload)
            assert ok.status_code == 200
            data = ok.json()
            assert data["id"] == str(post_id)
            assert data["radius_meters"] == 500.0
            assert len(data["route_points"]) == 2
            mock_rematch.assert_called_once_with(post_id)

        with patch(
            "app.api.routes.posts.post_service.update_post_location",
            side_effect=PermissionError("Không có quyền"),
        ):
            assert (
                client.put(f"/api/posts/{post_id}/location", json=valid_payload).status_code == 403
            )

        with patch(
            "app.api.routes.posts.post_service.update_post_location",
            side_effect=LookupError("missing"),
        ):
            assert (
                client.put(f"/api/posts/{post_id}/location", json=valid_payload).status_code == 404
            )

        with patch(
            "app.api.routes.posts.post_service.update_post_location",
            side_effect=ValueError("invalid"),
        ):
            assert (
                client.put(f"/api/posts/{post_id}/location", json=valid_payload).status_code == 400
            )

        # Pydantic validation rejects out-of-range latitude/radius
        bad_resp = client.put(
            f"/api/posts/{post_id}/location",
            json={"latitude": 120.0, "longitude": 105.8431, "radius_meters": 500.0},
        )
        assert bad_resp.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_get_post_route_matches_happy_path_and_404():
    mock_db = MagicMock()
    post_id = uuid.uuid4()
    expected = {
        "post": {"id": str(post_id), "title": "Mất thẻ"},
        "total_matches": 1,
        "matches": [
            {
                "distance_meters": 42.5,
                "radius_meters": 500.0,
                "is_matched": True,
                "candidate_post": {"id": str(uuid.uuid4()), "title": "Nhặt thẻ"},
            }
        ],
    }

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        with patch(
            "app.api.routes.posts.post_service.get_post_route_matches",
            return_value=expected,
        ) as mock_route_matches:
            resp = client.get(
                f"/api/posts/{post_id}/route-matches?radius_meters=750&same_category_only=true&include_out_of_radius=true"
            )
            assert resp.status_code == 200
            assert resp.json()["total_matches"] == 1
            assert mock_route_matches.call_args.kwargs["radius_meters"] == 750.0
            assert mock_route_matches.call_args.kwargs["same_category_only"] is True
            assert mock_route_matches.call_args.kwargs["include_out_of_radius"] is True

        with patch(
            "app.api.routes.posts.post_service.get_post_route_matches",
            side_effect=LookupError("missing"),
        ):
            assert client.get(f"/api/posts/{post_id}/route-matches").status_code == 404
    finally:
        app.dependency_overrides.clear()
