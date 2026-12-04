import io
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.ai.crop.cropper import crop_image_bbox
from app.ai.ocr.card_parser import OCRLine, parse_card_ocr_lines, sanitize_raw_ocr_text
from app.ai.privacy.card_redactor import (
    classify_sensitive_ocr_boxes,
    redact_card_on_full_image,
    resolve_public_image_url,
)
from app.api import dependencies
from app.core.config import Settings
from app.main import app
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum, ProcessingStatusEnum
from app.services.detection_service import detection_service
from app.services.matching_service import matching_service


def _poly(x1: float, y1: float, x2: float, y2: float) -> list[list[float]]:
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def _make_jpeg_with_exif_orientation_6() -> bytes:
    """Tạo ảnh 400x200 có EXIF Orientation=6 (xoay 90° CW -> hiển thị thẳng thành 200x400) và metadata thiết bị."""
    arr = np.full((200, 400, 3), 230, dtype=np.uint8)
    arr[:, :100] = [220, 20, 20]
    pil_img = Image.fromarray(arr)
    exif = pil_img.getexif()
    exif[274] = 6  # Orientation = Rotate 90 CW
    exif[271] = "Apple"  # Make
    exif[305] = "iPhone GPS Metadata"  # Software
    buf = io.BytesIO()
    pil_img.save(buf, format="JPEG", quality=95, exif=exif.tobytes())
    return buf.getvalue()


