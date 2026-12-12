import io
import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import jwt
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.ocr.card_parser import OCRLine, parse_card_ocr_lines
from app.ai.privacy.card_redactor import (
    classify_sensitive_ocr_boxes,
    ocr_lines_from_metadata,
    resolve_public_image_url,
)
from app.api import dependencies
from app.core.config import settings
from app.infrastructure.queue.tasks import (
    mark_post_ai_pipeline_failed,
    run_post_ai_pipeline_job,
)
from app.main import app
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum, ProcessingStatusEnum
from app.services.admin_service import admin_service
from app.services.detection_service import detection_service
from app.services.matching_service import matching_service
from app.services.ocr_service import ocr_service
from app.services.post_service import post_service


def _make_jpeg_bytes(size: tuple[int, int] = (100, 80)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=(200, 210, 220)).save(buf, format="JPEG")
    return buf.getvalue()


def test_detection_returns_failed_when_card_blur_or_ocr_or_private_publish_fails():
    # Case 1: Card image where blur fails -> DB and return payload MUST both report "failed"
    post_id = uuid.uuid4()
    card_post = SimpleNamespace(
        id=post_id,
        title="Nhặt được thẻ sinh viên Bách Khoa",
        description="Thẻ SV",
        category_id=None,
    )
    img_card_blur_fail = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post_id,
        original_url="https://pub.example.com/raw_student_card.jpg",
        blurred_url=None,
        thumbnail_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    db1 = MagicMock()
    db1.query.return_value.filter.return_value.first.return_value = card_post
    db1.query.return_value.filter.return_value.all.return_value = []

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=_make_jpeg_bytes(),
        ),
        patch("app.services.detection_service.dino_client.detect_objects", return_value=[]),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=SimpleNamespace(
                id=uuid.uuid4(),
                image_id=img_card_blur_fail.id,
                label="student card",
                confidence=0.9,
                bbox=None,
                crop_image_url=img_card_blur_fail.original_url,
                auto_description=None,
                is_primary=True,
            ),
        ),
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"embedded": 1, "skipped": 0, "failed": 0},
        ),
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            return_value={
                "processed": 1,
                "skipped": 0,
                "empty_skipped": 0,
                "non_card_skipped": 0,
                "failed": 0,
                "errors": [],
            },
        ),
        patch(
            "app.services.detection_service.ocr_service.redact_image_safely",
            return_value={
                "status": "failed",
                "blurred_url": None,
                "redacted_regions": 0,
                "error": "S3 upload failed",
            },
        ),
    ):
        res1 = detection_service.process_single_image(db1, img_card_blur_fail)

    assert img_card_blur_fail.processing_status == ProcessingStatusEnum.failed
    assert res1["status"] == "failed"
    assert "S3 upload failed" in res1["error"]
    assert resolve_public_image_url(img_card_blur_fail, is_card_post=True) is None

    # Case 2: Card image where OCR fails and blur finds 0 QR/barcodes (no_sensitive_regions)
    # -> MUST still mark `failed` so 1-bucket mode does not expose unredacted card image!
    img_card_ocr_fail = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post_id,
        original_url="https://pub.example.com/raw_bank_card.jpg",
        blurred_url=None,
        thumbnail_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    db2 = MagicMock()
    db2.query.return_value.filter.return_value.first.return_value = card_post
    db2.query.return_value.filter.return_value.all.return_value = []

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=_make_jpeg_bytes(),
        ),
        patch("app.services.detection_service.dino_client.detect_objects", return_value=[]),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=SimpleNamespace(
                id=uuid.uuid4(),
                image_id=img_card_ocr_fail.id,
                label="bank card",
                confidence=0.9,
                bbox=None,
                crop_image_url=img_card_ocr_fail.original_url,
                auto_description=None,
                is_primary=True,
            ),
        ),
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"embedded": 1, "skipped": 0, "failed": 0},
        ),
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            return_value={
                "processed": 0,
                "skipped": 0,
                "empty_skipped": 0,
                "non_card_skipped": 0,
                "failed": 1,
                "errors": [{"object_id": "x", "error": "OCR timeout"}],
            },
        ),
        patch(
            "app.services.detection_service.ocr_service.redact_image_safely",
            return_value={
                "status": "no_sensitive_regions",
                "blurred_url": None,
                "redacted_regions": 0,
            },
        ),
    ):
        res2 = detection_service.process_single_image(db2, img_card_ocr_fail)

    assert img_card_ocr_fail.processing_status == ProcessingStatusEnum.failed
    assert res2["status"] == "failed"
    assert resolve_public_image_url(img_card_ocr_fail, is_card_post=True) is None

    # Case 3: Normal private image where publishing public thumbnail_url fails -> MUST mark `failed`
    normal_post = SimpleNamespace(
        id=uuid.uuid4(),
        title="Mất ví da màu đen",
        description="Ví nam",
        category_id=None,
    )
    img_priv_normal = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=normal_post.id,
        original_url="private://wallet_orig.jpg",
        blurred_url=None,
        thumbnail_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    db3 = MagicMock()
    db3.query.return_value.filter.return_value.first.return_value = normal_post
    db3.query.return_value.filter.return_value.all.return_value = []

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=_make_jpeg_bytes(),
        ),
        patch(
            "app.services.detection_service.storage_client.upload_bytes",
            side_effect=RuntimeError("Public bucket write timeout"),
        ),
        patch("app.services.detection_service.dino_client.detect_objects", return_value=[]),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=SimpleNamespace(
                id=uuid.uuid4(),
                image_id=img_priv_normal.id,
                label="wallet",
                confidence=0.9,
                bbox=None,
                crop_image_url=img_priv_normal.original_url,
                auto_description=None,
                is_primary=True,
            ),
        ),
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"embedded": 1, "skipped": 0, "failed": 0},
        ),
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            return_value={
                "processed": 0,
                "skipped": 0,
                "empty_skipped": 0,
                "non_card_skipped": 1,
                "failed": 0,
                "errors": [],
            },
        ),
    ):
        res3 = detection_service.process_single_image(db3, img_priv_normal)

    assert img_priv_normal.processing_status == ProcessingStatusEnum.failed
    assert res3["status"] == "failed"
    assert "Public bucket write timeout" in res3["error"]


