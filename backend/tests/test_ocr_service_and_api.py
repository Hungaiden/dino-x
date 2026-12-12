import io
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.ai.ocr.card_parser import ParsedCardInfo
from app.api import dependencies
from app.main import app
from app.services.ocr_service import OCRService


def _make_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (600, 380), color=(240, 240, 240))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def test_api_extract_card_returns_masked_cccd_response():
    mock_parsed = ParsedCardInfo(
        card_type="cccd",
        holder_name="NGUYỄN VĂN AN",
        holder_name_norm="nguyen van an",
        card_number_masked="0792****2345",
        card_number_last4="2345",
        card_number_hash="abc123hash",
        issuer_org=None,
        issuer_org_norm=None,
        birth_or_expiry="15/08/2003",
        raw_ocr_text="CĂN CƯỚC CÔNG DÂN\n0792****2345\nNGUYỄN VĂN AN",
        ocr_confidence=0.95,
        auto_description="[CCCD/CMND] | Chủ thẻ: NGUYỄN VĂN AN | Số: 0792****2345 | NS/Khóa: 15/08/2003",
        extracted_metadata={"lines_count": 3},
    )

    fake_user = SimpleNamespace(id=uuid.uuid4(), role="user", is_active=True)
    app.dependency_overrides[dependencies.get_current_user] = lambda: fake_user
    try:
        client = TestClient(app)
        with patch(
            "app.services.ocr_service.card_ocr_engine.extract_card", return_value=mock_parsed
        ):
            resp = client.post(
                "/api/ocr/extract-card",
                files={"file": ("cccd.jpg", _make_jpeg_bytes(), "image/jpeg")},
                data={"title": "Nhặt được CCCD"},
            )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    body = resp.json()
    assert body["card_type"] == "cccd"
    assert body["holder_name"] == "NGUYỄN VĂN AN"
    assert body["card_number_masked"] == "0792****2345"
    assert body["card_number_last4"] == "2345"
    assert "079203012345" not in body["raw_ocr_text"]


def test_api_get_post_ocr_results_returns_records_and_404_when_missing():
    post_id = uuid.uuid4()
    obj_id = uuid.uuid4()
    rec_id = uuid.uuid4()
    fake_record = SimpleNamespace(
        id=rec_id,
        object_id=obj_id,
        post_id=post_id,
        card_type="student_card",
        holder_name="PHẠM HÀ LINH",
        holder_name_norm="pham ha linh",
        card_number_masked="2412920025",
        card_number_last4="0025",
        issuer_org="TRƯỜNG ĐẠI HỌC NGOẠI THƯƠNG",
        issuer_org_norm="truong dai hoc ngoai thuong",
        birth_or_expiry="11/05/2006",
        raw_ocr_text="THẺ SINH VIÊN\nPHẠM HÀ LINH\n2412920025",
        ocr_confidence=0.88,
        extracted_metadata={"lines_count": 3},
        created_at=datetime.now(timezone.utc),
    )

    client = TestClient(app)
    with patch(
        "app.services.ocr_service.ocr_service.get_post_ocr_results",
        return_value={"post_id": post_id, "total": 1, "items": [fake_record]},
    ):
        resp = client.get(f"/api/ocr/posts/{post_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["items"][0]["card_number_masked"] == "2412920025"

    with patch(
        "app.services.ocr_service.ocr_service.get_post_ocr_results",
        side_effect=LookupError("Post not found"),
    ):
        resp_404 = client.get(f"/api/ocr/posts/{uuid.uuid4()}")
    assert resp_404.status_code == 404


def test_ocr_service_skips_non_card_objects_without_invoking_engine():
    service = OCRService()
    db = MagicMock()
    post = SimpleNamespace(id=uuid.uuid4(), title="Mất mũ bảo hiểm Royal", description="Màu đen")
    obj = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post.id,
        image_id=uuid.uuid4(),
        label="helmet",
        bbox=[10, 10, 100, 100],
        crop_image_url="http://localhost:9000/bucket/crop.jpg",
        auto_description=None,
    )

    with patch("app.services.ocr_service.card_ocr_engine.extract_card") as mock_extract:
        summary = service.process_objects_safely(db, [obj], post=post, category_name="clothing")

    mock_extract.assert_not_called()
    assert summary["non_card_skipped"] == 1
    assert summary["processed"] == 0
    assert summary["failed"] == 0


