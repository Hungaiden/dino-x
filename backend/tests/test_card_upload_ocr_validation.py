import io
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.ai.detection.dino_client import DinoDetectionResult
from app.ai.ocr.card_parser import ParsedCardInfo
from app.api import dependencies
from app.main import app
from app.models.enums import PostTypeEnum
from app.services import ocr_service as ocr_service_module
from app.services.post_service import post_service


def _make_jpeg_bytes(color: tuple[int, int, int] = (40, 100, 180)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (640, 420), color=color).save(buf, format="JPEG")
    return buf.getvalue()


def _make_upload_file(name: str = "card.jpg") -> SimpleNamespace:
    return SimpleNamespace(
        filename=name,
        content_type="image/jpeg",
        file=io.BytesIO(_make_jpeg_bytes()),
    )


def _make_parsed_card(
    *,
    card_type: str = "student_card",
    holder_name: str | None = "Pham Tien Nghia",
    holder_name_norm: str | None = "pham tien nghia",
    card_number_masked: str | None = "B22DCKH083",
    card_number_last4: str | None = "H083",
    card_number_hash: str | None = "abc123hash",
    raw_ocr_text: str = "THE SINH VIEN\nPham Tien Nghia\nMa SV\nB22DCKH083",
    ocr_confidence: float = 0.92,
    lines: list[dict] | None = None,
) -> ParsedCardInfo:
    if lines is None:
        lines = [
            {
                "bbox": [[100.0, 40.0], [360.0, 40.0], [360.0, 80.0], [100.0, 80.0]],
                "text": "THE SINH VIEN",
                "confidence": ocr_confidence,
            },
            {
                "bbox": [[100.0, 120.0], [360.0, 120.0], [360.0, 160.0], [100.0, 160.0]],
                "text": "Ma SV",
                "confidence": ocr_confidence,
            },
            {
                "bbox": [[100.0, 170.0], [360.0, 170.0], [360.0, 210.0], [100.0, 210.0]],
                "text": card_number_masked or "B22DCKH083",
                "confidence": ocr_confidence,
            },
        ]
    return ParsedCardInfo(
        card_type=card_type,
        holder_name=holder_name,
        holder_name_norm=holder_name_norm,
        card_number_masked=card_number_masked,
        card_number_last4=card_number_last4,
        card_number_hash=card_number_hash,
        issuer_org="Học viện Công nghệ Bưu chính Viễn thông",
        issuer_org_norm="hoc vien cong nghe buu chinh vien thong",
        birth_or_expiry="06/01/2004",
        raw_ocr_text=raw_ocr_text,
        ocr_confidence=ocr_confidence,
        auto_description="Thẻ sinh viên PTIT",
        extracted_metadata={"lines": lines, "lines_count": len(lines)},
    )


def test_evaluate_card_ocr_quality_accepts_clear_student_card():
    parsed = _make_parsed_card()
    res = ocr_service_module.ocr_service.evaluate_card_ocr_quality(parsed)
    assert res["is_valid"] is True
    assert res["reason_code"] is None
    assert res["message"] is None


def test_evaluate_card_ocr_quality_rejects_low_confidence():
    parsed = _make_parsed_card(ocr_confidence=0.65)
    res = ocr_service_module.ocr_service.evaluate_card_ocr_quality(parsed, min_confidence=0.70)
    assert res["is_valid"] is False
    assert res["reason_code"] == "low_ocr_confidence"
    assert "70%" in (res["message"] or "")


def test_evaluate_card_ocr_quality_rejects_specific_card_missing_number_even_when_conf_high():
    # Tái hiện chính xác ca thực tế: conf = 0.74 nhưng không đọc được MSSV/số thẻ
    parsed = _make_parsed_card(
        card_type="student_card",
        holder_name=None,
        holder_name_norm=None,
        card_number_masked=None,
        card_number_last4=None,
        card_number_hash=None,
        ocr_confidence=0.74,
        lines=[
            {
                "bbox": [[10.0, 10.0], [200.0, 10.0], [200.0, 40.0], [10.0, 40.0]],
                "text": "THE SINH VIEN",
                "confidence": 0.85,
            },
            {
                "bbox": [[10.0, 80.0], [200.0, 80.0], [200.0, 110.0], [10.0, 110.0]],
                "text": "8iODCICT12n",
                "confidence": 0.63,
            },
        ],
    )
    res = ocr_service_module.ocr_service.evaluate_card_ocr_quality(parsed, min_confidence=0.70)
    assert res["is_valid"] is False
    assert res["reason_code"] == "missing_card_number"


