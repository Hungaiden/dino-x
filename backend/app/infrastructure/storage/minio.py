"""Backward-compatible re-export shim for modules still importing `minio_storage` (e.g. Card OCR branch)."""

from app.infrastructure.storage.s3 import S3Storage as MinioStorage
from app.infrastructure.storage.s3 import storage_client as minio_storage

__all__ = ["MinioStorage", "minio_storage"]
