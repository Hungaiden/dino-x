import base64
import binascii
import io
import logging
import os
import re
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from fastapi import FastAPI, HTTPException
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

logger = logging.getLogger("ocr_service")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

_NUMERIC_OR_DATE_RE = re.compile(r"^[\d\s/\-.:]+$")
_ALNUM_CODE_RE = re.compile(r"^[A-Za-z0-9\-/]{6,18}$")
_EMBEDDED_ID_DIGITS_RE = re.compile(r"(?<!\d)((?:\d{4}[\s\-]?){3}\d{4}|\d{9,12})(?!\d)")
_EMBEDDED_DATE_RE = re.compile(r"\b(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4})\b")


class OCRLinesRequest(BaseModel):
    image_base64: str = Field(..., description="Base64-encoded card image bytes (or data URI)")
    apply_clahe: bool = Field(default=True, description="Apply CLAHE contrast enhancement")


class OCRLineItem(BaseModel):
    text: str
    confidence: float
    bbox: list[list[float]]


class OCRLinesResponse(BaseModel):
    status: str = "success"
    vietocr_used: bool
    elapsed_ms: float
    rotation_deg: int = 0
    lines: list[OCRLineItem]


def _ensure_pillow_antialias_compat() -> None:
    if not hasattr(Image, "ANTIALIAS") and hasattr(Image, "Resampling"):
        Image.ANTIALIAS = Image.Resampling.LANCZOS  # type: ignore[attr-defined]


def decode_base64_image(raw_value: str) -> bytes:
    cleaned = (raw_value or "").strip()
    if not cleaned:
        raise ValueError("Empty image_base64 payload.")
    if cleaned.startswith("data:image/") and ";base64," in cleaned:
        cleaned = cleaned.split(";base64,", 1)[1]
    try:
        return base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid base64 image string.") from exc


def preprocess_card_image(
    image_bytes: bytes,
    *,
    apply_clahe: bool = True,
    target_min_width: int = 900,
    auto_rotate_portrait: bool = True,
) -> np.ndarray:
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
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def crop_text_polygon(
    image_bgr: np.ndarray,
    polygon: list[list[float]],
    pad: int = 3,
) -> Image.Image:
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
        max_w = max(
            8, int(round(max(float(np.linalg.norm(tr - tl)), float(np.linalg.norm(br - bl)))))
        )
        max_h = max(
            8, int(round(max(float(np.linalg.norm(bl - tl)), float(np.linalg.norm(br - tr)))))
        )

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
        crop = cv2.copyMakeBorder(crop, pad, pad, pad, pad, cv2.BORDER_REPLICATE)

    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    return Image.fromarray(rgb)


def merge_rapid_and_vietocr_text(
    rapid_text: str,
    rapid_conf: float,
    viet_text: str | None,
    viet_conf: float | None,
) -> tuple[str, float]:
    r_text = (rapid_text or "").strip()
    v_text = (viet_text or "").strip()

    if not v_text:
        return r_text, float(rapid_conf)
    if not r_text:
        return v_text, float(viet_conf if viet_conf is not None else 0.85)

    digit_count = sum(ch.isdigit() for ch in r_text)
    alpha_count = sum(ch.isalpha() for ch in r_text)

    if _NUMERIC_OR_DATE_RE.match(r_text) and digit_count >= 4 and rapid_conf >= 0.80:
        return r_text, float(rapid_conf)

    if (
        _ALNUM_CODE_RE.match(r_text)
        and digit_count >= 2
        and alpha_count >= 1
        and rapid_conf >= 0.82
        and rapid_conf >= float(viet_conf or 0.0)
    ):
        return r_text, float(rapid_conf)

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

    eff_v_conf = float(viet_conf) if viet_conf is not None and viet_conf > 0 else float(rapid_conf)
    merged_conf = round((eff_v_conf * 0.65 + float(rapid_conf) * 0.35), 4)
    return v_text, merged_conf


def sort_ocr_lines_reading_order(lines: list[OCRLineItem]) -> list[OCRLineItem]:
    if len(lines) <= 1:
        return list(lines)

    enriched: list[tuple[float, float, float, OCRLineItem]] = []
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

    rows: list[list[tuple[float, float, float, OCRLineItem]]] = []
    for item in enriched:
        if not rows or abs(item[0] - rows[-1][0][0]) > row_tolerance:
            rows.append([item])
        else:
            rows[-1].append(item)

    ordered: list[OCRLineItem] = []
    for row in rows:
        row.sort(key=lambda item: item[1])
        ordered.extend(item[3] for item in row)
    return ordered


_VIETOCR_GDRIVE_MIRRORS: dict[str, str] = {
    "vgg_seq2seq": "https://drive.google.com/uc?id=1nTKlEog9YFK74kPyX0qLwCWi60_YHHk4",
}


def _resolve_vietocr_weights_dir() -> Path:
    configured = os.environ.get("OCR_VIETOCR_WEIGHTS_DIR", "").strip()
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent / "weights"