def test_ocr_service_saves_card_result_and_updates_auto_description():
    service = OCRService()
    db = MagicMock()
    post = SimpleNamespace(id=uuid.uuid4(), title="Nhặt được thẻ sinh viên", description=None)
    obj = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post.id,
        image_id=uuid.uuid4(),
        label="student card",
        bbox=[0, 0, 500, 320],
        crop_image_url="http://localhost:9000/bucket/card.jpg",
        auto_description=None,
    )
    mock_parsed = ParsedCardInfo(
        card_type="student_card",
        holder_name="PHẠM HÀ LINH",
        holder_name_norm="pham ha linh",
        card_number_masked="2412920025",
        card_number_last4="0025",
        card_number_hash="hash_sv",
        issuer_org="TRƯỜNG ĐẠI HỌC NGOẠI THƯƠNG",
        issuer_org_norm="truong dai hoc ngoai thuong",
        birth_or_expiry="11/05/2006",
        raw_ocr_text="THẺ SINH VIÊN\nPHẠM HÀ LINH\n2412920025",
        ocr_confidence=0.89,
        auto_description="[Thẻ sinh viên] | Chủ thẻ: PHẠM HÀ LINH | Số: 2412920025",
        extracted_metadata={"lines_count": 3},
    )

    with (
        patch("app.services.ocr_service.card_ocr_repo.get_by_object_id", return_value=None),
        patch(
            "app.services.ocr_service.card_ocr_repo.upsert_ocr_result", return_value=MagicMock()
        ) as mock_upsert,
        patch(
            "app.services.ocr_service.storage_client.get_file_bytes",
            return_value=_make_jpeg_bytes(),
        ),
        patch("app.services.ocr_service.card_ocr_engine.extract_card", return_value=mock_parsed),
    ):
        summary = service.process_objects_safely(db, [obj], post=post, category_name="documents")

    assert summary["processed"] == 1
    assert summary["failed"] == 0
    mock_upsert.assert_called_once()
    assert obj.auto_description == "[Thẻ sinh viên] | Chủ thẻ: PHẠM HÀ LINH | Số: 2412920025"
    db.commit.assert_called_once()


def test_ocr_service_is_fault_tolerant_and_saves_placeholder_for_unreadable_card():
    service = OCRService()
    db = MagicMock()
    post = SimpleNamespace(id=uuid.uuid4(), title="Nhặt được thẻ nhựa", description=None)
    obj_empty = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post.id,
        image_id=uuid.uuid4(),
        label="id card",
        bbox=None,
        crop_image_url="http://localhost:9000/bucket/blank.jpg",
        auto_description=None,
    )
    obj_err = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post.id,
        image_id=uuid.uuid4(),
        label="id card",
        bbox=None,
        crop_image_url="http://localhost:9000/bucket/broken.jpg",
        auto_description=None,
    )

    empty_parsed = ParsedCardInfo(card_type="other_card", raw_ocr_text="", ocr_confidence=0.0)

    with (
        patch("app.services.ocr_service.card_ocr_repo.get_by_object_id", return_value=None),
        patch(
            "app.services.ocr_service.card_ocr_repo.upsert_ocr_result",
            return_value=SimpleNamespace(id=uuid.uuid4()),
        ) as mock_upsert,
        patch(
            "app.services.ocr_service.storage_client.get_file_bytes",
            side_effect=[_make_jpeg_bytes(), RuntimeError("Storage timeout")],
        ),
        patch("app.services.ocr_service.card_ocr_engine.extract_card", return_value=empty_parsed),
    ):
        summary = service.process_objects_safely(
            db, [obj_empty, obj_err], post=post, category_name="documents"
        )

    mock_upsert.assert_called_once()
    upsert_meta = mock_upsert.call_args.kwargs["extracted_metadata"]
    assert upsert_meta["needs_manual_update"] is True
    assert upsert_meta["ocr_status"] == "needs_manual_update"
    assert upsert_meta["quality_reason_code"] == "ocr_unreadable"
    assert summary["processed"] == 1
    assert summary["empty_skipped"] == 0
    assert summary["failed"] == 1
    assert len(summary["errors"]) == 1
    db.rollback.assert_called_once()