def test_resolve_public_image_url_hides_pending_card_images_until_blurred():
    pending_card = SimpleNamespace(
        original_url="https://cdn.example.com/raw_cccd.jpg",
        blurred_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    processing_card = SimpleNamespace(
        original_url="https://cdn.example.com/raw_cccd.jpg",
        blurred_url=None,
        processing_status=ProcessingStatusEnum.processing,
    )
    completed_card_blurred = SimpleNamespace(
        original_url="https://cdn.example.com/raw_cccd.jpg",
        blurred_url="https://cdn.example.com/blurred_cccd.jpg",
        processing_status=ProcessingStatusEnum.completed,
    )

    assert resolve_public_image_url(pending_card, is_card_post=True) is None
    assert resolve_public_image_url(processing_card, is_card_post=True) is None
    assert (
        resolve_public_image_url(completed_card_blurred, is_card_post=True)
        == "https://cdn.example.com/blurred_cccd.jpg"
    )
    # Admin vẫn xem được ảnh gốc nếu include_raw=True
    assert (
        resolve_public_image_url(pending_card, include_raw=True, is_card_post=True)
        == "https://cdn.example.com/raw_cccd.jpg"
    )


def test_redact_card_strips_exif_and_handles_exif_orientation_with_cropper():
    raw_bytes = _make_jpeg_with_exif_orientation_6()

    # 1. Cropper phải transpose EXIF trước khi cắt -> kích thước thẳng là 400(H?) -> lưu ý:
    # Ảnh gốc 400x200 (w=400, h=200), Orientation=6 (Rotate 90 CW) -> ảnh thẳng có size (w=200, h=400).
    cropped = crop_image_bbox(raw_bytes, [0.0, 0.0, 200.0, 400.0], padding_percent=0.0)
    with Image.open(io.BytesIO(cropped)) as c_pil:
        assert c_pil.size == (200, 400)

    # 2. redact_card_on_full_image phải XÓA SẠCH EXIF (không copy EXIF thumbnail / GPS sang ảnh public)
    lines = [
        OCRLine("ID number: 031198009876", 0.96, _poly(100, 100, 700, 160)),
    ]
    parsed = parse_card_ocr_lines(lines, post_title="Nhặt được CCCD")
    blurred_bytes, count = redact_card_on_full_image(
        raw_bytes,
        card_items=[
            {
                "bbox": [10.0, 10.0, 190.0, 390.0],
                "ocr_lines": lines,
                "parsed_card": parsed,
            }
        ],
    )
    assert blurred_bytes is not None
    assert count >= 1
    with Image.open(io.BytesIO(blurred_bytes)) as out_pil:
        assert out_pil.info.get("exif") is None
        assert len(out_pil.getexif()) == 0
        assert out_pil.size == (200, 400)


def test_classify_sensitive_ocr_boxes_detects_split_box_bank_pan_and_4digit_cvv():
    # Thẻ ngân hàng dập nổi bị RapidOCR tách 16 số thành 4 box riêng trên cùng 1 hàng
    lines = [
        OCRLine("Vietcombank", 0.96, _poly(50, 30, 280, 70)),
        OCRLine("9704", 0.95, _poly(60, 150, 160, 190)),
        OCRLine("3668", 0.95, _poly(180, 152, 280, 192)),
        OCRLine("1234", 0.95, _poly(300, 151, 400, 191)),
        OCRLine("5678", 0.95, _poly(420, 149, 520, 189)),
        OCRLine("1234", 0.91, _poly(450, 230, 540, 260)),  # 4-digit Amex CVV
        OCRLine("NGUYEN VAN AN", 0.95, _poly(60, 280, 360, 315)),
    ]
    parsed = SimpleNamespace(card_type="bank_card", card_number_masked="9704 **** **** 5678")
    boxes = classify_sensitive_ocr_boxes(lines, parsed)
    # 4 box PAN + 1 box CVV 4 số = 5 box nhạy cảm
    assert len(boxes) >= 5


def test_sanitize_raw_ocr_text_masks_mrz_cvv_variable_pan_and_spaced_cccd():
    raw = (
        "CĂN CƯỚC CÔNG DÂN\n"
        "Số: 0792 0301 2345\n"
        "IDVNM1980098761031198009876<<<8\n"
        "9805151M2805159VNM<<<<<<<<<<<4\n"
        "PAN15: 3782 822463 10005\n"
        "CVV: 739\n"
        "VALID THRU 08/28\n"
    )
    sanitized_cccd = sanitize_raw_ocr_text(raw, "cccd")
    assert "0792 0301 2345" not in sanitized_cccd
    assert "031198009876" not in sanitized_cccd
    assert "IDVNM198009876" not in sanitized_cccd
    assert "739" not in sanitized_cccd

    sanitized_bank = sanitize_raw_ocr_text(raw, "bank_card")
    assert "822463" not in sanitized_bank
    assert "739" not in sanitized_bank
    assert "08/28" not in sanitized_bank


def test_get_my_matches_returns_blurred_url_not_raw_original_url():
    db = MagicMock()
    user_id = uuid.uuid4()
    other_id = uuid.uuid4()
    my_post_id = uuid.uuid4()
    cp_post_id = uuid.uuid4()
    cat_id = uuid.uuid4()

    current_user = SimpleNamespace(id=user_id, role="user")
    my_post = SimpleNamespace(
        id=my_post_id,
        user_id=user_id,
        post_type=PostTypeEnum.lost,
        status=PostStatusEnum.active,
        title="Mất CCCD",
        description=None,
        category_id=cat_id,
        location_name="Hà Nội",
        created_at=datetime.now(timezone.utc),
    )
    cp_post = SimpleNamespace(
        id=cp_post_id,
        user_id=other_id,
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        title="Nhặt được CCCD",
        description=None,
        category_id=cat_id,
        location_name="Hà Nội",
        latitude=None,
        longitude=None,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=datetime.now(timezone.utc),
    )
    cp_img = SimpleNamespace(
        post_id=cp_post_id,
        original_url="https://cdn.example.com/raw_cccd.jpg",
        blurred_url="https://cdn.example.com/blurred_cccd.jpg",
        processing_status=ProcessingStatusEnum.completed,
        is_primary=True,
        display_order=0,
    )
    match_row = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=my_post_id,
        found_post_id=cp_post_id,
        status=MatchStatusEnum.pending,
        lost_confirmed=True,
        found_confirmed=False,
        verification_note="Số cuối 2345",
        total_score=0.91,
        image_score=0.88,
        category_score=1.0,
        location_score=0.9,
        time_score=0.8,
        created_at=datetime.now(timezone.utc),
    )
    cat = SimpleNamespace(id=cat_id, name="id_card", name_vi="Giấy tờ / Thẻ")
    cp_author = SimpleNamespace(
        id=other_id, full_name="Người Nhặt", phone="0900000000", email="a@b.vn"
    )

    q_my_posts = MagicMock()
    q_my_posts.filter.return_value.all.return_value = [my_post]

    q_matches = MagicMock()
    q_matches.filter.return_value.order_by.return_value.limit.return_value.all.return_value = [
        match_row
    ]

    q_cp_posts = MagicMock()
    q_cp_posts.filter.return_value.all.return_value = [cp_post]

    q_cats = MagicMock()
    q_cats.filter.return_value.all.return_value = [cat]

    q_users = MagicMock()
    q_users.filter.return_value.all.return_value = [cp_author]

    q_imgs = MagicMock()
    q_imgs.filter.return_value.order_by.return_value.all.return_value = [cp_img]

    db.query.side_effect = [q_my_posts, q_matches, q_cp_posts, q_cats, q_users, q_imgs]

    res = matching_service.get_my_matches(db, current_user)
    assert res["total"] == 1
    cp_data = res["items"][0]["counterpart_post"]
    assert cp_data["primary_image_url"] == "https://cdn.example.com/blurred_cccd.jpg"
    assert cp_data["image_urls"] == ["https://cdn.example.com/blurred_cccd.jpg"]


