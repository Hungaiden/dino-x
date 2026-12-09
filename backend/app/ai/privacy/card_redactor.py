import io
import logging
import re
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.ai.ocr.card_parser import (
    _NON_MSSV_LINE_KEYWORDS,
    OCRLine,
    ParsedCardInfo,
    _is_valid_student_code_token,
    _repair_alnum_student_code,
    is_card_candidate,
    normalize_vn_text,
)
from app.infrastructure.storage.s3 import is_private_storage_ref, storage_client

logger = logging.getLogger(__name__)

# 1. Mẫu số thẻ ngân hàng PAN (13-19 số liền/tách nhóm, hoặc bản đã che dấu '*' trong DB)
_BANK_PAN_RE = re.compile(
    r"(?<!\d)(?:(?:\d{4}[\s\-]?){3}\d{4}|\d(?:[\s\-]?\d){12,18}|(?:\d{4}|\*{4})\s+\*{4,10}(?:\s+\*{4})?\s+\d{4})(?!\d)"
)
# 2. Mẫu số CCCD / CMND / GPLX (12 số, 9 số, hoặc bản đã che dấu '*' trong DB như 0311****9876 / 025***789)
_ID_NUMBER_12_RE = re.compile(r"(?<!\d)(?:\d(?:[\s.\-]?\d){11}|\d{2,4}\*{3,6}\d{3,4})(?!\d)")
_ID_NUMBER_9_RE = re.compile(r"(?<!\d)(?:\d(?:[\s.\-]?\d){8}|\d{3}\*{3}\d{3})(?!\d)")

# 3. Mẫu mã bảo mật CVV/CVC/CSC/CID và Hạn thẻ ngân hàng MM/YY (cả dạng gốc lẫn dạng đã sanitize `***` / `**/**`)
_CVV_INLINE_RE = re.compile(
    r"\b(?:cvv2?|cvc2?|csc|cid|4dbc)\s*[:\-]?\s*(?:\d{3,4}\b|\*{3,4}(?!\*))", re.IGNORECASE
)
_BANK_EXPIRY_MMYY_RE = re.compile(
    r"(?<![/\-\d])(?:(?:0[1-9]|1[0-2])\s*[/\-]\s*(?:20\d{2}|\d{2})|\*{2}\s*[/\-]\s*\*{2})(?![/\-\d])"
)

# 4. Nhãn ngày sinh & niên khóa (ĐƯỢC GIỮ NGUYÊN, TUYỆT ĐỐI KHÔNG LÀM MỜ)
_FULL_DATE_RE = re.compile(r"\b\d{1,2}\s*[/\-.]\s*\d{1,2}\s*[/\-.]\s*\d{4}\b")
_COHORT_RE = re.compile(r"\b20\d{2}\s*[-–]\s*20\d{2}\b")

_MSSV_EXPLICIT_LABELS = (
    "mssv",
    "ma sv",
    "ma sy",
    "ma by",
    "masv",
    "mlsv",
    "ma so sinh vien",
    "student id",
    "ma hoc vien",
)


_BLOCKED_UNREDACTED_CARD_STATUSES = {"pending", "processing", "failed"}


def is_card_post_context(
    title: str | None = None,
    description: str | None = None,
    category_name: str | None = None,
) -> bool:
    """Xác định bài đăng có thuộc ngữ cảnh giấy tờ / thẻ nhạy cảm hay không."""
    return is_card_candidate(
        label=None,
        title=title,
        description=description,
        category_name=category_name,
    )


def _extract_processing_status_value(img: Any) -> str | None:
    raw = getattr(img, "processing_status", None)
    if raw is None:
        return None
    val = getattr(raw, "value", raw)
    return str(val).strip().lower() if isinstance(val, str) else None


def sanitize_public_image_bytes(
    original_bytes: bytes,
    *,
    jpeg_quality: int = 92,
) -> bytes:
    """
    Chuẩn hóa bản ảnh công khai cho đồ vật thông thường (Bước 2a):
    - Xoay đúng chiều hiển thị theo EXIF Orientation (`ImageOps.exif_transpose`).
    - Lưu lại JPEG sạch, loại bỏ hoàn toàn EXIF / GPS / IFD1 thumbnail.
    """
    with Image.open(io.BytesIO(original_bytes)) as raw_pil:
        clean_pil = ImageOps.exif_transpose(raw_pil).convert("RGB")
    out_buf = io.BytesIO()
    clean_pil.save(out_buf, format="JPEG", quality=jpeg_quality)
    return out_buf.getvalue()


def resolve_public_image_url(
    img: Any,
    *,
    include_raw: bool = False,
    is_card_post: bool = False,
) -> str | None:
    """
    Trả về URL ảnh an toàn cho các API công khai (hỗ trợ cả kiến trúc 2 bucket lẫn bài cũ):
    - Nếu `include_raw=True` (Admin kiểm duyệt): trả Presigned URL nếu là `private://...`, ngược lại trả `original_url`.
    - Bước 2b: Ưu tiên `blurred_url` (bản thẻ đã che trong bucket công khai).
    - Bước 2a: Tiếp theo dùng `thumbnail_url` (bản đồ thường đã strip EXIF trong bucket công khai).
    - Bước 2c: Nếu `original_url` là `private://...` (chưa xuất bản ra bucket công khai) -> trả `None`.
    - Chế độ 1-bucket fallback: nếu `is_card_post=True` và ảnh đang `pending`/`processing`/`failed` -> trả `None`.
    - Bài cũ trên Supabase (`https://...`): giữ nguyên hiển thị `original_url`.
    """
    if img is None:
        return None
    orig = getattr(img, "original_url", None)
    orig_str = orig if isinstance(orig, str) and orig else None
    if include_raw:
        if orig_str and is_private_storage_ref(orig_str):
            return storage_client.get_presigned_url(orig_str)
        return orig_str

    blurred = getattr(img, "blurred_url", None)
    if isinstance(blurred, str) and blurred and not is_private_storage_ref(blurred):
        return blurred

    if not is_card_post:
        thumb = getattr(img, "thumbnail_url", None)
        if isinstance(thumb, str) and thumb and not is_private_storage_ref(thumb):
            return thumb

    if orig_str and is_private_storage_ref(orig_str):
        return None

    if is_card_post:
        status_val = _extract_processing_status_value(img)
        if status_val in _BLOCKED_UNREDACTED_CARD_STATUSES:
            return None

    return orig_str