def test_ocr_service_skips_post_with_card_keyword_in_title_when_category_is_not_card():
    service = OCRService()
    db = MagicMock()
    post = SimpleNamespace(
        id=uuid.uuid4(),
        title="Nhặt được thẻ nhớ máy ảnh 64GB",
        description="Thẻ màu đen giống thẻ từ",
    )
    obj = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post.id,
        image_id=uuid.uuid4(),
        label="card",
        bbox=[10, 10, 100, 100],
        crop_image_url="http://localhost:9000/bucket/crop.jpg",
        auto_description=None,
    )

    with patch("app.services.ocr_service.card_ocr_engine.extract_card") as mock_extract:
        summary = service.process_objects_safely(db, [obj], post=post, category_name="accessories")

    mock_extract.assert_not_called()
    assert summary["non_card_skipped"] == 1
    assert summary["processed"] == 0


def _make_mock_db_for_ocr_update(post, record, detected_obj=None):
    db = MagicMock()

    def _query_side_effect(model):
        q = MagicMock()
        name = getattr(model, "__name__", "")
        if name == "Post":
            q.filter.return_value.first.return_value = post
        elif name == "CardOCRResult":
            q.filter.return_value.first.return_value = record
        elif name == "DetectedObject":
            q.filter.return_value.first.return_value = detected_obj
        return q

    db.query.side_effect = _query_side_effect
    return db


def test_update_card_ocr_record_owner_updates_fields_and_preserves_number_when_blank():
    from app.models.enums import PostStatusEnum
    from app.schemas.ocr import CardOCRUpdateRequest

    owner_id = uuid.uuid4()
    post = SimpleNamespace(id=uuid.uuid4(), user_id=owner_id, status=PostStatusEnum.active)
    owner = SimpleNamespace(id=owner_id, role="user", is_active=True)
    obj = SimpleNamespace(id=uuid.uuid4(), auto_description="old")
    record = SimpleNamespace(
        id=uuid.uuid4(),
        object_id=obj.id,
        post_id=post.id,
        card_type="student_card",
        holder_name="NGUYEN VAN MINH",
        holder_name_norm="nguyen van minh",
        card_number_masked="22123456",
        card_number_last4="3456",
        card_number_hash="existing_hash_123",
        issuer_org=None,
        issuer_org_norm=None,
        birth_or_expiry=None,
        raw_ocr_text="TRƯỜNG ĐẠI HỌC VĂN LANG",
        ocr_confidence=0.81,
        extracted_metadata={"lines_count": 3, "rotation_deg": 0},
        created_at=datetime.now(timezone.utc),
    )

    db = _make_mock_db_for_ocr_update(post, record, obj)
    payload = CardOCRUpdateRequest(
        holder_name="  NGUYỄN VĂN MINH  ",
        issuer_org="Trường Đại học Văn Lang",
        birth_or_expiry="15/08/2004",
        card_number="",  # Để trống -> giữ nguyên số thẻ & mã băm cũ
    )

    service = OCRService()
    with patch("app.services.matching_service.matching_service.match_post_safely") as mock_match:
        updated = service.update_card_ocr_record(
            db, post.id, record.id, payload, current_user=owner
        )

    assert updated.holder_name == "NGUYỄN VĂN MINH"
    assert updated.holder_name_norm == "nguyen van minh"
    assert updated.issuer_org == "Trường Đại học Văn Lang"
    assert updated.issuer_org_norm == "truong dai hoc van lang"
    assert updated.birth_or_expiry == "15/08/2004"
    # Giữ nguyên số thẻ & mã băm cũ khi để trống card_number
    assert updated.card_number_masked == "22123456"
    assert updated.card_number_last4 == "3456"
    assert updated.card_number_hash == "existing_hash_123"
    assert updated.ocr_confidence >= 0.98
    assert updated.extracted_metadata["manually_edited"] is True
    assert updated.extracted_metadata["rotation_deg"] == 0
    assert "NGUYỄN VĂN MINH" in (obj.auto_description or "")
    db.commit.assert_called_once()
    mock_match.assert_called_once_with(db, post.id)


