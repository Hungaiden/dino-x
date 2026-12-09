import io
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import Image

from app.ai.ocr.card_parser import OCRLine, parse_card_ocr_lines
from app.ai.privacy.card_redactor import (
    _extract_non_sensitive_text_boxes,
    classify_sensitive_ocr_boxes,
    detect_qr_and_barcode_boxes,
    ocr_lines_from_metadata,
    redact_card_on_full_image,
    resolve_public_crop_url,
    resolve_public_image_url,
)


def _poly(x1: float, y1: float, x2: float, y2: float) -> list[list[float]]:
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def test_classify_sensitive_ocr_boxes_blurs_only_numbers_cvv_expiry_and_mrz():
    # 1. CCCD: chỉ làm mờ số CCCD và MRZ; giữ nguyên Tiêu đề, Họ tên, Ngày sinh, Quê quán
    cccd_lines = [
        OCRLine("CĂN CƯỚC CÔNG DÂN", 0.95, _poly(100, 30, 500, 65)),
        OCRLine("ID number: 031198009876", 0.94, _poly(100, 80, 520, 115)),
        OCRLine("LÊ VĂN LONG", 0.93, _poly(100, 140, 400, 175)),
        OCRLine("Ngày, tháng, năm sinh: 15/05/1998", 0.92, _poly(100, 190, 520, 220)),
        OCRLine("Quê quán: Xã Hưng Đạo, Huyện Kim Động", 0.90, _poly(100, 240, 580, 270)),
        OCRLine("IDVNM1980098761031198009876<<<8", 0.91, _poly(60, 320, 620, 350)),
    ]
    cccd_parsed = parse_card_ocr_lines(cccd_lines)
    cccd_boxes = classify_sensitive_ocr_boxes(cccd_lines, cccd_parsed)
    # Đúng 2 vùng bị làm mờ: phần số '031198009876' và dòng MRZ '<<<'
    assert len(cccd_boxes) == 2
    # Kiểm chứng dòng 'ID number: 031198009876' có nhãn ở đầu -> x_min được dịch sang phải giữ lại nhãn, x_max che hết số
    num_box = cccd_boxes[0]
    assert num_box[0] > 100
    assert num_box[2] >= 520

    # 2. Thẻ sinh viên: chỉ làm mờ MSSV (cả dạng số & chữ-số PTIT); giữ nguyên Tên trường, Họ tên, Ngày sinh, Lớp
    sv_lines = [
        OCRLine("TRƯỜNG ĐẠI HỌC SƯ PHẠM TP.HCM", 0.93, _poly(80, 40, 560, 75)),
        OCRLine("HỌ TÊN - NGUYỄN THỊ NHẬT TUYẾN", 0.90, _poly(80, 100, 540, 135)),
        OCRLine("Ngày sinh: 18.3.1989", 0.92, _poly(80, 150, 380, 180)),
        OCRLine("Lớp: D23CQAT01-B", 0.90, _poly(80, 195, 360, 225)),
        OCRLine("B23DCAT201", 0.96, _poly(420, 250, 600, 285)),
    ]
    sv_parsed = parse_card_ocr_lines(sv_lines)
    sv_boxes = classify_sensitive_ocr_boxes(sv_lines, sv_parsed)
    assert len(sv_boxes) == 1
    assert sv_boxes[0][1] <= 250 and sv_boxes[0][3] >= 285

    # 3. Thẻ ngân hàng: làm mờ 16 số PAN, hạn thẻ MM/YY và CVV; giữ nguyên tên Ngân hàng & Họ tên chủ thẻ
    bank_lines = [
        OCRLine("Vietcombank", 0.97, _poly(50, 30, 300, 70)),
        OCRLine("9704 3668 1234 5678", 0.96, _poly(60, 150, 560, 195)),
        OCRLine("VALID THRU 08/28", 0.94, _poly(240, 215, 430, 245)),
        OCRLine("CVV 739", 0.91, _poly(460, 215, 560, 245)),
        OCRLine("NGUYEN VAN AN", 0.95, _poly(60, 270, 360, 305)),
    ]
    bank_parsed = parse_card_ocr_lines(bank_lines)
    bank_boxes = classify_sensitive_ocr_boxes(bank_lines, bank_parsed)
    assert len(bank_boxes) == 3