def test_rq_on_failure_skips_when_retries_remain_and_pipeline_retries_partial_failure():
    post_id = uuid.uuid4()
    img = SimpleNamespace(
        id=uuid.uuid4(), post_id=post_id, processing_status=ProcessingStatusEnum.processing
    )
    mock_session = MagicMock()
    mock_session.query.return_value.filter.return_value.all.return_value = [img]

    # When retries_left > 0 -> do NOT mark DB image failed yet
    retryable_job = SimpleNamespace(args=(str(post_id),), id="job-1", retries_left=2)
    with patch("app.infrastructure.queue.tasks.SessionLocal", return_value=mock_session):
        mark_post_ai_pipeline_failed(
            retryable_job, None, RuntimeError, RuntimeError("timeout"), None
        )

    assert img.processing_status == ProcessingStatusEnum.processing
    mock_session.commit.assert_not_called()

    # When retries_left == 0 -> mark DB image failed
    exhausted_job = SimpleNamespace(args=(str(post_id),), id="job-1", retries_left=0)
    with patch("app.infrastructure.queue.tasks.SessionLocal", return_value=mock_session):
        mark_post_ai_pipeline_failed(
            exhausted_job, None, RuntimeError, RuntimeError("timeout"), None
        )

    assert img.processing_status == ProcessingStatusEnum.failed
    mock_session.commit.assert_called_once()

    # Multi-image post where 1 succeeded and 1 failed -> MUST raise RuntimeError to trigger RQ retry
    with patch.object(
        detection_service,
        "process_post_images",
        return_value=[
            {"image_id": str(uuid.uuid4()), "status": "completed"},
            {"image_id": str(uuid.uuid4()), "status": "failed", "error": "blur failed"},
        ],
    ):
        with pytest.raises(RuntimeError, match="1/2"):
            run_post_ai_pipeline_job(str(post_id))


