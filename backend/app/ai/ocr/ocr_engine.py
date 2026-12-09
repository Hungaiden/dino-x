import base64
import io
import json
import logging
import os
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.ai.ocr.card_parser import OCRLine, ParsedCardInfo, parse_card_ocr_lines
from app.core.config import settings

logger = logging.getLogger(__name__)

# Chuỗi thuần số / ngày tháng / số thẻ ngân hàng (RapidOCR PP-OCRv4 đọc rất chuẩn trên chữ số in nổi)
_NUMERIC_OR_DATE_RE = re.compile(r"^[\d\s/\-.:]+$")
# Mã định danh chữ-số IN HOA không khoảng trắng (VD: B23DCAT201, BI5DCAT072, D23CQAT01-B, SE171234)
_ALNUM_CODE_RE = re.compile(r"^[A-Za-z0-9\-/]{6,18}$")
# Dãy số định danh dài gắn kèm trong dòng có nhãn (VD: 'IDumber.031198009876', 'Số/No: 791149379530')
_EMBEDDED_ID_DIGITS_RE = re.compile(r"(?<!\d)((?:\d{4}[\s\-]?){3}\d{4}|\d{9,12})(?!\d)")
# Ngày tháng chuẩn gắn trong dòng (hỗ trợ /, -, .) để ưu tiên số năm chính xác của RapidOCR khi VietOCR đọc mờ (1995 -> 1895)
_EMBEDDED_DATE_RE = re.compile(r"\b(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4})\b")


def preprocess_card_image(
    image_bytes: bytes,
    *,
    apply_clahe: bool = True,
    target_min_width: int = 900,
    auto_rotate_portrait: bool = True,
) -> np.ndarray:
    """
    Tiền xử lý ảnh thẻ trước khi đưa vào OCR:
    1. Tôn trọng hướng EXIF của ảnh chụp từ điện thoại.
    2. Tùy chọn xoay ngang 90° CW nếu ảnh thẻ đang bị dựng dọc (`H > 1.25 * W`) và `auto_rotate_portrait=True`.
    3. Nâng độ phân giải nếu ảnh crop quá nhỏ để không sót chữ nhỏ trên CCCD/Thẻ SV.
    4. Cân bằng tương phản cục bộ nhẹ (CLAHE trên kênh độ sáng L) hỗ trợ số thẻ dập nổi / thiếu sáng.
    """
    pil_img = Image.open(io.BytesIO(image_bytes))
    pil_img = ImageOps.exif_transpose(pil_img).convert("RGB")
    img_bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    h, w = img_bgr.shape[:2]
    if auto_rotate_portrait and h > int(w * 1.25):
        img_bgr = cv2.rotate(img_bgr, cv2.ROTATE_90_CLOCKWISE)
        h, w = img_bgr.shape[:2]

    if w < target_min_width and w > 0:
        scale = min(2.5, target_min_width / float(w))
        img_bgr = cv2.resize(
            img_bgr,
            (int(round(w * scale)), int(round(h * scale))),
            interpolation=cv2.INTER_CUBIC,
        )

    if apply_clahe:
        lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
        l_enhanced = clahe.apply(l_ch)
        enhanced_bgr = cv2.cvtColor(cv2.merge((l_enhanced, a_ch, b_ch)), cv2.COLOR_LAB2BGR)
        img_bgr = cv2.addWeighted(img_bgr, 0.55, enhanced_bgr, 0.45, 0)

    return img_bgr