def test_detect_qr_and_1d_barcode_boxes_on_synthetic_card():
    card_bgr = np.full((420, 680, 3), 245, dtype=np.uint8)

    # Vẽ dải mã vạch 1D (Barcode) đặc trưng ở nửa dưới thẻ sinh viên (x: 220..560, y: 310..375)
    rng = np.random.default_rng(42)
    x = 220
    while x < 560:
        bar_w = int(rng.integers(2, 6))
        gap_w = int(rng.integers(2, 6))
        cv2.rectangle(card_bgr, (x, 310), (min(560, x + bar_w), 375), (15, 15, 15), -1)
        x += bar_w + gap_w

    boxes = detect_qr_and_barcode_boxes(card_bgr, card_type="student_card")
    assert len(boxes) >= 1
    # Có ít nhất 1 box bao phủ dải barcode
    assert any(
        bx1 <= 245 and bx2 >= 535 and by1 <= 325 and by2 >= 360 for bx1, by1, bx2, by2 in boxes
    )


def test_redact_card_on_full_image_inverse_maps_rotated_card_accurately():
    # Tạo ảnh gốc 700x700 màu xám đồng nhất ở nền, bên trong có 1 thẻ dựng dọc (portrait: w=260, h=420)
    full_rgb = np.full((700, 700, 3), 200, dtype=np.uint8)
    # Bbox thẻ dựng dọc trong ảnh gốc: [xmin=180, ymin=100, xmax=440, ymax=520] (w=260, h=420 -> h > 1.25*w!)
    card_bbox = [180.0, 100.0, 440.0, 520.0]

    # Vẽ họa tiết caro tần số cao lên toàn bộ thẻ để kiểm tra vùng nào bị làm mờ vs giữ nguyên
    checker = ((np.indices((420, 260)).sum(axis=0) // 4) % 2 * 255).astype(np.uint8)
    full_rgb[100:520, 180:440, 0] = checker
    full_rgb[100:520, 180:440, 1] = checker
    full_rgb[100:520, 180:440, 2] = checker

    buf = io.BytesIO()
    Image.fromarray(full_rgb).save(buf, format="JPEG", quality=98)
    orig_bytes = buf.getvalue()

    # Giả lập kết quả OCR trên hệ tọa độ thẻ ĐÃ XOAY NGANG 90 CW + UPSCALE lên rộng 900px:
    # Dòng số CCCD nằm ở trung tâm trên (x: 250..780, y: 140..200)
    # Dòng Họ tên nằm ở dưới (x: 250..650, y: 320..380) -> KHÔNG ĐƯỢC LÀM MỜ
    fake_lines = [
        OCRLine("031198009876", 0.96, _poly(250, 140, 780, 200)),
        OCRLine("LÊ VĂN LONG", 0.95, _poly(250, 320, 650, 380)),
    ]
    fake_parsed = parse_card_ocr_lines(fake_lines, post_title="Tìm thấy CCCD")

    blurred_bytes, redacted_count = redact_card_on_full_image(
        orig_bytes,
        card_items=[
            {
                "bbox": card_bbox,
                "ocr_lines": fake_lines,
                "parsed_card": fake_parsed,
            }
        ],
    )
    assert blurred_bytes is not None
    assert redacted_count >= 1

    out_rgb = np.array(Image.open(io.BytesIO(blurred_bytes)).convert("RGB"))
    # Vùng nền bên ngoài thẻ giữ nguyên tuyệt đối (sai số nén JPEG < 3)
    bg_diff = np.abs(out_rgb[10:80, 10:80].astype(float) - 200.0).mean()
    assert bg_diff < 3.0

    # Trong thẻ dựng dọc (sau khi biến đổi ngược 90 CCW từ ảnh ngang 900x557):
    # - Dòng số CCCD (work_x: 250..780, work_y: 140..200) ánh xạ ngược về dải dọc x_rel ~ [65..95], y_rel ~ [60..300] -> PHẢI MỜ MỊN (std < 25)
    # - Dòng Họ tên 'LÊ VĂN LONG' (work_x: 250..650, work_y: 320..380) ánh xạ ngược về x_rel ~ [148..178], y_rel ~ [115..300] -> GIỮ NGUYÊN NÉT CARO (std > 100)
    card_patch = out_rgb[100:520, 180:440, 0].astype(float)
    redacted_number_strip = card_patch[80:280, 70:90]
    preserved_name_strip = card_patch[120:280, 152:174]
    assert redacted_number_strip.std() < 25.0
    assert preserved_name_strip.std() > 100.0


def test_redact_card_on_full_image_respects_rotation_deg_0_for_upright_portrait_card():
    # Thẻ dọc tự nhiên (w=260, h=420) với OCR chạy ở rotation_deg=0 (KHÔNG xoay 90° CW):
    # Khi upscale (scale = min(2.5, 900/260) = 2.5 -> 650x1050), dòng MSSV ở phần đáy (y: 800..880)
    # phải được che đúng ở phần đáy thẻ trên ảnh gốc, còn phần tên ở trên (y: 250..330) giữ nguyên!
    full_rgb = np.full((700, 700, 3), 200, dtype=np.uint8)
    card_bbox = [180.0, 100.0, 440.0, 520.0]

    checker = ((np.indices((420, 260)).sum(axis=0) // 4) % 2 * 255).astype(np.uint8)
    full_rgb[100:520, 180:440, 0] = checker
    full_rgb[100:520, 180:440, 1] = checker
    full_rgb[100:520, 180:440, 2] = checker

    buf = io.BytesIO()
    Image.fromarray(full_rgb).save(buf, format="JPEG", quality=98)
    orig_bytes = buf.getvalue()

    fake_lines = [
        OCRLine("TRƯỜNG ĐẠI HỌC VĂN LANG", 0.94, _poly(40, 60, 600, 120)),
        OCRLine("NGUYỄN TRỊNH QUỲNH NHI", 0.94, _poly(40, 250, 600, 330)),
        OCRLine("MSSV: 187DH10695", 0.96, _poly(60, 800, 580, 880)),
    ]
    fake_parsed = parse_card_ocr_lines(fake_lines, post_title="Nhặt được thẻ sinh viên")

    blurred_bytes, redacted_count = redact_card_on_full_image(
        orig_bytes,
        card_items=[
            {
                "bbox": card_bbox,
                "ocr_lines": fake_lines,
                "parsed_card": fake_parsed,
                "rotation_deg": 0,
            }
        ],
    )
    assert blurred_bytes is not None
    assert redacted_count >= 1

    out_rgb = np.array(Image.open(io.BytesIO(blurred_bytes)).convert("RGB"))
    card_patch = out_rgb[100:520, 180:440, 0].astype(float)
    # y=800..880 trong hệ 650x1050 (scale 2.5) -> y_rel = 320..352 trên thẻ gốc (phần giá trị MSSV bên phải)
    redacted_bottom_strip = card_patch[325:348, 100:220]
    # y=250..330 -> y_rel = 100..132 trên thẻ gốc (phần tên ở trên) -> giữ nguyên nét caro
    preserved_top_strip = card_patch[105:128, 40:210]
    assert redacted_bottom_strip.std() < 25.0
    assert preserved_top_strip.std() > 100.0


def test_resolve_public_image_url_prefers_blurred_url():
    img_with_blur = SimpleNamespace(
        original_url="https://cdn.example.com/raw_cccd.jpg",
        blurred_url="https://cdn.example.com/blurred_cccd.jpg",
    )
    img_plain = SimpleNamespace(
        original_url="https://cdn.example.com/backpack.jpg",
        blurred_url=None,
    )
    assert resolve_public_image_url(img_with_blur) == "https://cdn.example.com/blurred_cccd.jpg"
    assert resolve_public_image_url(img_plain) == "https://cdn.example.com/backpack.jpg"
    assert (
        resolve_public_image_url(img_with_blur, include_raw=True)
        == "https://cdn.example.com/raw_cccd.jpg"
    )

    obj = SimpleNamespace(crop_image_url="https://cdn.example.com/raw_crop_cccd.jpg")
    assert resolve_public_crop_url(obj, img_with_blur) == "https://cdn.example.com/blurred_cccd.jpg"
    assert resolve_public_crop_url(obj, img_plain) == "https://cdn.example.com/raw_crop_cccd.jpg"


def test_metadata_roundtrip_and_cccd_qr_fallback_detection():
    # Kiểm chứng khôi phục OCRLine từ extracted_metadata (đã bị che dấu '*' trong DB) vẫn bắt trúng hộp cần làm mờ
    raw_lines = [
        OCRLine("ID number: 031198009876", 0.95, _poly(120, 90, 540, 125)),
        OCRLine("LÊ VĂN LONG", 0.94, _poly(120, 150, 410, 185)),
    ]
    parsed = parse_card_ocr_lines(raw_lines, post_title="CCCD gắn chip")
    restored_lines = ocr_lines_from_metadata(parsed.extracted_metadata)
    assert len(restored_lines) == 2
    assert "0311****9876" in restored_lines[0].text

    boxes = classify_sensitive_ocr_boxes(restored_lines, parsed)
    assert len(boxes) == 1
    assert boxes[0][0] > 120 and boxes[0][2] >= 540

    # Kiểm chứng phát hiện mã QR ở góc trên bên phải của CCCD gắn chip
    cccd_bgr = np.full((560, 900, 3), 240, dtype=np.uint8)
    rng = np.random.default_rng(7)
    # Vẽ ma trận vuông các module đen-trắng mật độ cao ở góc trên phải (x: 710..850, y: 45..185)
    qr_modules = (rng.integers(0, 2, size=(20, 20)) * 255).astype(np.uint8)
    qr_patch = cv2.resize(qr_modules, (140, 140), interpolation=cv2.INTER_NEAREST)
    cccd_bgr[45:185, 710:850, 0] = qr_patch
    cccd_bgr[45:185, 710:850, 1] = qr_patch
    cccd_bgr[45:185, 710:850, 2] = qr_patch

    qr_boxes = detect_qr_and_barcode_boxes(cccd_bgr, card_type="cccd")
    assert len(qr_boxes) >= 1
    assert any(
        bx1 <= 720 and bx2 >= 840 and by1 <= 55 and by2 >= 175 for bx1, by1, bx2, by2 in qr_boxes
    )


def test_plastic_sleeve_student_card_blurs_barcode_and_mssv_under_label_not_blurry_khoa():
    # Tái hiện chính xác lỗi thực tế trên bài đăng thẻ SV PTIT bọc trong vỏ nhựa cứng (Post 93037db6):
    # 1) Dòng 'Khóa: 2018 - 2023' bị lóa nhựa nên VietOCR đọc nhầm thành 'KSÔN 10132022' (conf=0.574 < 0.65) -> KHÔNG ĐƯỢC LÀM MỜ
    # 2) Nhãn 'Mã SV' đọc thành 'MA BY' ở dòng trên (y: 396..419), ngay dưới nó là 'BIBDCKTIEN' ('B18DCKT128' bị nhòe số thành chữ) -> PHẢI LÀM MỜ
    # 3) Dải mã vạch 1D (y: 422..444) nằm sát mép khung dọc của vỏ nhựa cứng (x=572 chạy dọc từ y=120..480) -> PHẢI TÁCH KHỎI VIỀN NHỰA VÀ LÀM MỜ
    sleeve_ocr_lines = [
        OCRLine("HỌC VIỆN", 0.84, _poly(324, 156, 455, 183)),
        OCRLine("THỂ SINH VIÊN", 0.88, _poly(282, 216, 498, 254)),
        OCRLine("Ngành: Kh toàn", 0.63, _poly(217, 368, 360, 392)),
        OCRLine("KSÔN 10132022", 0.5743, _poly(412, 371, 573, 395)),
        OCRLine("MA BY", 0.6634, _poly(104, 396, 161, 419)),
        OCRLine("BIBDCKTIEN", 0.5549, _poly(67, 419, 196, 445)),
    ]
    parsed = parse_card_ocr_lines(sleeve_ocr_lines, post_title="nhặt được thẻ sinh viên")
    ocr_boxes = classify_sensitive_ocr_boxes(sleeve_ocr_lines, parsed)

    # Chỉ duy nhất ô 'BIBDCKTIEN' (ngay dưới nhãn 'MA BY') được làm mờ; ô 'KSÔN 10132022' không bị làm mờ nhầm
    assert len(ocr_boxes) == 1
    mx1, my1, mx2, my2 = ocr_boxes[0]
    assert mx1 <= 70 and mx2 >= 195 and my1 <= 420 and my2 >= 444

    # Dựng thẻ bọc vỏ nhựa cứng có viền nghiêng hình thang chạy sát đầu phải của dải Barcode 1D
    card_bgr = np.full((528, 695, 3), 235, dtype=np.uint8)
    cv2.line(card_bgr, (38, 120), (14, 485), (40, 40, 40), 10)
    cv2.line(card_bgr, (548, 120), (576, 485), (40, 40, 40), 10)
    cv2.rectangle(card_bgr, (14, 480), (576, 488), (40, 40, 40), -1)

    # Dải mã vạch 1D nằm sát mép phải khung vỏ nhựa (x: 208..562, y: 422..444) -> cách viền x=568 chỉ 6px (< close_w!)
    rng = np.random.default_rng(19)
    x = 208
    while x < 562:
        bw = int(rng.integers(2, 6))
        gw = int(rng.integers(2, 5))
        cv2.rectangle(card_bgr, (x, 422), (min(562, x + bw), 444), (30, 30, 30), -1)
        x += bw + gw

    vis_boxes = detect_qr_and_barcode_boxes(card_bgr, card_type="student_card")
    assert any(
        bx1 <= 225 and bx2 >= 545 and by1 <= 426 and by2 >= 440 for bx1, by1, bx2, by2 in vis_boxes
    )


def test_detect_undecodable_qr_code_by_concentric_finder_patterns_on_student_card():
    # Tái hiện ảnh thẻ sinh viên có mã QR ở góc dưới bên phải (Post 10bf6667 / 5b9fee83.jpg)
    # mà QRCodeDetector.detectAndDecode không giải mã được payload -> phải bắt trúng nhờ cấu trúc 3 mắt định vị đồng tâm!
    card_bgr = np.full((600, 850, 3), 245, dtype=np.uint8)
    qx, qy, qsize = 640, 440, 98

    # Vẽ ma trận hạt ngẫu nhiên bên trong vùng QR
    rng = np.random.default_rng(123)
    mods = (rng.integers(0, 2, size=(21, 21)) * 255).astype(np.uint8)
    qr_patch = cv2.resize(mods, (qsize, qsize), interpolation=cv2.INTER_NEAREST)
    card_bgr[qy : qy + qsize, qx : qx + qsize] = cv2.cvtColor(qr_patch, cv2.COLOR_GRAY2BGR)

    # Vẽ 3 mắt định vị Finder Pattern chuẩn đồng tâm 3 lớp (đen ngoài 28x28 -> trắng giữa 20x20 -> nhân đen 12x12)
    for fx, fy in ((qx, qy), (qx + qsize - 28, qy), (qx, qy + qsize - 28)):
        cv2.rectangle(card_bgr, (fx - 2, fy - 2), (fx + 30, fy + 30), (255, 255, 255), -1)
        cv2.rectangle(card_bgr, (fx, fy), (fx + 28, fy + 28), (15, 15, 15), -1)
        cv2.rectangle(card_bgr, (fx + 4, fy + 4), (fx + 24, fy + 24), (250, 250, 250), -1)
        cv2.rectangle(card_bgr, (fx + 8, fy + 8), (fx + 20, fy + 20), (15, 15, 15), -1)

    boxes = detect_qr_and_barcode_boxes(card_bgr, card_type="student_card")
    assert len(boxes) >= 1
    assert any(
        bx1 <= qx + 4 and bx2 >= qx + qsize - 4 and by1 <= qy + 4 and by2 >= qy + qsize - 4
        for bx1, by1, bx2, by2 in boxes
    )


def test_portrait_rotated_card_redacts_vertical_mssv_and_rejects_perpendicular_text_barcode():
    # Tái hiện bài 9827e23c (thẻ dọc xoay 90° CW): chữ OCR xếp thành cột dọc (h >> w),
    # từng cột chữ chỉ giao nhau ~14% với vệt ngang giả barcode -> phải kiểm tra giao hội (union)
    # với keep_text_boxes để không che nhầm họ tên / ngày sinh / khoa, đồng thời che đúng dòng MSSV.
    rotated_lines = [
        OCRLine("MSSV: 151A140823", 0.90, _poly(46, 182, 79, 449)),
        OCRLine("LOẠI HÌNH ĐÀO TẠO: CHÍNH QUY", 0.88, _poly(70, 102, 121, 532)),
        OCRLine("KHÓA HỌC: 2015-2019.", 0.89, _poly(108, 163, 143, 472)),
        OCRLine("KHOA: NN & VHNN", 0.87, _poly(139, 172, 174, 445)),
        OCRLine("NGÀY SINH: 02/09/1997", 0.91, _poly(173, 160, 208, 470)),
        OCRLine("LÊ THỊ THANH HIỀN", 0.90, _poly(204, 156, 250, 476)),
    ]
    parsed = parse_card_ocr_lines(rotated_lines, post_title="Tôi nhặt được thẻ sinh viên")
    sensitive_boxes = classify_sensitive_ocr_boxes(rotated_lines, parsed)
    assert len(sensitive_boxes) == 1
    sx1, sy1, sx2, sy2 = sensitive_boxes[0]
    # Phải phủ trọn dòng dọc MSSV nhưng không tràn quá pad sang các dòng chữ bên cạnh (x=70..250)
    assert 35 <= sx1 <= 46 and 79 <= sx2 <= 95 and sy1 <= 182 and sy2 >= 449

    # Dựng ảnh 900x569 giả lập các sọc dọc lặp đều tại vùng x=45..250 (xuyên qua các dòng chữ dọc)
    card_bgr = np.full((569, 900, 3), 240, dtype=np.uint8)
    for col_x in range(48, 248, 8):
        cv2.rectangle(card_bgr, (col_x, 195), (col_x + 3, 245), (25, 25, 25), -1)

    keep_boxes = _extract_non_sensitive_text_boxes(rotated_lines, sensitive_boxes)
    vis_boxes = detect_qr_and_barcode_boxes(
        card_bgr, card_type="student_card", keep_text_boxes=keep_boxes
    )
    assert vis_boxes == []