def test_evaluate_card_ocr_quality_rejects_when_no_sensitive_box_can_be_redacted():
    # OCR đoán ra hash nhưng các dòng có bbox không chứa bất kỳ vùng nhạy cảm nào để che mờ
    parsed = _make_parsed_card(
        card_type="cccd",
        card_number_masked="0792****5678",
        card_number_last4="5678",
        card_number_hash="hash123",
        ocr_confidence=0.88,
        lines=[
            {
                "bbox": [[10.0, 10.0], [200.0, 10.0], [200.0, 40.0], [10.0, 40.0]],
                "text": "CAN CUOC CONG DAN",
                "confidence": 0.90,
            }
        ],
    )
    res = ocr_service_module.ocr_service.evaluate_card_ocr_quality(parsed, min_confidence=0.70)
    assert res["is_valid"] is False
    assert res["reason_code"] == "no_sensitive_region_to_redact"


def test_evaluate_card_ocr_quality_other_card_allows_holder_name_only_or_rejects_both_missing():
    ok_other = _make_parsed_card(
        card_type="other_card",
        holder_name="Nguyen Van A",
        holder_name_norm="nguyen van a",
        card_number_masked=None,
        card_number_last4=None,
        card_number_hash=None,
        ocr_confidence=0.82,
    )
    assert ocr_service_module.ocr_service.evaluate_card_ocr_quality(ok_other)["is_valid"] is True

    bad_other = _make_parsed_card(
        card_type="other_card",
        holder_name=None,
        holder_name_norm=None,
        card_number_masked=None,
        card_number_last4=None,
        card_number_hash=None,
        ocr_confidence=0.82,
    )
    res_bad = ocr_service_module.ocr_service.evaluate_card_ocr_quality(bad_other)
    assert res_bad["is_valid"] is False
    assert res_bad["reason_code"] == "missing_card_identity"


def test_create_post_allows_blurry_card_for_both_lost_and_found_without_blocking():
    cat_id = uuid.uuid4()
    fake_cat = SimpleNamespace(id=cat_id, name="documents", name_vi="Giấy tờ / Thẻ")
    fake_created = SimpleNamespace(id=uuid.uuid4(), title="Thẻ SV mờ")

    blurry_parsed = _make_parsed_card(
        card_type="student_card",
        holder_name=None,
        holder_name_norm=None,
        card_number_masked=None,
        card_number_last4=None,
        card_number_hash=None,
        ocr_confidence=0.45,
        raw_ocr_text="",
        lines=[],
    )

    for post_type in (PostTypeEnum.found, PostTypeEnum.lost):
        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = fake_cat
        with (
            patch(
                "app.services.ocr_service.dino_client.detect_objects",
                return_value=[
                    DinoDetectionResult("student card", 0.80, [20.0, 20.0, 500.0, 340.0])
                ],
            ),
            patch(
                "app.services.ocr_service.card_ocr_engine.extract_card",
                return_value=blurry_parsed,
            ),
            patch(
                "app.services.post_service.storage_client.upload_private_file",
                return_value="private://posts/blurry.jpg",
            ) as mock_upload,
            patch(
                "app.services.post_service.post_repo.create_post_with_images",
                return_value=fake_created,
            ) as mock_create_db,
        ):
            created = post_service.create_post(
                mock_db,
                post_type=post_type,
                title=f"Ảnh thẻ mờ ({post_type.value})",
                category_id=cat_id,
                files=[_make_upload_file()],
                user_id=uuid.uuid4(),
            )
            assert created.id == fake_created.id
            mock_upload.assert_called_once()
            mock_create_db.assert_called_once()


def test_create_post_allows_found_card_when_second_image_is_clear():
    cat_id = uuid.uuid4()
    fake_cat = SimpleNamespace(id=cat_id, name="Giấy tờ / Thẻ")
    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = fake_cat
    fake_created = SimpleNamespace(id=uuid.uuid4(), title="Nhặt được thẻ SV")

    blurry_back = _make_parsed_card(
        holder_name=None,
        holder_name_norm=None,
        card_number_masked=None,
        card_number_last4=None,
        card_number_hash=None,
        ocr_confidence=0.40,
        raw_ocr_text="",
        lines=[],
    )
    clear_front = _make_parsed_card(ocr_confidence=0.93)

    with (
        patch(
            "app.services.ocr_service.dino_client.detect_objects",
            return_value=[DinoDetectionResult("student card", 0.90, [20.0, 20.0, 500.0, 340.0])],
        ),
        patch(
            "app.services.ocr_service.card_ocr_engine.extract_card",
            side_effect=[blurry_back, clear_front],
        ),
        patch(
            "app.services.post_service.storage_client.upload_private_file",
            return_value="private://posts/x.jpg",
        ) as mock_upload,
        patch(
            "app.services.post_service.post_repo.create_post_with_images",
            return_value=fake_created,
        ) as mock_create_db,
    ):
        created = post_service.create_post(
            mock_db,
            post_type=PostTypeEnum.found,
            title="Nhặt được thẻ SV",
            category_id=cat_id,
            files=[_make_upload_file("back.jpg"), _make_upload_file("front.jpg")],
            user_id=uuid.uuid4(),
        )
        assert created.id == fake_created.id
        assert mock_upload.call_count == 2
        mock_create_db.assert_called_once()