def test_multibox_mixed_bank_pan_sanitized_in_json_and_blurred_on_reload():
    # Mixed 4-digit + 8-digit + 4-digit Visa PAN split across 3 boxes on one row
    visa_lines = [
        OCRLine(
            text="VIETCOMBANK VISA",
            confidence=0.95,
            bbox=[[20, 20], [260, 20], [260, 50], [20, 50]],
        ),
        OCRLine(text="4111", confidence=0.94, bbox=[[30, 140], [110, 140], [110, 175], [30, 175]]),
        OCRLine(
            text="2222 3333", confidence=0.94, bbox=[[130, 140], [310, 140], [310, 175], [130, 175]]
        ),
        OCRLine(
            text="4444", confidence=0.94, bbox=[[330, 140], [410, 140], [410, 175], [330, 175]]
        ),
        OCRLine(
            text="NGUYEN VAN A",
            confidence=0.95,
            bbox=[[30, 220], [280, 220], [280, 250], [30, 250]],
        ),
    ]
    parsed = parse_card_ocr_lines(visa_lines, post_title="Nhặt được thẻ ngân hàng Vietcombank")

    assert "2222" not in parsed.raw_ocr_text
    assert "3333" not in parsed.raw_ocr_text
    assert "4111" not in parsed.raw_ocr_text
    for line_entry in parsed.extracted_metadata["lines"]:
        assert "2222" not in line_entry["text"]
        assert "3333" not in line_entry["text"]

    # Reload sanitized lines from metadata -> classify_sensitive_ocr_boxes MUST still merge and redact the full PAN row
    reloaded = ocr_lines_from_metadata(parsed.extracted_metadata)
    boxes = classify_sensitive_ocr_boxes(reloaded, parsed)
    assert any(b[0] <= 30 and b[2] >= 410 and b[1] <= 140 and b[3] >= 175 for b in boxes)

    # Also verify legacy DB lines with "***" + "2222 3333" + "***" still get merged & blurred!
    legacy_lines = [
        OCRLine(text="***", confidence=0.94, bbox=[[30, 140], [110, 140], [110, 175], [30, 175]]),
        OCRLine(
            text="2222 3333", confidence=0.94, bbox=[[130, 140], [310, 140], [310, 175], [130, 175]]
        ),
        OCRLine(text="***", confidence=0.94, bbox=[[330, 140], [410, 140], [410, 175], [330, 175]]),
    ]
    legacy_boxes = classify_sensitive_ocr_boxes(
        legacy_lines, SimpleNamespace(card_type="bank_card")
    )
    assert any(b[0] <= 30 and b[2] >= 410 for b in legacy_boxes)


