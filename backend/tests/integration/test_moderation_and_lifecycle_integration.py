from __future__ import annotations

import io
import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from rq import Queue, SimpleWorker

from app.ai.detection.dino_client import DinoDetectionResult
from app.core.security import hash_password
from app.infrastructure.queue import ai_job_queue
from app.main import app
from app.models.category import Category
from app.models.enums import MatchStatusEnum, PostStatusEnum
from app.models.match_result import MatchResult
from app.models.post import Post
from app.models.user import User


def _make_jpeg_bytes(color: tuple[int, int, int] = (90, 90, 90)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (320, 240), color=color).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _unit_vector_512(seed_index: int = 3) -> list[float]:
    vec = [0.0] * 512
    vec[seed_index] = 1.0
    return vec


def _create_user_and_headers(
    client: TestClient,
    *,
    email: str,
    full_name: str,
    phone: str,
) -> tuple[str, dict[str, str]]:
    resp = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": full_name,
            "phone": phone,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


def _seed_admin_and_category(db_session, client: TestClient) -> tuple[dict[str, str], str]:
    admin = User(
        id=uuid.uuid4(),
        email="mod-admin@timlai.io.vn",
        password_hash=hash_password("AdminPass123!"),
        full_name="Mod Admin",
        phone="0900000001",
        role="admin",
        is_active=True,
    )
    cat = Category(id=uuid.uuid4(), name="wallet", name_vi="Ví / Bóp", icon="wallet")
    db_session.add_all([admin, cat])
    db_session.commit()

    login_resp = client.post(
        "/api/auth/login",
        json={"email": "mod-admin@timlai.io.vn", "password": "AdminPass123!"},
    )
    assert login_resp.status_code == 200
    headers_admin = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}
    return headers_admin, str(cat.id)