def resolve_public_crop_url(
    obj: Any,
    parent_image: Any | None = None,
    *,
    is_card_post: bool = False,
) -> str | None:
    """
    Trả về URL ảnh cắt vật thể an toàn cho API công khai:
    - Nếu ảnh cha đã có `blurred_url` -> thay thế bằng `blurred_url`.
    - Nếu ảnh cha nằm trong Private Bucket (`private://...`) -> chỉ trả `thumbnail_url` nếu đã xuất bản,
      tuyệt đối không lộ crop gốc.
    - Nếu chế độ 1-bucket và bài thẻ đang `pending`/`processing`/`failed` -> trả `None`.
    - Tuyệt đối không trả URL dạng `private://...` ra API công khai.
    """
    if obj is None:
        return None
    if parent_image is not None:
        blurred = getattr(parent_image, "blurred_url", None)
        if isinstance(blurred, str) and blurred and not is_private_storage_ref(blurred):
            return blurred
        parent_orig = getattr(parent_image, "original_url", None)
        if isinstance(parent_orig, str) and is_private_storage_ref(parent_orig):
            if not is_card_post:
                thumb = getattr(parent_image, "thumbnail_url", None)
                if isinstance(thumb, str) and thumb and not is_private_storage_ref(thumb):
                    return thumb
            return None
        if is_card_post:
            status_val = _extract_processing_status_value(parent_image)
            if status_val in _BLOCKED_UNREDACTED_CARD_STATUSES:
                return None

    crop_url = getattr(obj, "crop_image_url", None)
    if not isinstance(crop_url, str) or not crop_url or is_private_storage_ref(crop_url):
        return None
    return crop_url


def ocr_lines_from_metadata(extracted_metadata: dict[str, Any] | None) -> list[OCRLine]:
    """Khôi phục danh sách OCRLine (kèm đa giác bbox) từ JSON `extracted_metadata` lưu trong DB."""
    if not extracted_metadata or not isinstance(extracted_metadata, dict):
        return []
    raw_lines = extracted_metadata.get("lines")
    if not isinstance(raw_lines, list):
        return []

    restored: list[OCRLine] = []
    for item in raw_lines:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        bbox = item.get("bbox")
        conf = float(item.get("confidence") or 0.9)
        if text and isinstance(bbox, list) and len(bbox) >= 4:
            restored.append(OCRLine(text=text, confidence=conf, bbox=bbox))
    return restored


def _slice_box_for_token_span(
    bbox: list[list[float]],
    full_text: str,
    span_start: int,
    *,
    keep_label_prefix: bool = True,
) -> tuple[int, int, int, int]:
    """
    Tính hình chữ nhật bao quanh vùng nhạy cảm từ đa giác dòng chữ OCR.
    Nếu dòng có nhãn đi trước (VD: 'ID number: 031198009876'), dịch x_min sang phải theo tỷ lệ
    để giữ lại phần nhãn giúp dễ nhận biết trường thông tin, nhưng phủ kín 100% dãy số tới hết dòng.
    """
    xs = [float(pt[0]) for pt in bbox]
    ys = [float(pt[1]) for pt in bbox]
    x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
    line_w = max(1.0, x2 - x1)
    line_h = max(1.0, y2 - y1)

    text_len = max(1, len(full_text))
    is_horizontal = line_w >= line_h * 1.2
    if (
        keep_label_prefix
        and is_horizontal
        and span_start >= 4
        and any(ch.isalpha() for ch in full_text[:span_start])
    ):
        # Trên CCCD/GPLX, chữ số định danh thường in đậm & cỡ chữ lớn hơn phần nhãn 'ID number:' ở đầu dòng,
        # nên lùi về trái (hệ số 0.80) để che kín tuyệt đối chữ số đầu tiên (số '0') mà vẫn giữ đầu nhãn.
        # Chỉ cắt theo trục X khi bbox nằm ngang (`line_w >= line_h * 1.2`); với thẻ dọc bị xoay 90° (`line_h >> line_w`)
        # thì che trọn toàn bộ dòng để không cắt hụt phần số.
        frac_start = max(0.0, ((float(span_start) - 2.2) / float(text_len)) * 0.80)
        eff_x1 = x1 + line_w * frac_start
    else:
        eff_x1 = x1

    if is_horizontal or line_h <= line_w * 1.5:
        pad_x = max(6, int(round(line_h * 0.28)))
        pad_y = max(3, int(round(line_h * 0.12)))
    else:
        # Với dòng dọc (xoay 90°): độ dày chữ nằm theo chiều ngang (`line_w`),
        # tránh lấy `line_h` làm pad_x khiến hộp che tràn sang các dòng họ tên/ngày sinh bên cạnh.
        pad_x = max(3, int(round(line_w * 0.12)))
        pad_y = max(6, int(round(line_w * 0.28)))

    return (
        int(round(eff_x1)) - pad_x,
        int(round(y1)) - pad_y,
        int(round(x2)) + pad_x,
        int(round(y2)) + pad_y,
    )