def test_create_post_skips_card_validation_for_non_card_and_lost_posts_under_default_scope():
    cat_id_wallet = uuid.uuid4()
    cat_id_card = uuid.uuid4()
    fake_created = SimpleNamespace(id=uuid.uuid4(), title="Test")

    with (
        patch("app.services.ocr_service.card_ocr_engine.extract_card") as mock_ocr,
        patch(
            "app.services.post_service.storage_client.upload_private_file",
            return_value="private://posts/x.jpg",
        ),
        patch(
            "app.services.post_service.post_repo.create_post_with_images",
            return_value=fake_created,
        ),
    ):
        # 1. Đồ thường (ví da / phụ kiện) có chữ "thẻ" trong tiêu đề + found -> KHÔNG gọi OCR validate
        db1 = MagicMock()
        db1.query.return_value.filter.return_value.first.return_value = SimpleNamespace(
            id=cat_id_wallet, name="accessories", name_vi="Phụ kiện điện tử"
        )
        post_service.create_post(
            db1,
            post_type=PostTypeEnum.found,
            title="Nhặt được thẻ nhớ 64GB ở thư viện",
            description="Thẻ nhớ màu đen",
            category_id=cat_id_wallet,
            files=[_make_upload_file()],
            user_id=uuid.uuid4(),
        )

        # 2. Thẻ + lost (mặc định scope="found") -> không chặn người bị mất
        db2 = MagicMock()
        db2.query.return_value.filter.return_value.first.return_value = SimpleNamespace(
            id=cat_id_card, name="documents", name_vi="Giấy tờ / Thẻ"
        )
        post_service.create_post(
            db2,
            post_type=PostTypeEnum.lost,
            title="Mất thẻ sinh viên PTIT",
            category_id=cat_id_card,
            files=[_make_upload_file()],
            user_id=uuid.uuid4(),
        )

        mock_ocr.assert_not_called()


def test_should_validate_card_upload_checks_category_name_vi_when_slug_is_generic(monkeypatch):
    monkeypatch.setattr(ocr_service_module.settings, "CARD_UPLOAD_VALIDATION_ENABLED", True)
    assert (
        ocr_service_module.ocr_service.should_validate_card_upload(
            PostTypeEnum.found,
            category_name="documents",
            category_name_vi="Giấy tờ / Thẻ",
            title="Nhặt được đồ ở sảnh",
        )
        is True
    )
    assert (
        ocr_service_module.ocr_service.should_validate_card_upload(
            PostTypeEnum.found,
            category_name="other",
            category_name_vi="Khác",
            title="Nhặt được thẻ giữ xe",
            description="Thẻ nhựa màu xanh",
        )
        is False
    )


def test_post_route_returns_422_on_blurry_card_and_503_on_ocr_outage():
    fake_user = SimpleNamespace(id=uuid.uuid4(), role="user", is_active=True)
    app.dependency_overrides[dependencies.get_current_user] = lambda: fake_user
    app.dependency_overrides[dependencies.get_db] = lambda: MagicMock()
    try:
        client = TestClient(app)

        with patch(
            "app.api.routes.posts.post_service.create_post",
            side_effect=ocr_service_module.CardImageValidationError(
                "Ảnh thẻ bị mờ, vui lòng chụp lại.",
                reason_code="low_ocr_confidence",
            ),
        ):
            r422 = client.post(
                "/api/posts?run_async=true",
                data={
                    "post_type": "found",
                    "title": "Nhặt được thẻ SV",
                    "category_id": str(uuid.uuid4()),
                },
                files=[("files", ("blurry.jpg", _make_jpeg_bytes(), "image/jpeg"))],
            )
            assert r422.status_code == 422
            assert "chụp lại" in r422.json()["detail"].lower()

        with patch(
            "app.api.routes.posts.post_service.create_post",
            side_effect=ocr_service_module.CardValidationServiceUnavailableError(
                "Dịch vụ OCR tạm gián đoạn."
            ),
        ):
            r503 = client.post(
                "/api/posts?run_async=true",
                data={
                    "post_type": "found",
                    "title": "Nhặt được thẻ SV",
                    "category_id": str(uuid.uuid4()),
                },
                files=[("files", ("blurry.jpg", _make_jpeg_bytes(), "image/jpeg"))],
            )
            assert r503.status_code == 503
            assert "ocr" in r503.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()


