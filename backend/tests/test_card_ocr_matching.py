from app.ai.matching.scorer import (
    IDENTITY_CONFLICT_PENALTY,
    apply_card_ocr_adjustment,
    compute_card_ocr_score,
)
from app.ai.ocr.card_parser import (
    OCRLine,
    extract_card_info_from_post_text,
    hash_card_number,
    parse_card_ocr_lines,
)


def test_passport_header_is_not_mistaken_for_holder_name():
    info = parse_card_ocr_lines([OCRLine("HỘ CHIẾU", 0.90), OCRLine("PASSPORT", 0.91)])
    assert info.holder_name is None


def test_compute_card_ocr_score_exact_hash_match_boosts_to_top():
    card_lost = {
        "card_type": "cccd",
        "holder_name_norm": "nguyen van an",
        "card_number_last4": "2345",
        "card_number_hash": hash_card_number("079203012345", "cccd"),
        "ocr_confidence": 0.91,
    }
    card_found = {
        "card_type": "cccd",
        "holder_name_norm": "nguyen van an",
        "card_number_last4": "2345",
        "card_number_hash": hash_card_number("079203012345", "cccd"),
        "ocr_confidence": 0.88,
    }

    res = compute_card_ocr_score(card_lost, card_found)
    assert res["identity_status"] == "exact_match"
    assert res["ocr_score"] == 1.0
    assert res["identity_conflict"] is False

    # Kể cả khi ảnh chụp mờ làm CLIP image_score chỉ đạt 0.62, exact_match vẫn đẩy lên >= 0.95
    adjusted = apply_card_ocr_adjustment(base_score=0.62, ocr_eval=res)
    assert adjusted >= 0.95


def test_compute_card_ocr_score_asymmetric_lost_text_to_found_image_match():
    # Bài Lost chỉ ghi văn bản (không chụp ảnh thẻ), bài Found đọc OCR từ ảnh thẻ sinh viên
    lost_info = extract_card_info_from_post_text(
        title="Rơi thẻ sinh viên ĐH Ngoại Thương tên Phạm Hà Linh",
        description="Em làm rơi thẻ SV MSSV 2412920025 ở gần cổng trường.",
    )
    found_info = parse_card_ocr_lines(
        [
            OCRLine("TRƯỜNG ĐẠI HỌC NGOẠI THƯƠNG", 0.90),
            OCRLine("THẺ SINH VIÊN", 0.89),
            OCRLine("Họ và tên , PHẠM HÀ LINH", 0.91),
            OCRLine("2412920025", 0.94),
        ]
    )

    res = compute_card_ocr_score(lost_info, found_info)
    assert res["identity_status"] == "exact_match"
    assert res["ocr_score"] == 1.0
    assert apply_card_ocr_adjustment(base_score=0.50, ocr_eval=res) >= 0.95


def test_compute_card_ocr_score_same_holder_name_boosts_even_without_card_number():
    # Giống thực tế 2 ảnh CCCD cùng chủ thẻ "TRẦN VĂN MINH" nhưng số CCCD bị che/mờ
    lost_card = {
        "card_type": "cccd",
        "holder_name_norm": "tran van minh",
        "card_number_last4": None,
        "card_number_hash": None,
        "birth_or_expiry": "15/05/1995",
        "ocr_confidence": 0.85,
    }
    found_card = {
        "card_type": "cccd",
        "holder_name_norm": "tran van minh",
        "card_number_last4": None,
        "card_number_hash": None,
        "birth_or_expiry": "15/05/1995",
        "ocr_confidence": 0.88,
    }

    res = compute_card_ocr_score(lost_card, found_card)
    assert res["identity_status"] == "name_match"
    assert res["ocr_score"] >= 0.90
    assert apply_card_ocr_adjustment(base_score=0.72, ocr_eval=res) > 0.84


def test_compute_card_ocr_score_penalizes_explicit_identity_conflict():
    # Hai CCCD của 2 người hoàn toàn khác nhau dù ảnh CLIP giống nhau (base_score = 0.86)
    card_a = {
        "card_type": "cccd",
        "holder_name_norm": "tran van minh",
        "card_number_last4": "1111",
        "card_number_hash": "hash_a",
        "ocr_confidence": 0.88,
    }
    card_b = {
        "card_type": "cccd",
        "holder_name_norm": "nguyen minh duc",
        "card_number_last4": "2222",
        "card_number_hash": "hash_b",
        "ocr_confidence": 0.90,
    }

    res = compute_card_ocr_score(card_a, card_b)
    assert res["identity_status"] == "identity_conflict"
    assert res["identity_conflict"] is True
    assert res["ocr_score"] == 0.0

    adjusted = apply_card_ocr_adjustment(base_score=0.86, ocr_eval=res)
    assert abs(adjusted - (0.86 * IDENTITY_CONFLICT_PENALTY)) < 1e-6
    assert adjusted < 0.40


def test_compute_card_ocr_score_neutral_when_missing_ocr_keeps_base_score_untouched():
    res = compute_card_ocr_score(None, {"holder_name_norm": "tran van minh", "ocr_confidence": 0.9})
    assert res["identity_status"] == "neutral"
    assert res["ocr_score"] is None
    assert apply_card_ocr_adjustment(base_score=0.77, ocr_eval=res) == 0.77