def _should_rotate_portrait_from_raw(raw_result: list[Any] | None) -> bool:
    """
    Quyết định xem ảnh khổ dọc (`H > 1.25 * W`) có cần xoay ngang 90° CW hay không:
    - Nếu đa số khung chữ phát hiện ở góc 0° đã nằm ngang (`box_w > box_h * 1.2`) -> thẻ dọc tự nhiên
      (VD: thẻ SV ĐH Văn Lang, ĐH Văn Hiến), GIỮ NGUYÊN góc 0° (return False).
    - Nếu đa số khung chữ dựng đứng (`box_h > box_w * 1.2`) hoặc không đọc được ở góc 0° -> thẻ ngang
      bị chụp dựng dọc, XOAY 90° CW (return True).
    """
    if not raw_result:
        return True
    horiz = 0
    vert = 0
    for item in raw_result:
        if not item or len(item) < 3 or not item[0] or len(item[0]) < 4:
            continue
        xs = [float(pt[0]) for pt in item[0]]
        ys = [float(pt[1]) for pt in item[0]]
        bw = max(xs) - min(xs)
        bh = max(ys) - min(ys)
        if bw > bh * 1.2:
            horiz += 1
        elif bh > bw * 1.2:
            vert += 1
    if horiz == 0 and vert == 0:
        return True
    return vert > horiz


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]  # top-left
    rect[2] = pts[np.argmax(s)]  # bottom-right
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]  # top-right
    rect[3] = pts[np.argmax(diff)]  # bottom-left
    return rect