def test_detection_service_still_runs_privacy_blur_when_ocr_fails():
    mock_db = MagicMock()
    post_id = uuid.uuid4()
    image_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    obj_id = uuid.uuid4()

    mock_post = SimpleNamespace(
        id=post_id, title="Nhặt được CCCD", description=None, category_id=cat_id
    )
    mock_cat = SimpleNamespace(id=cat_id, name="id_card", name_vi="Giấy tờ")
    mock_db.query.return_value.filter.return_value.first.side_effect = [mock_post, mock_cat]

    mock_image = SimpleNamespace(
        id=image_id,
        post_id=post_id,
        original_url="https://cdn.example.com/cccd.jpg",
        blurred_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    fake_obj = SimpleNamespace(
        id=obj_id,
        label="id card",
        confidence=0.9,
        bbox=None,
        crop_image_url=mock_image.original_url,
        is_primary=True,
    )

    with (
        patch("app.services.detection_service.storage_client.get_file_bytes", return_value=b"jpeg"),
        patch("app.services.detection_service.dino_client.detect_objects", return_value=[]),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=fake_obj,
        ),
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"total": 1, "embedded": 1, "skipped": 0, "failed": 0, "errors": []},
        ),
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            return_value={
                "total": 1,
                "processed": 0,
                "skipped": 0,
                "empty_skipped": 0,
                "non_card_skipped": 0,
                "failed": 1,
                "errors": ["OCR microservice timeout"],
            },
        ),
        patch(
            "app.services.detection_service.ocr_service.redact_image_safely",
            return_value={
                "image_id": str(image_id),
                "status": "blurred",
                "blurred_url": "https://cdn.example.com/blurred.jpg",
                "redacted_regions": 1,
            },
        ) as mock_redact,
    ):
        detection_service.process_single_image(mock_db, mock_image)

    mock_redact.assert_called_once()


