from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_OCR_HASH_SALT = "dino-x-card-ocr-salt-v1"
_DEFAULT_JWT_SECRET_KEY = "dino-x-dev-secret-change-in-production"


class Settings(BaseSettings):
    APP_ENV: str = "development"  # "development" | "production" | "test"
    CORS_ORIGINS: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"
    )
    DATABASE_URL: str

    # Supabase S3-Compatible Object Storage (falls back to legacy MINIO_* env vars if set)
    STORAGE_ENDPOINT: str | None = None
    STORAGE_ACCESS_KEY: str | None = None
    STORAGE_SECRET_KEY: str | None = None
    STORAGE_BUCKET: str | None = None
    STORAGE_REGION: str | None = None
    STORAGE_SECURE: bool | None = None

    # Legacy env variable fallbacks (kept for backward compatibility with existing .env)
    MINIO_ENDPOINT: str = ""
    MINIO_ACCESS_KEY: str = ""
    MINIO_SECRET_KEY: str = ""
    MINIO_BUCKET: str = "lost-and-found"
    MINIO_REGION: str = "ap-southeast-1"
    MINIO_SECURE: bool = True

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

    # Card OCR Configuration (Microservice RapidOCR + VietOCR / Local Fallback)
    OCR_ENABLED: bool = True
    OCR_PROVIDER: str = "hybrid"  # "remote" | "local" | "hybrid"
    OCR_SERVICE_URL: str = "http://127.0.0.1:8002"
    OCR_TIMEOUT_SECONDS: float = 30.0
    OCR_HASH_SALT: str = _DEFAULT_OCR_HASH_SALT
    OCR_VIETOCR_WEIGHTS: str = "vgg_seq2seq"
    OCR_DEVICE: str = "cpu"

    # Async AI Job Queue Configuration (Redis + RQ Worker)
    QUEUE_BACKEND: str = "auto"  # "redis" | "background_tasks" | "auto"
    REDIS_URL: str = "redis://127.0.0.1:6379/0"
    AI_QUEUE_NAME: str = "ai_pipeline"
    AI_JOB_TIMEOUT_SECONDS: int = 300
    AI_JOB_MAX_RETRIES: int = 3

    # Authentication & JWT Configuration
    JWT_SECRET_KEY: str = _DEFAULT_JWT_SECRET_KEY
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def resolved_cors_origins(self) -> list[str]:
        origins = [o.strip() for o in (self.CORS_ORIGINS or "").split(",") if o.strip()]
        return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]

    @model_validator(mode="after")
    def _validate_production_security(self) -> "Settings":
        if (self.APP_ENV or "").strip().lower() == "production":
            if self.JWT_SECRET_KEY == _DEFAULT_JWT_SECRET_KEY or len(self.JWT_SECRET_KEY) < 32:
                raise ValueError(
                    "APP_ENV=production yêu cầu JWT_SECRET_KEY khác mặc định và dài ít nhất 32 ký tự."
                )
            if self.OCR_HASH_SALT == _DEFAULT_OCR_HASH_SALT or len(self.OCR_HASH_SALT) < 16:
                raise ValueError(
                    "APP_ENV=production yêu cầu OCR_HASH_SALT khác mặc định và dài ít nhất 16 ký tự."
                )
            if "*" in self.resolved_cors_origins:
                raise ValueError(
                    "APP_ENV=production không cho phép CORS_ORIGINS='*' khi bật allow_credentials."
                )
        return self

    @property
    def resolved_storage_endpoint(self) -> str:
        return (self.STORAGE_ENDPOINT or self.MINIO_ENDPOINT).strip()

    @property
    def resolved_storage_access_key(self) -> str:
        return self.STORAGE_ACCESS_KEY or self.MINIO_ACCESS_KEY

    @property
    def resolved_storage_secret_key(self) -> str:
        return self.STORAGE_SECRET_KEY or self.MINIO_SECRET_KEY

    @property
    def resolved_storage_bucket(self) -> str:
        return self.STORAGE_BUCKET or self.MINIO_BUCKET

    @property
    def resolved_storage_region(self) -> str:
        return self.STORAGE_REGION or self.MINIO_REGION

    @property
    def resolved_storage_secure(self) -> bool:
        if self.STORAGE_SECURE is not None:
            return self.STORAGE_SECURE
        return self.MINIO_SECURE


settings = Settings()
