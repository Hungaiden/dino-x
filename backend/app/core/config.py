from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str

    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "lost-and-found"
    MINIO_REGION: str = "ap-southeast-1"
    MINIO_SECURE: bool = False

    # Object Detection Provider Configuration ("grounding_dino" | "dinox" | "hybrid")
    DETECTION_PROVIDER: str = "grounding_dino"
    GDINO_SERVICE_URL: str = "http://127.0.0.1:8001"
    GDINO_TIMEOUT_SECONDS: float = 30.0

    # DINO-X API Configuration (Dormant fallback)
    DINOX_API_TOKEN: str = ""
    DINOX_API_TOKENS: str = ""
    DINOX_MODEL: str = "DINO-X-1.0"
    DINOX_BBOX_THRESHOLD: float = 0.25
    DINOX_IOU_THRESHOLD: float = 0.8

    # Card OCR Configuration (RapidOCR PP-OCRv4 ONNX + VietOCR)
    OCR_ENABLED: bool = True
    OCR_HASH_SALT: str = "dino-x-card-ocr-salt-v1"
    OCR_VIETOCR_WEIGHTS: str = "vgg_seq2seq"
    OCR_DEVICE: str = "cpu"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = Settings()