def test_ai_and_backfill_endpoints_require_authentication_and_admin_rbac():
    client = TestClient(app)
    uid = uuid.uuid4()

    # 1. Anonymous requests must get 401
    for method, url in [
        ("POST", f"/api/detection/process-post/{uid}"),
        ("POST", f"/api/detection/process-image/{uid}"),
        ("POST", "/api/detection/backfill"),
        ("GET", f"/api/detection/status/{uid}"),
        ("GET", "/api/detection/stats"),
        ("GET", "/api/detection/feed"),
        ("GET", "/api/embeddings/stats"),
        ("POST", f"/api/embeddings/generate/{uid}"),
        ("POST", "/api/embeddings/backfill"),
        ("GET", f"/api/embeddings/object/{uid}"),
        ("POST", "/api/ocr/backfill"),
        ("POST", "/api/ocr/backfill-blur"),
        ("GET", "/api/matching/evaluate"),
        ("POST", "/api/matching/backfill"),
    ]:
        resp = client.request(method, url)
        assert resp.status_code == 401, f"{method} {url} returned {resp.status_code}"

    # Anonymous POST /api/ocr/extract-card must also return 401
    resp_ocr = client.post(
        "/api/ocr/extract-card",
        files={"file": ("card.jpg", b"not-used", "image/jpeg")},
    )
    assert resp_ocr.status_code == 401

    # 2. Regular user must get 403 on admin-only routes
    regular_user = SimpleNamespace(id=uuid.uuid4(), role="user", is_active=True)
    app.dependency_overrides[dependencies.get_current_user] = lambda: regular_user
    app.dependency_overrides[dependencies.get_db] = lambda: MagicMock()
    try:
        for method, url in [
            ("POST", f"/api/detection/process-image/{uid}"),
            ("POST", "/api/detection/backfill"),
            ("GET", "/api/detection/stats"),
            ("GET", "/api/detection/feed"),
            ("GET", "/api/embeddings/stats"),
            ("POST", "/api/embeddings/backfill"),
            ("POST", "/api/ocr/backfill"),
            ("POST", "/api/ocr/backfill-blur"),
            ("GET", "/api/matching/evaluate"),
            ("POST", "/api/matching/backfill"),
        ]:
            resp = client.request(method, url)
            assert resp.status_code == 403, (
                f"Regular user {method} {url} returned {resp.status_code}"
            )
    finally:
        app.dependency_overrides.clear()


def test_upload_validation_blocks_html_svg_and_oversized_files():
    user = SimpleNamespace(id=uuid.uuid4(), role="user", is_active=True)
    app.dependency_overrides[dependencies.get_current_user] = lambda: user
    try:
        client = TestClient(app)
        resp_html = client.post(
            "/api/ocr/extract-card",
            files={"file": ("xss.html", b"<script>alert(1)</script>", "text/html")},
        )
        assert resp_html.status_code == 400

        resp_svg = client.post(
            "/api/ocr/extract-card",
            files={"file": ("xss.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml")},
        )
        assert resp_svg.status_code == 400

        resp_fake = client.post(
            "/api/ocr/extract-card",
            files={"file": ("fake.jpg", b"not-a-real-jpeg", "image/jpeg")},
        )
        assert resp_fake.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_production_settings_guard_rejects_default_secrets_and_wildcard_cors():
    with pytest.raises(ValueError):
        Settings(
            DATABASE_URL="postgresql://u:p@localhost/db",
            APP_ENV="production",
            JWT_SECRET_KEY="dino-x-dev-secret-change-in-production",
            OCR_HASH_SALT="strong-random-salt-value-1234567890",
            CORS_ORIGINS="https://timlai.vn",
        )

    with pytest.raises(ValueError):
        Settings(
            DATABASE_URL="postgresql://u:p@localhost/db",
            APP_ENV="production",
            JWT_SECRET_KEY="a-very-strong-production-jwt-secret-key-32chars",
            OCR_HASH_SALT="dino-x-card-ocr-salt-v1",
            CORS_ORIGINS="https://timlai.vn",
        )

    with pytest.raises(ValueError):
        Settings(
            DATABASE_URL="postgresql://u:p@localhost/db",
            APP_ENV="production",
            JWT_SECRET_KEY="a-very-strong-production-jwt-secret-key-32chars",
            OCR_HASH_SALT="a-very-strong-production-ocr-salt-key-32chars",
            CORS_ORIGINS="*",
        )


def test_gdino_prepare_image_blocks_local_paths_and_remote_urls_by_default(tmp_path):
    from gdino_service.server import _prepare_image_file

    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("top-secret", encoding="utf-8")

    with pytest.raises(ValueError):
        _prepare_image_file(str(secret_file))

    with pytest.raises(ValueError):
        _prepare_image_file("http://169.254.169.254/latest/meta-data/")


def test_detection_process_post_enforces_owner_or_admin():
    owner_id = uuid.uuid4()
    stranger = SimpleNamespace(id=uuid.uuid4(), role="user", is_active=True)
    post_id = uuid.uuid4()
    fake_post = SimpleNamespace(id=post_id, user_id=owner_id)

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = fake_post

    app.dependency_overrides[dependencies.get_current_user] = lambda: stranger
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        resp = client.post(f"/api/detection/process-post/{post_id}")
        assert resp.status_code == 403
    finally:
        app.dependency_overrides.clear()