def test_thumbnail_url_never_leaked_on_card_post_detail_or_reclassification_or_redaction():
    # 1. resolve_public_image_url never returns thumbnail_url when is_card_post=True
    card_img_with_stale_thumb = SimpleNamespace(
        id=uuid.uuid4(),
        original_url="private://card_orig.jpg",
        thumbnail_url="https://pub.example.com/unredacted_thumb.jpg",
        blurred_url=None,
        display_order=0,
        is_primary=True,
        processing_status=ProcessingStatusEnum.completed,
    )
    assert resolve_public_image_url(card_img_with_stale_thumb, is_card_post=True) is None

    # 2. get_post_detail never returns unredacted thumbnail_url on a card post
    card_cat_id = uuid.uuid4()
    card_cat = SimpleNamespace(
        id=card_cat_id, name="documents", name_vi="Giấy tờ / Thẻ", icon="id-card"
    )
    card_post = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        title="Nhặt được CCCD",
        description="Căn cước công dân",
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        category_id=card_cat_id,
        location_name="Hà Nội",
        latitude=21.0,
        longitude=105.8,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=None,
        updated_at=None,
    )
    db_detail = MagicMock()

    def _detail_query(model_or_col):
        q = MagicMock()
        mname = getattr(model_or_col, "__name__", str(model_or_col))
        if mname == "Post":
            q.filter.return_value.first.return_value = card_post
        elif mname == "Category":
            q.filter.return_value.first.return_value = card_cat
        elif mname == "PostImage":
            q.filter.return_value.order_by.return_value.all.return_value = [
                card_img_with_stale_thumb
            ]
        return q

    db_detail.query.side_effect = _detail_query
    with (
        patch("app.services.post_service.detected_object_repo.get_by_post_id", return_value=[]),
        patch("app.services.post_service.card_ocr_repo.get_by_post_id", return_value=[]),
        patch("app.services.post_service.user_repo.get", return_value=None),
        patch("app.services.post_service.ai_job_queue.get_post_job_status", return_value=None),
    ):
        detail = post_service.get_post_detail(db_detail, card_post.id)
    assert detail["images"][0]["original_url"] == ""
    assert detail["images"][0]["thumbnail_url"] is None

    # 3. update_post reclassifying normal post -> card post clears thumbnail_url & deletes file & enqueues AI
    owner_id = uuid.uuid4()
    owner = SimpleNamespace(id=owner_id, role="user")
    wallet_cat_id = uuid.uuid4()
    wallet_cat = SimpleNamespace(id=wallet_cat_id, name="wallet", name_vi="Ví / Bóp")
    normal_post = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=owner_id,
        title="Nhặt được ví da đen",
        description="Ví da",
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        category_id=wallet_cat_id,
        location_name="Hà Nội",
        event_time=None,
    )
    img_to_reclassify = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=normal_post.id,
        original_url="private://orig.jpg",
        thumbnail_url="https://pub.example.com/public_thumb.jpg",
        blurred_url=None,
        processing_status=ProcessingStatusEnum.completed,
    )
    db_upd = MagicMock()
    q_post = MagicMock()
    q_post.filter.return_value.first.return_value = normal_post
    q_old_cat = MagicMock()
    q_old_cat.filter.return_value.first.return_value = wallet_cat
    q_new_cat = MagicMock()
    q_new_cat.filter.return_value.first.return_value = card_cat
    q_imgs = MagicMock()
    q_imgs.filter.return_value.all.return_value = [img_to_reclassify]
    db_upd.query.side_effect = [q_post, q_old_cat, q_new_cat, q_imgs]
    with (
        patch("app.services.post_service.storage_client.delete_file") as mock_del,
        patch("app.services.post_service.ai_job_queue.enqueue_post_pipeline") as mock_enq,
    ):
        post_service.update_post(
            db_upd,
            normal_post.id,
            current_user=owner,
            category_id=card_cat_id,
            title="Nhặt được CCCD trong ví da",
        )
    assert img_to_reclassify.thumbnail_url is None
    assert img_to_reclassify.processing_status == ProcessingStatusEnum.pending
    mock_del.assert_called_once_with("https://pub.example.com/public_thumb.jpg")
    mock_enq.assert_called_once()

    # 4. redact_image_safely clears & deletes superseded thumbnail_url after commit
    img_redact = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=uuid.uuid4(),
        original_url="private://card.jpg",
        blurred_url=None,
        thumbnail_url="https://pub.example.com/old_thumb.jpg",
    )
    db_red = MagicMock()
    with (
        patch.object(
            ocr_service,
            "redact_post_image_cards",
            side_effect=lambda *a, **kw: (
                setattr(img_redact, "blurred_url", "https://pub.example.com/blurred.jpg")
                or setattr(img_redact, "thumbnail_url", None)
                or ("https://pub.example.com/blurred.jpg", "blurred", 2)
            ),
        ),
        patch("app.services.ocr_service.storage_client.delete_file") as mock_del_thumb,
    ):
        res_red = ocr_service.redact_image_safely(db_red, img_redact)
    assert res_red["status"] == "blurred"
    assert img_redact.thumbnail_url is None
    mock_del_thumb.assert_called_once_with("https://pub.example.com/old_thumb.jpg")