def test_extract_card_ocr_endpoint_includes_quality_evaluation_fields():
    fake_user = SimpleNamespace(id=uuid.uuid4(), role="user", is_active=True)
    app.dependency_overrides[dependencies.get_current_user] = lambda: fake_user
    try:
        client = TestClient(app)
        blurry_parsed = _make_parsed_card(
            card_type="student_card",
            holder_name=None,
            holder_name_norm=None,
            card_number_masked=None,
            card_number_last4=None,
            card_number_hash=None,
            ocr_confidence=0.60,
        )
        with patch(
            "app.api.routes.ocr.ocr_service.extract_card_from_bytes",
            return_value=blurry_parsed,
        ):
            resp = client.post(
                "/api/ocr/extract-card",
                files={"file": ("card.jpg", _make_jpeg_bytes(), "image/jpeg")},
                data={"title": "Nhặt được thẻ SV"},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["is_quality_valid"] is False
            assert body["quality_reason_code"] == "low_ocr_confidence"
            assert body["quality_message"]
    finally:
        app.dependency_overrides.clear()


def test_validate_card_images_raises_503_error_when_ocr_service_unavailable(monkeypatch):
    monkeypatch.setattr(ocr_service_module.settings, "CARD_UPLOAD_VALIDATION_ENABLED", True)
    cat = SimpleNamespace(id=uuid.uuid4(), name="Giấy tờ / Thẻ")
    with (
        patch(
            "app.services.ocr_service.dino_client.detect_objects",
            side_effect=RuntimeError("gdino offline"),
        ),
        patch(
            "app.services.ocr_service.card_ocr_engine.extract_card",
            side_effect=ConnectionError("ocr timeout"),
        ),
    ):
        with pytest.raises(ocr_service_module.CardValidationServiceUnavailableError):
            ocr_service_module.ocr_service.validate_card_images_before_upload(
                [_make_jpeg_bytes()],
                post_type=PostTypeEnum.found,
                title="Nhặt được thẻ SV",
                category=cat,
            )


def test_card_validation_scope_all_also_validates_lost_card_posts(monkeypatch):
    monkeypatch.setattr(ocr_service_module.settings, "CARD_UPLOAD_VALIDATION_ENABLED", True)
    monkeypatch.setattr(ocr_service_module.settings, "CARD_UPLOAD_VALIDATION_SCOPE", "all")
    cat = SimpleNamespace(id=uuid.uuid4(), name="Giấy tờ / Thẻ")
    blurry = _make_parsed_card(ocr_confidence=0.55)
    with (
        patch("app.services.ocr_service.dino_client.detect_objects", return_value=[]),
        patch("app.services.ocr_service.card_ocr_engine.extract_card", return_value=blurry),
    ):
        with pytest.raises(ocr_service_module.CardImageValidationError):
            ocr_service_module.ocr_service.validate_card_images_before_upload(
                [_make_jpeg_bytes()],
                post_type=PostTypeEnum.lost,
                title="Mất thẻ SV",
                category=cat,
            )


def test_validate_card_images_crops_detected_card_bbox_using_category_attr(monkeypatch):
    monkeypatch.setattr(ocr_service_module.settings, "CARD_UPLOAD_VALIDATION_ENABLED", True)
    cat = SimpleNamespace(id=uuid.uuid4(), name="Giấy tờ / Thẻ")
    clear = _make_parsed_card(ocr_confidence=0.93)
    with (
        patch(
            "app.services.ocr_service.dino_client.detect_objects",
            return_value=[DinoDetectionResult("student card", 0.91, [40.0, 40.0, 500.0, 340.0])],
        ) as card_detector,
        patch(
            "app.services.ocr_service.crop_image_bbox",
            wraps=ocr_service_module.crop_image_bbox,
        ) as spy_crop,
        patch("app.services.ocr_service.card_ocr_engine.extract_card", return_value=clear),
    ):
        res = ocr_service_module.ocr_service.validate_card_images_before_upload(
            [_make_jpeg_bytes()],
            post_type=PostTypeEnum.found,
            title="Nhặt được thẻ SV",
            category=cat,
        )
        assert res is not None and res["is_valid"] is True
        assert card_detector.call_args.kwargs["local_only"] is True
        spy_crop.assert_called_once()
