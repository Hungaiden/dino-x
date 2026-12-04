import io
import logging
import os
import threading
import uuid
from typing import BinaryIO
from urllib.parse import urlparse

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings
from app.infrastructure.storage.base import StorageBackend

logger = logging.getLogger(__name__)


def _normalize_endpoint_host(raw_endpoint: str) -> str:
    cleaned = (raw_endpoint or "").strip()
    for prefix in ("https://", "http://"):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix) :]
            break
    return cleaned.rstrip("/")


class S3Storage(StorageBackend):
    """S3-compatible Object Storage client (Supabase Storage) with lazy initialization."""

    def __init__(self) -> None:
        self._init_lock = threading.Lock()
        self._client = None
        self.bucket_name = settings.resolved_storage_bucket

    @property
    def client(self):
        if self._client is None:
            with self._init_lock:
                if self._client is None:
                    protocol = "https" if settings.resolved_storage_secure else "http"
                    endpoint = _normalize_endpoint_host(settings.resolved_storage_endpoint)
                    endpoint_url = f"{protocol}://{endpoint}" if endpoint else None
                    self.bucket_name = settings.resolved_storage_bucket
                    self._client = boto3.client(
                        "s3",
                        endpoint_url=endpoint_url,
                        aws_access_key_id=settings.resolved_storage_access_key,
                        aws_secret_access_key=settings.resolved_storage_secret_key,
                        config=Config(
                            signature_version="s3v4",
                            connect_timeout=5,
                            read_timeout=15,
                            retries={"max_attempts": 2},
                        ),
                        region_name=settings.resolved_storage_region,
                    )
        return self._client

    def _extract_key(self, filename_or_url: str) -> str:
        raw = (filename_or_url or "").strip()
        if raw.startswith(("http://", "https://")):
            path = urlparse(raw).path.lstrip("/")
            bucket_prefix = f"{self.bucket_name}/"
            if bucket_prefix in path:
                return path.split(bucket_prefix, 1)[1]
            return path.rsplit("/", 1)[-1]
        return raw.split("?", 1)[0].lstrip("/")

    def upload_file(self, file: BinaryIO, filename: str | None, content_type: str | None) -> str:
        """Tải file lên Supabase S3 Storage và trả về tên file duy nhất (UUID)."""
        ext = os.path.splitext(filename or "upload.jpg")[1] or ".jpg"
        safe_content_type = content_type or "application/octet-stream"
        unique_filename = f"{uuid.uuid4()}{ext}"

        file.seek(0)
        try:
            self.client.upload_fileobj(
                file,
                self.bucket_name,
                unique_filename,
                ExtraArgs={"ContentType": safe_content_type},
            )
            return unique_filename
        except (ClientError, BotoCoreError) as err:
            raise RuntimeError(f"Failed to upload to S3 Storage: {err}") from err

    def get_file_url(self, filename: str) -> str:
        """Trả về Public URL để truy cập ảnh trên Supabase Storage."""
        protocol = "https" if settings.resolved_storage_secure else "http"
        endpoint = _normalize_endpoint_host(settings.resolved_storage_endpoint)

        if "supabase.co" in endpoint:
            public_endpoint = endpoint.replace(
                ".storage.supabase.co/storage/v1/s3", ".supabase.co/storage/v1/object/public"
            )
            return f"{protocol}://{public_endpoint}/{self.bucket_name}/{filename}"

        return f"{protocol}://{endpoint}/{self.bucket_name}/{filename}"

    def get_file_bytes(self, filename_or_url: str) -> bytes:
        """Đọc nội dung bytes của file từ S3 Storage hoặc tải qua HTTP URL."""
        key = self._extract_key(filename_or_url)
        try:
            response = self.client.get_object(Bucket=self.bucket_name, Key=key)
            return response["Body"].read()
        except Exception:
            if filename_or_url.startswith(("http://", "https://")):
                import requests

                resp = requests.get(filename_or_url, timeout=20)
                resp.raise_for_status()
                return resp.content
            raise

    def upload_bytes(self, data: bytes, filename: str, content_type: str = "image/jpeg") -> str:
        """Tải dữ liệu bytes lên S3 Storage và trả về tên file duy nhất."""
        return self.upload_file(io.BytesIO(data), filename, content_type)

    def delete_file(self, filename: str) -> bool:
        """Xóa file khỏi bucket Supabase Storage."""
        key = self._extract_key(filename)
        if not key:
            return False
        try:
            self.client.delete_object(Bucket=self.bucket_name, Key=key)
            return True
        except (ClientError, BotoCoreError):
            return False


storage_client = S3Storage()
