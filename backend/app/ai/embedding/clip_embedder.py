import io
import logging
import os
import threading
from pathlib import Path

import numpy as np
from PIL import Image

# Windows không hỗ trợ symlink nếu không bật Developer Mode -> huggingface_hub chỉ cảnh báo, vẫn chạy bình thường.
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

logger = logging.getLogger(__name__)

# Model CLIP ViT-B/32 (phần vision) chạy bằng ONNX Runtime qua fastembed.
# Đầu ra: vector 512 chiều -> khớp với cột object_embeddings.image_embedding = Vector(512)
CLIP_MODEL_NAME = "Qdrant/clip-ViT-B-32-vision"
EMBEDDING_DIM = 512

# Lưu cache model trong thư mục backend/.cache/fastembed để không phải tải lại
# (mặc định fastembed lưu ở thư mục Temp của hệ điều hành, có thể bị xoá).
_DEFAULT_CACHE_DIR = Path(__file__).resolve().parents[3] / ".cache" / "fastembed"


def resolve_fastembed_cache_dir() -> Path:
    """Ưu tiên biến môi trường FASTEMBED_CACHE_PATH (ví dụ Docker volume), fallback backend/.cache/fastembed."""
    env_cache = os.environ.get("FASTEMBED_CACHE_PATH", "").strip()
    if env_cache:
        return Path(env_cache)
    return _DEFAULT_CACHE_DIR


def l2_normalize(vector, eps: float = 1e-12) -> list[float]:
    """
    Chuẩn hoá L2 một vector: v / ||v||_2 -> độ dài (norm) = 1.
    Khi mọi vector đều có norm = 1 thì cosine similarity = dot product,
    giúp tìm kiếm tương đồng bằng pgvector chính xác và nhanh hơn.
    """
    arr = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(arr))
    if norm < eps:
        raise ValueError("Embedding vector has zero norm.")
    return (arr / norm).tolist()


class ClipEmbedder:
    """
    Bộ sinh image embedding dùng CLIP ViT-B/32.
    - Lazy-load: model chỉ được tải khi lần đầu cần dùng (không làm chậm lúc khởi động server).
    - Thread-safe: dùng lock để tránh tải model nhiều lần khi có nhiều background task song song.
    """

    def __init__(
        self,
        model_name: str = CLIP_MODEL_NAME,
        cache_dir: Path | str | None = None,
    ):
        self.model_name = model_name
        self.cache_dir = Path(cache_dir) if cache_dir is not None else resolve_fastembed_cache_dir()
        self._model = None
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()

    def _get_model(self):
        if self._model is None:
            with self._load_lock:
                if self._model is None:
                    from fastembed import ImageEmbedding

                    self.cache_dir.mkdir(parents=True, exist_ok=True)
                    logger.info(
                        "Loading CLIP model '%s' (cache: %s)...", self.model_name, self.cache_dir
                    )
                    self._model = ImageEmbedding(
                        model_name=self.model_name, cache_dir=str(self.cache_dir)
                    )
                    logger.info("CLIP model '%s' loaded.", self.model_name)
        return self._model

    def embed_image_bytes(self, image_bytes: bytes) -> list[float]:
        """
        Nhận bytes của ảnh (ảnh crop vật thể) -> trả về vector 512 float đã chuẩn hoá L2.
        Vector chuẩn hoá L2 giúp cosine similarity = dot product (dùng cho pgvector ở bước 4).
        """
        if not image_bytes:
            raise ValueError("image_bytes is empty.")

        with Image.open(io.BytesIO(image_bytes)) as img:
            rgb_img = img.convert("RGB")

        model = self._get_model()
        with self._infer_lock:
            raw = next(iter(model.embed([rgb_img])))

        vector = np.asarray(raw, dtype=np.float32).reshape(-1)
        if vector.shape[0] != EMBEDDING_DIM:
            raise ValueError(
                f"Unexpected embedding dim {vector.shape[0]}, expected {EMBEDDING_DIM}."
            )

        return l2_normalize(vector)


clip_embedder = ClipEmbedder()