def test_legacy_jwt_without_tv_claim_is_revoked_when_token_version_incremented():
    user = SimpleNamespace(
        id=uuid.uuid4(),
        email="legacy@example.com",
        full_name="Legacy User",
        phone=None,
        role="user",
        is_active=True,
        token_version=1,
        created_at=datetime.now(timezone.utc),
    )
    legacy_token = jwt.encode(
        {
            "sub": str(user.id),
            "role": "user",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=30),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    mock_db = MagicMock()
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        with patch("app.api.dependencies.user_repo.get", return_value=user):
            # Legacy token works while token_version == 1
            assert (
                client.get(
                    "/api/auth/me", headers={"Authorization": f"Bearer {legacy_token}"}
                ).status_code
                == 200
            )
            # After password change / lock bumps token_version to 2 -> MUST return 401
            user.token_version = 2
            assert (
                client.get(
                    "/api/auth/me", headers={"Authorization": f"Bearer {legacy_token}"}
                ).status_code
                == 401
            )
    finally:
        app.dependency_overrides.clear()


def test_lifecycle_guards_block_unilateral_reopen_non_admin_close_and_cascade_admin_close():
    owner_id = uuid.uuid4()
    owner = SimpleNamespace(id=owner_id, role="user")
    admin = SimpleNamespace(id=uuid.uuid4(), role="admin")

    # 1. Non-admin cannot set own post to `closed`
    active_post = SimpleNamespace(
        id=uuid.uuid4(), user_id=owner_id, status=PostStatusEnum.active, title="Ví"
    )
    db1 = MagicMock()
    db1.query.return_value.filter.return_value.first.return_value = active_post
    with pytest.raises(PermissionError):
        post_service.update_post_status(
            db1, active_post.id, current_user=owner, status=PostStatusEnum.closed
        )

    # 2. Non-admin CANNOT reopen a resolved post with a confirmed handover match
    resolved_post = SimpleNamespace(
        id=uuid.uuid4(), user_id=owner_id, status=PostStatusEnum.resolved, title="Ví"
    )
    db2 = MagicMock()
    db2.query.return_value.filter.return_value.first.side_effect = [
        resolved_post,
        SimpleNamespace(id=uuid.uuid4(), status=MatchStatusEnum.confirmed),
    ]
    with pytest.raises(ValueError, match="hoàn tất trao trả"):
        post_service.update_post_status(
            db2, resolved_post.id, current_user=owner, status=PostStatusEnum.active
        )

    # 3. Non-admin CAN reopen a manually resolved post with NO confirmed handover match
    db3 = MagicMock()
    db3.query.return_value.filter.return_value.first.side_effect = [resolved_post, None]
    reopened = post_service.update_post_status(
        db3, resolved_post.id, current_user=owner, status=PostStatusEnum.active
    )
    assert reopened.status == PostStatusEnum.active

    # 4. Admin setting status=closed via update_post_status triggers moderation cascade
    active_post2 = SimpleNamespace(
        id=uuid.uuid4(), user_id=owner_id, status=PostStatusEnum.active, title="Spam"
    )
    db4 = MagicMock()
    db4.query.return_value.filter.return_value.first.return_value = active_post2
    with (
        patch.object(admin_service, "_cascade_close_post_moderation") as mock_cascade,
        patch("app.services.post_service.notification_service.notify_post_moderated"),
    ):
        post_service.update_post_status(
            db4, active_post2.id, current_user=admin, status=PostStatusEnum.closed
        )
    mock_cascade.assert_called_once_with(db4, [active_post2.id], admin_user=admin)


def test_matching_filters_closed_counterpart_posts_and_report_handles_integrity_error():
    owner_id = uuid.uuid4()
    owner = SimpleNamespace(id=owner_id, role="user")
    my_post = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=owner_id,
        title="Mất ví",
        description="",
        post_type=PostTypeEnum.lost,
        status=PostStatusEnum.active,
        category_id=None,
        location_name="Hà Nội",
        latitude=None,
        longitude=None,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=None,
    )
    closed_cp = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        title="Tin vi phạm đã bị ẩn",
        description="",
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.closed,
        category_id=None,
        location_name="Hà Nội",
        latitude=None,
        longitude=None,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=None,
    )
    match_rec = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=my_post.id,
        found_post_id=closed_cp.id,
        lost_object_id=None,
        found_object_id=None,
        total_score=0.9,
        image_score=0.9,
        category_score=1.0,
        status=MatchStatusEnum.confirmed,
        lost_confirmed=True,
        found_confirmed=True,
        confirmed_at=None,
        verification_note=None,
        created_at=None,
    )

    mock_db = MagicMock()
    q_my_posts = MagicMock()
    q_my_posts.filter.return_value.all.return_value = [my_post]
    q_matches = MagicMock()
    q_matches.filter.return_value.order_by.return_value.limit.return_value.all.return_value = [
        match_rec
    ]
    q_cp_posts = MagicMock()
    q_cp_posts.filter.return_value.all.return_value = [closed_cp]
    q_imgs = MagicMock()
    q_imgs.filter.return_value.order_by.return_value.all.return_value = []
    mock_db.query.side_effect = [q_my_posts, q_matches, q_cp_posts, q_imgs]

    with patch("app.services.matching_service.user_repo.get_by_ids", return_value={}):
        res = matching_service.get_my_matches(mock_db, owner)
    assert res["total"] == 0
    assert res["items"] == []

    # Concurrent duplicate report commit raising IntegrityError -> FileExistsError (HTTP 409)
    db_rep = MagicMock()
    db_rep.query.return_value.filter.return_value.first.side_effect = [
        SimpleNamespace(id=my_post.id, user_id=uuid.uuid4(), status=PostStatusEnum.active),
        None,
    ]
    db_rep.commit.side_effect = IntegrityError("INSERT", {}, Exception("duplicate pending report"))
    with pytest.raises(FileExistsError):
        admin_service.create_post_report(db_rep, post_id=my_post.id, reporter=owner, reason="spam")
    db_rep.rollback.assert_called_once()