def test_update_card_ocr_record_clears_needs_manual_update_and_rejects_empty_pending_submit():
    from app.models.enums import PostStatusEnum
    from app.schemas.ocr import CardOCRUpdateRequest

    owner_id = uuid.uuid4()
    post = SimpleNamespace(id=uuid.uuid4(), user_id=owner_id, status=PostStatusEnum.active)
    owner = SimpleNamespace(id=owner_id, role="user", is_active=True)
    obj = SimpleNamespace(id=uuid.uuid4(), auto_description=None)
    record = SimpleNamespace(
        id=uuid.uuid4(),
        object_id=obj.id,
        post_id=post.id,
        card_type="other_card",
        holder_name=None,
        holder_name_norm=None,
        card_number_masked=None,
        card_number_last4=None,
        card_number_hash=None,
        issuer_org=None,
        issuer_org_norm=None,
        birth_or_expiry=None,
        raw_ocr_text="",
        ocr_confidence=0.0,
        extracted_metadata={
            "needs_manual_update": True,
            "ocr_status": "needs_manual_update",
            "quality_reason_code": "ocr_unreadable",
            "quality_message": "Ảnh thẻ quá mờ",
        },
        created_at=datetime.now(timezone.utc),
    )

    service = OCRService()
    db_empty = _make_mock_db_for_ocr_update(post, record, obj)
    with pytest.raises(ValueError, match="Họ tên chủ thẻ hoặc Mã / Số thẻ"):
        service.update_card_ocr_record(
            db_empty,
            post.id,
            record.id,
            CardOCRUpdateRequest(card_type="cccd", holder_name=""),
            current_user=owner,
        )

    db_ok = _make_mock_db_for_ocr_update(post, record, obj)
    with patch("app.services.matching_service.matching_service.match_post_safely") as mock_match:
        updated = service.update_card_ocr_record(
            db_ok,
            post.id,
            record.id,
            CardOCRUpdateRequest(
                card_type="driver_license",
                holder_name="ĐẶNG NGỌC TRÂM",
                card_number="790123456789",
            ),
            current_user=owner,
        )

    assert updated.extracted_metadata["needs_manual_update"] is False
    assert updated.extracted_metadata["manually_edited"] is True
    assert updated.extracted_metadata["ocr_status"] == "manually_verified"
    assert "quality_reason_code" not in updated.extracted_metadata
    assert "quality_message" not in updated.extracted_metadata
    mock_match.assert_called_once_with(db_ok, post.id)


def test_process_detected_object_sets_needs_manual_update_by_ocr_quality_for_lost_and_found():
    service = OCRService()
    db = MagicMock()
    lost_post = SimpleNamespace(id=uuid.uuid4(), title="Mất bằng lái xe", description=None)
    obj = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=lost_post.id,
        image_id=uuid.uuid4(),
        label="driver license",
        bbox=None,
        crop_image_url="http://localhost:9000/bucket/gplx.jpg",
        auto_description=None,
    )

    partial_gplx = ParsedCardInfo(
        card_type="driver_license",
        holder_name="ĐẶNG NGỌC TRÂM",
        holder_name_norm="dang ngoc tram",
        card_number_masked=None,
        card_number_last4=None,
        card_number_hash=None,
        raw_ocr_text="GIẤY PHÉP LÁI XE\nĐẶNG NGỌC TRÂM",
        ocr_confidence=0.84,
        extracted_metadata={"lines": []},
    )
    clear_gplx = ParsedCardInfo(
        card_type="driver_license",
        holder_name="ĐẶNG NGỌC TRÂM",
        holder_name_norm="dang ngoc tram",
        card_number_masked="7901****6789",
        card_number_last4="6789",
        card_number_hash="hash_gplx",
        raw_ocr_text="GIẤY PHÉP LÁI XE\nSố: 7901****6789\nĐẶNG NGỌC TRÂM",
        ocr_confidence=0.91,
        extracted_metadata={
            "lines": [
                {
                    "bbox": [[100.0, 80.0], [380.0, 80.0], [380.0, 110.0], [100.0, 110.0]],
                    "text": "Số/No: 7901****6789",
                    "confidence": 0.93,
                }
            ]
        },
    )

    with (
        patch("app.services.ocr_service.card_ocr_repo.get_by_object_id", return_value=None),
        patch(
            "app.services.ocr_service.card_ocr_repo.upsert_ocr_result",
            side_effect=[SimpleNamespace(id=uuid.uuid4()), SimpleNamespace(id=uuid.uuid4())],
        ) as mock_upsert,
        patch(
            "app.services.ocr_service.storage_client.get_file_bytes",
            return_value=_make_jpeg_bytes(),
        ),
        patch(
            "app.services.ocr_service.card_ocr_engine.extract_card",
            side_effect=[partial_gplx, clear_gplx],
        ),
    ):
        _, st1 = service.process_detected_object(db, obj, post=lost_post, category_name="documents")
        _, st2 = service.process_detected_object(
            db, obj, post=lost_post, category_name="documents", force_recompute=True
        )

    assert st1 == "processed"
    assert st2 == "processed"
    first_meta = mock_upsert.call_args_list[0].kwargs["extracted_metadata"]
    second_meta = mock_upsert.call_args_list[1].kwargs["extracted_metadata"]
    assert first_meta["needs_manual_update"] is True
    assert first_meta["quality_reason_code"] == "missing_card_number"
    assert second_meta["needs_manual_update"] is False
    assert second_meta["ocr_status"] == "ok"


