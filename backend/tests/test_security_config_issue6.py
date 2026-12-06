import pytest
from pydantic import ValidationError
from starlette.middleware.cors import CORSMiddleware

from app.core.config import Settings
from app.main import app

_DUMMY_DB = "postgresql+psycopg://user:pass@localhost:5432/testdb"
_STRONG_JWT = "a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2"
_STRONG_SALT = "prod-ocr-salt-2026-secure"


def test_production_rejects_default_or_short_jwt_secret():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DATABASE_URL=_DUMMY_DB,
            APP_ENV="production",
            JWT_SECRET_KEY="dino-x-dev-secret-change-in-production",
            OCR_HASH_SALT=_STRONG_SALT,
            CORS_ORIGINS="https://timlai.example.com",
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DATABASE_URL=_DUMMY_DB,
            APP_ENV="prod",
            JWT_SECRET_KEY="too-short-secret",
            OCR_HASH_SALT=_STRONG_SALT,
            CORS_ORIGINS="https://timlai.example.com",
        )


def test_production_rejects_default_or_short_ocr_hash_salt():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DATABASE_URL=_DUMMY_DB,
            APP_ENV="production",
            JWT_SECRET_KEY=_STRONG_JWT,
            OCR_HASH_SALT="dino-x-card-ocr-salt-v1",
            CORS_ORIGINS="https://timlai.example.com",
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DATABASE_URL=_DUMMY_DB,
            APP_ENV="production",
            JWT_SECRET_KEY=_STRONG_JWT,
            OCR_HASH_SALT="short-salt",
            CORS_ORIGINS="https://timlai.example.com",
        )


def test_production_rejects_wildcard_or_empty_cors_origins():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DATABASE_URL=_DUMMY_DB,
            APP_ENV="production",
            JWT_SECRET_KEY=_STRONG_JWT,
            OCR_HASH_SALT=_STRONG_SALT,
            CORS_ORIGINS="*",
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            DATABASE_URL=_DUMMY_DB,
            APP_ENV="production",
            JWT_SECRET_KEY=_STRONG_JWT,
            OCR_HASH_SALT=_STRONG_SALT,
            CORS_ORIGINS=" , ",
        )


def test_valid_production_and_development_settings_and_cors_middleware():
    prod = Settings(
        _env_file=None,
        DATABASE_URL=_DUMMY_DB,
        APP_ENV="production",
        JWT_SECRET_KEY=_STRONG_JWT,
        OCR_HASH_SALT=_STRONG_SALT,
        CORS_ORIGINS="https://timlai.example.com, https://admin.timlai.example.com ",
    )
    assert prod.resolved_cors_origins == [
        "https://timlai.example.com",
        "https://admin.timlai.example.com",
    ]

    dev = Settings(_env_file=None, DATABASE_URL=_DUMMY_DB)
    assert dev.APP_ENV == "development"
    assert "http://localhost:5173" in dev.resolved_cors_origins

    # Kiểm chứng CORSMiddleware trên FastAPI app không dùng allow_origins=["*"] kèm allow_credentials=True
    cors_mw = next((m for m in app.user_middleware if m.cls is CORSMiddleware), None)
    assert cors_mw is not None
    origins = cors_mw.kwargs.get("allow_origins", [])
    assert not ("*" in origins and cors_mw.kwargs.get("allow_credentials") is True)
    assert "http://localhost:5173" in origins
