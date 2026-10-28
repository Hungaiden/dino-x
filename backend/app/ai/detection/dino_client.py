import logging
import time
from typing import Any

from dds_cloudapi_sdk import Client, Config
from dds_cloudapi_sdk.tasks.base import TaskStatus
from dds_cloudapi_sdk.tasks.v2_task import V2Task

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


class DinoClient:
    def __init__(
        self,
        token: str | None = None,
        model: str | None = None,
        bbox_threshold: float | None = None,
        iou_threshold: float | None = None,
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

        if not self.token:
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
    ) -> list[DinoDetectionResult]:
        """
        Calls DINO-X detection API with the specified prompt and image.
        Returns standardized list of DinoDetectionResult objects.
        Supports bounded retries for network resilience.
        """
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

                # Parse and normalize result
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
                    time.sleep(1.5 * attempt)

        raise RuntimeError(f"DINO-X detection failed after {max_retries} attempts: {last_error}")


dino_client = DinoClient()