def test_update_card_ocr_record_rehashes_and_masks_new_cccd_and_strips_bank_expiry():
    from app.ai.ocr.card_parser import hash_card_number
    from app.models.enums import PostStatusEnum
    from app.schemas.ocr import CardOCRUpdateRequest

    owner_id = uuid.uuid4()
    post = SimpleNamespace(id=uuid.uuid4(), user_id=owner_id, status=PostStatusEnum.active)
    owner = SimpleNamespace(id=owner_id, role="user", is_active=True)
    record = SimpleNamespace(
        id=uuid.uuid4(),
        object_id=uuid.uuid4(),
        post_id=post.id,
        card_type="cccd",
        holder_name="LE VAN A",
        holder_name_norm="le van a",
        card_number_masked="0792****1111",
        card_number_last4="1111",
        card_number_hash="old_hash",
        issuer_org=None,
        issuer_org_norm=None,
        birth_or_expiry="01/01/2000",
        raw_ocr_text="",
        ocr_confidence=0.80,
        extracted_metadata={},
        created_at=datetime.now(timezone.utc),
    )

    db = _make_mock_db_for_ocr_update(post, record, None)
    service = OCRService()
    with patch("app.services.matching_service.matching_service.match_post_safely"):
        updated = service.update_card_ocr_record(
            db,
            post.id,
            record.id,
            CardOCRUpdateRequest(card_type="cccd", card_number="079203099988"),
            current_user=owner,
        )

    assert updated.card_number_masked == "0792****9988"
    assert updated.card_number_last4 == "9988"
    assert updated.card_number_hash == hash_card_number("079203099988", "cccd")

    # Đổi sang bank_card -> birth_or_expiry bắt buộc bị xóa về None
    db2 = _make_mock_db_for_ocr_update(post, record, None)
    with patch("app.services.matching_service.matching_service.match_post_safely"):
        updated_bank = service.update_card_ocr_record(
            db2,
            post.id,
            record.id,
            CardOCRUpdateRequest(
                card_type="bank_card", birth_or_expiry="12/28", issuer_org="Vietcombank"
            ),
            current_user=owner,
        )
    assert updated_bank.card_type == "bank_card"
    assert updated_bank.birth_or_expiry is None


