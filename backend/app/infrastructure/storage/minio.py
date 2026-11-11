import os
import uuid
from typing import BinaryIO

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings
from app.infrastructure.storage.base import StorageBackend


class MinioStorage(StorageBackend):
    def __init__(self):
        # Determine protocol
        protocol = "https" if settings.MINIO_SECURE else "http"
        endpoint_url = f"{protocol}://{settings.MINIO_ENDPOINT}"

        # Initialize boto3 S3 client
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=settings.MINIO_ACCESS_KEY,
            aws_secret_access_key=settings.MINIO_SECRET_KEY,
            config=Config(signature_version="s3v4"),
            region_name=getattr(settings, "MINIO_REGION", "ap-southeast-1"),
        )
        self.bucket_name = settings.MINIO_BUCKET
        self._ensure_bucket_exists()

    def _ensure_bucket_exists(self):
        """Kiểm tra xem bucket đã tồn tại chưa, nếu chưa thì báo (Supabase thường tạo sẵn trên Web)."""
        try:
            self.client.head_bucket(Bucket=self.bucket_name)
        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            if error_code == "404":
                print(
                    f"⚠️ Bucket {self.bucket_name} không tồn tại. Hãy tạo trên Dashboard của Supabase!"
                )
            else:
                print(f"❌ Lỗi S3: {e}")
        except BotoCoreError as e:
            print(f"⚠️ Không thể kết nối S3/MinIO lúc khởi tạo (Offline mode): {e}")

    def upload_file(self, file: BinaryIO, filename: str, content_type: str) -> str:
        """Tải file lên S3 và trả về tên file (đã làm lại tên bằng UUID để tránh trùng)."""
        ext = os.path.splitext(filename)[1]
        unique_filename = f"{uuid.uuid4()}{ext}"

        file.seek(0)

        try:
            self.client.upload_fileobj(
                file, self.bucket_name, unique_filename, ExtraArgs={"ContentType": content_type}
            )
            return unique_filename
        except ClientError as err:
            raise Exception(f"Failed to upload to S3: {err}") from err

    def get_file_url(self, filename: str) -> str:
        """Trả về đường dẫn tĩnh (URL) để xem ảnh."""
        protocol = "https" if settings.MINIO_SECURE else "http"
        endpoint = settings.MINIO_ENDPOINT

        # Nếu là Supabase, chuyển đổi S3 endpoint thành Public URL
        if "supabase.co" in endpoint:
            # Chuyển: xyz.storage.supabase.co/storage/v1/s3 -> xyz.supabase.co/storage/v1/object/public
            public_endpoint = endpoint.replace(
                ".storage.supabase.co/storage/v1/s3", ".supabase.co/storage/v1/object/public"
            )
            return f"{protocol}://{public_endpoint}/{self.bucket_name}/{filename}"

        # Dành cho MinIO local thông thường
        return f"{protocol}://{endpoint}/{self.bucket_name}/{filename}"

    def get_file_bytes(self, filename_or_url: str) -> bytes:
        """Lấy nội dung bytes của file từ S3 storage hoặc URL."""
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
        """Tải dữ liệu bytes lên S3 và trả về tên file duy nhất."""
        import io

        return self.upload_file(io.BytesIO(data), filename, content_type)

    def delete_file(self, filename: str) -> bool:
        """Xóa file khỏi bucket."""
        try:
            self.client.delete_object(Bucket=self.bucket_name, Key=filename)
            return True
        except ClientError:
            return False


# Tạo sẵn 1 instance để dùng chung trong toàn bộ app
minio_storage = MinioStorage()