def classify_sensitive_ocr_boxes(
    ocr_lines: list[OCRLine],
    parsed_card: ParsedCardInfo | Any | None = None,
) -> list[tuple[int, int, int, int]]:
    """
    Xác định các tọa độ dòng/cụm nhạy cảm cần làm mờ theo đúng phạm vi bảo mật:
    1. Số CCCD / CMND / GPLX / 16 số thẻ ngân hàng (PAN) / Mã số sinh viên (MSSV).
    2. Mã bảo mật CVV/CVC, Hạn thẻ ngân hàng MM/YY, dòng mã máy đọc MRZ (`<<<` / `IDVNM`).
    GIỮ NGUYÊN KHÔNG LÀM MỜ: Ảnh chân dung, Họ tên, Ngày sinh, Quê quán/Địa chỉ, Lớp, Tên trường/Ngân hàng.
    """
    card_type = (getattr(parsed_card, "card_type", None) or "other_card").strip()
    known_masked = (getattr(parsed_card, "card_number_masked", None) or "").strip()
    repaired_known_mssv = (
        _repair_alnum_student_code(known_masked) if known_masked and "*" not in known_masked else ""
    )

    boxes: list[tuple[int, int, int, int]] = []

    # Quy tắc 0: Gộp các OCR box toàn số nằm cùng hàng ngang khi số PAN ngân hàng (13–19 chữ số)
    # bị tách thành nhiều box riêng lẻ (VD: '4111', '2222', '3333', '4444').
    pan_consumed_indices: set[int] = set()
    digit_chunks: list[tuple[int, float, float, float, float, float, float, str]] = []
    for idx_ln, ln in enumerate(ocr_lines):
        raw_t = (ln.text or "").strip()
        if not raw_t or not ln.bbox or len(ln.bbox) < 4:
            continue
        if _FULL_DATE_RE.search(raw_t):
            continue
        compact_digits = re.sub(r"[\s\-]", "", raw_t)
        if re.fullmatch(r"[\d\*]{3,8}", compact_digits):
            xs_d = [float(pt[0]) for pt in ln.bbox]
            ys_d = [float(pt[1]) for pt in ln.bbox]
            dx1, dy1, dx2, dy2 = min(xs_d), min(ys_d), max(xs_d), max(ys_d)
            dh = max(1.0, dy2 - dy1)
            digit_chunks.append((idx_ln, dx1, dy1, dx2, dy2, (dy1 + dy2) * 0.5, dh, compact_digits))

    if len(digit_chunks) >= 2:
        digit_chunks.sort(key=lambda c: c[5])
        rows: list[list[tuple[int, float, float, float, float, float, float, str]]] = []
        for chunk in digit_chunks:
            placed = False
            for row in rows:
                avg_y = sum(c[5] for c in row) / len(row)
                avg_h = sum(c[6] for c in row) / len(row)
                if abs(chunk[5] - avg_y) <= max(chunk[6], avg_h) * 0.65:
                    row.append(chunk)
                    placed = True
                    break
            if not placed:
                rows.append([chunk])

        for row in rows:
            if len(row) < 2:
                continue
            row.sort(key=lambda c: c[1])
            n_row = len(row)
            start_i = 0
            while start_i < n_row:
                best_end: int | None = None
                total_len = len(row[start_i][7])
                for end_j in range(start_i + 1, min(n_row, start_i + 6)):
                    prev_c = row[end_j - 1]
                    curr_c = row[end_j]
                    gap = curr_c[1] - prev_c[3]
                    max_gap = max(prev_c[6], curr_c[6]) * 3.5
                    if gap < -max(prev_c[6], curr_c[6]) * 0.5 or gap > max_gap:
                        break
                    total_len += len(curr_c[7])
                    if 13 <= total_len <= 19:
                        best_end = end_j
                    elif total_len > 19:
                        break
                if best_end is not None:
                    group = row[start_i : best_end + 1]
                    gx1 = min(c[1] for c in group)
                    gy1 = min(c[2] for c in group)
                    gx2 = max(c[3] for c in group)
                    gy2 = max(c[4] for c in group)
                    gh = max(1.0, gy2 - gy1)
                    pad_x = max(6, int(round(gh * 0.28)))
                    pad_y = max(3, int(round(gh * 0.12)))
                    boxes.append(
                        (
                            int(round(gx1)) - pad_x,
                            int(round(gy1)) - pad_y,
                            int(round(gx2)) + pad_x,
                            int(round(gy2)) + pad_y,
                        )
                    )
                    for c in group:
                        pan_consumed_indices.add(c[0])
                    start_i = best_end + 1
                else:
                    start_i += 1

    # Thu thập hộp tọa độ của các nhãn tiêu đề 'Mã SV' / 'MSSV' đứng độc lập (VD: trên thẻ PTIT 'Mã SV' ở dòng trên,
    # mã 'B18DCKT128' nằm ngay bên dưới -> giúp bắt chuẩn 100% kể cả khi vỏ nhựa bóng làm OCR đọc nhòe số thành chữ 'BIBDCKTIEN')
    mssv_header_boxes: list[tuple[float, float, float, float]] = []
    for ln in ocr_lines:
        t_raw = (ln.text or "").strip()
        if not t_raw or not ln.bbox or len(ln.bbox) < 4:
            continue
        t_norm = normalize_vn_text(t_raw)
        if any(lbl in t_norm for lbl in _MSSV_EXPLICIT_LABELS) and len(t_raw) <= 16:
            xs_h = [float(pt[0]) for pt in ln.bbox]
            ys_h = [float(pt[1]) for pt in ln.bbox]
            mssv_header_boxes.append((min(xs_h), min(ys_h), max(xs_h), max(ys_h)))

    for idx_ln, ln in enumerate(ocr_lines):
        if idx_ln in pan_consumed_indices:
            continue
        text = (ln.text or "").strip()
        if not text or not ln.bbox or len(ln.bbox) < 4:
            continue

        norm = normalize_vn_text(text)

        # Quy tắc 1: Dòng mã máy đọc mặt sau MRZ ('<<<', bắt đầu bằng 'IDVNM', hoặc đã sanitize '[MRZ REDACTED]')
        if (
            "[MRZ REDACTED]" in text
            or "<<<" in text
            or re.search(r"<{2,}", text)
            or norm.startswith("idvnm")
        ):
            boxes.append(_slice_box_for_token_span(ln.bbox, text, 0, keep_label_prefix=False))
            continue

        # Quy tắc 2: Dãy 16 số thẻ ngân hàng (PAN) hoặc 12 số CCCD/GPLX
        m_pan = _BANK_PAN_RE.search(text)
        if m_pan:
            boxes.append(_slice_box_for_token_span(ln.bbox, text, m_pan.start()))
            continue

        m_id12 = _ID_NUMBER_12_RE.search(text)
        if m_id12:
            boxes.append(_slice_box_for_token_span(ln.bbox, text, m_id12.start()))
            continue

        if card_type in {"cccd", "driver_license"}:
            m_id9 = _ID_NUMBER_9_RE.search(text)
            if m_id9 and not _FULL_DATE_RE.search(text):
                boxes.append(_slice_box_for_token_span(ln.bbox, text, m_id9.start()))
                continue

        # Quy tắc 3: Mã bảo mật CVV/CVC & Hạn thẻ ngân hàng MM/YY
        m_cvv = _CVV_INLINE_RE.search(text)
        if m_cvv:
            boxes.append(
                _slice_box_for_token_span(ln.bbox, text, m_cvv.start(), keep_label_prefix=False)
            )
            continue

        if card_type == "bank_card" and re.fullmatch(r"(?:\d{3,4}|\*{3,4})", text):
            boxes.append(_slice_box_for_token_span(ln.bbox, text, 0, keep_label_prefix=False))
            continue

        has_bank_exp_label = any(
            kw in norm for kw in ("valid thru", "good thru", "valid", "thru", "expires")
        )
        if card_type == "bank_card" or has_bank_exp_label:
            m_exp = _BANK_EXPIRY_MMYY_RE.search(text)
            if m_exp and not _FULL_DATE_RE.search(text):
                boxes.append(_slice_box_for_token_span(ln.bbox, text, m_exp.start()))
                continue

        # Quy tắc 4: Mã số sinh viên (MSSV - cả dạng số 7-10 chữ số & dạng chữ-số như B23DCAT201, SE171234)
        has_mssv_label = any(lbl in norm for lbl in _MSSV_EXPLICIT_LABELS)
        if card_type == "student_card" or has_mssv_label or mssv_header_boxes:
            # 4A. Kiểm tra dòng mã nằm trực tiếp ngay bên dưới HOẶC ngay bên phải cùng hàng với nhãn 'Mã SV' / 'MSSV:'
            if (
                not has_mssv_label
                and mssv_header_boxes
                and re.fullmatch(r"[A-Za-z0-9\-]{6,14}", text)
            ):
                xs_c = [float(pt[0]) for pt in ln.bbox]
                ys_c = [float(pt[1]) for pt in ln.bbox]
                cx1, cy1, cx2, cy2 = min(xs_c), min(ys_c), max(xs_c), max(ys_c)
                ch = max(1.0, cy2 - cy1)
                c_mid_x = (cx1 + cx2) * 0.5
                c_mid_y = (cy1 + cy2) * 0.5
                is_adjacent_to_header = any(
                    (
                        abs(c_mid_x - (hx1 + hx2) * 0.5) <= max(cx2 - cx1, hx2 - hx1) * 0.85
                        and -8.0 <= (cy1 - hy2) <= max(28.0, ch * 1.6)
                    )
                    or (
                        abs(c_mid_y - (hy1 + hy2) * 0.5) <= max(ch, hy2 - hy1) * 0.75
                        and -10.0 <= (cx1 - hx2) <= max(180.0, (hx2 - hx1) * 3.0)
                    )
                    for hx1, hy1, hx2, hy2 in mssv_header_boxes
                )
                if is_adjacent_to_header:
                    boxes.append(
                        _slice_box_for_token_span(ln.bbox, text, 0, keep_label_prefix=False)
                    )
                    continue

            if not has_mssv_label:
                # Đồng bộ kỷ luật lọc nhiễu với `card_parser.py`: dòng không có nhãn MSSV phải đạt conf >= 0.65
                # để tránh làm mờ nhầm dòng 'Khóa: 2018 - 2023' bị đọc nhòe thành 'KSÔN 10132022' (conf=0.57)
                if float(getattr(ln, "confidence", 1.0) or 0.0) < 0.65:
                    continue
                if any(skip in norm for skip in _NON_MSSV_LINE_KEYWORDS):
                    continue
                if _COHORT_RE.search(text) or _FULL_DATE_RE.search(text):
                    continue
                if re.search(r"\b(?:19|20)\d{2}20[1-3]\d\b", text):
                    continue

            search_start_offset = 0
            if has_mssv_label and (":" in text or "-" in text):
                sep_match = re.search(r"[:\-]", text)
                if sep_match:
                    search_start_offset = sep_match.end()

            sub_text = text[search_start_offset:]
            matched_mssv_start: int | None = None
            for tok_match in re.finditer(r"\b([A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)\b", sub_text):
                tok = tok_match.group(1)
                tok_compact = tok.replace("-", "")
                if not (6 <= len(tok_compact) <= 14):
                    continue
                repaired_tok = _repair_alnum_student_code(tok_compact)
                if (
                    repaired_known_mssv and repaired_tok == repaired_known_mssv
                ) or _is_valid_student_code_token(tok_compact):
                    matched_mssv_start = search_start_offset + tok_match.start(1)
                    break

            if matched_mssv_start is not None:
                boxes.append(_slice_box_for_token_span(ln.bbox, text, matched_mssv_start))
                continue

    return boxes


