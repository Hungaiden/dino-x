from __future__ import annotations

import io
import json
import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from rq import Queue, SimpleWorker

from app.ai.detection.dino_client import DinoDetectionResult
from app.ai.ocr.card_parser import OCRLine, parse_card_ocr_lines
from app.core.security import hash_password
from app.infrastructure.queue import ai_job_queue
from app.main import app
from app.models.detected_object import DetectedObject
from app.models.enums import MatchStatusEnum, PostStatusEnum, ProcessingStatusEnum
from app.models.match_result import MatchResult
from app.models.notification import Notification
from app.models.object_embedding import ObjectEmbedding
from app.models.post import Post
from app.models.post_image import PostImage
from app.models.user import User


def _make_jpeg_bytes(color: tuple[int, int, int] = (40, 120, 200)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (600, 400), color=color)
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _unit_vector_512(seed_index: int = 0) -> list[float]:
    vec = [0.0] * 512
    vec[seed_index] = 1.0
    return vec


def _make_fake_ocr_info(raw_id: str, holder_name: str, *, post_title: str | None = None):
    lines = [
        OCRLine(
            text="CAN CUOC CONG DAN",
            confidence=0.98,
            bbox=[[40.0, 30.0], [320.0, 30.0], [320.0, 65.0], [40.0, 65.0]],
        ),
        OCRLine(
            text=f"So: {raw_id}",
            confidence=0.99,
            bbox=[[40.0, 110.0], [380.0, 110.0], [380.0, 150.0], [40.0, 150.0]],
        ),
        OCRLine(
            text=f"Ho va ten: {holder_name}",
            confidence=0.97,
            bbox=[[40.0, 175.0], [420.0, 175.0], [420.0, 215.0], [40.0, 215.0]],
        ),
    ]
    return parse_card_ocr_lines(lines, post_title=post_title)


