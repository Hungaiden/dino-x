import io
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PIL import Image

from app.ai.ocr.card_parser import ParsedCardInfo, is_card_candidate
from app.ai.privacy.card_redactor import is_card_post_context
from app.services.ocr_service import OCRService


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (400, 260), color=(30, 30, 30)).save(buf, format="JPEG")
    return buf.getvalue()


# --- 1. Gating: vật thể là đồ chứa (ví/túi) không phải là thẻ -------------------------------


def test_wallet_object_with_cccd_mentioned_only_in_description_is_not_card():
    # Bug thực tế bài bc530edf: "Tôi bị rơi ví da màu đen" / "bên trong có giấy tờ căn cước công dân"
    assert (
        is_card_candidate(
            label="wallet",
            title="Tôi bị rơi ví da màu đen",
            description="Ví màu đen, bên trong có giấy tờ căn cước công dân",
            category_name="wallet",
        )
        is False
    )


def test_container_labels_are_never_ocr_targets_when_title_is_about_container():
    for label in ("wallet", "purse", "handbag", "tote bag", "backpack"):
        assert (
            is_card_candidate(
                label=label,
                title="Mất ví có CCCD và thẻ ATM bên trong",
                description=None,
                category_name="wallet",
            )
            is False
        ), label


def test_container_post_context_with_card_only_in_description_is_not_card_context():
    assert (
        is_card_post_context(
            "Tôi bị rơi ví da màu đen",
            "Ví màu đen, bên trong có giấy tờ căn cước công dân",
            "wallet",
        )
        is False
    )
    assert (
        is_card_post_context(
            "Nhặt được balo xanh", "Trong balo có thẻ sinh viên và sách vở", "bags"
        )
        is False
    )


def test_real_card_posts_still_detected():
    # Tiêu đề nói rõ là thẻ -> vẫn chạy OCR trên vùng 'card'
    assert is_card_candidate(
        label="student card", title="Nhặt được thẻ sinh viên", category_name="documents"
    )
    # Tiêu đề chung chung, mô tả nhắc thẻ, nhãn là thẻ -> vẫn chạy
    assert is_card_candidate(
        label="card",
        title="Nhặt được đồ ở thư viện",
        description="Một thẻ căn cước công dân",
        category_name="other",
    )
    # Nhãn DINO gán nhầm 'wallet' nhưng tiêu đề khẳng định là thẻ (không nhắc ví) -> vẫn chạy
    assert is_card_candidate(
        label="wallet", title="Nhặt được thẻ sinh viên PTIT", category_name="documents"
    )
    assert is_card_post_context("Nhặt được CCCD", None, "documents")


def test_common_words_vi_and_vi_tri_do_not_suppress_card_context():
    # 'vì' / 'vị trí' bỏ dấu thành 'vi' -> không được hiểu nhầm là 'ví'
    assert is_card_post_context(
        "Nhặt được đồ ở vị trí cổng trường", "Một thẻ căn cước công dân", "other"
    )
    assert is_card_candidate(
        label="card",
        title="Tìm giúp mình vì rất cần gấp",
        description="Thẻ sinh viên PTIT",
        category_name="other",
    )


# --- 2. Không lưu bản ghi OCR rác (không có trường định danh + tin cậy thấp) -----------------


def _card_obj(post_id):
    return SimpleNamespace(
        id=uuid.uuid4(),
        post_id=post_id,
        image_id=uuid.uuid4(),
        label="card",
        bbox=None,
        crop_image_url="http://localhost/crop.jpg",
        auto_description=None,
    )


def test_junk_ocr_without_identity_fields_and_low_confidence_is_not_saved():
    service = OCRService()
    db = MagicMock()
    post = SimpleNamespace(
        id=uuid.uuid4(), title="Nhặt được thẻ", description=None, category_id=None
    )
    obj = _card_obj(post.id)
    junk = ParsedCardInfo(
        card_type="cccd", raw_ocr_text="ATSKIN", ocr_confidence=0.505, auto_description="[CCCD]"
    )

    with (
        patch("app.services.ocr_service.card_ocr_repo.get_by_object_id", return_value=None),
        patch("app.services.ocr_service.card_ocr_repo.upsert_ocr_result") as mock_upsert,
        patch("app.services.ocr_service.card_ocr_repo.delete_by_object_id") as mock_delete,
        patch("app.services.ocr_service.storage_client.get_file_bytes", return_value=_jpeg()),
        patch("app.services.ocr_service.card_ocr_engine.extract_card", return_value=junk),
    ):
        summary = service.process_objects_safely(
            db, [obj], post=post, category_name="documents", force_recompute=True
        )

    mock_upsert.assert_not_called()
    # Khi chạy lại (force_recompute) phải xóa bản ghi rác cũ còn sót trong DB
    mock_delete.assert_called_once_with(db, obj.id)
    assert summary["empty_skipped"] == 1
    assert summary["processed"] == 0
    assert obj.auto_description is None


def test_low_confidence_ocr_with_identity_field_is_still_saved():
    service = OCRService()
    db = MagicMock()
    post = SimpleNamespace(
        id=uuid.uuid4(), title="Nhặt được thẻ sinh viên", description=None, category_id=None
    )
    obj = _card_obj(post.id)
    blurry_but_useful = ParsedCardInfo(
        card_type="student_card",
        holder_name="TRẦN THU HƯỜNG",
        holder_name_norm="tran thu huong",
        raw_ocr_text="TRẦN THU HƯỜNG",
        ocr_confidence=0.62,
    )

    with (
        patch("app.services.ocr_service.card_ocr_repo.get_by_object_id", return_value=None),
        patch(
            "app.services.ocr_service.card_ocr_repo.upsert_ocr_result", return_value=MagicMock()
        ) as mock_upsert,
        patch("app.services.ocr_service.storage_client.get_file_bytes", return_value=_jpeg()),
        patch(
            "app.services.ocr_service.card_ocr_engine.extract_card",
            return_value=blurry_but_useful,
        ),
    ):
        summary = service.process_objects_safely(db, [obj], post=post, category_name="documents")

    mock_upsert.assert_called_once()
    assert summary["processed"] == 1
