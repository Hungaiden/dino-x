import uuid
from types import SimpleNamespace

from app.ai.ocr.card_parser import (
    OCRLine,
    mask_card_number,
    parse_card_ocr_lines,
    sanitize_raw_ocr_text,
)
from app.ai.privacy.card_redactor import classify_sensitive_ocr_boxes, ocr_lines_from_metadata
from app.schemas.ocr import CardOCRRecordResponse
from app.schemas.post import PostDetectedObjectSummary


def _poly(x1: float, y1: float, x2: float, y2: float) -> list[list[float]]:
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def test_sanitize_raw_ocr_text_redacts_mrz_cvv_pan_13_to_19_spaced_cccd_and_bank_expiry():
    # 1. MRZ mặt sau CCCD & Hộ chiếu -> thay toàn bộ dòng bằng [MRZ REDACTED]
    cccd_back = (
        "CĂN CƯỚC CÔNG DÂN\n"
        "IDVNM0792010012349<<<<<<<<<<<<\n"
        "9805152M3305158VNM<<<<<<<<<<<6\n"
        "NGUYEN<<VAN<AN<<<<<<<<<<<<<<<<\n"
        "Ngày sinh: 15/05/1998"
    )
    out_mrz = sanitize_raw_ocr_text(cccd_back, "cccd")
    assert "079201001234" not in out_mrz
    assert "IDVNM" not in out_mrz
    assert "[MRZ REDACTED]" in out_mrz
    assert "15/05/1998" in out_mrz  # Ngày sinh vẫn giữ nguyên

    # 2. Số CCCD / CMND có khoảng trắng, dấu chấm, gạch nối
    spaced_cccd = "Số: 079 201 001 234\nBản khác: 079.201.001.234\nCMND cũ: 025 123 789"
    out_cccd = sanitize_raw_ocr_text(spaced_cccd, "cccd")
    assert "079 201 001 234" not in out_cccd
    assert "079.201.001.234" not in out_cccd
    assert "025 123 789" not in out_cccd
    assert "0792****1234" in out_cccd
    assert "025***789" in out_cccd

    # 3. PAN ngân hàng 15 số (Amex), 16 số (Visa/MC), 19 số (BIDV/NAPAS) -> chỉ giữ 4 số cuối
    bank_raw = (
        "BIDV\n"
        "9704 1873 2401 9109 138\n"
        "3782 822463 10005\n"
        "4111-2222-3333-4444\n"
        "VALID THRU 08/28\n"
        "EXP 12/2029\n"
        "CVV: 842\n"
        "CID 4567\n"
        "739\n"
        "NGUYEN VAN AN"
    )
    out_bank = sanitize_raw_ocr_text(bank_raw, "bank_card")
    # Không còn bất kỳ chuỗi số thẻ gốc hay prefix BIN 4 số đầu nào
    for leaked in (
        "9704 1873",
        "1873",
        "2401",
        "3782",
        "822463",
        "4111",
        "2222",
        "3333",
        "08/28",
        "12/2029",
        "842",
        "4567",
        "739",
    ):
        assert leaked not in out_bank, (
            f"PII leaked in sanitized bank text: {leaked!r} -> {out_bank}"
        )
    assert "**** **** **** 9138" in out_bank
    assert "**** **** **** 0005" in out_bank
    assert "**** **** **** 4444" in out_bank
    assert "**/**" in out_bank
    assert "CVV: ***" in out_bank
    assert "CID ***" in out_bank
    assert "NGUYEN VAN AN" in out_bank

    # 4. Guardrail: MSSV trên thẻ sinh viên vẫn giữ nguyên (nhưng số thẻ ngân hàng 19 số & Hiệu lực MM/YY trên thẻ liên kết vẫn bị che!)
    student_raw = (
        "THẺ SINH VIÊN\n"
        "9704 1873 2401 9109 138\n"
        "Hiệu lực: 10/24 - 10/30\n"
        "MSSV: 2110456\n"
        "Ngày sinh: 07/02/2006"
    )
    out_sv = sanitize_raw_ocr_text(student_raw, "student_card")
    assert "2110456" in out_sv
    assert "07/02/2006" in out_sv
    assert "9704 1873" not in out_sv
    assert "**** **** **** 9138" in out_sv
    assert "10/24" not in out_sv and "10/30" not in out_sv
    assert mask_card_number("2110456", "student_card") == "2110456"


def test_parse_card_ocr_lines_hides_bank_expiry_and_sanitizes_metadata_lines():
    lines = [
        OCRLine("BIDV", 0.97, _poly(40, 20, 220, 60)),
        OCRLine("9704 1873 2401 9109 138", 0.96, _poly(60, 140, 620, 185)),
        OCRLine("VALID THRU 08/28", 0.94, _poly(200, 210, 420, 245)),
        OCRLine("CVV: 739", 0.92, _poly(450, 210, 560, 245)),
        OCRLine("NGUYEN MINH HIEU", 0.95, _poly(60, 270, 380, 305)),
    ]
    info = parse_card_ocr_lines(lines, post_title="Nhặt được thẻ ngân hàng BIDV")

    assert info.card_type == "bank_card"
    assert info.birth_or_expiry is None
    assert "expiry_date" not in info.extracted_metadata
    assert "08/28" not in info.auto_description
    assert "08/28" not in info.raw_ocr_text
    assert "739" not in info.raw_ocr_text
    assert "1873" not in info.raw_ocr_text
    assert "**** **** **** 9138" in info.raw_ocr_text

    meta_texts = [ln["text"] for ln in info.extracted_metadata["lines"]]
    joined_meta = "\n".join(meta_texts)
    assert "08/28" not in joined_meta
    assert "739" not in joined_meta
    assert "1873" not in joined_meta
    assert "**** **** **** 9138" in joined_meta


