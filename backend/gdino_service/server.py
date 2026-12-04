import os

os.environ["MPLBACKEND"] = "Agg"

import base64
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
DEFAULT_SWINT_CKPT_NAME = "groundingdino_swint_ogc_mmdet-822d7e9d.pth"
DEFAULT_SWINT_CKPT_URL = (
    "https://download.openmmlab.com/mmdetection/v3.0/grounding_dino/"
    "groundingdino_swint_ogc_mmdet-822d7e9d.pth"
)
MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB safety cap
_infer_lock = threading.Lock()


def _ensure_default_checkpoint_if_missing(ckpt_path: str) -> None:
    """Downloads the default pre-trained Swin-T OGC checkpoint on fresh clones when missing."""
    target = Path(ckpt_path)
    if target.exists() and target.stat().st_size > 0:
        return
    if target.name != DEFAULT_SWINT_CKPT_NAME:
        return
    if not _env_flag("GDINO_AUTO_DOWNLOAD", default=True):
        return

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = target.with_suffix(target.suffix + ".tmp")
    logger.info(
        "Default Grounding DINO checkpoint missing at %s; downloading from %s ...",
        target,
        DEFAULT_SWINT_CKPT_URL,
    )
    try:
        req = urllib.request.Request(
            DEFAULT_SWINT_CKPT_URL, headers={"User-Agent": "GDINO-Service/1.0"}
        )
        with urllib.request.urlopen(req, timeout=300) as resp, open(tmp_target, "wb") as out:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        os.replace(tmp_target, target)
        logger.info("Downloaded Grounding DINO checkpoint to %s", target)
    except Exception:
        if tmp_target.exists():
            try:
                tmp_target.unlink()
            except OSError:
                pass
        raise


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
    default_ckpt = WEIGHTS_DIR / "groundingdino_swint_ogc_mmdet-822d7e9d.pth"
    return str(env_cfg or default_cfg), str(env_ckpt or default_ckpt)


class DetectRequest(BaseModel):
    image: str = Field(..., description="Image URL, data:image base64 URI, or local file path")
    prompt: str = Field(..., description="Dot-separated English object prompt")
    bbox_threshold: float = Field(default=0.25, ge=0.01, le=0.99)


class DetectedItem(BaseModel):
    category: str
    score: float
    bbox: list[float]


class DetectResponse(BaseModel):
    status: str = "success"
    objects: list[DetectedItem]


def _env_flag(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _prepare_image_file(image_input: str) -> tuple[str, bool]:
    """
    Returns (local_image_path, is_temp_file) from base64 data URI (default safe mode).
    Remote URL fetching and local filesystem paths are disabled by default to prevent
    SSRF and arbitrary file reads unless explicitly enabled via env flags.
    """
    raw = (image_input or "").strip()
    if not raw:
        raise ValueError("Empty image input.")

    if raw.startswith("data:image/") and ";base64," in raw:
        b64_part = raw.split(";base64,", 1)[1]
        try:
            img_bytes = base64.b64decode(b64_part, validate=True)
        except Exception as exc:
            raise ValueError("Invalid base64 image data URI.") from exc
        if not img_bytes or len(img_bytes) > MAX_IMAGE_BYTES:
            raise ValueError("Image payload is empty or exceeds maximum allowed size.")
        tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
        try:
            tmp.write(img_bytes)
            tmp.close()
            return tmp.name, True
        except Exception:
            tmp.close()
            if os.path.exists(tmp.name):
                os.remove(tmp.name)
            raise

    if raw.startswith(("http://", "https://")):
        if not _env_flag("GDINO_ALLOW_REMOTE_URLS", default=False):
            raise ValueError(
                "Remote image URL fetching is disabled for security; send base64 data URI instead."
            )
        req = urllib.request.Request(raw, headers={"User-Agent": "GDINO-Service/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            img_bytes = resp.read(MAX_IMAGE_BYTES + 1)
        if not img_bytes or len(img_bytes) > MAX_IMAGE_BYTES:
            raise ValueError("Remote image is empty or exceeds maximum allowed size.")
        tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
        try:
            tmp.write(img_bytes)
            tmp.close()
            return tmp.name, True
        except Exception:
            tmp.close()
            if os.path.exists(tmp.name):
                os.remove(tmp.name)
            raise

    if _env_flag("GDINO_ALLOW_LOCAL_PATHS", default=False):
        local_p = Path(raw)
        if local_p.exists() and local_p.is_file():
            return str(local_p), False

    # Fallback: try decoding as raw base64
    try:
        img_bytes = base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise ValueError(f"Unsupported or disallowed image source: {raw[:80]}") from exc
    if not img_bytes or len(img_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("Decoded image payload is empty or exceeds maximum allowed size.")
    tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
    try:
        tmp.write(img_bytes)
        tmp.close()
        return tmp.name, True
    except Exception:
        tmp.close()
        if os.path.exists(tmp.name):
            os.remove(tmp.name)
        raise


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
    _ensure_default_checkpoint_if_missing(ckpt_path)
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
    model_loaded = getattr(app.state, "inferencer", None) is not None
    if not model_loaded:
        raise HTTPException(status_code=503, detail="Grounding DINO model is not loaded.")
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
