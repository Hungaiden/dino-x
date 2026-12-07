from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from botocore.exceptions import ClientError
from redis import Redis
from sqlalchemy import create_engine, text

from alembic import command
from tests.integration.safety import validate_test_database_url, validate_test_redis_url

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def _resolve_validated_test_urls() -> tuple[str, str]:
    raw_db_url = os.environ.get("TEST_DATABASE_URL", "")
    raw_redis_url = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6389/0")
    try:
        validated_db_url = validate_test_database_url(raw_db_url)
        validated_redis_url = validate_test_redis_url(raw_redis_url)
    except ValueError as exc:
        pytest.exit(str(exc), returncode=2)
    return validated_db_url, validated_redis_url


class InMemoryS3Client:
    """In-memory stand-in for boto3 S3 client so real S3Storage helpers execute without network."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def head_bucket(self, Bucket: str) -> dict[str, Any]:
        return {"Bucket": Bucket}

    def upload_fileobj(
        self,
        file_obj: io.BytesIO | Any,
        bucket: str,
        key: str,
        ExtraArgs: dict[str, Any] | None = None,
    ) -> None:
        _ = ExtraArgs
        file_obj.seek(0)
        self.objects[(bucket, key)] = file_obj.read()

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        payload = self.objects.get((Bucket, Key))
        if payload is None:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey", "Message": f"Missing {(Bucket, Key)}"}},
                "GetObject",
            )
        return {"Body": io.BytesIO(payload)}

    def delete_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        self.objects.pop((Bucket, Key), None)
        return {}

    def generate_presigned_url(
        self,
        operation_name: str,
        Params: dict[str, Any],
        ExpiresIn: int = 900,
    ) -> str:
        _ = (operation_name, ExpiresIn)
        return f"https://test-storage.local/presigned/{Params['Bucket']}/{Params['Key']}"


def build_alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url.replace("%", "%%"))
    return cfg


def ensure_required_extensions(engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))


def _truncate_application_tables(engine) -> None:
    from app.models import Base

    table_names = [
        t.name for t in reversed(Base.metadata.sorted_tables) if t.name != "spatial_ref_sys"
    ]
    if not table_names:
        return
    joined = ", ".join(f'"{name}"' for name in table_names)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {joined} RESTART IDENTITY CASCADE"))


@pytest.fixture(scope="session")
def test_urls() -> tuple[str, str]:
    return _resolve_validated_test_urls()


@pytest.fixture(scope="session")
def integration_engine(test_urls: tuple[str, str]):
    db_url, redis_url = test_urls
    os.environ["DATABASE_URL"] = db_url
    os.environ["REDIS_URL"] = redis_url
    os.environ["QUEUE_BACKEND"] = "redis"

    from app.core import database as db_module
    from app.core.config import settings
    from app.infrastructure.queue import ai_job_queue

    old_engine = db_module.engine
    test_engine = create_engine(db_url, pool_pre_ping=True)

    settings.DATABASE_URL = db_url
    settings.REDIS_URL = redis_url
    settings.QUEUE_BACKEND = "redis"
    db_module.engine = test_engine
    db_module.SessionLocal.configure(bind=test_engine)

    ai_job_queue.backend = "redis"
    ai_job_queue.redis_url = redis_url
    ai_job_queue._conn = None
    ai_job_queue._pool = None

    old_engine.dispose()

    ensure_required_extensions(test_engine)
    command.upgrade(build_alembic_config(db_url), "head")

    yield test_engine

    test_engine.dispose()


@pytest.fixture(scope="session")
def redis_conn(test_urls: tuple[str, str]):
    _, redis_url = test_urls
    conn = Redis.from_url(redis_url)
    conn.ping()
    yield conn
    conn.close()


@pytest.fixture(autouse=True)
def clean_integration_state(integration_engine, redis_conn: Redis):
    _truncate_application_tables(integration_engine)
    redis_conn.flushdb()
    yield
    _truncate_application_tables(integration_engine)
    redis_conn.flushdb()


@pytest.fixture()
def in_memory_storage(monkeypatch):
    from app.core.config import settings
    from app.infrastructure.storage.s3 import storage_client

    fake_s3 = InMemoryS3Client()
    monkeypatch.setattr(settings, "STORAGE_ENDPOINT", "test-storage.local")
    monkeypatch.setattr(settings, "STORAGE_SECURE", True)
    monkeypatch.setattr(storage_client, "bucket_name", "lost-and-found")
    monkeypatch.setattr(storage_client, "private_bucket_name", "lost-and-found-private")
    monkeypatch.setattr(storage_client, "_client", fake_s3)
    return fake_s3


@pytest.fixture()
def db_session(integration_engine):
    from app.core.database import SessionLocal

    _ = integration_engine
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