def test_match_post_handles_concurrent_integrity_error_on_real_session():
    lost_post = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        title="Mất ví",
        description="",
        post_type=PostTypeEnum.lost,
        status=PostStatusEnum.active,
        category_id=None,
        location_name="Hà Nội",
        latitude=None,
        longitude=None,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
    )
    found_post = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        title="Nhặt được ví",
        description="",
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        category_id=None,
        location_name="Hà Nội",
        latitude=None,
        longitude=None,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
    )
    l_obj = SimpleNamespace(id=uuid.uuid4(), label="wallet", is_primary=True)
    f_obj = SimpleNamespace(id=uuid.uuid4(), label="wallet", is_primary=True)
    existing_concurrent = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=lost_post.id,
        found_post_id=found_post.id,
        lost_object_id=None,
        found_object_id=None,
        total_score=0.5,
        image_score=0.5,
        category_score=0.5,
        status=MatchStatusEnum.pending,
        lost_confirmed=False,
        found_confirmed=False,
    )

    real_db = MagicMock(spec=Session)
    q_post = MagicMock()
    q_post.filter.return_value.first.return_value = lost_post
    q_cands = MagicMock()
    q_cands.join.return_value.join.return_value.filter.return_value.all.return_value = [
        (f_obj, found_post, SimpleNamespace(image_embedding=[1.0, 0.0]))
    ]
    q_existing = MagicMock()
    q_existing.filter.return_value.all.return_value = []
    q_concurrent = MagicMock()
    q_concurrent.filter.return_value.first.return_value = existing_concurrent
    real_db.query.side_effect = [q_post, q_cands, q_existing, q_concurrent]
    real_db.flush.side_effect = IntegrityError(
        "INSERT", {}, Exception("uq_match_results_lost_found_post")
    )

    with (
        patch(
            "app.services.matching_service.detected_object_repo.get_by_post_id",
            return_value=[l_obj],
        ),
        patch.object(
            matching_service, "_get_post_embedded_objects", return_value=[(l_obj, [1.0, 0.0])]
        ),
        patch("app.services.matching_service.card_ocr_repo.get_by_post_ids", return_value={}),
        patch.object(
            matching_service,
            "_evaluate_pair",
            return_value={
                "lost_obj": l_obj,
                "found_obj": f_obj,
                "scores": {"total_score": 0.85, "image_score": 0.88, "category_score": 1.0},
            },
        ),
    ):
        res = matching_service.match_post(real_db, lost_post.id)

    assert res["matches_created"] == 0
    assert res["matches_updated"] == 1
    assert existing_concurrent.total_score == 0.85


def test_migration_f4dc9972233e_deduplicates_before_adding_unique_constraints():
    mig_path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "f4dc9972233e_add_token_version_unique_constraints_.py"
    )
    content = mig_path.read_text(encoding="utf-8")
    assert "DELETE FROM match_results" in content
    assert "DELETE FROM object_embeddings" in content
    assert "DELETE FROM post_reports" in content
    assert "uq_users_email_lower" in content
    assert "HAVING COUNT(*) > 1" in content


def test_supabase_backup_verifies_private_storage_bucket(tmp_path: Path):
    from scripts.supabase_backup import verify_snapshot

    snap_dir = tmp_path / "snapshots" / "20261207_120000"
    snap_dir.mkdir(parents=True)
    pub_dir = tmp_path / "storage" / "lost-and-found"
    priv_dir = tmp_path / "storage" / "lost-and-found-private"
    pub_dir.mkdir(parents=True)
    priv_dir.mkdir(parents=True)

    (pub_dir / "pub.jpg").write_bytes(b"1234")
    (priv_dir / "priv.jpg").write_bytes(b"123456")

    (snap_dir / "storage_manifest.json").write_text(
        json.dumps({"bucket": "lost-and-found", "objects": [{"key": "pub.jpg", "size": 4}]}),
        encoding="utf-8",
    )
    (snap_dir / "storage_private_manifest.json").write_text(
        json.dumps(
            {"bucket": "lost-and-found-private", "objects": [{"key": "priv.jpg", "size": 6}]}
        ),
        encoding="utf-8",
    )
    (snap_dir / "metadata.json").write_text(
        json.dumps(
            {
                "database": {"included": False},
                "storage": {
                    "included": True,
                    "bucket": "lost-and-found",
                    "manifest_file": "storage_manifest.json",
                },
                "private_storage": {
                    "included": True,
                    "bucket": "lost-and-found-private",
                    "manifest_file": "storage_private_manifest.json",
                },
            }
        ),
        encoding="utf-8",
    )

    ok, issues = verify_snapshot(snap_dir, tmp_path)
    assert ok is True
    assert issues == []

    # Removing private bucket file MUST fail verification
    (priv_dir / "priv.jpg").unlink()
    ok2, issues2 = verify_snapshot(snap_dir, tmp_path)
    assert ok2 is False
    assert any("priv.jpg" in msg for msg in issues2)