def test_update_card_ocr_record_enforces_owner_admin_and_post_status():
    import pytest

    from app.models.enums import PostStatusEnum
    from app.schemas.ocr import CardOCRUpdateRequest

    owner_id = uuid.uuid4()
    stranger = SimpleNamespace(id=uuid.uuid4(), role="user", is_active=True)
    owner = SimpleNamespace(id=owner_id, role="user", is_active=True)
    admin = SimpleNamespace(id=uuid.uuid4(), role="admin", is_active=True)

    post_active = SimpleNamespace(id=uuid.uuid4(), user_id=owner_id, status=PostStatusEnum.active)
    post_resolved = SimpleNamespace(
        id=uuid.uuid4(), user_id=owner_id, status=PostStatusEnum.resolved
    )
    record = SimpleNamespace(
        id=uuid.uuid4(),
        object_id=uuid.uuid4(),
        post_id=post_active.id,
        card_type="student_card",
        holder_name="A",
        holder_name_norm="a",
        card_number_masked=None,
        card_number_last4=None,
        card_number_hash=None,
        issuer_org=None,
        issuer_org_norm=None,
        birth_or_expiry=None,
        raw_ocr_text="",
        ocr_confidence=0.8,
        extracted_metadata={},
        created_at=datetime.now(timezone.utc),
    )

    service = OCRService()
    payload = CardOCRUpdateRequest(holder_name="NGUYỄN VĂN B")

    # Người lạ bị chặn 403 (PermissionError)
    db_stranger = _make_mock_db_for_ocr_update(post_active, record, None)
    with pytest.raises(PermissionError):
        service.update_card_ocr_record(
            db_stranger, post_active.id, record.id, payload, current_user=stranger
        )

    # Chủ bài không được sửa khi bài đã resolved
    record.post_id = post_resolved.id
    db_resolved = _make_mock_db_for_ocr_update(post_resolved, record, None)
    with pytest.raises(ValueError):
        service.update_card_ocr_record(
            db_resolved, post_resolved.id, record.id, payload, current_user=owner
        )

    # Admin vẫn được sửa bài đã resolved (và không chạy lại matching trên bài đã đóng)
    db_admin = _make_mock_db_for_ocr_update(post_resolved, record, None)
    with patch("app.services.matching_service.matching_service.match_post_safely") as mock_match:
        updated = service.update_card_ocr_record(
            db_admin, post_resolved.id, record.id, payload, current_user=admin
        )
    assert updated.holder_name == "NGUYỄN VĂN B"
    mock_match.assert_not_called()


def test_api_patch_post_card_ocr_record_status_codes():
    post_id = uuid.uuid4()
    rec_id = uuid.uuid4()
    fake_user = SimpleNamespace(id=uuid.uuid4(), role="user", is_active=True)
    fake_updated = SimpleNamespace(
        id=rec_id,
        object_id=uuid.uuid4(),
        post_id=post_id,
        card_type="student_card",
        holder_name="LÊ THỊ THANH HIỀN",
        holder_name_norm="le thi thanh hien",
        card_number_masked="151A140823",
        card_number_last4="0823",
        issuer_org="Trường Đại học Văn Hiến",
        issuer_org_norm="truong dai hoc van hien",
        birth_or_expiry="02/09/1997",
        raw_ocr_text="THẺ SINH VIÊN",
        ocr_confidence=0.98,
        extracted_metadata={"manually_edited": True},
        created_at=datetime.now(timezone.utc),
    )

    app.dependency_overrides[dependencies.get_current_user] = lambda: fake_user
    try:
        client = TestClient(app)
        with patch(
            "app.services.ocr_service.ocr_service.update_card_ocr_record",
            return_value=fake_updated,
        ):
            resp = client.patch(
                f"/api/ocr/posts/{post_id}/records/{rec_id}",
                json={"holder_name": "LÊ THỊ THANH HIỀN", "issuer_org": "Trường Đại học Văn Hiến"},
            )
        assert resp.status_code == 200
        assert resp.json()["issuer_org"] == "Trường Đại học Văn Hiến"
        assert resp.json()["extracted_metadata"]["manually_edited"] is True

        with patch(
            "app.services.ocr_service.ocr_service.update_card_ocr_record",
            side_effect=PermissionError("Không có quyền chỉnh sửa"),
        ):
            resp_403 = client.patch(
                f"/api/ocr/posts/{post_id}/records/{rec_id}",
                json={"holder_name": "X"},
            )
        assert resp_403.status_code == 403

        resp_422 = client.patch(
            f"/api/ocr/posts/{post_id}/records/{rec_id}",
            json={"card_type": "invalid_type"},
        )
        assert resp_422.status_code == 422
    finally:
        app.dependency_overrides.clear()