@pytest.mark.integration
def test_report_admin_moderation_hide_post_and_lock_user(
    db_session,
    in_memory_storage,
):
    client = TestClient(app)
    _ = in_memory_storage

    author_id, headers_author = _create_user_and_headers(
        client,
        email="spammer@hust.edu.vn",
        full_name="Author User",
        phone="0910000001",
    )
    _, headers_reporter = _create_user_and_headers(
        client,
        email="reporter@hust.edu.vn",
        full_name="Reporter User",
        phone="0910000002",
    )
    headers_admin, category_id = _seed_admin_and_category(db_session, client)

    # Create active post asynchronously (left active even before worker completes)
    create_resp = client.post(
        "/api/posts?run_async=true&run_matching=false",
        headers=headers_author,
        data={
            "post_type": "lost",
            "title": "Mất ví da nâu gần C1",
            "category_id": category_id,
            "location_name": "Tòa C1 Bách Khoa",
            "latitude": "21.0040",
            "longitude": "105.8430",
        },
        files=[("files", ("wallet.jpg", _make_jpeg_bytes(), "image/jpeg"))],
    )
    assert create_resp.status_code == 201, create_resp.text
    post_id = create_resp.json()["id"]

    # Reporter flags post; duplicate report from same reporter returns 409
    report_resp = client.post(
        f"/api/posts/{post_id}/report",
        headers=headers_reporter,
        json={"reason": "spam", "details": "Bài đăng lặp nhiều lần"},
    )
    assert report_resp.status_code == 201, report_resp.text
    report_id = report_resp.json()["id"]

    dup_resp = client.post(
        f"/api/posts/{post_id}/report",
        headers=headers_reporter,
        json={"reason": "spam"},
    )
    assert dup_resp.status_code == 409

    # Admin inspects pending reports and hides the post
    reports_list = client.get("/api/admin/reports?status=pending", headers=headers_admin)
    assert reports_list.status_code == 200
    assert reports_list.json()["pending_count"] >= 1
    assert reports_list.json()["items"][0]["post"]["id"] == post_id

    review_resp = client.patch(
        f"/api/admin/reports/{report_id}",
        headers=headers_admin,
        json={"action": "hide_post"},
    )
    assert review_resp.status_code == 200, review_resp.text
    assert review_resp.json()["status"] == "resolved_hidden"
    assert review_resp.json()["post_status"] == "closed"

    # Closed post is hidden from public/strangers (404) & feed, visible only to owner/admin (200),
    # and cannot be edited/deleted by author (403)
    assert client.get(f"/api/posts/{post_id}").status_code == 404
    assert client.get(f"/api/posts/{post_id}", headers=headers_reporter).status_code == 404
    assert client.get(f"/api/posts/{post_id}", headers=headers_author).status_code == 200
    assert client.get(f"/api/posts/{post_id}", headers=headers_admin).status_code == 200
    feed_ids = [item["id"] for item in client.get("/api/posts").json()["items"]]
    assert post_id not in feed_ids
    assert client.get("/api/posts?status=closed", headers=headers_author).status_code == 403
    assert (
        client.patch(
            f"/api/posts/{post_id}",
            headers=headers_author,
            json={"title": "Cố tình sửa bài bị ẩn"},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/posts/{post_id}", headers=headers_author).status_code == 403

    # Admin exports CSV cleanly and locks the author account -> existing JWT gets rejected with 401
    csv_resp = client.get("/api/admin/export/posts.csv", headers=headers_admin)
    assert csv_resp.status_code == 200
    assert "Mất ví da nâu gần C1" in csv_resp.text

    lock_resp = client.patch(
        f"/api/admin/users/{author_id}",
        headers=headers_admin,
        json={"is_active": False},
    )
    assert lock_resp.status_code == 200
    assert lock_resp.json()["is_active"] is False
    assert client.get("/api/auth/me", headers=headers_author).status_code == 401


@pytest.mark.integration
def test_delete_post_cancels_queued_rq_job_and_cleans_storage(
    db_session,
    redis_conn,
    in_memory_storage,
):
    client = TestClient(app)
    _, headers_user = _create_user_and_headers(
        client,
        email="owner-del@hust.edu.vn",
        full_name="Delete Owner",
        phone="0910000003",
    )
    _, category_id = _seed_admin_and_category(db_session, client)

    resp = client.post(
        "/api/posts?run_async=true&run_matching=false",
        headers=headers_user,
        data={
            "post_type": "found",
            "title": "Nhặt được ví da đen",
            "category_id": category_id,
            "location_name": "Ký túc xá B9",
            "latitude": "21.0030",
            "longitude": "105.8420",
        },
        files=[("files", ("wallet_del.jpg", _make_jpeg_bytes(), "image/jpeg"))],
    )
    assert resp.status_code == 201, resp.text
    post_id = resp.json()["id"]
    job_id = f"post-ai-{post_id}"

    rq_queue = Queue(name=ai_job_queue.queue_name, connection=redis_conn)
    assert job_id in rq_queue.job_ids
    assert len(in_memory_storage.objects) == 1

    del_resp = client.delete(f"/api/posts/{post_id}", headers=headers_user)
    assert del_resp.status_code == 200, del_resp.text
    assert del_resp.json()["deleted"] is True

    db_session.expire_all()
    assert db_session.query(Post).filter(Post.id == uuid.UUID(post_id)).first() is None
    assert job_id not in rq_queue.job_ids
    assert len(in_memory_storage.objects) == 0


@pytest.mark.integration
def test_reject_match_keeps_both_posts_active_and_contact_locked(
    db_session,
    redis_conn,
    in_memory_storage,
):
    client = TestClient(app)
    _ = in_memory_storage

    _, headers_loser = _create_user_and_headers(
        client,
        email="loser-rej@hust.edu.vn",
        full_name="Loser Reject",
        phone="0910000004",
    )
    _, headers_finder = _create_user_and_headers(
        client,
        email="finder-rej@hust.edu.vn",
        full_name="Finder Reject",
        phone="0910000005",
    )
    _, category_id = _seed_admin_and_category(db_session, client)

    with (
        patch(
            "app.services.detection_service.dino_client.detect_objects",
            return_value=[DinoDetectionResult("wallet", 0.91, [30.0, 30.0, 280.0, 210.0])],
        ),
        patch(
            "app.services.embedding_service.clip_embedder.embed_image_bytes",
            return_value=_unit_vector_512(seed_index=11),
        ),
    ):
        lost_resp = client.post(
            "/api/posts?run_async=true&run_matching=true",
            headers=headers_loser,
            data={
                "post_type": "lost",
                "title": "Mất ví da màu đen",
                "category_id": category_id,
                "location_name": "Thư viện Tạ Quang Bửu",
                "latitude": "21.0045",
                "longitude": "105.8431",
                "radius_meters": "400",
            },
            files=[("files", ("lost_w.jpg", _make_jpeg_bytes((20, 20, 20)), "image/jpeg"))],
        )
        assert lost_resp.status_code == 201, lost_resp.text
        lost_post_id = lost_resp.json()["id"]

        found_resp = client.post(
            "/api/posts?run_async=true&run_matching=true",
            headers=headers_finder,
            data={
                "post_type": "found",
                "title": "Nhặt được ví da đen",
                "category_id": category_id,
                "location_name": "Sân C2 Bách Khoa",
                "latitude": "21.0048",
                "longitude": "105.8435",
                "radius_meters": "300",
            },
            files=[("files", ("found_w.jpg", _make_jpeg_bytes((25, 25, 25)), "image/jpeg"))],
        )
        assert found_resp.status_code == 201, found_resp.text
        found_post_id = found_resp.json()["id"]

        rq_queue = Queue(name=ai_job_queue.queue_name, connection=redis_conn)
        assert SimpleWorker([rq_queue], connection=redis_conn).work(burst=True) is True

    db_session.expire_all()
    match_row = (
        db_session.query(MatchResult)
        .filter(
            MatchResult.lost_post_id == uuid.UUID(lost_post_id),
            MatchResult.found_post_id == uuid.UUID(found_post_id),
        )
        .one()
    )

    # Loser confirms first, then Finder rejects -> status becomes rejected, contact stays locked, posts stay active
    confirm_resp = client.post(
        f"/api/matching/{match_row.id}/confirm",
        headers=headers_loser,
        json={"verification_note": "Bên trong có ảnh thẻ"},
    )
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["contact_unlocked"] is False

    reject_resp = client.post(
        f"/api/matching/{match_row.id}/reject",
        headers=headers_finder,
    )
    assert reject_resp.status_code == 200, reject_resp.text
    rej_data = reject_resp.json()
    assert rej_data["status"] == "rejected"
    assert rej_data["contact_unlocked"] is False
    assert rej_data["counterpart_contact"] is None

    db_session.expire_all()
    db_session.refresh(match_row)
    assert match_row.status == MatchStatusEnum.rejected
    assert (
        db_session.query(Post).filter(Post.id == uuid.UUID(lost_post_id)).one().status
        == PostStatusEnum.active
    )
    assert (
        db_session.query(Post).filter(Post.id == uuid.UUID(found_post_id)).one().status
        == PostStatusEnum.active
    )