def _build_vietocr_config(vietocr_weights: str, device: str) -> Any:
    """
    Nạp cấu hình và trọng số VietOCR ưu tiên 100% offline từ thư mục local (`weights/`).
    Tránh phụ thuộc hoàn toàn vào domain `vocr.vn` (thường lỗi chứng chỉ SSL).
    """
    from vietocr.tool.config import Cfg

    weights_dir = _resolve_vietocr_weights_dir()
    explicit_cfg = os.environ.get("OCR_VIETOCR_CONFIG_PATH", "").strip()
    explicit_pth = os.environ.get("OCR_VIETOCR_WEIGHTS_PATH", "").strip()

    cfg_path = Path(explicit_cfg) if explicit_cfg else weights_dir / f"{vietocr_weights}.yml"
    pth_path = Path(explicit_pth) if explicit_pth else weights_dir / f"{vietocr_weights}.pth"

    if cfg_path.is_file():
        logger.info("Loading VietOCR config offline from %s", cfg_path)
        cfg = Cfg.load_config_from_file(str(cfg_path))
    else:
        logger.info("Local VietOCR config %s not found; falling back to remote Cfg", cfg_path)
        cfg = Cfg.load_config_from_name(vietocr_weights)

    if not pth_path.is_file() and vietocr_weights in _VIETOCR_GDRIVE_MIRRORS:
        try:
            import gdown

            pth_path.parent.mkdir(parents=True, exist_ok=True)
            mirror_url = _VIETOCR_GDRIVE_MIRRORS[vietocr_weights]
            logger.info("Downloading VietOCR weights from official mirror to %s...", pth_path)
            gdown.download(mirror_url, str(pth_path), quiet=False)
        except Exception as dl_err:
            logger.warning("Could not download VietOCR weights from mirror: %s", dl_err)

    if pth_path.is_file():
        logger.info("Using local VietOCR weights: %s", pth_path)
        cfg["weights"] = str(pth_path)

    cfg["cnn"]["pretrained"] = False
    cfg["device"] = device
    cfg["predictor"]["beamsearch"] = False
    return cfg


def _load_models() -> tuple[Any, Any | None, str, str]:
    from rapidocr_onnxruntime import RapidOCR

    vietocr_weights = os.environ.get("OCR_VIETOCR_WEIGHTS", "vgg_seq2seq").strip() or "vgg_seq2seq"
    device = os.environ.get("OCR_DEVICE", "cpu").strip() or "cpu"

    logger.info("Loading RapidOCR (PP-OCRv4 ONNX)...")
    rapid = RapidOCR()

    viet = None
    try:
        _ensure_pillow_antialias_compat()
        from vietocr.tool.predictor import Predictor

        logger.info("Loading VietOCR (%s on %s)...", vietocr_weights, device)
        cfg = _build_vietocr_config(vietocr_weights, device)
        viet = Predictor(cfg)
        logger.info("VietOCR loaded successfully!")
    except Exception as err:
        logger.warning("VietOCR unavailable, continuing with RapidOCR only: %s", err)

    return rapid, viet, vietocr_weights, device


@asynccontextmanager
async def lifespan(app: FastAPI):
    rapid, viet, weights, device = _load_models()
    app.state.rapid_ocr = rapid
    app.state.viet_ocr = viet
    app.state.vietocr_weights = weights
    app.state.device = device
    app.state.infer_lock = threading.Lock()
    logger.info("Card OCR microservice is ready (device=%s, vietocr=%s)", device, viet is not None)
    yield


app = FastAPI(
    title="Card OCR Microservice (RapidOCR + VietOCR)",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
def health_check() -> dict[str, Any]:
    if getattr(app.state, "rapid_ocr", None) is None:
        raise HTTPException(status_code=503, detail="RapidOCR engine is not loaded yet.")
    return {
        "status": "ok",
        "rapidocr_loaded": True,
        "vietocr_loaded": getattr(app.state, "viet_ocr", None) is not None,
        "vietocr_weights": getattr(app.state, "vietocr_weights", "vgg_seq2seq"),
        "device": getattr(app.state, "device", "cpu"),
    }


@app.post("/v1/ocr/lines", response_model=OCRLinesResponse)
def extract_ocr_lines(req: OCRLinesRequest) -> OCRLinesResponse:
    rapid = getattr(app.state, "rapid_ocr", None)
    if rapid is None:
        raise HTTPException(status_code=503, detail="RapidOCR engine is not loaded yet.")

    try:
        image_bytes = decode_base64_image(req.image_base64)
        img_bgr = preprocess_card_image(
            image_bytes,
            apply_clahe=req.apply_clahe,
            auto_rotate_portrait=False,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid image payload: {exc}") from exc

    started = time.perf_counter()
    is_portrait = img_bgr.shape[0] > int(img_bgr.shape[1] * 1.25)
    rotation_deg = 0
    infer_lock = getattr(app.state, "infer_lock", None)
    if infer_lock is None:
        infer_lock = threading.Lock()
        app.state.infer_lock = infer_lock
    try:
        with infer_lock:
            raw_result, _ = rapid(img_bgr)
            if is_portrait and _should_rotate_portrait_from_raw(raw_result):
                rotated_bgr = preprocess_card_image(
                    image_bytes,
                    apply_clahe=req.apply_clahe,
                    auto_rotate_portrait=True,
                )
                rotated_raw, _ = rapid(rotated_bgr)
                if rotated_raw:
                    img_bgr = rotated_bgr
                    raw_result = rotated_raw
                    rotation_deg = 90

            viet = getattr(app.state, "viet_ocr", None)
            ocr_lines: list[OCRLineItem] = []

            if raw_result:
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
                        ocr_lines.append(
                            OCRLineItem(
                                text=final_text,
                                confidence=round(float(final_conf), 4),
                                bbox=bbox,
                            )
                        )

        ordered = sort_ocr_lines_reading_order(ocr_lines)
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return OCRLinesResponse(
            status="success",
            vietocr_used=viet is not None,
            elapsed_ms=elapsed_ms,
            rotation_deg=rotation_deg,
            lines=ordered,
        )
    except Exception as exc:
        logger.exception("OCR inference failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
