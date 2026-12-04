import io
import logging
import os
import uuid
from typing import BinaryIO

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings
from app.infrastructure.storage.base import StorageBackend

logger = logging.getLogger(__name__)


class S3Storage(StorageBackend):
    """S3-compatible Object Storage client (Supabase Storage)."""

    def __init__(self) -> None:
        protocol = "https" if settings.resolved_storage_secure else "http"
        endpoint = settings.resolved_storage_endpoint
        endpoint_url = f"{protocol}://{endpoint}" if endpoint else None

        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=settings.resolved_storage_access_key,
            aws_secret_access_key=settings.resolved_storage_secret_key,
            config=Config(signature_version="s3v4"),
            region_name=settings.resolved_storage_region,
        )
        self.bucket_name = settings.resolved_storage_bucket
        if endpoint_url:
            self._ensure_bucket_exists()

    def _ensure_bucket_exists(self) -> None:
        """Kiểm tra bucket trên Supabase Storage lúc khởi tạo."""
        try:
            self.client.head_bucket(Bucket=self.bucket_name)
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code")
            if error_code == "404":
                logger.warning(
                    "Bucket '%s' không tồn tại. Hãy tạo trên Supabase Storage Dashboard.",
                    self.bucket_name,
                )
            else:
                logger.warning("Lỗi kiểm tra S3 Storage: %s", e)
        except BotoCoreError as e:
            logger.warning("Không thể kết nối S3 Storage lúc khởi tạo (Offline mode): %s", e)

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
        endpoint = settings.resolved_storage_endpoint

        if "supabase.co" in endpoint:
            public_endpoint = endpoint.replace(
                ".storage.supabase.co/storage/v1/s3", ".supabase.co/storage/v1/object/public"
            )
            return f"{protocol}://{public_endpoint}/{self.bucket_name}/{filename}"

        return f"{protocol}://{endpoint}/{self.bucket_name}/{filename}"

    def get_file_bytes(self, filename_or_url: str) -> bytes:
        """Đọc nội dung bytes của file từ S3 Storage hoặc tải qua HTTP URL."""
        key = filename_or_url.split("/")[-1]
        try:
            response = self.client.get_object(Bucket=self.bucket_name, Key=key)
            return response["Body"].read()
        except Exception:
            if filename_or_url.startswith("http"):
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
        try:
            self.client.delete_object(Bucket=self.bucket_name, Key=filename)
            return True
        except ClientError:
            return False


storage_client = S3Storage()