def crop_text_polygon(
    image_bgr: np.ndarray,
    polygon: list[list[float]],
    pad: int = 3,
) -> Image.Image:
    """Cắt và duỗi thẳng 1 dòng chữ theo đa giác 4 đỉnh (perspective crop) thành ảnh PIL RGB."""
    pts = np.array(polygon, dtype=np.float32)
    if pts.shape != (4, 2):
        h, w = image_bgr.shape[:2]
        x1 = max(0, int(np.min(pts[:, 0])) - pad)
        y1 = max(0, int(np.min(pts[:, 1])) - pad)
        x2 = min(w, int(np.max(pts[:, 0])) + pad)
        y2 = min(h, int(np.max(pts[:, 1])) + pad)
        crop = image_bgr[y1:y2, x1:x2]
    else:
        rect = _order_quad_points(pts)
        (tl, tr, br, bl) = rect
        width_top = float(np.linalg.norm(tr - tl))
        width_bot = float(np.linalg.norm(br - bl))
        max_w = max(8, int(round(max(width_top, width_bot))))

        height_left = float(np.linalg.norm(bl - tl))
        height_right = float(np.linalg.norm(br - tr))
        max_h = max(8, int(round(max(height_left, height_right))))

        dst = np.array(
            [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
            dtype=np.float32,
        )
        m = cv2.getPerspectiveTransform(rect, dst)
        crop = cv2.warpPerspective(
            image_bgr,
            m,
            (max_w, max_h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
        if crop.shape[0] > int(crop.shape[1] * 1.6):
            crop = cv2.rotate(crop, cv2.ROTATE_90_COUNTERCLOCKWISE)

    if crop.size == 0:
        raise ValueError("Empty text polygon crop.")

    if pad > 0:
        crop = cv2.copyMakeBorder(
            crop,
            pad,
            pad,
            pad,
            pad,
            cv2.BORDER_REPLICATE,
        )

    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    return Image.fromarray(rgb)


def sort_ocr_lines_reading_order(lines: list[OCRLine]) -> list[OCRLine]:
    """Sắp xếp các dòng OCR theo đúng thứ tự đọc tự nhiên (trên -> dưới, cùng dòng thì trái -> phải)."""
    if len(lines) <= 1:
        return list(lines)

    enriched: list[tuple[float, float, float, OCRLine]] = []
    for ln in lines:
        if ln.bbox and len(ln.bbox) >= 4:
            ys = [float(p[1]) for p in ln.bbox]
            xs = [float(p[0]) for p in ln.bbox]
            y_center = (min(ys) + max(ys)) / 2.0
            height = max(1.0, max(ys) - min(ys))
            x_min = min(xs)
        else:
            y_center, height, x_min = 0.0, 20.0, 0.0
        enriched.append((y_center, x_min, height, ln))

    enriched.sort(key=lambda item: (item[0], item[1]))
    avg_h = sum(item[2] for item in enriched) / len(enriched)
    row_tolerance = max(10.0, avg_h * 0.55)

    rows: list[list[tuple[float, float, float, OCRLine]]] = []
    for item in enriched:
        if not rows or abs(item[0] - rows[-1][0][0]) > row_tolerance:
            rows.append([item])
        else:
            rows[-1].append(item)

    ordered: list[OCRLine] = []
    for row in rows:
        row.sort(key=lambda item: item[1])
        ordered.extend(item[3] for item in row)
    return ordered


def merge_rapid_and_vietocr_text(
    rapid_text: str,
    rapid_conf: float,
    viet_text: str | None,
    viet_conf: float | None,
) -> tuple[str, float]:
    """
    Hợp nhất thông minh cấp độ token giữa RapidOCR (PP-OCRv4-rec) và VietOCR (vgg_seq2seq):
    1. Dòng thuần số / ngày tháng / số thẻ 16 số (conf >= 0.80) -> giữ RapidOCR.
    2. Mã chữ-số không dấu viết liền như MSSV/Mã lớp ('B23DCAT201', 'BI5DCAT072') với rapid_conf >= 0.82 -> giữ RapidOCR.
    3. Dòng có nhãn tiếng Anh/Việt đi kèm dãy số định danh 9-16 chữ số (VD: 'IDumber.031198009876' vs 'ID number:001198009876')
       với rapid_conf >= 0.80 -> giữ phần nhãn của VietOCR nhưng thay thế dãy số chính xác từ RapidOCR!
    4. Các dòng chữ tiếng Việt thông thường (họ tên, tên trường, địa chỉ) -> ưu tiên VietOCR để chuẩn dấu.
    """
    r_text = (rapid_text or "").strip()
    v_text = (viet_text or "").strip()

    if not v_text:
        return r_text, float(rapid_conf)
    if not r_text:
        return v_text, float(viet_conf if viet_conf is not None else 0.85)

    digit_count = sum(ch.isdigit() for ch in r_text)
    alpha_count = sum(ch.isalpha() for ch in r_text)

    # 1. Dòng thuần chữ số / ngày tháng / 16 số thẻ
    if _NUMERIC_OR_DATE_RE.match(r_text) and digit_count >= 4 and rapid_conf >= 0.80:
        return r_text, float(rapid_conf)

    # 2. Mã chữ-số viết liền không khoảng trắng (MSSV dạng B23DCAT201, BI5DCAT072, SE171234)
    if (
        _ALNUM_CODE_RE.match(r_text)
        and digit_count >= 2
        and alpha_count >= 1
        and rapid_conf >= 0.82
        and rapid_conf >= float(viet_conf or 0.0)
    ):
        return r_text, float(rapid_conf)

    # 3. Dòng có nhãn + dãy số định danh dài 9-16 chữ số (VD: 'IDumber.031198009876')
    if rapid_conf >= 0.80:
        r_match = _EMBEDDED_ID_DIGITS_RE.search(r_text)
        if r_match:
            rapid_digits = r_match.group(1)
            v_match = _EMBEDDED_ID_DIGITS_RE.search(v_text)
            if v_match:
                if v_match.group(1) != rapid_digits:
                    merged_text = (
                        v_text[: v_match.start(1)] + rapid_digits + v_text[v_match.end(1) :]
                    )
                    return merged_text, float(rapid_conf)
            else:
                return r_text, float(rapid_conf)

        # Bảo toàn chuỗi ngày tháng từ RapidOCR nếu RapidOCR đọc được năm hợp lệ 19xx/20xx còn VietOCR đọc nhầm thành 18xx
        r_date = _EMBEDDED_DATE_RE.search(r_text)
        if r_date and rapid_conf >= 0.85:
            r_year = int(r_date.group(1)[-4:])
            v_date = _EMBEDDED_DATE_RE.search(v_text)
            if 1930 <= r_year <= 2060 and (not v_date or int(v_date.group(1)[-4:]) < 1930):
                if v_date:
                    merged_date = (
                        v_text[: v_date.start(1)] + r_date.group(1) + v_text[v_date.end(1) :]
                    )
                    return merged_date, float(rapid_conf)
                return r_text, float(rapid_conf)

    # 4. Văn bản tiếng Việt có dấu (họ tên, địa chỉ, tên trường) -> ưu tiên VietOCR
    eff_v_conf = float(viet_conf) if viet_conf is not None and viet_conf > 0 else float(rapid_conf)
    merged_conf = round((eff_v_conf * 0.65 + float(rapid_conf) * 0.35), 4)
    return v_text, merged_conf


def _ensure_pillow_antialias_compat() -> None:
    """Pillow >= 10 bỏ thuộc tính Image.ANTIALIAS mà vietocr 0.3.x còn tham chiếu."""
    if not hasattr(Image, "ANTIALIAS") and hasattr(Image, "Resampling"):
        Image.ANTIALIAS = Image.Resampling.LANCZOS  # type: ignore[attr-defined]


_VIETOCR_GDRIVE_MIRRORS: dict[str, str] = {
    "vgg_seq2seq": "https://drive.google.com/uc?id=1nTKlEog9YFK74kPyX0qLwCWi60_YHHk4",
}


def _resolve_vietocr_weights_dir() -> Path:
    configured = os.environ.get("OCR_VIETOCR_WEIGHTS_DIR", "").strip()
    if configured:
        return Path(configured)
    # backend/app/ai/ocr/ocr_engine.py -> parents[3] == backend/
    return Path(__file__).resolve().parents[3] / "ocr_service" / "weights"


def build_vietocr_config(
    vietocr_weights: str,
    device: str,
    *,
    weights_dir: Path | None = None,
    config_path: str | Path | None = None,
    weights_path: str | Path | None = None,
) -> Any:
    """
    Nạp cấu hình và trọng số VietOCR ưu tiên offline từ thư mục local (`backend/ocr_service/weights/`).
    Tránh phụ thuộc hoàn toàn vào domain `vocr.vn` khi chứng chỉ SSL hết hạn.
    """
    from vietocr.tool.config import Cfg

    base_dir = weights_dir if weights_dir is not None else _resolve_vietocr_weights_dir()
    explicit_cfg = (
        str(config_path)
        if config_path is not None
        else os.environ.get("OCR_VIETOCR_CONFIG_PATH", "").strip()
    )
    explicit_pth = (
        str(weights_path)
        if weights_path is not None
        else os.environ.get("OCR_VIETOCR_WEIGHTS_PATH", "").strip()
    )

    cfg_file = Path(explicit_cfg) if explicit_cfg else base_dir / f"{vietocr_weights}.yml"
    pth_file = Path(explicit_pth) if explicit_pth else base_dir / f"{vietocr_weights}.pth"

    if cfg_file.is_file():
        logger.info("Loading VietOCR config offline from %s", cfg_file)
        cfg = Cfg.load_config_from_file(str(cfg_file))
    else:
        cfg = Cfg.load_config_from_name(vietocr_weights)

    if not pth_file.is_file() and vietocr_weights in _VIETOCR_GDRIVE_MIRRORS:
        try:
            import gdown

            pth_file.parent.mkdir(parents=True, exist_ok=True)
            mirror_url = _VIETOCR_GDRIVE_MIRRORS[vietocr_weights]
            logger.info("Downloading VietOCR weights from official mirror to %s...", pth_file)
            gdown.download(mirror_url, str(pth_file), quiet=False)
        except Exception as dl_err:
            logger.warning("Could not download VietOCR weights from mirror: %s", dl_err)

    if pth_file.is_file():
        logger.info("Using local VietOCR weights: %s", pth_file)
        cfg["weights"] = str(pth_file)

    cfg["cnn"]["pretrained"] = False
    cfg["device"] = device
    cfg["predictor"]["beamsearch"] = False
    return cfg


class CardOCREngine:
    """
    Pipeline OCR lai 2 tầng hỗ trợ 3 chế độ (OCR_PROVIDER):
    - "remote": Gọi HTTP sang OCR Microservice container (RapidOCR PP-OCRv4 + VietOCR vgg_seq2seq).
    - "local": Chạy trực tiếp in-process (dùng cho unit test hoặc dev không Docker).
    - "hybrid": Ưu tiên gọi OCR Microservice; tự động fallback về local RapidOCR nếu service offline.
    """

    def __init__(
        self,
        *,
        rapid_ocr: Any | None = None,
        viet_ocr: Any | None = None,
        use_vietocr: bool = True,
        vietocr_weights: str | None = None,
        device: str | None = None,
        provider: str | None = None,
        ocr_service_url: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self._rapid_ocr = rapid_ocr
        self._viet_ocr = viet_ocr
        self._use_vietocr = use_vietocr
        self._vietocr_weights = vietocr_weights or settings.OCR_VIETOCR_WEIGHTS
        self._device = device or settings.OCR_DEVICE
        self._vietocr_failed = False
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._thread_local = threading.local()

        if provider is not None:
            resolved_provider = provider.strip().lower()
        elif rapid_ocr is not None or viet_ocr is not None:
            resolved_provider = "local"
        else:
            resolved_provider = settings.OCR_PROVIDER.strip().lower()

        if resolved_provider not in {"remote", "local", "hybrid"}:
            logger.warning("Unknown OCR_PROVIDER '%s', falling back to 'hybrid'", resolved_provider)
            resolved_provider = "hybrid"

        self.provider = resolved_provider
        self.ocr_service_url = (ocr_service_url or settings.OCR_SERVICE_URL).rstrip("/")
        self.timeout_seconds = (
            float(timeout_seconds)
            if timeout_seconds is not None
            else float(settings.OCR_TIMEOUT_SECONDS)
        )

    def _get_rapid_ocr(self) -> Any:
        if self._rapid_ocr is None:
            with self._load_lock:
                if self._rapid_ocr is None:
                    from rapidocr_onnxruntime import RapidOCR

                    logger.info("Loading RapidOCR (PP-OCRv4 ONNX) engine...")
                    self._rapid_ocr = RapidOCR()
        return self._rapid_ocr

    def _get_viet_ocr(self) -> Any | None:
        if not self._use_vietocr or self._vietocr_failed:
            return None
        if self._viet_ocr is None:
            with self._load_lock:
                if self._viet_ocr is None and not self._vietocr_failed:
                    try:
                        _ensure_pillow_antialias_compat()
                        from vietocr.tool.predictor import Predictor

                        logger.info(
                            "Loading VietOCR (%s on %s)...",
                            self._vietocr_weights,
                            self._device,
                        )
                        cfg = build_vietocr_config(self._vietocr_weights, self._device)
                        self._viet_ocr = Predictor(cfg)
                    except Exception as err:
                        logger.warning(
                            "VietOCR unavailable, falling back to RapidOCR only: %s", err
                        )
                        self._vietocr_failed = True
                        return None
        return self._viet_ocr

    def _extract_lines_remote(
        self,
        image_bytes: bytes,
        *,
        apply_clahe: bool = True,
    ) -> list[OCRLine]:
        """Gửi ảnh thẻ dạng base64 tới OCR Microservice (`POST /v1/ocr/lines`)."""
        endpoint = f"{self.ocr_service_url}/v1/ocr/lines"
        payload = json.dumps(
            {
                "image_base64": base64.b64encode(image_bytes).decode("ascii"),
                "apply_clahe": apply_clahe,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                raw_body = resp.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            raise RuntimeError(f"OCR service request failed ({endpoint}): {err}") from err

        try:
            data = json.loads(raw_body)
        except json.JSONDecodeError as err:
            raise RuntimeError(f"OCR service returned invalid JSON ({endpoint}): {err}") from err

        if data.get("status") != "success" or not isinstance(data.get("lines"), list):
            raise RuntimeError(f"OCR service returned unexpected payload: {data}")

        lines: list[OCRLine] = []
        for item in data["lines"]:
            text = str(item.get("text", "")).strip()
            if not text:
                continue
            conf = float(item.get("confidence", 0.0))
            bbox_raw = item.get("bbox") or []
            bbox = [[float(pt[0]), float(pt[1])] for pt in bbox_raw]
            lines.append(OCRLine(text=text, confidence=conf, bbox=bbox))
        raw_rot = data.get("rotation_deg")
        self._thread_local.last_rotation_deg = int(raw_rot) if raw_rot is not None else None
        return lines

    def _extract_lines_local(
        self,
        image_bytes: bytes,
        *,
        apply_clahe: bool = True,
    ) -> list[OCRLine]:
        """Chạy OCR cục bộ in-process (RapidOCR + optional VietOCR) với tự nhận diện hướng thẻ dọc."""
        img_bgr = preprocess_card_image(
            image_bytes,
            apply_clahe=apply_clahe,
            auto_rotate_portrait=False,
        )
        is_portrait = img_bgr.shape[0] > int(img_bgr.shape[1] * 1.25)
        rotation_deg = 0

        rapid = self._get_rapid_ocr()
        viet = self._get_viet_ocr()
        ocr_lines: list[OCRLine] = []

        with self._infer_lock:
            raw_result, _ = rapid(img_bgr)
            if is_portrait and _should_rotate_portrait_from_raw(raw_result):
                rotated_bgr = preprocess_card_image(
                    image_bytes,
                    apply_clahe=apply_clahe,
                    auto_rotate_portrait=True,
                )
                rotated_raw, _ = rapid(rotated_bgr)
                if rotated_raw:
                    img_bgr = rotated_bgr
                    raw_result = rotated_raw
                    rotation_deg = 90

            self._thread_local.last_rotation_deg = rotation_deg
            if not raw_result:
                return []

            for item in raw_result:
                if not item or len(item) < 3:
                    continue
                bbox_raw, rapid_text, rapid_conf = item[0], str(item[1]), float(item[2])
                bbox = [[float(pt[0]), float(pt[1])] for pt in bbox_raw]

                viet_text: str | None = None
                viet_conf: float | None = None
                if viet is not None:
                    try:
                        line_pil = crop_text_polygon(img_bgr, bbox)
                        pred = viet.predict(line_pil, return_prob=True)
                        if isinstance(pred, tuple) and len(pred) == 2:
                            viet_text, viet_conf = str(pred[0]), float(pred[1])
                        else:
                            viet_text, viet_conf = str(pred), rapid_conf
                    except Exception as line_err:
                        logger.debug("VietOCR failed on line '%s': %s", rapid_text, line_err)

                final_text, final_conf = merge_rapid_and_vietocr_text(
                    rapid_text=rapid_text,
                    rapid_conf=rapid_conf,
                    viet_text=viet_text,
                    viet_conf=viet_conf,
                )
                if final_text:
                    ocr_lines.append(OCRLine(text=final_text, confidence=final_conf, bbox=bbox))

        return sort_ocr_lines_reading_order(ocr_lines)

    def extract_lines(
        self,
        image_bytes: bytes,
        *,
        apply_clahe: bool = True,
    ) -> list[OCRLine]:
        """Phát hiện và nhận dạng toàn bộ dòng chữ từ ảnh thẻ (bytes)."""
        self._thread_local.last_rotation_deg = None
        if self.provider == "local":
            return self._extract_lines_local(image_bytes, apply_clahe=apply_clahe)

        if self.provider == "remote":
            return self._extract_lines_remote(image_bytes, apply_clahe=apply_clahe)

        # Hybrid mode: ưu tiên OCR microservice (có đủ VietOCR), fallback local khi offline
        try:
            return self._extract_lines_remote(image_bytes, apply_clahe=apply_clahe)
        except Exception as err:
            logger.warning(
                "OCR microservice unavailable (%s), falling back to local OCR engine.",
                err,
            )
            return self._extract_lines_local(image_bytes, apply_clahe=apply_clahe)

    def extract_card(
        self,
        image_bytes: bytes,
        *,
        post_title: str | None = None,
        post_description: str | None = None,
        apply_clahe: bool = True,
    ) -> ParsedCardInfo:
        """Chạy trọn gói OCR + bóc tách cấu trúc & che PII cho 1 ảnh thẻ."""
        lines = self.extract_lines(image_bytes, apply_clahe=apply_clahe)
        rotation_deg = getattr(self._thread_local, "last_rotation_deg", None)
        return parse_card_ocr_lines(
            lines,
            post_title=post_title,
            post_description=post_description,
            rotation_deg=rotation_deg,
        )


card_ocr_engine = CardOCREngine()
