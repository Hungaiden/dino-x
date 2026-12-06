import io
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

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


def test_ocr_service_is_fault_tolerant_and_skips_empty_text():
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
        patch("app.services.ocr_service.card_ocr_repo.upsert_ocr_result") as mock_upsert,
        patch(
            "app.services.ocr_service.storage_client.get_file_bytes",
            side_effect=[_make_jpeg_bytes(), RuntimeError("Storage timeout")],
        ),
        patch("app.services.ocr_service.card_ocr_engine.extract_card", return_value=empty_parsed),
    ):
        summary = service.process_objects_safely(db, [obj_empty, obj_err], post=post)

    mock_upsert.assert_not_called()
    assert summary["empty_skipped"] == 1
    assert summary["failed"] == 1
    assert len(summary["errors"]) == 1
    db.rollback.assert_called_once()
