import io
import logging
import os
import threading
import uuid
from typing import Any, BinaryIO
from urllib.parse import urlparse

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings
from app.infrastructure.storage.base import StorageBackend

logger = logging.getLogger(__name__)

PRIVATE_URI_PREFIX = "private://"


def is_private_storage_ref(value: str | None) -> bool:
    """Trả về True nếu chuỗi tham chiếu ảnh nằm trong Private Bucket (`private://<key>`)."""
    return isinstance(value, str) and value.strip().startswith(PRIVATE_URI_PREFIX)


def make_private_storage_ref(key: str) -> str:
    """Tạo chuỗi tham chiếu nội bộ cho object nằm trong Private Bucket."""
    return f"{PRIVATE_URI_PREFIX}{key.lstrip('/')}"


def extract_storage_ref(value: str | None) -> tuple[bool, str | None]:
    """
    Tách tham chiếu lưu trữ thành `(is_private, object_key)`.
    Hỗ trợ cả `private://<key>`, URL công khai `https://.../<bucket>/<key>`, và key thuần.
    """
    if not value or not isinstance(value, str):
        return False, None
    cleaned = value.strip()
    if not cleaned:
        return False, None
    if cleaned.startswith(PRIVATE_URI_PREFIX):
        key_part = cleaned[len(PRIVATE_URI_PREFIX) :].split("?", 1)[0].strip().lstrip("/")
        return True, key_part or None
    if cleaned.startswith("http://") or cleaned.startswith("https://"):
        parsed = urlparse(cleaned)
        parts = [p for p in parsed.path.split("/") if p]
        return False, parts[-1] if parts else None
    key_part = cleaned.split("?", 1)[0].strip().lstrip("/")
    return False, key_part or None


