import uuid
from types import SimpleNamespace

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
from app.services.matching_service import matching_service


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
        category_name="documents",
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


def test_resolve_post_card_ocr_merges_blurry_image_ocr_with_post_text_exact_match():
    post_id = uuid.uuid4()
    blurry_rec = SimpleNamespace(
        card_type="student_card",
        holder_name=None,
        holder_name_norm=None,
        card_number_masked=None,
        card_number_last4=None,
        card_number_hash=None,
        issuer_org="Học viện Công nghệ Bưu chính Viễn thông",
        issuer_org_norm="hoc vien cong nghe buu chinh vien thong",
        birth_or_expiry=None,
        raw_ocr_text="HOC VIEN\nTHE SINH VIEN",
        ocr_confidence=0.65,
    )
    lost_post = SimpleNamespace(
        id=post_id,
        title="Mất thẻ sinh viên PTIT mang tên Phạm Tiến Nghĩa",
        description="Em làm rơi thẻ SV MSSV B22DCKH083 gần cổng trường.",
        category=SimpleNamespace(name="documents", name_vi="Giấy tờ / Thẻ"),
    )

    resolved = matching_service._resolve_post_card_ocr(lost_post, {post_id: [blurry_rec]})
    assert resolved is not None
    assert resolved.holder_name_norm == "pham tien nghia"
    assert resolved.card_number_last4 == "H083"
    assert resolved.card_number_hash == hash_card_number("B22DCKH083", "student_card")
    assert resolved.ocr_confidence == 1.0
    # Không mutate bản ghi ORM gốc
    assert blurry_rec.holder_name_norm is None
    assert blurry_rec.card_number_hash is None

    found_clear = {
        "card_type": "student_card",
        "holder_name_norm": "pham tien nghia",
        "card_number_last4": "H083",
        "card_number_hash": hash_card_number("B22DCKH083", "student_card"),
        "ocr_confidence": 0.9307,
    }
    eval_res = compute_card_ocr_score(resolved, found_clear)
    assert eval_res["identity_status"] == "exact_match"
    assert apply_card_ocr_adjustment(base_score=0.78, ocr_eval=eval_res) >= 0.95


def test_resolve_post_card_ocr_merged_text_triggers_identity_conflict_against_different_owner():
    post_id = uuid.uuid4()
    blurry_rec = SimpleNamespace(
        card_type="student_card",
        holder_name=None,
        holder_name_norm=None,
        card_number_masked=None,
        card_number_last4=None,
        card_number_hash=None,
        issuer_org="Học viện Công nghệ Bưu chính Viễn thông",
        issuer_org_norm="hoc vien cong nghe buu chinh vien thong",
        birth_or_expiry=None,
        ocr_confidence=0.62,
    )
    lost_post = SimpleNamespace(
        id=post_id,
        title="Mất thẻ sinh viên tên Nguyễn Văn An",
        description="MSSV B21DCCN999, rơi tối qua",
        category=SimpleNamespace(name="documents", name_vi="Giấy tờ / Thẻ"),
    )

    resolved = matching_service._resolve_post_card_ocr(lost_post, {post_id: [blurry_rec]})
    found_other = {
        "card_type": "student_card",
        "holder_name_norm": "pham tien nghia",
        "card_number_last4": "H083",
        "card_number_hash": hash_card_number("B22DCKH083", "student_card"),
        "ocr_confidence": 0.93,
    }

    eval_res = compute_card_ocr_score(resolved, found_other)
    assert eval_res["identity_status"] == "identity_conflict"
    assert eval_res["identity_conflict"] is True
    assert apply_card_ocr_adjustment(base_score=0.86, ocr_eval=eval_res) < 0.40


def test_resolve_post_card_ocr_prioritizes_image_fields_and_refines_other_card_type():
    post_id = uuid.uuid4()
    img_hash = hash_card_number("079203012345", "cccd")
    img_rec = SimpleNamespace(
        card_type="other_card",
        holder_name="TRAN VAN MINH",
        holder_name_norm="tran van minh",
        card_number_masked="0792****2345",
        card_number_last4="2345",
        card_number_hash=img_hash,
        issuer_org=None,
        issuer_org_norm=None,
        birth_or_expiry=None,
        ocr_confidence=0.88,
    )
    post = SimpleNamespace(
        id=post_id,
        title="Mất CCCD mang tên Nguyen Van Gia, đuôi 9999",
        description="Ngày sinh 15/05/1995",
        category=SimpleNamespace(name="documents", name_vi="Giấy tờ / Thẻ"),
    )

    resolved = matching_service._resolve_post_card_ocr(post, {post_id: [img_rec]})
    assert resolved is not None
    # Loại thẻ được tinh chỉnh từ other_card -> cccd
    assert resolved.card_type == "cccd"
    # Dữ liệu định danh từ ảnh rõ vẫn được ưu tiên giữ nguyên
    assert resolved.holder_name_norm == "tran van minh"
    assert resolved.card_number_hash == img_hash
    assert resolved.card_number_last4 == "2345"
    # Trường bổ sung còn thiếu (ngày sinh) được điền thêm
    assert resolved.birth_or_expiry == "15/05/1995"
    # Bản ghi gốc không bị sửa đổi
    assert img_rec.card_type == "other_card"


def test_resolve_post_card_ocr_does_not_merge_incompatible_specific_card_types():
    post_id = uuid.uuid4()
    img_rec = SimpleNamespace(
        card_type="cccd",
        holder_name=None,
        holder_name_norm=None,
        card_number_masked=None,
        card_number_last4=None,
        card_number_hash=None,
        issuer_org=None,
        issuer_org_norm=None,
        birth_or_expiry=None,
        ocr_confidence=0.60,
    )
    post = SimpleNamespace(
        id=post_id,
        title="Mất thẻ sinh viên mang tên Phạm Tiến Nghĩa",
        description="MSSV B22DCKH083",
        category=SimpleNamespace(name="documents", name_vi="Giấy tờ / Thẻ"),
    )

    resolved = matching_service._resolve_post_card_ocr(post, {post_id: [img_rec]})
    assert resolved is img_rec


def test_resolve_post_card_ocr_skips_text_extraction_for_non_card_category():
    post_id = uuid.uuid4()
    wallet_cat_id = uuid.uuid4()
    wallet_post = SimpleNamespace(
        id=post_id,
        category_id=wallet_cat_id,
        title="Rơi ví da có thẻ sinh viên tên Nguyễn Văn An",
        description="Trong ví có thẻ SV MSSV B21DCCN999.",
    )
    categories_map = {
        wallet_cat_id: SimpleNamespace(id=wallet_cat_id, name="wallet", name_vi="Ví / Bóp")
    }
    assert (
        matching_service._resolve_post_card_ocr(wallet_post, {}, categories_map=categories_map)
        is None
    )