def test_detection_fails_closed_on_1bucket_empty_ocr_and_partial_multicard_ocr_failure():
    post_id = uuid.uuid4()
    card_post = SimpleNamespace(
        id=post_id,
        title="Nhặt được CCCD",
        description="Căn cước công dân",
        category_id=None,
    )

    # Case A: 1-bucket card image where OCR returns empty_skipped=1 and blur finds 0 regions
    # -> MUST mark failed so resolve_public_image_url does NOT leak unredacted original_url
    img_empty = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post_id,
        original_url="https://pub.example.com/blurry_cccd.jpg",
        blurred_url=None,
        thumbnail_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    db_a = MagicMock()
    db_a.query.return_value.filter.return_value.first.return_value = card_post
    db_a.query.return_value.filter.return_value.all.return_value = []

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=_make_jpeg_bytes(),
        ),
        patch("app.services.detection_service.dino_client.detect_objects", return_value=[]),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=SimpleNamespace(
                id=uuid.uuid4(),
                image_id=img_empty.id,
                label="id card",
                confidence=0.9,
                bbox=None,
                crop_image_url=img_empty.original_url,
                auto_description=None,
                is_primary=True,
            ),
        ),
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"embedded": 1, "skipped": 0, "failed": 0},
        ),
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            return_value={
                "processed": 0,
                "skipped": 0,
                "empty_skipped": 1,
                "non_card_skipped": 0,
                "failed": 0,
                "errors": [],
            },
        ),
        patch(
            "app.services.detection_service.ocr_service.redact_image_safely",
            return_value={
                "status": "no_sensitive_regions",
                "blurred_url": None,
                "redacted_regions": 0,
            },
        ),
    ):
        res_a = detection_service.process_single_image(db_a, img_empty)

    assert img_empty.processing_status == ProcessingStatusEnum.failed
    assert res_a["status"] == "failed"
    assert resolve_public_image_url(img_empty, is_card_post=True) is None

    # Case B: Multi-card image where Card 1 blurred (blurred_url set) but Card 2 failed OCR
    # -> MUST fail, clear partial blurred_url, and delete it from public storage
    img_multi = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post_id,
        original_url="private://two_cards.jpg",
        blurred_url=None,
        thumbnail_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    db_b = MagicMock()
    db_b.query.return_value.filter.return_value.first.return_value = card_post
    db_b.query.return_value.filter.return_value.all.return_value = []

    def _fake_partial_blur(*_a, **_kw):
        img_multi.blurred_url = "https://pub.example.com/partial_blur.jpg"
        return {"status": "blurred", "blurred_url": img_multi.blurred_url, "redacted_regions": 1}

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=_make_jpeg_bytes(),
        ),
        patch(
            "app.services.detection_service.storage_client.delete_file",
            return_value=True,
        ) as mock_del_partial,
        patch("app.services.detection_service.dino_client.detect_objects", return_value=[]),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=SimpleNamespace(
                id=uuid.uuid4(),
                image_id=img_multi.id,
                label="id card",
                confidence=0.9,
                bbox=None,
                crop_image_url=img_multi.original_url,
                auto_description=None,
                is_primary=True,
            ),
        ),
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"embedded": 1, "skipped": 0, "failed": 0},
        ),
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            return_value={
                "processed": 1,
                "skipped": 0,
                "empty_skipped": 0,
                "non_card_skipped": 0,
                "failed": 1,
                "errors": [{"object_id": "card2", "error": "OCR crashed on card 2"}],
            },
        ),
        patch(
            "app.services.detection_service.ocr_service.redact_image_safely",
            side_effect=_fake_partial_blur,
        ),
    ):
        res_b = detection_service.process_single_image(db_b, img_multi)

    assert img_multi.processing_status == ProcessingStatusEnum.failed
    assert img_multi.blurred_url is None
    assert res_b["status"] == "failed"
    mock_del_partial.assert_called_once_with("https://pub.example.com/partial_blur.jpg")