class S3Storage(StorageBackend):
    """S3-compatible Object Storage client (Supabase Storage) hỗ trợ Public + Private Bucket."""

    def __init__(self) -> None:
        protocol = "https" if settings.resolved_storage_secure else "http"
        endpoint = settings.resolved_storage_endpoint
        self._endpoint_url = f"{protocol}://{endpoint}" if endpoint else None
        self._client: Any | None = None
        self._client_lock = threading.Lock()
        self.bucket_name = settings.resolved_storage_bucket
        self.private_bucket_name = settings.resolved_storage_private_bucket

    @property
    def client(self) -> Any:
        """Khởi tạo lười boto3 S3 client với timeout rõ ràng, tránh chặn mạng lúc import module."""
        if self._client is not None:
            return self._client
        with self._client_lock:
            if self._client is None:
                self._client = boto3.client(
                    "s3",
                    endpoint_url=self._endpoint_url,
                    aws_access_key_id=settings.resolved_storage_access_key,
                    aws_secret_access_key=settings.resolved_storage_secret_key,
                    config=Config(
                        signature_version="s3v4",
                        connect_timeout=5,
                        read_timeout=15,
                    ),
                    region_name=settings.resolved_storage_region,
                )
            return self._client

    @client.setter
    def client(self, value: Any) -> None:
        self._client = value

    @property
    def has_private_bucket(self) -> bool:
        return bool(self.private_bucket_name and self.private_bucket_name.strip())

    def _resolve_bucket(self, *, private: bool = False) -> str:
        if private and self.has_private_bucket:
            return str(self.private_bucket_name).strip()
        return self.bucket_name

    def _ensure_bucket_exists(self, bucket: str) -> None:
        """Kiểm tra bucket trên Supabase Storage lúc khởi tạo."""
        try:
            self.client.head_bucket(Bucket=bucket)
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code")
            if error_code == "404":
                logger.warning(
                    "Bucket '%s' không tồn tại. Hãy tạo trên Supabase Storage Dashboard.",
                    bucket,
                )
            else:
                logger.warning("Lỗi kiểm tra S3 Storage (%s): %s", bucket, e)
        except BotoCoreError as e:
            logger.warning("Không thể kết nối S3 Storage lúc khởi tạo (Offline mode): %s", e)

    def upload_file(
        self,
        file: BinaryIO,
        filename: str | None,
        content_type: str,
        *,
        private: bool = False,
    ) -> str:
        """Tải file lên Supabase S3 Storage và trả về tên file duy nhất (UUID)."""
        safe_name = filename or "upload.jpg"
        ext = os.path.splitext(safe_name)[1] or ".jpg"
        unique_filename = f"{uuid.uuid4()}{ext}"
        target_bucket = self._resolve_bucket(private=private)

        file.seek(0)
        try:
            self.client.upload_fileobj(
                file,
                target_bucket,
                unique_filename,
                ExtraArgs={"ContentType": content_type or "image/jpeg"},
            )
            return unique_filename
        except ClientError as err:
            raise RuntimeError(f"Failed to upload to S3 Storage: {err}") from err

    def upload_private_file(self, file: BinaryIO, filename: str | None, content_type: str) -> str:
        """
        Tải ảnh gốc vào Private Bucket (nếu đã cấu hình `STORAGE_PRIVATE_BUCKET`) và trả về
        tham chiếu `private://<key>`. Nếu chưa cấu hình Private Bucket, fallback về Public URL.
        """
        if self.has_private_bucket:
            saved_key = self.upload_file(file, filename, content_type, private=True)
            return make_private_storage_ref(saved_key)
        saved_key = self.upload_file(file, filename, content_type, private=False)
        return self.get_file_url(saved_key)

    def upload_private_bytes(
        self, data: bytes, filename: str | None, content_type: str = "image/jpeg"
    ) -> str:
        """Tải bytes vào Private Bucket (hoặc fallback Public URL nếu chưa cấu hình)."""
        return self.upload_private_file(io.BytesIO(data), filename, content_type)

    def get_file_url(self, filename: str) -> str:
        """Trả về Public URL để truy cập ảnh trên Supabase Public Bucket."""
        protocol = "https" if settings.resolved_storage_secure else "http"
        endpoint = settings.resolved_storage_endpoint

        if "supabase.co" in endpoint:
            public_endpoint = endpoint.replace(
                ".storage.supabase.co/storage/v1/s3", ".supabase.co/storage/v1/object/public"
            )
            return f"{protocol}://{public_endpoint}/{self.bucket_name}/{filename}"

        return f"{protocol}://{endpoint}/{self.bucket_name}/{filename}"

    def get_presigned_url(
        self, filename_or_ref: str | None, *, expires_in: int | None = None
    ) -> str | None:
        """
        Sinh Presigned URL có hạn ngắn cho object trong Private Bucket (`private://<key>`),
        dành riêng cho Admin kiểm duyệt vi phạm. Với URL công khai sẵn thì giữ nguyên.
        """
        if not filename_or_ref or not isinstance(filename_or_ref, str):
            return None
        cleaned = filename_or_ref.strip()
        if not cleaned:
            return None
        if not is_private_storage_ref(cleaned):
            return cleaned

        _, key = extract_storage_ref(cleaned)
        if not key:
            return None
        ttl = int(expires_in or settings.STORAGE_PRESIGNED_EXPIRE_SECONDS or 900)
        try:
            return self.client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self._resolve_bucket(private=True), "Key": key},
                ExpiresIn=ttl,
            )
        except Exception as err:
            logger.warning("Failed to generate presigned URL for %s: %s", cleaned, err)
            return None

    def get_file_bytes(self, filename_or_url: str) -> bytes:
        """Đọc nội dung bytes của file từ Private/Public S3 Storage hoặc tải qua HTTP URL."""
        is_priv, key = extract_storage_ref(filename_or_url)
        if not key:
            raise ValueError(f"Invalid storage reference: {filename_or_url!r}")
        target_bucket = self._resolve_bucket(private=is_priv)
        try:
            response = self.client.get_object(Bucket=target_bucket, Key=key)
            return response["Body"].read()
        except Exception:
            if not is_priv and filename_or_url.startswith("http"):
                import requests

                resp = requests.get(filename_or_url, timeout=20)
                resp.raise_for_status()
                return resp.content
            raise

    def upload_bytes(
        self,
        data: bytes,
        filename: str | None,
        content_type: str = "image/jpeg",
        *,
        private: bool = False,
    ) -> str:
        """Tải dữ liệu bytes lên S3 Storage và trả về tên file duy nhất."""
        return self.upload_file(io.BytesIO(data), filename, content_type, private=private)

    def delete_file(self, filename_or_ref: str, *, private: bool | None = None) -> bool:
        """Xóa file khỏi đúng bucket Supabase Storage (Private hoặc Public)."""
        is_priv, key = extract_storage_ref(filename_or_ref)
        if not key:
            return False
        target_private = is_priv if private is None else private
        target_bucket = self._resolve_bucket(private=target_private)
        try:
            self.client.delete_object(Bucket=target_bucket, Key=key)
            return True
        except ClientError:
            return False


storage_client = S3Storage()
