import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api import dependencies
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.main import app


def _make_fake_user(
    *,
    email: str = "student@hust.edu.vn",
    password: str = "Secret123!",
    full_name: str = "Nguyen Van A",
    phone: str | None = "0912345678",
    role: str = "user",
    is_active: bool = True,
) -> MagicMock:
    user = MagicMock()
    user.id = uuid.uuid4()
    user.email = email
    user.password_hash = hash_password(password)
    user.full_name = full_name
    user.phone = phone
    user.role = role
    user.is_active = is_active
    user.created_at = datetime.now(timezone.utc)
    return user


def test_password_hashing_and_verification():
    hashed = hash_password("MyStrongPass123!")
    assert hashed != "MyStrongPass123!"
    assert verify_password("MyStrongPass123!", hashed) is True
    assert verify_password("WrongPass!", hashed) is False


def test_jwt_create_and_decode_roundtrip():
    uid = str(uuid.uuid4())
    token = create_access_token(subject=uid, role="user")
    payload = decode_access_token(token)
    assert payload["sub"] == uid
    assert payload["role"] == "user"
    assert "exp" in payload


def test_register_success_and_duplicate_email_conflict():
    mock_db = MagicMock()
    created_user = _make_fake_user(email="newuser@hust.edu.vn", full_name="Tran Thi B")

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        with (
            patch("app.services.auth_service.user_repo.get_by_email", return_value=None),
            patch("app.services.auth_service.user_repo.create_user", return_value=created_user),
        ):
            resp = client.post(
                "/api/auth/register",
                json={
                    "email": "newuser@hust.edu.vn",
                    "password": "Password123",
                    "full_name": "Tran Thi B",
                    "phone": "0987654321",
                },
            )
        assert resp.status_code == 201
        data = resp.json()
        assert data["token_type"] == "bearer"
        assert data["access_token"]
        assert data["user"]["email"] == "newuser@hust.edu.vn"
        assert data["user"]["role"] == "user"

        with patch("app.services.auth_service.user_repo.get_by_email", return_value=created_user):
            dup_resp = client.post(
                "/api/auth/register",
                json={
                    "email": "newuser@hust.edu.vn",
                    "password": "Password123",
                    "full_name": "Tran Thi B",
                },
            )
        assert dup_resp.status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_login_success_and_invalid_password():
    mock_db = MagicMock()
    existing = _make_fake_user(email="login@hust.edu.vn", password="CorrectPassword1")

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        with patch("app.services.auth_service.user_repo.get_by_email", return_value=existing):
            ok_resp = client.post(
                "/api/auth/login",
                json={"email": "login@hust.edu.vn", "password": "CorrectPassword1"},
            )
            bad_resp = client.post(
                "/api/auth/login",
                json={"email": "login@hust.edu.vn", "password": "WrongPassword!"},
            )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["access_token"]
        assert ok_resp.json()["user"]["email"] == "login@hust.edu.vn"
        assert bad_resp.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_me_update_profile_and_change_password():
    mock_db = MagicMock()
    user = _make_fake_user(email="me@hust.edu.vn", password="OldPassword123")
    token = create_access_token(subject=str(user.id), role=user.role)
    headers = {"Authorization": f"Bearer {token}"}

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        with patch("app.api.dependencies.user_repo.get", return_value=user):
            me_resp = client.get("/api/auth/me", headers=headers)
            assert me_resp.status_code == 200
            assert me_resp.json()["email"] == "me@hust.edu.vn"

            patch_resp = client.patch(
                "/api/auth/me",
                headers=headers,
                json={"full_name": "Nguyen Updated", "phone": "0909111222"},
            )
            assert patch_resp.status_code == 200
            assert user.full_name == "Nguyen Updated"
            assert user.phone == "0909111222"

            wrong_pw_resp = client.post(
                "/api/auth/change-password",
                headers=headers,
                json={"current_password": "WrongOldPassword", "new_password": "NewPassword456"},
            )
            assert wrong_pw_resp.status_code == 400

            ok_pw_resp = client.post(
                "/api/auth/change-password",
                headers=headers,
                json={"current_password": "OldPassword123", "new_password": "NewPassword456"},
            )
            assert ok_pw_resp.status_code == 200
            assert verify_password("NewPassword456", user.password_hash) is True
    finally:
        app.dependency_overrides.clear()


def test_me_requires_valid_bearer_token():
    mock_db = MagicMock()
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        resp_missing = client.get("/api/auth/me")
        assert resp_missing.status_code == 401

        resp_invalid = client.get(
            "/api/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}
        )
        assert resp_invalid.status_code == 401
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role,expected_ok", [("admin", True), ("user", False)])
def test_get_current_admin_dependency(role, expected_ok):
    user = _make_fake_user(role=role)
    if expected_ok:
        assert dependencies.get_current_admin(current_user=user) == user
    else:
        with pytest.raises(Exception) as exc_info:
            dependencies.get_current_admin(current_user=user)
        assert getattr(exc_info.value, "status_code", None) == 403