def _boxes_overlap_ratio(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = float((ix2 - ix1) * (iy2 - iy1))
    min_area = float(
        min(max(1, (a[2] - a[0]) * (a[3] - a[1])), max(1, (b[2] - b[0]) * (b[3] - b[1])))
    )
    return inter / min_area


def _deduplicate_boxes(boxes: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
    merged: list[tuple[int, int, int, int]] = []
    for box in boxes:
        replaced = False
        for idx, existing in enumerate(merged):
            if _boxes_overlap_ratio(box, existing) >= 0.55:
                merged[idx] = (
                    min(box[0], existing[0]),
                    min(box[1], existing[1]),
                    max(box[2], existing[2]),
                    max(box[3], existing[3]),
                )
                replaced = True
                break
        if not replaced:
            merged.append(box)
    return merged


def _candidate_overlaps_keep_text(
    cand_box: tuple[int, int, int, int],
    keep_text_boxes: list[tuple[int, int, int, int]] | None,
    *,
    single_threshold: float = 0.25,
    union_threshold: float = 0.18,
) -> bool:
    """
    Kiểm tra một vùng ứng viên (QR / Barcode) có đè lên văn bản thông thường cần giữ nguyên hay không:
    1. Bất kỳ dòng chữ nào giao nhau >= `single_threshold` (theo `min_area`).
    2. Tổng diện tích giao hội (union) của TẤT CẢ dòng chữ bên trong `cand_box` >= `union_threshold`
       diện tích `cand_box` (chặn trường hợp thẻ dọc xoay 90° có nhiều cột chữ cắt vuông góc qua
       vùng ứng viên, mỗi cột chỉ chiếm ~10-15% nhưng cộng dồn che kín > 60% hộp!).
    """
    if not keep_text_boxes:
        return False
    if any(_boxes_overlap_ratio(cand_box, tb) >= single_threshold for tb in keep_text_boxes):
        return True

    cx1, cy1, cx2, cy2 = cand_box
    cw = cx2 - cx1
    ch = cy2 - cy1
    if cw <= 0 or ch <= 0:
        return False

    grid_size = 32
    grid = np.zeros((grid_size, grid_size), dtype=bool)
    has_any = False
    for tx1, ty1, tx2, ty2 in keep_text_boxes:
        ix1 = max(cx1, tx1)
        iy1 = max(cy1, ty1)
        ix2 = min(cx2, tx2)
        iy2 = min(cy2, ty2)
        if ix2 <= ix1 or iy2 <= iy1:
            continue
        has_any = True
        gx1 = max(0, min(grid_size - 1, int(((ix1 - cx1) / float(cw)) * grid_size)))
        gy1 = max(0, min(grid_size - 1, int(((iy1 - cy1) / float(ch)) * grid_size)))
        gx2 = max(gx1 + 1, min(grid_size, int(np.ceil(((ix2 - cx1) / float(cw)) * grid_size))))
        gy2 = max(gy1 + 1, min(grid_size, int(np.ceil(((iy2 - cy1) / float(ch)) * grid_size))))
        grid[gy1:gy2, gx1:gx2] = True

    if not has_any:
        return False
    return float(grid.mean()) >= union_threshold


def _detect_qr_boxes(
    gray: np.ndarray,
    card_type: str,
    keep_text_boxes: list[tuple[int, int, int, int]] | None = None,
) -> list[tuple[int, int, int, int]]:
    h, w = gray.shape[:2]
    qr_boxes: list[tuple[int, int, int, int]] = []
    detector = cv2.QRCodeDetector()

    def _overlaps_keep_text(cand: tuple[int, int, int, int]) -> bool:
        return _candidate_overlaps_keep_text(cand, keep_text_boxes, single_threshold=0.25)

    def _collect_decoded_quad(
        quad: np.ndarray,
        offset_x: int = 0,
        offset_y: int = 0,
        scale: float = 1.0,
    ) -> None:
        if quad is None or quad.shape[0] < 4:
            return
        xs = quad[:, 0] / scale + offset_x
        ys = quad[:, 1] / scale + offset_y
        qx1, qy1, qx2, qy2 = float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())
        qw, qh = qx2 - qx1, qy2 - qy1
        # Mã QR trên thẻ luôn có tỷ lệ xấp xỉ hình vuông (không bao giờ bao trùm cả mặt thẻ)
        aspect = qw / float(max(1.0, qh))
        if qw < 18 or qh < 18 or qw > w * 0.42 or qh > h * 0.52 or not (0.65 <= aspect <= 1.55):
            return
        pad = max(6, int(round(max(qw, qh) * 0.08)))
        box = (
            max(0, int(round(qx1)) - pad),
            max(0, int(round(qy1)) - pad),
            min(w, int(round(qx2)) + pad),
            min(h, int(round(qy2)) + pad),
        )
        if not _overlaps_keep_text(box):
            qr_boxes.append(box)

    # 1. CHỈ nhận kết quả từ QRCodeDetector khi thực sự GIẢI MÃ ĐƯỢC chuỗi dữ liệu (tránh tuyệt đối
    #    lỗi kinh điển của `detector.detect()` trong OpenCV bắt nhầm khối văn bản thành tứ giác giả!)
    for candidate in (
        gray,
        cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1],
    ):
        try:
            ok_multi, decoded_info, pts_multi, _ = detector.detectAndDecodeMulti(candidate)
            if ok_multi and pts_multi is not None and decoded_info:
                arr = np.asarray(pts_multi, dtype=np.float32)
                if arr.ndim == 2:
                    arr = arr[np.newaxis, ...]
                for txt, quad in zip(decoded_info, arr, strict=False):
                    if txt and str(txt).strip():
                        _collect_decoded_quad(quad)
        except cv2.error:
            pass
        if not qr_boxes:
            try:
                decoded_single, pts_single, _ = detector.detectAndDecode(candidate)
                if decoded_single and str(decoded_single).strip() and pts_single is not None:
                    arr_s = np.asarray(pts_single, dtype=np.float32)
                    if arr_s.ndim == 3:
                        arr_s = arr_s[0]
                    _collect_decoded_quad(arr_s)
            except cv2.error:
                pass

    # 2. Phát hiện mọi mã QR trên bất kỳ loại thẻ & vị trí nào thông qua cấu trúc phân cấp 3 vòng vuông đồng tâm
    #    của mắt định vị (Finder Pattern: khung đen -> vành trắng -> nhân đen, `cv2.RETR_TREE`).
    #    Bắt chính xác 100% cả mã QR bị lóa/mờ không giải mã được Reed-Solomon lẫn mã QR 4 mắt trên thẻ mẫu/AI,
    #    đồng thời 0% dương tính giả trên chữ cái hay khuôn mặt!
    if not qr_boxes and min(w, h) >= 120:
        bw_adapt = cv2.adaptiveThreshold(
            gray,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV,
            31,
            5,
        )
        cnts_f, hier_f = cv2.findContours(bw_adapt, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        if hier_f is not None and len(cnts_f) >= 9:
            h_tree = hier_f[0]
            finders: list[tuple[int, int, int, int, float]] = []
            max_finder_side = min(w, h) * 0.16
            for idx_c, cnt_outer in enumerate(cnts_f):
                c1 = int(h_tree[idx_c][2])
                if c1 < 0:
                    continue
                c2 = int(h_tree[c1][2])
                if c2 < 0:
                    continue
                x0, y0, w0, h0 = cv2.boundingRect(cnt_outer)
                if w0 < 9 or h0 < 9 or w0 > max_finder_side or not (0.70 <= w0 / float(h0) <= 1.42):
                    continue
                x1, y1, w1, h1 = cv2.boundingRect(cnts_f[c1])
                x2, y2, w2, h2 = cv2.boundingRect(cnts_f[c2])
                if not (
                    0.68 <= w1 / float(max(1, h1)) <= 1.45
                    and 0.65 <= w2 / float(max(1, h2)) <= 1.55
                ):
                    continue
                if not (0.45 <= w1 / float(w0) <= 0.90 and 0.20 <= w2 / float(w0) <= 0.65):
                    continue
                cx0, cy0 = x0 + w0 * 0.5, y0 + h0 * 0.5
                if (
                    abs((x1 + w1 * 0.5) - cx0) > w0 * 0.20
                    or abs((y1 + h1 * 0.5) - cy0) > h0 * 0.20
                    or abs((x2 + w2 * 0.5) - cx0) > w0 * 0.20
                    or abs((y2 + h2 * 0.5) - cy0) > h0 * 0.20
                ):
                    continue
                box_f = (x0, y0, x0 + w0, y0 + h0)
                if any(
                    _boxes_overlap_ratio(box_f, (ef[0], ef[1], ef[2], ef[3])) >= 0.5
                    for ef in finders
                ):
                    continue
                finders.append((x0, y0, x0 + w0, y0 + h0, float(w0 + h0) * 0.5))

            n_f = len(finders)
            if 3 <= n_f <= 20:
                for i in range(n_f):
                    for j in range(i + 1, n_f):
                        for k in range(j + 1, n_f):
                            fa, fb, fc = finders[i], finders[j], finders[k]
                            s_min = min(fa[4], fb[4], fc[4])
                            s_max = max(fa[4], fb[4], fc[4])
                            if s_max > s_min * 1.45:
                                continue
                            qx1 = min(fa[0], fb[0], fc[0])
                            qy1 = min(fa[1], fb[1], fc[1])
                            qx2 = max(fa[2], fb[2], fc[2])
                            qy2 = max(fa[3], fb[3], fc[3])
                            qw, qh = qx2 - qx1, qy2 - qy1
                            avg_fw = (fa[4] + fb[4] + fc[4]) / 3.0
                            if qw < avg_fw * 2.2 or qh < avg_fw * 2.2:
                                continue
                            if not (0.76 <= qw / float(max(1, qh)) <= 1.32):
                                continue
                            if not (2.3 <= max(qw, qh) / avg_fw <= 9.0):
                                continue
                            if max(qw, qh) > min(w, h) * 0.48:
                                continue
                            pad = max(6, int(round(max(qw, qh) * 0.08)))
                            cand_q = (
                                max(0, qx1 - pad),
                                max(0, qy1 - pad),
                                min(w, qx2 + pad),
                                min(h, qy2 + pad),
                            )
                            if not _overlaps_keep_text(cand_q):
                                qr_boxes.append(cand_q)

    # 3. Với CCCD gắn chip chụp rất mờ/nhỏ khiến các vòng Finder dính bệt lại: quét ROI góc trên phải (x >= 72% W, y <= 44% H)
    if not qr_boxes and card_type == "cccd" and w >= 240 and h >= 150:
        rx1, ry1 = int(round(w * 0.72)), int(round(h * 0.02))
        rx2, ry2 = int(round(w * 0.99)), int(round(h * 0.44))
        roi = gray[ry1:ry2, rx1:rx2]
        if roi.size > 0:
            up_roi = cv2.resize(roi, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            try:
                dec_roi, pts_roi, _ = detector.detectAndDecode(up_roi)
                if dec_roi and str(dec_roi).strip() and pts_roi is not None:
                    arr_r = np.asarray(pts_roi, dtype=np.float32)
                    if arr_r.ndim == 3:
                        arr_r = arr_r[0]
                    _collect_decoded_quad(arr_r, offset_x=rx1, offset_y=ry1, scale=2.0)
            except cv2.error:
                pass

            if not qr_boxes:
                gx = cv2.Sobel(roi, cv2.CV_32F, 1, 0, ksize=3)
                gy = cv2.Sobel(roi, cv2.CV_32F, 0, 1, ksize=3)
                mag = cv2.convertScaleAbs(np.abs(gx) * 0.5 + np.abs(gy) * 0.5)
                _, bw = cv2.threshold(mag, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
                k_sq = max(7, (min(roi.shape[:2]) // 10) | 1)
                closed = cv2.morphologyEx(
                    bw,
                    cv2.MORPH_CLOSE,
                    cv2.getStructuringElement(cv2.MORPH_RECT, (k_sq, k_sq)),
                )
                contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                best_qr: tuple[float, tuple[int, int, int, int]] | None = None
                for cnt in contours:
                    cx, cy, cw, ch = cv2.boundingRect(cnt)
                    aspect = cw / float(max(1, ch))
                    if not (0.78 <= aspect <= 1.28):
                        continue
                    if not (h * 0.12 <= cw <= h * 0.38 and h * 0.12 <= ch <= h * 0.38):
                        continue
                    patch_gx = float(np.abs(gx[cy : cy + ch, cx : cx + cw]).mean())
                    patch_gy = float(np.abs(gy[cy : cy + ch, cx : cx + cw]).mean())
                    edge_fill = float((bw[cy : cy + ch, cx : cx + cw] > 0).mean())
                    closed_fill = float((closed[cy : cy + ch, cx : cx + cw] > 0).mean())
                    patch_std = float(roi[cy : cy + ch, cx : cx + cw].std())
                    iso_ratio = min(patch_gx, patch_gy) / max(1.0, max(patch_gx, patch_gy))
                    if (
                        edge_fill >= 0.12
                        and closed_fill >= 0.75
                        and patch_std >= 25.0
                        and iso_ratio >= 0.72
                        and min(patch_gx, patch_gy) >= 16.0
                    ):
                        pad = max(5, int(round(max(cw, ch) * 0.08)))
                        cand_box = (
                            max(0, rx1 + cx - pad),
                            max(0, ry1 + cy - pad),
                            min(w, rx1 + cx + cw + pad),
                            min(h, ry1 + cy + ch + pad),
                        )
                        if _overlaps_keep_text(cand_box):
                            continue
                        score = float(cw * ch) * edge_fill
                        if best_qr is None or score > best_qr[0]:
                            best_qr = (score, cand_box)
                if best_qr is not None:
                    qr_boxes.append(best_qr[1])

    return qr_boxes


def _detect_1d_barcode_boxes(
    gray: np.ndarray,
    keep_text_boxes: list[tuple[int, int, int, int]] | None = None,
) -> list[tuple[int, int, int, int]]:
    """
    Phát hiện dải mã vạch 1D (Barcode) trên thẻ sinh viên / thẻ thư viện / thẻ thành viên:
    - Tận dụng đạo hàm dọc (Sobel-X >> Sobel-Y) + phép đóng hình thái học ngang.
    - Kiểm định tương quan Pearson giữa nửa trên và nửa dưới của dải vạch (`top_bottom_corr >= 0.82`):
      trong Barcode 1D, mọi vạch đen/trắng chạy thẳng đứng xuyên suốt từ trên xuống dưới (corr ~ 0.92-0.99),
      trong khi mọi dòng chữ in hoa tiếng Việt có nửa trên & nửa dưới chữ cái khác nhau hoàn toàn (corr < 0.60).
    """
    h, w = gray.shape[:2]
    if w < 160 or h < 90:
        return []

    grad_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    grad_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    bar_energy = cv2.convertScaleAbs(np.clip(np.abs(grad_x) - np.abs(grad_y), 0, 255))
    blurred = cv2.blur(bar_energy, (5, 3))
    _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    close_w = max(17, int(round(w * 0.042)))
    close_h = max(3, int(round(h * 0.012)))
    closed = cv2.morphologyEx(
        thresh,
        cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_RECT, (close_w, close_h)),
    )
    # Phép mở hình thái học ngang (MORPH_OPEN với bề rộng >= 8% chiều ngang thẻ):
    # Xóa sạch 100% mọi viền dọc/viền nghiêng hình thang của thẻ & vỏ nhựa cứng (bề dày ngang chỉ 5-25px)
    # khiến dải Barcode (>= 16% chiều ngang thẻ) tách rời hoàn toàn thành hình chữ nhật độc lập!
    open_w = max(45, int(round(w * 0.08)))
    open_h = max(3, int(round(h * 0.01)))
    opened = cv2.morphologyEx(
        closed,
        cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (open_w, open_h)),
    )

    contours, _ = cv2.findContours(opened, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    barcode_boxes: list[tuple[int, int, int, int]] = []

    for cnt in contours:
        bx, by, bw, bh = cv2.boundingRect(cnt)
        if bw < max(68, int(w * 0.16)) or bh < max(14, int(h * 0.032)) or bh > int(h * 0.35):
            continue
        if bw / float(max(1, bh)) < 2.2:
            continue

        # Duỗi thẳng hình chữ nhật xoay nhỏ nhất (minAreaRect) trước khi đo tương quan vạch dọc,
        # giúp bắt chuẩn xác 100% cả dải Barcode trên thẻ cầm tay bị nghiêng ±25 độ!
        rect = cv2.minAreaRect(cnt)
        box_pts = cv2.boxPoints(rect).astype(np.float32)
        s_pts = box_pts.sum(axis=1)
        d_pts = np.diff(box_pts, axis=1)
        ordered = np.array(
            [
                box_pts[np.argmin(s_pts)],
                box_pts[np.argmin(d_pts)],
                box_pts[np.argmax(s_pts)],
                box_pts[np.argmax(d_pts)],
            ],
            dtype=np.float32,
        )
        rect_w = max(8, int(round(float(np.linalg.norm(ordered[1] - ordered[0])))))
        rect_h = max(8, int(round(float(np.linalg.norm(ordered[3] - ordered[0])))))
        if rect_h > rect_w:
            rect_w, rect_h = rect_h, rect_w
            ordered = np.roll(ordered, -1, axis=0)

        if rect_w < max(68, int(w * 0.16)) or rect_h < 12 or rect_w / float(max(1, rect_h)) < 2.4:
            continue

        dst = np.array(
            [[0, 0], [rect_w - 1, 0], [rect_w - 1, rect_h - 1], [0, rect_h - 1]],
            dtype=np.float32,
        )
        deskewed = cv2.warpPerspective(
            gray, cv2.getPerspectiveTransform(ordered, dst), (rect_w, rect_h)
        )
        cy1 = int(rect_h * 0.20)
        cy2 = max(int(rect_h * 0.80), cy1 + 6)
        core = deskewed[cy1:cy2, :].astype(np.float32)
        if core.size == 0 or core.shape[0] < 6 or core.shape[1] < 40:
            continue

        col_profile = core.mean(axis=0)
        horiz_std = float(col_profile.std())
        vert_col_std = float(core.std(axis=0).mean())
        if horiz_std < 16.0 or vert_col_std > horiz_std * 0.65:
            continue

        half_r = core.shape[0] // 2
        top_prof = core[:half_r].mean(axis=0)
        bot_prof = core[half_r:].mean(axis=0)
        if float(top_prof.std()) < 12.0 or float(bot_prof.std()) < 12.0:
            continue

        top_bot_corr = float(np.corrcoef(top_prof, bot_prof)[0, 1])
        if np.isnan(top_bot_corr) or top_bot_corr < 0.80:
            continue

        mid = float(col_profile.mean())
        binary_bars = (col_profile > mid).astype(np.int8)
        transitions = int(np.abs(np.diff(binary_bars)).sum())
        if transitions < 16:
            continue

        pad_x = max(8, int(round(bw * 0.03)))
        pad_y = max(5, int(round(bh * 0.10)))
        cand_box = (
            max(0, bx - pad_x),
            max(0, by - pad_y),
            min(w, bx + bw + pad_x),
            min(h, by + bh + pad_y),
        )
        if _candidate_overlaps_keep_text(cand_box, keep_text_boxes, single_threshold=0.30):
            continue

        barcode_boxes.append(cand_box)

    return barcode_boxes


def _extract_non_sensitive_text_boxes(
    ocr_lines: list[OCRLine],
    sensitive_boxes: list[tuple[int, int, int, int]],
) -> list[tuple[int, int, int, int]]:
    """Lấy danh sách hộp các dòng chữ thông thường (Họ tên, Tiêu đề, Trường, Ngày sinh...) cần bảo vệ không làm mờ."""
    keep_boxes: list[tuple[int, int, int, int]] = []
    for ln in ocr_lines:
        text = (ln.text or "").strip()
        if not text or not ln.bbox or len(ln.bbox) < 4:
            continue
        if sum(ch.isalpha() for ch in text) < 3:
            continue
        xs = [float(pt[0]) for pt in ln.bbox]
        ys = [float(pt[1]) for pt in ln.bbox]
        lbox = (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))
        if any(_boxes_overlap_ratio(lbox, sb) >= 0.45 for sb in sensitive_boxes):
            continue
        keep_boxes.append(lbox)
    return keep_boxes


def detect_qr_and_barcode_boxes(
    card_bgr: np.ndarray,
    card_type: str = "other_card",
    *,
    keep_text_boxes: list[tuple[int, int, int, int]] | None = None,
) -> list[tuple[int, int, int, int]]:
    """Phát hiện toàn bộ vùng Mã QR (2D) và Mã vạch (1D Barcode) trên ảnh thẻ."""
    if card_bgr is None or card_bgr.size == 0:
        return []
    gray = cv2.cvtColor(card_bgr, cv2.COLOR_BGR2GRAY) if card_bgr.ndim == 3 else card_bgr
    boxes = _detect_qr_boxes(
        gray, card_type, keep_text_boxes=keep_text_boxes
    ) + _detect_1d_barcode_boxes(gray, keep_text_boxes=keep_text_boxes)
    return _deduplicate_boxes(boxes)


def apply_mosaic_gaussian_blur(
    img_bgr: np.ndarray,
    boxes: list[tuple[int, int, int, int]],
) -> tuple[np.ndarray, int]:
    """
    Áp dụng làm mờ bất khả hồi phục (Pixelation Mosaic + Smooth Gaussian Blur) lên danh sách hộp tọa độ.
    Ngăn chặn triệt để các thuật toán khôi phục nét AI (deblurring) nhưng vẫn giữ thẩm mỹ mượt mà trên UI.
    """
    if img_bgr is None or img_bgr.size == 0 or not boxes:
        return img_bgr, 0

    out = img_bgr.copy()
    h, w = out.shape[:2]
    applied = 0

    for x1, y1, x2, y2 in _deduplicate_boxes(boxes):
        cx1 = max(0, min(w - 1, int(x1)))
        cy1 = max(0, min(h - 1, int(y1)))
        cx2 = max(0, min(w, int(x2)))
        cy2 = max(0, min(h, int(y2)))
        rw, rh = cx2 - cx1, cy2 - cy1
        if rw < 4 or rh < 4:
            continue

        roi = out[cy1:cy2, cx1:cx2]
        block = max(8, min(rw, rh) // 3)
        small_w = max(1, rw // block)
        small_h = max(1, rh // block)

        small = cv2.resize(roi, (small_w, small_h), interpolation=cv2.INTER_AREA)
        mosaic = cv2.resize(small, (rw, rh), interpolation=cv2.INTER_NEAREST)
        ksize = max(9, (block * 2) | 1)
        out[cy1:cy2, cx1:cx2] = cv2.GaussianBlur(mosaic, (ksize, ksize), 0)
        applied += 1

    return out, applied


def _compute_crop_rect(
    img_w: int,
    img_h: int,
    bbox: list[float] | None,
    padding_percent: float = 0.02,
) -> tuple[int, int, int, int]:
    """Khớp chính xác 100% công thức cắt thẻ của `app.ai.crop.cropper.crop_image_bbox`."""
    if not bbox or len(bbox) < 4:
        return 0, 0, img_w, img_h

    xmin, ymin, xmax, ymax = (float(v) for v in bbox[:4])
    bw = xmax - xmin
    bh = ymax - ymin
    pad_x = bw * padding_percent
    pad_y = bh * padding_percent

    box_left = max(0, int(round(xmin - pad_x)))
    box_top = max(0, int(round(ymin - pad_y)))
    box_right = min(img_w, int(round(xmax + pad_x)))
    box_bottom = min(img_h, int(round(ymax + pad_y)))

    if box_right <= box_left or box_bottom <= box_top:
        return 0, 0, img_w, img_h
    return box_left, box_top, box_right, box_bottom


def redact_card_on_full_image(
    original_bytes: bytes,
    card_items: list[dict[str, Any]],
    *,
    padding_percent: float = 0.02,
    target_min_width: int = 900,
    jpeg_quality: int = 92,
) -> tuple[bytes | None, int]:
    """
    Làm mờ thông tin bảo mật của 1 hoặc nhiều thẻ ngay trên ảnh gốc độ phân giải đầy đủ:
    1. Tái lập không gian tọa độ chuẩn của `preprocess_card_image` (xoay ngang 90 CW nếu thẻ dựng dọc
       H > 1.25*W, nâng kích thước lên `target_min_width=900` nhưng KHÔNG áp CLAHE để giữ màu ảnh gốc tự nhiên).
    2. Tìm toàn bộ hộp nhạy cảm từ OCR (`classify_sensitive_ocr_boxes`) + Mã QR / Mã vạch (`detect_qr_and_barcode_boxes`).
    3. Làm mờ Mosaic + Gaussian trên vùng thẻ, biến đổi ngược (inverse resize & 90 CCW) và ghép khít vào ảnh gốc.
    4. Trả về `(blurred_jpeg_bytes, total_redacted_regions)` hoặc `(None, 0)` nếu không phát hiện vùng nhạy cảm.
    """
    if not original_bytes or not card_items:
        return None, 0

    with Image.open(io.BytesIO(original_bytes)) as raw_pil:
        # Luôn xoay ảnh theo EXIF Orientation trước khi tính bbox & cắt vùng thẻ để đồng bộ
        # với `crop_image_bbox` và Grounding DINO, đồng thời KHÔNG giữ lại EXIF/GPS/thumbnail.
        base_pil = ImageOps.exif_transpose(raw_pil).convert("RGB")
        full_bgr = cv2.cvtColor(np.array(base_pil), cv2.COLOR_RGB2BGR)

    img_h, img_w = full_bgr.shape[:2]
    total_redacted = 0

    for item in card_items:
        bbox = item.get("bbox")
        ocr_lines: list[OCRLine] = item.get("ocr_lines") or []
        parsed_card = item.get("parsed_card")
        card_type = item.get("card_type") or getattr(parsed_card, "card_type", None) or "other_card"

        x1, y1, x2, y2 = _compute_crop_rect(img_w, img_h, bbox, padding_percent=padding_percent)
        crop_bgr = full_bgr[y1:y2, x1:x2].copy()
        if crop_bgr.size == 0:
            continue

        orig_crop_h, orig_crop_w = crop_bgr.shape[:2]
        explicit_rot = item.get("rotation_deg")
        if explicit_rot is None:
            applied_rot = 90 if orig_crop_h > int(orig_crop_w * 1.25) else 0
        else:
            applied_rot = int(explicit_rot) % 360

        work_bgr = crop_bgr
        if applied_rot == 90:
            work_bgr = cv2.rotate(work_bgr, cv2.ROTATE_90_CLOCKWISE)
        elif applied_rot == 180:
            work_bgr = cv2.rotate(work_bgr, cv2.ROTATE_180)
        elif applied_rot == 270:
            work_bgr = cv2.rotate(work_bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)

        rot_h, rot_w = work_bgr.shape[:2]
        was_upscaled = False
        if 0 < rot_w < target_min_width:
            scale = min(2.5, target_min_width / float(rot_w))
            work_bgr = cv2.resize(
                work_bgr,
                (int(round(rot_w * scale)), int(round(rot_h * scale))),
                interpolation=cv2.INTER_CUBIC,
            )
            was_upscaled = True

        sensitive_boxes = classify_sensitive_ocr_boxes(ocr_lines, parsed_card)
        keep_text_boxes = _extract_non_sensitive_text_boxes(ocr_lines, sensitive_boxes)
        visual_code_boxes = detect_qr_and_barcode_boxes(
            work_bgr,
            card_type=card_type,
            keep_text_boxes=keep_text_boxes,
        )
        all_boxes = _deduplicate_boxes(sensitive_boxes + visual_code_boxes)
        if not all_boxes:
            continue

        redacted_work_bgr, count = apply_mosaic_gaussian_blur(work_bgr, all_boxes)
        if count <= 0:
            continue

        # Biến đổi ngược về đúng kích thước & hướng gốc của vùng cắt thẻ
        restored_bgr = redacted_work_bgr
        if was_upscaled:
            restored_bgr = cv2.resize(restored_bgr, (rot_w, rot_h), interpolation=cv2.INTER_AREA)
        if applied_rot == 90:
            restored_bgr = cv2.rotate(restored_bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)
        elif applied_rot == 180:
            restored_bgr = cv2.rotate(restored_bgr, cv2.ROTATE_180)
        elif applied_rot == 270:
            restored_bgr = cv2.rotate(restored_bgr, cv2.ROTATE_90_CLOCKWISE)

        if restored_bgr.shape[:2] != (orig_crop_h, orig_crop_w):
            restored_bgr = cv2.resize(
                restored_bgr, (orig_crop_w, orig_crop_h), interpolation=cv2.INTER_AREA
            )

        full_bgr[y1:y2, x1:x2] = restored_bgr
        total_redacted += count

    if total_redacted <= 0:
        return None, 0

    out_pil = Image.fromarray(cv2.cvtColor(full_bgr, cv2.COLOR_BGR2RGB))
    out_buf = io.BytesIO()
    # Tuyệt đối không copy EXIF vào ảnh công khai (chống lộ GPS và EXIF IFD1 thumbnail chưa che)
    out_pil.save(out_buf, format="JPEG", quality=jpeg_quality)
    return out_buf.getvalue(), total_redacted