@pytest.mark.integration
def test_full_lost_found_lifecycle_with_real_postgres_pgvector_and_rq_worker(
    db_session,
    redis_conn,
    in_memory_storage,
):
    client = TestClient(app)
    _ = in_memory_storage

    # 1. Register User A (loser), User B (finder), and seed Admin directly
    reg_a = client.post(
        "/api/auth/register",
        json={
            "email": "loser@hust.edu.vn",
            "password": "Password123!",
            "full_name": "Nguyen Van A",
            "phone": "0911111111",
        },
    )
    assert reg_a.status_code == 201, reg_a.text
    token_a_old = reg_a.json()["access_token"]

    # Change password invalidates previous JWT via token_version check in real DB
    ch_pw = client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token_a_old}"},
        json={"current_password": "Password123!", "new_password": "NewPassword123!"},
    )
    assert ch_pw.status_code == 200, ch_pw.text
    assert (
        client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_a_old}"}).status_code
        == 401
    )

    login_a = client.post(
        "/api/auth/login",
        json={"email": "loser@hust.edu.vn", "password": "NewPassword123!"},
    )
    assert login_a.status_code == 200, login_a.text
    token_a = login_a.json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    reg_b = client.post(
        "/api/auth/register",
        json={
            "email": "finder@hust.edu.vn",
            "password": "Password123!",
            "full_name": "Tran Thi B",
            "phone": "0922222222",
        },
    )
    assert reg_b.status_code == 201, reg_b.text
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    admin_user = User(
        id=uuid.uuid4(),
        email="admin@timlai.io.vn",
        password_hash=hash_password("AdminPass123!"),
        full_name="System Admin",
        phone="0900000000",
        role="admin",
        is_active=True,
    )
    db_session.add(admin_user)
    db_session.commit()

    login_admin = client.post(
        "/api/auth/login",
        json={"email": "admin@timlai.io.vn", "password": "AdminPass123!"},
    )
    assert login_admin.status_code == 200
    headers_admin = {"Authorization": f"Bearer {login_admin.json()['access_token']}"}

    # 2. Admin creates Category (normal user rejected with 403)
    forbidden_cat = client.post(
        "/api/categories",
        headers=headers_a,
        json={"name": "id_card", "name_vi": "Giấy tờ / CCCD"},
    )
    assert forbidden_cat.status_code == 403

    cat_resp = client.post(
        "/api/categories",
        headers=headers_admin,
        json={"name": "Citizen ID Card", "name_vi": "Căn cước công dân", "icon": "id-card"},
    )
    assert cat_resp.status_code == 201, cat_resp.text
    category_id = cat_resp.json()["id"]

    # 3. User A posts LOST card asynchronously (`run_async=True`)
    raw_cccd = "031198009876"
    route_points_json = json.dumps(
        [
            {"order": 1, "latitude": 21.0045, "longitude": 105.8431, "note": "Cổng Parabol"},
            {"order": 2, "latitude": 21.0060, "longitude": 105.8450, "note": "Thư viện TQB"},
        ]
    )

    lost_resp = client.post(
        "/api/posts?run_async=true&run_matching=true",
        headers=headers_a,
        data={
            "post_type": "lost",
            "title": "Mất CCCD gắn chip mang tên Nguyen Van A",
            "category_id": category_id,
            "description": "Rơi gần thư viện Tạ Quang Bửu",
            "location_name": "Đại học Bách Khoa Hà Nội",
            "latitude": "21.0045",
            "longitude": "105.8431",
            "radius_meters": "500",
            "route_points": route_points_json,
        },
        files=[("files", ("cccd_lost.jpg", _make_jpeg_bytes((30, 80, 160)), "image/jpeg"))],
    )
    assert lost_resp.status_code == 201, lost_resp.text
    lost_data = lost_resp.json()
    lost_post_id = lost_data["id"]
    assert lost_data["ai_queue_backend"] == "redis"
    assert lost_data["ai_job_id"] == f"post-ai-{lost_post_id}"

    # Verify job is genuinely sitting in Redis queue and card image URL is NOT leaked while pending
    rq_queue = Queue(name=ai_job_queue.queue_name, connection=redis_conn)
    assert f"post-ai-{lost_post_id}" in rq_queue.job_ids

    pending_detail = client.get(f"/api/posts/{lost_post_id}", headers=headers_a)
    assert pending_detail.status_code == 200
    assert pending_detail.json()["ai_processing_status"] == "pending"
    assert pending_detail.json()["images"][0]["original_url"] == ""
    assert pending_detail.json()["images"][0]["is_blurred"] is False

    # 4. Run RQ SimpleWorker (burst=True) with mocked external AI inference (GDINO/CLIP/OCR)
    # All DB, pgvector, card parser, PII masking, privacy blurring, and S3 storage helpers run for real.
    with (
        patch(
            "app.services.detection_service.dino_client.detect_objects",
            return_value=[DinoDetectionResult("id card", 0.94, [20.0, 20.0, 560.0, 360.0])],
        ),
        patch(
            "app.services.embedding_service.clip_embedder.embed_image_bytes",
            return_value=_unit_vector_512(seed_index=7),
        ),
        patch(
            "app.services.ocr_service.card_ocr_engine.extract_card",
            side_effect=lambda *_args, **kwargs: _make_fake_ocr_info(
                raw_cccd,
                "NGUYEN VAN A",
                post_title=kwargs.get("post_title"),
            ),
        ),
    ):
        worker = SimpleWorker([rq_queue], connection=redis_conn)
        worked = worker.work(burst=True)
        assert worked is True

        # Verify LOST post completed AI pipeline cleanly in real PostgreSQL
        db_session.expire_all()
        lost_img = (
            db_session.query(PostImage).filter(PostImage.post_id == uuid.UUID(lost_post_id)).one()
        )
        assert lost_img.processing_status == ProcessingStatusEnum.completed
        assert lost_img.blurred_url is not None

        lost_obj = (
            db_session.query(DetectedObject)
            .filter(DetectedObject.post_id == uuid.UUID(lost_post_id))
            .one()
        )
        lost_emb = (
            db_session.query(ObjectEmbedding).filter(ObjectEmbedding.object_id == lost_obj.id).one()
        )
        assert len(lost_emb.image_embedding) == 512

        lost_detail = client.get(f"/api/posts/{lost_post_id}", headers=headers_a)
        assert lost_detail.status_code == 200
        lost_detail_json = lost_detail.json()
        assert lost_detail_json["ai_processing_status"] == "completed"
        assert lost_detail_json["images"][0]["is_blurred"] is True
        assert lost_detail_json["detected_objects"][0]["has_embedding"] is True
        assert raw_cccd not in json.dumps(lost_detail_json)
        assert lost_detail_json["card_ocr_results"][0]["card_number_last4"] == "9876"

        # 5. User B posts matching FOUND card nearby (`run_async=True`) -> triggers real RQ + pgvector match
        found_resp = client.post(
            "/api/posts?run_async=true&run_matching=true",
            headers=headers_b,
            data={
                "post_type": "found",
                "title": "Nhặt được CCCD mang tên Nguyen Van A",
                "category_id": category_id,
                "description": "Nhặt được trước cổng thư viện Tạ Quang Bửu",
                "location_name": "Thư viện TQB",
                "latitude": "21.0052",
                "longitude": "105.8440",
                "radius_meters": "300",
            },
            files=[("files", ("cccd_found.jpg", _make_jpeg_bytes((35, 85, 165)), "image/jpeg"))],
        )
        assert found_resp.status_code == 201, found_resp.text
        found_post_id = found_resp.json()["id"]

        worked_found = worker.work(burst=True)
        assert worked_found is True

    # 6. Verify real MatchResult + in-app Notification created in PostgreSQL
    db_session.expire_all()
    match_row = (
        db_session.query(MatchResult)
        .filter(
            MatchResult.lost_post_id == uuid.UUID(lost_post_id),
            MatchResult.found_post_id == uuid.UUID(found_post_id),
        )
        .one_or_none()
    )
    assert match_row is not None
    assert match_row.status == MatchStatusEnum.pending
    assert float(match_row.total_score) > 0.7
    assert float(match_row.image_score) > 0.9

    unread_a = client.get("/api/notifications/unread-count", headers=headers_a)
    assert unread_a.status_code == 200
    assert unread_a.json()["unread_count"] >= 1

    notif_list_a = client.get("/api/notifications/", headers=headers_a)
    assert notif_list_a.status_code == 200
    assert notif_list_a.json()["total"] >= 1
    assert db_session.query(Notification).count() >= 1

    # 7. Route matching & location update against real DB
    route_matches_resp = client.get(f"/api/posts/{lost_post_id}/route-matches", headers=headers_a)
    assert route_matches_resp.status_code == 200, route_matches_resp.text
    matched_ids = [item["candidate_post"]["id"] for item in route_matches_resp.json()["matches"]]
    assert found_post_id in matched_ids

    loc_update_resp = client.put(
        f"/api/posts/{lost_post_id}/location",
        headers=headers_a,
        json={
            "location_name": "Khu vực Tạ Quang Bửu - Bách Khoa",
            "latitude": 21.0050,
            "longitude": 105.8442,
            "radius_meters": 600.0,
            "route_points": [
                {"order": 1, "latitude": 21.0050, "longitude": 105.8442, "note": "Điểm cập nhật"}
            ],
        },
    )
    assert loc_update_resp.status_code == 200, loc_update_resp.text
    assert loc_update_resp.json()["radius_meters"] == 600.0

    # 8. Two-way confirmation -> Contact unlock -> Resolve handover
    match_id = str(match_row.id)
    confirm_a = client.post(
        f"/api/matching/{match_id}/confirm",
        headers=headers_a,
        json={"verification_note": "Mặt sau có tem dán nhỏ ở góc phải"},
    )
    assert confirm_a.status_code == 200, confirm_a.text
    assert confirm_a.json()["lost_confirmed"] is True
    assert confirm_a.json()["found_confirmed"] is False
    assert confirm_a.json()["status"] == "pending"
    assert confirm_a.json()["contact_unlocked"] is False
    assert confirm_a.json()["counterpart_contact"] is None

    confirm_b = client.post(
        f"/api/matching/{match_id}/confirm",
        headers=headers_b,
        json={"verification_note": "Đã kiểm tra đúng thông tin"},
    )
    assert confirm_b.status_code == 200, confirm_b.text
    assert confirm_b.json()["lost_confirmed"] is True
    assert confirm_b.json()["found_confirmed"] is True
    assert confirm_b.json()["status"] == "confirmed"
    assert confirm_b.json()["contact_unlocked"] is True
    assert confirm_b.json()["counterpart_contact"]["phone"] == "0911111111"

    resolve_resp = client.post(f"/api/matching/{match_id}/resolve", headers=headers_b)
    assert resolve_resp.status_code == 200, resolve_resp.text
    assert resolve_resp.json()["resolved"] is True

    db_session.expire_all()
    lost_post_final = db_session.query(Post).filter(Post.id == uuid.UUID(lost_post_id)).one()
    found_post_final = db_session.query(Post).filter(Post.id == uuid.UUID(found_post_id)).one()
    assert lost_post_final.status == PostStatusEnum.resolved
    assert found_post_final.status == PostStatusEnum.resolved
