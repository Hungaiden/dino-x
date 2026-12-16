import json
import logging
import time
import urllib.error
import urllib.request
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)


class DinoDetectionResult:
    def __init__(self, category: str, score: float, bbox: list[float]):
        self.category = category
        self.score = score
        self.bbox = bbox

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "score": round(float(self.score), 4),
            "bbox": [round(float(coord), 2) for coord in self.bbox],
        }

    def __repr__(self) -> str:
        return f"DinoDetectionResult(category='{self.category}', score={self.score:.3f}, bbox={self.bbox})"


def _valid_bbox_coords(
    bbox: list[float] | tuple[float, ...] | None,
) -> tuple[float, float, float, float] | None:
    if not bbox or len(bbox) != 4:
        return None
    x1, y1, x2, y2 = (float(v) for v in bbox)
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def _bbox_area(coords: tuple[float, float, float, float] | None) -> float:
    if coords is None:
        return 0.0
    return (coords[2] - coords[0]) * (coords[3] - coords[1])


def _intersection_area(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    return (ix2 - ix1) * (iy2 - iy1)


def deduplicate_detections(
    detections: list[DinoDetectionResult],
    *,
    iou_threshold: float = 0.50,
    containment_threshold: float = 0.75,
) -> list[DinoDetectionResult]:
    """
    Khử trùng lặp bounding boxes không phân biệt nhãn (class-agnostic):
    1. Gộp/loại các box chồng lấn nhau (IoU >= iou_threshold), giữ box score cao nhất.
    2. Loại các sub-box nằm lọt bên trong box lớn hợp lệ (IoS >= containment_threshold)
       để tránh cắt rời góc/logo (VD: 'BỘ GTVT' trên GPLX) thành vật thể riêng.
    """
    if len(detections) <= 1:
        return list(detections)

    indexed = [(det, _valid_bbox_coords(getattr(det, "bbox", None))) for det in detections]
    indexed.sort(
        key=lambda item: (float(item[0].score), _bbox_area(item[1])),
        reverse=True,
    )

    # Bước 1: Class-agnostic IoU NMS
    nms_kept: list[tuple[Any, tuple[float, float, float, float] | None]] = []
    for cand_det, cand_coords in indexed:
        if cand_coords is None:
            nms_kept.append((cand_det, cand_coords))
            continue
        cand_area = _bbox_area(cand_coords)
        is_dup = False
        for _, kept_coords in nms_kept:
            if kept_coords is None:
                continue
            inter = _intersection_area(cand_coords, kept_coords)
            if inter <= 0.0:
                continue
            union = cand_area + _bbox_area(kept_coords) - inter
            if union > 0.0 and (inter / union) >= iou_threshold:
                is_dup = True
                break
        if not is_dup:
            nms_kept.append((cand_det, cand_coords))

    # Bước 2: Suppress sub-boxes nằm lọt bên trong box lớn hơn
    final_kept: list[Any] = []
    for i, (small_det, small_coords) in enumerate(nms_kept):
        if small_coords is None:
            final_kept.append(small_det)
            continue
        small_area = _bbox_area(small_coords)
        small_score = float(small_det.score)
        is_subsumed = False
        for j, (large_det, large_coords) in enumerate(nms_kept):
            if i == j or large_coords is None:
                continue
            large_area = _bbox_area(large_coords)
            if large_area <= small_area:
                continue
            inter = _intersection_area(small_coords, large_coords)
            ios = inter / small_area if small_area > 0.0 else 0.0
            if ios < containment_threshold:
                continue
            large_score = float(large_det.score)
            if large_score >= small_score or (
                large_score >= 0.40
                and (small_score - large_score) <= 0.15
                and ios >= 0.85
                and large_area >= 2.5 * small_area
            ):
                is_subsumed = True
                break
        if not is_subsumed:
            final_kept.append(small_det)

    final_kept.sort(key=lambda det: float(det.score), reverse=True)
    return final_kept


class DinoClient:
    def __init__(
        self,
        token: str | None = None,
        model: str | None = None,
        bbox_threshold: float | None = None,
        iou_threshold: float | None = None,
        provider: str | None = None,
        gdino_service_url: str | None = None,
        gdino_timeout: float | None = None,
    ):
        tokens_str = getattr(settings, "DINOX_API_TOKENS", "")
        if tokens_str:
            self.tokens = [t.strip() for t in tokens_str.split(",") if t.strip()]
        elif settings.DINOX_API_TOKEN:
            self.tokens = [settings.DINOX_API_TOKEN.strip()]
        else:
            self.tokens = []

        self.token = token or (self.tokens[0] if self.tokens else "")
        self.model = model or settings.DINOX_MODEL
        self.bbox_threshold = (
            bbox_threshold if bbox_threshold is not None else settings.DINOX_BBOX_THRESHOLD
        )
        self.iou_threshold = (
            iou_threshold if iou_threshold is not None else settings.DINOX_IOU_THRESHOLD
        )

        self.provider = (
            provider or getattr(settings, "DETECTION_PROVIDER", "grounding_dino")
        ).lower()
        self.gdino_service_url = (
            gdino_service_url or getattr(settings, "GDINO_SERVICE_URL", "http://127.0.0.1:8001")
        ).rstrip("/")
        self.gdino_timeout = (
            gdino_timeout
            if gdino_timeout is not None
            else float(getattr(settings, "GDINO_TIMEOUT_SECONDS", 30.0))
        )

        if self.provider == "dinox" and not self.token:
            logger.warning("DINOX_API_TOKEN is not configured in settings/environment.")

    def rotate_token(self) -> str:
        """Rotates to the next available token if multiple tokens exist."""
        if not self.tokens or len(self.tokens) <= 1:
            return self.token
        try:
            curr_idx = self.tokens.index(self.token)
            next_idx = (curr_idx + 1) % len(self.tokens)
        except ValueError:
            next_idx = 0
        self.token = self.tokens[next_idx]
        logger.info("Rotated DINO-X token to index %d (%s...)", next_idx, self.token[:6])
        return self.token

    def detect_objects(
        self,
        image_url_or_base64: str,
        prompt_text: str,
        max_retries: int = 2,
        *,
        local_only: bool = False,
    ) -> list[DinoDetectionResult]:
        """
        local_only overrides the provider and disables cloud fallback for this request.
        Dispatches object detection according to the configured DETECTION_PROVIDER:
        - 'grounding_dino' (default): Calls local Grounding DINO Microservice (:8001).
        - 'hybrid': Calls local Grounding DINO first; falls back to DINO-X if offline or 0 objects.
        - 'dinox': Calls DINO-X Cloud API.
        """
        if local_only or self.provider == "grounding_dino":
            results = self._detect_via_grounding_dino(
                image_url_or_base64=image_url_or_base64,
                prompt_text=prompt_text,
                max_retries=max_retries,
            )
            return deduplicate_detections(results)

        if self.provider == "hybrid":
            try:
                results = self._detect_via_grounding_dino(
                    image_url_or_base64=image_url_or_base64,
                    prompt_text=prompt_text,
                    max_retries=max_retries,
                )
                if results or not self.token:
                    return deduplicate_detections(results)
                logger.info(
                    "Grounding DINO returned 0 objects; falling back to DINO-X Cloud API..."
                )
            except Exception as gdino_err:
                if not self.token:
                    raise
                logger.warning(
                    "Grounding DINO service unavailable (%s); falling back to DINO-X Cloud API.",
                    gdino_err,
                )
            results = self._detect_via_dinox(
                image_url_or_base64=image_url_or_base64,
                prompt_text=prompt_text,
                max_retries=max_retries,
            )
            return deduplicate_detections(results)

        results = self._detect_via_dinox(
            image_url_or_base64=image_url_or_base64,
            prompt_text=prompt_text,
            max_retries=max_retries,
        )
        return deduplicate_detections(results)

    def _detect_via_grounding_dino(
        self,
        image_url_or_base64: str,
        prompt_text: str,
        max_retries: int = 2,
    ) -> list[DinoDetectionResult]:
        """Calls the local MMDetection Grounding DINO microservice (:8001/v1/detect) with backoff retries."""
        endpoint = f"{self.gdino_service_url}/v1/detect"
        payload = json.dumps(
            {
                "image": image_url_or_base64,
                "prompt": prompt_text,
                "bbox_threshold": self.bbox_threshold,
            }
        ).encode("utf-8")

        attempts = max(1, int(max_retries))
        last_err: Exception | None = None
        data: dict[str, Any] = {}

        for attempt in range(1, attempts + 1):
            req = urllib.request.Request(
                endpoint,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.gdino_timeout) as resp:
                    raw_body = resp.read().decode("utf-8")
                    data = json.loads(raw_body)
                last_err = None
                break
            except urllib.error.HTTPError as err:
                last_err = err
                # Không retry lỗi 4xx từ phía client (ảnh hỏng/quá lớn)
                if 400 <= err.code < 500:
                    raise RuntimeError(
                        f"Grounding DINO service rejected request ({err.code}) at {endpoint}: {err}"
                    ) from err
                logger.warning(
                    "Grounding DINO HTTP %d attempt %d/%d failed: %s",
                    err.code,
                    attempt,
                    attempts,
                    err,
                )
            except (urllib.error.URLError, TimeoutError, OSError) as err:
                last_err = err
                logger.warning(
                    "Grounding DINO attempt %d/%d failed: %s",
                    attempt,
                    attempts,
                    err,
                )
            if attempt < attempts:
                time.sleep(1.0 * attempt)

        if last_err is not None:
            raise RuntimeError(
                f"Cannot connect to Grounding DINO service at {endpoint} ({last_err}). "
                "Run 'cd backend && make run-gdino' to start the local service."
            ) from last_err

        raw_objects = data.get("objects", [])
        normalized_results: list[DinoDetectionResult] = []
        for obj in raw_objects:
            bbox = obj.get("bbox", [])
            category = obj.get("category", "")
            score = float(obj.get("score", 0.0))
            if len(bbox) == 4 and score >= self.bbox_threshold:
                normalized_results.append(
                    DinoDetectionResult(category=category, score=score, bbox=bbox)
                )

        logger.info(
            "Grounding DINO detection completed. Prompt: '%s', Found %d objects.",
            prompt_text,
            len(normalized_results),
        )
        return normalized_results

    def _detect_via_dinox(
        self,
        image_url_or_base64: str,
        prompt_text: str,
        max_retries: int = 2,
    ) -> list[DinoDetectionResult]:
        """Calls DINO-X Cloud API with bounded retries (Dormant/Fallback provider)."""
        if not self.token:
            raise ValueError(
                "DINO-X API token is missing. Please check DINOX_API_TOKEN in backend/.env."
            )

        api_path = "/v2/task/dinox/detection"
        api_body = {
            "model": self.model,
            "image": image_url_or_base64,
            "prompt": {"type": "text", "text": prompt_text},
            "targets": ["bbox"],
            "bbox_threshold": self.bbox_threshold,
            "iou_threshold": self.iou_threshold,
        }

        from dds_cloudapi_sdk import Client, Config
        from dds_cloudapi_sdk.tasks.base import TaskStatus
        from dds_cloudapi_sdk.tasks.v2_task import V2Task

        config = Config(self.token)
        client = Client(config)

        last_error = None
        for attempt in range(1, max_retries + 1):
            try:
                task = V2Task(api_path=api_path, api_body=api_body)
                client.run_task(task)

                if task.status != TaskStatus.Success:
                    error_msg = (
                        f"DINO-X task failed with status {task.status}. Result: {task.result}"
                    )
                    logger.error(error_msg)
                    raise RuntimeError(error_msg)

                result = task.result or {}
                raw_objects = result.get("objects", [])
                normalized_results: list[DinoDetectionResult] = []

                for obj in raw_objects:
                    bbox = obj.get("bbox", [])
                    category = obj.get("category", "")
                    score = obj.get("score", 0.0)

                    if len(bbox) == 4 and score >= self.bbox_threshold:
                        normalized_results.append(
                            DinoDetectionResult(category=category, score=score, bbox=bbox)
                        )

                logger.info(
                    "DINO-X detection completed. Prompt: '%s', Found %d objects.",
                    prompt_text,
                    len(normalized_results),
                )
                return normalized_results

            except Exception as e:
                last_error = e
                logger.warning(
                    "DINO-X API attempt %d/%d failed: %s",
                    attempt,
                    max_retries,
                    str(e),
                )
                if attempt < max_retries:
                    prev_token = self.token
                    new_token = self.rotate_token()
                    if new_token and new_token != prev_token:
                        config = Config(new_token)
                        client = Client(config)
                    time.sleep(1.5 * attempt)

        raise RuntimeError(f"DINO-X detection failed after {max_retries} attempts: {last_error}")


dino_client = DinoClient()
