import os

os.environ["MPLBACKEND"] = "Agg"

import base64
import binascii
import glob
import logging
import tempfile
import threading
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger("gdino_service")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

SERVICE_DIR = Path(__file__).resolve().parent
WEIGHTS_DIR = SERVICE_DIR / "weights"
MMDET_DIR = Path(os.environ.get("MMDET_DIR", str(SERVICE_DIR / "mmdetection")))
DEFAULT_CKPT_FILENAME = "groundingdino_swint_ogc_mmdet-822d7e9d.pth"
DEFAULT_CKPT_URL = (
    "https://download.openmmlab.com/mmdetection/v3.0/grounding_dino/"
    "groundingdino_swint_ogc_mmdet-822d7e9d.pth"
)

MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB
_MAX_BASE64_CHARS = (MAX_IMAGE_BYTES * 4 // 3) + 1024
_infer_lock = threading.Lock()


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def resolve_model_paths() -> tuple[str, str]:
    """
    Resolves MMDetection config and checkpoint paths with priority:
    1. Explicit environment variables (GDINO_CONFIG_PATH, GDINO_WEIGHTS_PATH).
    2. Fine-tuned checkpoint dropped into gdino_service/weights/ (from Google Colab).
    3. Default Pre-trained Swin-T OGC checkpoint in gdino_service/weights/.
    """
    env_cfg = os.environ.get("GDINO_CONFIG_PATH", "").strip()
    env_ckpt = os.environ.get("GDINO_WEIGHTS_PATH", "").strip()
    if env_cfg and env_ckpt:
        return env_cfg, env_ckpt

    finetune_cfg = WEIGHTS_DIR / "grounding_dino_finetune_colab.py"
    finetune_ckpts = sorted(glob.glob(str(WEIGHTS_DIR / "best_coco_*.pth")))
    if not finetune_ckpts and (WEIGHTS_DIR / "best_model.pth").exists():
        finetune_ckpts = [str(WEIGHTS_DIR / "best_model.pth")]

    if finetune_cfg.exists() and finetune_ckpts:
        logger.info("Using FINE-TUNED Grounding DINO model: %s", finetune_ckpts[-1])
        return str(finetune_cfg), finetune_ckpts[-1]

    default_cfg = (
        MMDET_DIR / "configs" / "grounding_dino" / "grounding_dino_swin-t_finetune_8xb2_20e_cat.py"
    )
    default_ckpt = WEIGHTS_DIR / DEFAULT_CKPT_FILENAME
    return str(env_cfg or default_cfg), str(env_ckpt or default_ckpt)


def ensure_checkpoint_exists(ckpt_path: str) -> str:
    """
    Ensures the Grounding DINO checkpoint exists locally.
    When missing and GDINO_AUTO_DOWNLOAD=true (default), downloads atomically (.tmp -> os.replace).
    """
    target = Path(ckpt_path)
    if target.is_file() and target.stat().st_size > 0:
        return str(target)

    if not _env_flag("GDINO_AUTO_DOWNLOAD", default=True):
        raise FileNotFoundError(
            f"Grounding DINO checkpoint missing at {target} and GDINO_AUTO_DOWNLOAD is disabled."
        )

    download_url = os.environ.get("GDINO_WEIGHTS_URL", "").strip()
    if not download_url and target.name == DEFAULT_CKPT_FILENAME:
        download_url = DEFAULT_CKPT_URL
    if not download_url:
        raise FileNotFoundError(
            f"Grounding DINO checkpoint missing at {target}. Set GDINO_WEIGHTS_URL or mount the weights file."
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(target.suffix + ".tmp")
    logger.info("Downloading Grounding DINO weights from %s -> %s ...", download_url, target)
    try:
        req = urllib.request.Request(download_url, headers={"User-Agent": "GDINO-Service/1.0"})
        with urllib.request.urlopen(req, timeout=300) as resp, open(tmp_path, "wb") as out:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        os.replace(tmp_path, target)
        logger.info("Downloaded Grounding DINO checkpoint to %s", target)
        return str(target)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


class DetectRequest(BaseModel):
    image: str = Field(..., description="data:image base64 URI or raw base64 image payload")
    prompt: str = Field(..., description="Dot-separated English object prompt")
    bbox_threshold: float = Field(default=0.25, ge=0.01, le=0.99)


class DetectedItem(BaseModel):
    category: str
    score: float
    bbox: list[float]


class DetectResponse(BaseModel):
    status: str = "success"
    objects: list[DetectedItem]


def _write_temp_image(img_bytes: bytes) -> str:
    if not img_bytes:
        raise ValueError("Empty image payload.")
    if len(img_bytes) > MAX_IMAGE_BYTES:
        raise ValueError(f"Image payload exceeds maximum size of {MAX_IMAGE_BYTES} bytes.")

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            tmp_path = tmp.name
            tmp.write(img_bytes)
        return tmp_path
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


def _decode_base64_image(b64_payload: str) -> bytes:
    cleaned = "".join(b64_payload.split())
    if not cleaned:
        raise ValueError("Empty base64 image payload.")
    if len(cleaned) > _MAX_BASE64_CHARS:
        raise ValueError(f"Encoded image payload exceeds maximum size of {MAX_IMAGE_BYTES} bytes.")
    try:
        img_bytes = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid base64 image payload.") from exc
    if not img_bytes:
        raise ValueError("Decoded image payload is empty.")
    if len(img_bytes) > MAX_IMAGE_BYTES:
        raise ValueError(f"Image payload exceeds maximum size of {MAX_IMAGE_BYTES} bytes.")
    return img_bytes


def _prepare_image_file(image_input: str) -> tuple[str, bool]:
    """
    Returns (local_image_path, is_temp_file) from base64 image data.
    Remote URL fetching and local filesystem paths are disabled by default to prevent SSRF/LFI
    unless explicitly opted in via `GDINO_ALLOW_REMOTE_URLS=true` / `GDINO_ALLOW_LOCAL_PATHS=true`.
    """
    raw = (image_input or "").strip()
    if not raw:
        raise ValueError("Missing image payload.")

    if raw.startswith("data:image/") and ";base64," in raw:
        b64_part = raw.split(";base64,", 1)[1]
        img_bytes = _decode_base64_image(b64_part)
        return _write_temp_image(img_bytes), True

    if raw.startswith(("http://", "https://")):
        if not _env_flag("GDINO_ALLOW_REMOTE_URLS", default=False):
            raise ValueError(
                "Remote image URLs are disabled on GDINO service; send base64 image data instead."
            )
        req = urllib.request.Request(raw, headers={"User-Agent": "GDINO-Service/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            img_bytes = resp.read(MAX_IMAGE_BYTES + 1)
        return _write_temp_image(img_bytes), True

    if _env_flag("GDINO_ALLOW_LOCAL_PATHS", default=False):
        local_p = Path(raw)
        if local_p.is_file():
            return str(local_p), False

    # Fallback: accept raw base64 image payload only
    try:
        img_bytes = _decode_base64_image(raw)
        return _write_temp_image(img_bytes), True
    except ValueError as exc:
        raise ValueError(f"Unsupported or invalid image input: {raw[:80]}") from exc


def format_gdino_prompt(prompt: str) -> tuple[str, list[str]]:
    """Normalizes dot-separated prompt for MMDetection Grounding DINO."""
    entities = [part.strip() for part in prompt.replace(".", " . ").split(".") if part.strip()]
    if not entities:
        entities = ["object"]
    clean_prompt = " . ".join(entities) + " ."
    return clean_prompt, entities


@asynccontextmanager
async def lifespan(app: FastAPI):
    import torch
    from mmdet.apis import DetInferencer

    cfg_path, ckpt_path = resolve_model_paths()
    ckpt_path = ensure_checkpoint_exists(ckpt_path)
    device = os.environ.get("GDINO_DEVICE") or ("cuda:0" if torch.cuda.is_available() else "cpu")

    logger.info("Loading Grounding DINO on device=%s ...", device)
    logger.info("  Config     : %s", cfg_path)
    logger.info("  Checkpoint : %s", ckpt_path)

    app.state.device = device
    app.state.config_path = cfg_path
    app.state.weights_path = ckpt_path
    app.state.inferencer = DetInferencer(model=cfg_path, weights=ckpt_path, device=device)
    logger.info("✅ Grounding DINO service is ready on %s!", device)
    yield


app = FastAPI(
    title="Grounding DINO Local Detection Microservice",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
def health_check() -> dict[str, Any]:
    if getattr(app.state, "inferencer", None) is None:
        raise HTTPException(status_code=503, detail="Grounding DINO model is not loaded yet.")
    return {
        "status": "ok",
        "model_loaded": True,
        "device": getattr(app.state, "device", "unknown"),
        "config_path": getattr(app.state, "config_path", ""),
        "weights_path": getattr(app.state, "weights_path", ""),
    }


@app.post("/v1/detect", response_model=DetectResponse)
def detect_objects(req: DetectRequest) -> DetectResponse:
    inferencer = getattr(app.state, "inferencer", None)
    if inferencer is None:
        raise HTTPException(status_code=503, detail="Grounding DINO model is not loaded yet.")

    clean_prompt, entities = format_gdino_prompt(req.prompt)
    local_path: str | None = None
    is_temp = False

    try:
        local_path, is_temp = _prepare_image_file(req.image)
        with _infer_lock:
            res = inferencer(
                inputs=local_path,
                texts=clean_prompt,
                pred_score_thr=req.bbox_threshold,
                custom_entities=True,
            )
        pred = res["predictions"][0]
        bboxes = pred.get("bboxes", [])
        scores = pred.get("scores", [])
        labels = pred.get("labels", [])

        items: list[DetectedItem] = []
        for box, sc, lbl in zip(bboxes, scores, labels, strict=False):
            score_val = float(sc)
            if score_val < req.bbox_threshold:
                continue
            lbl_idx = int(lbl)
            category_name = entities[lbl_idx] if 0 <= lbl_idx < len(entities) else entities[0]
            coords = [round(float(v), 2) for v in box[:4]]
            items.append(
                DetectedItem(
                    category=category_name,
                    score=round(score_val, 4),
                    bbox=coords,
                )
            )

        return DetectResponse(status="success", objects=items)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Grounding DINO inference failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    finally:
        if is_temp and local_path and os.path.exists(local_path):
            try:
                os.remove(local_path)
            except OSError:
                pass