def test_public_response_schemas_defensively_sanitize_legacy_db_ocr_records():
    # Giả lập bản ghi cũ trong DB trước khi fix Lỗi #2 còn chứa plaintext PII
    legacy_ocr_row = SimpleNamespace(
        id=uuid.uuid4(),
        object_id=uuid.uuid4(),
        post_id=uuid.uuid4(),
        card_type="bank_card",
        holder_name="NGUYEN MINH HIEU",
        holder_name_norm="nguyen minh hieu",
        card_number_masked="9704 **** **** 9138",
        card_number_last4="9138",
        issuer_org="BIDV",
        issuer_org_norm="bidv",
        birth_or_expiry="08/28",
        raw_ocr_text="BIDV\n9704 1873 2401 9109 138\nVALID THRU 08/28\nCVV: 842",
        ocr_confidence=0.92,
        extracted_metadata={
            "lines_count": 3,
            "expiry_date": "08/28",
            "lines": [
                {
                    "text": "9704 1873 2401 9109 138",
                    "confidence": 0.96,
                    "bbox": _poly(0, 0, 100, 20),
                },
                {"text": "VALID THRU 08/28", "confidence": 0.94, "bbox": _poly(0, 30, 100, 50)},
                {"text": "CVV: 842", "confidence": 0.91, "bbox": _poly(0, 60, 100, 80)},
            ],
        },
        created_at=None,
    )

    resp = CardOCRRecordResponse.model_validate(legacy_ocr_row)
    assert resp.birth_or_expiry is None
    assert "expiry_date" not in (resp.extracted_metadata or {})
    assert "1873" not in (resp.raw_ocr_text or "")
    assert "08/28" not in (resp.raw_ocr_text or "")
    assert "842" not in (resp.raw_ocr_text or "")
    assert "**** **** **** 9138" in (resp.raw_ocr_text or "")
    meta_joined = "\n".join(ln["text"] for ln in resp.extracted_metadata["lines"])
    assert "1873" not in meta_joined
    assert "08/28" not in meta_joined
    assert "842" not in meta_joined

    # Giả lập detected_objects.auto_description cũ còn dính hạn thẻ ngân hàng & PAN 19 số
    obj_summary = PostDetectedObjectSummary(
        id=str(uuid.uuid4()),
        label="bank card",
        auto_description="[Thẻ ngân hàng] | Đơn vị: BIDV | Số: 9704 1873 2401 9109 138 | Hạn thẻ: 08/28",
    )
    assert "08/28" not in (obj_summary.auto_description or "")
    assert "Hạn thẻ" not in (obj_summary.auto_description or "")
    assert "1873" not in (obj_summary.auto_description or "")


def test_card_redactor_metadata_roundtrip_still_blurs_sanitized_mrz_pan_cvv_expiry():
    # 1. CCCD có dòng MRZ -> sau sanitize thành [MRZ REDACTED] -> backfill blur vẫn bắt được hộp MRZ
    cccd_lines = [
        OCRLine("ID number: 079 201 001 234", 0.95, _poly(100, 80, 520, 115)),
        OCRLine("IDVNM0792010012349<<<<<<<<<<<<", 0.91, _poly(60, 320, 620, 350)),
    ]
    parsed_cccd = parse_card_ocr_lines(cccd_lines, post_title="CCCD")
    restored_cccd = ocr_lines_from_metadata(parsed_cccd.extracted_metadata)
    cccd_boxes = classify_sensitive_ocr_boxes(restored_cccd, parsed_cccd)
    assert len(cccd_boxes) == 2

    # 2. Thẻ ngân hàng có PAN + VALID THRU + CVV -> sau sanitize vẫn bắt đủ 3 hộp khi backfill blur
    bank_lines = [
        OCRLine("Vietcombank", 0.96, _poly(40, 20, 260, 60)),
        OCRLine("9704 1873 2401 9109 138", 0.95, _poly(60, 140, 620, 185)),
        OCRLine("VALID THRU 08/28", 0.94, _poly(200, 210, 420, 245)),
        OCRLine("CVV: 739", 0.92, _poly(450, 210, 560, 245)),
    ]
    parsed_bank = parse_card_ocr_lines(bank_lines, post_title="Thẻ ngân hàng")
    restored_bank = ocr_lines_from_metadata(parsed_bank.extracted_metadata)
    bank_boxes = classify_sensitive_ocr_boxes(restored_bank, parsed_bank)
    assert len(bank_boxes) == 3
