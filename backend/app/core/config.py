from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_JWT_SECRET_KEY = "dino-x-dev-secret-change-in-production"
_DEFAULT_OCR_HASH_SALT = "dino-x-card-ocr-salt-v1"
_DEFAULT_DEV_CORS_ORIGINS = (
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"
)


class Settings(BaseSettings):
    APP_ENV: str = "development"
    CORS_ORIGINS: str = _DEFAULT_DEV_CORS_ORIGINS
    DATABASE_URL: str

    # Supabase S3-Compatible Object Storage
    STORAGE_ENDPOINT: str = ""
    STORAGE_ACCESS_KEY: str = ""
    STORAGE_SECRET_KEY: str = ""
    STORAGE_BUCKET: str = "lost-and-found"
    STORAGE_PRIVATE_BUCKET: str | None = None
    STORAGE_PRESIGNED_EXPIRE_SECONDS: int = 900
    STORAGE_REGION: str = "ap-southeast-1"
    STORAGE_SECURE: bool = True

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
    CARD_UPLOAD_VALIDATION_ENABLED: bool = False
    CARD_UPLOAD_MIN_OCR_CONFIDENCE: float = 0.70
    CARD_UPLOAD_VALIDATION_SCOPE: str = "found"  # "found" | "all" | "off"

    # Async AI Job Queue Configuration (Redis + RQ Worker)
    QUEUE_BACKEND: str = "auto"  # "redis" | "background_tasks" | "auto"
    REDIS_URL: str = "redis://127.0.0.1:6379/0"
    AI_QUEUE_NAME: str = "ai_pipeline"
    AI_JOB_TIMEOUT_SECONDS: int = 300
    AI_JOB_MAX_RETRIES: int = 3
    AI_WORKER_SIMPLE: bool = True

    # Authentication & JWT Configuration
    JWT_SECRET_KEY: str = _DEFAULT_JWT_SECRET_KEY
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def resolved_storage_endpoint(self) -> str:
        return self.STORAGE_ENDPOINT.strip()

    @property
    def resolved_storage_access_key(self) -> str:
        return self.STORAGE_ACCESS_KEY

    @property
    def resolved_storage_secret_key(self) -> str:
        return self.STORAGE_SECRET_KEY

    @property
    def resolved_storage_bucket(self) -> str:
        return self.STORAGE_BUCKET

    @property
    def resolved_storage_private_bucket(self) -> str | None:
        val = (self.STORAGE_PRIVATE_BUCKET or "").strip()
        return val or None

    @property
    def resolved_storage_region(self) -> str:
        return self.STORAGE_REGION

    @property
    def resolved_storage_secure(self) -> bool:
        return self.STORAGE_SECURE

    @property
    def resolved_cors_origins(self) -> list[str]:
        return [origin.strip() for origin in (self.CORS_ORIGINS or "").split(",") if origin.strip()]

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        env = (self.APP_ENV or "development").strip().lower()
        if env in {"prod", "production"}:
            jwt_key = (self.JWT_SECRET_KEY or "").strip()
            if jwt_key == _DEFAULT_JWT_SECRET_KEY or len(jwt_key) < 32:
                raise ValueError(
                    "Production yêu cầu JWT_SECRET_KEY riêng (khác giá trị mặc định và >= 32 ký tự)."
                )
            ocr_salt = (self.OCR_HASH_SALT or "").strip()
            if ocr_salt == _DEFAULT_OCR_HASH_SALT or len(ocr_salt) < 16:
                raise ValueError(
                    "Production yêu cầu OCR_HASH_SALT riêng (khác giá trị mặc định và >= 16 ký tự)."
                )
            origins = self.resolved_cors_origins
            if not origins or "*" in origins:
                raise ValueError(
                    "Production yêu cầu cấu hình CORS_ORIGINS rõ ràng và không được chứa '*'."
                )
        return self


settings = Settings()