def test_reclassify_post_clears_stale_thumbnail_even_with_blurred_url_and_list_posts_reports_handover():
    owner_id = uuid.uuid4()
    owner = SimpleNamespace(id=owner_id, role="user")
    wallet_cat_id = uuid.uuid4()
    card_cat_id = uuid.uuid4()
    wallet_cat = SimpleNamespace(id=wallet_cat_id, name="wallet", name_vi="Ví / Bóp")
    card_cat = SimpleNamespace(
        id=card_cat_id, name="documents", name_vi="Giấy tờ / Thẻ", icon="id-card"
    )
    post = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=owner_id,
        title="Nhặt được ví da",
        description="Ví",
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        category_id=wallet_cat_id,
        location_name="Hà Nội",
        event_time=None,
    )
    img_both = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post.id,
        original_url="private://orig.jpg",
        thumbnail_url="https://pub.example.com/stale_unredacted_thumb.jpg",
        blurred_url="https://pub.example.com/blurred.jpg",
        processing_status=ProcessingStatusEnum.completed,
    )
    db_upd = MagicMock()
    q_post = MagicMock()
    q_post.filter.return_value.first.return_value = post
    q_old_cat = MagicMock()
    q_old_cat.filter.return_value.first.return_value = wallet_cat
    q_new_cat = MagicMock()
    q_new_cat.filter.return_value.first.return_value = card_cat
    q_imgs = MagicMock()
    q_imgs.filter.return_value.all.return_value = [img_both]
    db_upd.query.side_effect = [q_post, q_old_cat, q_new_cat, q_imgs]

    with (
        patch(
            "app.services.post_service.storage_client.delete_file",
            return_value=False,
        ) as mock_del,
        patch("app.services.post_service.ai_job_queue.enqueue_post_pipeline") as mock_enq,
    ):
        post_service.update_post(
            db_upd,
            post.id,
            current_user=owner,
            category_id=card_cat_id,
            title="Nhặt được thẻ CCCD",
        )

    assert img_both.thumbnail_url is None
    mock_del.assert_called_once_with("https://pub.example.com/stale_unredacted_thumb.jpg")
    # Already had blurred_url -> no unnecessary re-enqueue
    mock_enq.assert_not_called()

    # list_posts(include_match_counts=True) marks has_confirmed_handover=True for confirmed matches
    resolved_post = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=owner_id,
        title="Mất ví da",
        description="",
        post_type=PostTypeEnum.lost,
        status=PostStatusEnum.resolved,
        category_id=None,
        location_name="Hà Nội",
        latitude=None,
        longitude=None,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=None,
    )
    db_list = MagicMock()
    q_posts = MagicMock()
    q_posts.filter.return_value = q_posts
    q_posts.count.return_value = 1
    q_posts.order_by.return_value.offset.return_value.limit.return_value.all.return_value = [
        resolved_post
    ]
    q_imgs = MagicMock()
    q_imgs.filter.return_value.order_by.return_value.all.return_value = []
    q_objs = MagicMock()
    q_objs.filter.return_value.all.return_value = []
    q_matches = MagicMock()
    q_matches.filter.return_value.all.return_value = [
        SimpleNamespace(
            lost_post_id=resolved_post.id,
            found_post_id=uuid.uuid4(),
            status=MatchStatusEnum.confirmed,
            lost_confirmed=True,
            found_confirmed=True,
            total_score=0.9,
        )
    ]
    db_list.query.side_effect = [q_posts, q_imgs, q_objs, q_matches]

    with (
        patch("app.services.post_service.user_repo.get_by_ids", return_value={}),
        patch("app.services.post_service.card_ocr_repo.get_by_post_ids", return_value={}),
    ):
        listed = post_service.list_posts(
            db_list, user_id=owner_id, status=None, include_match_counts=True
        )
    assert listed["items"][0]["has_confirmed_handover"] is True
