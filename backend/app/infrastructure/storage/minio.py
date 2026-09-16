import os
import uuid
from typing import BinaryIO

from minio import Minio
from minio.error import S3Error

from app.core.config import settings
from app.infrastructure.storage.base import StorageBackend


class MinioStorage(StorageBackend):
    def __init__(self):
        # Khởi tạo MinIO client lấy cấu hình từ settings (.env)
        self.client = Minio(
            endpoint=settings.MINIO_ENDPOINT,
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_SECURE,
        )
        self.bucket_name = settings.MINIO_BUCKET
        self._ensure_bucket_exists()

    def _ensure_bucket_exists(self):
        """Kiểm tra xem bucket đã tồn tại chưa, nếu chưa thì tự động tạo."""
        try:
            if not self.client.bucket_exists(self.bucket_name):
                self.client.make_bucket(self.bucket_name)
                # Thiết lập policy cho phép đọc file công khai (tùy chọn)
                policy = f'{{"Version":"2012-10-17","Statement":[{{"Effect":"Allow","Principal":{{"AWS":["*"]}},"Action":["s3:GetObject"],"Resource":["arn:aws:s3:::{self.bucket_name}/*"]}}]}}'
                self.client.set_bucket_policy(self.bucket_name, policy)
                print(f"✅ Đã tạo bucket mới: {self.bucket_name}")
        except S3Error as err:
            print(f"❌ Lỗi MinIO: {err}")

    def upload_file(self, file: BinaryIO, filename: str, content_type: str) -> str:
        """Tải file lên MinIO và trả về tên file (đã làm lại tên bằng UUID để tránh trùng)."""
        # Đổi tên file gốc thành chuỗi UUID ngẫu nhiên để tránh lỗi ghi đè
        ext = os.path.splitext(filename)[1]
        unique_filename = f"{uuid.uuid4()}{ext}"
        
        # Đưa con trỏ file về đầu
        file.seek(0, os.SEEK_END)
        size = file.tell()
        file.seek(0)
        
        try:
            self.client.put_object(
                bucket_name=self.bucket_name,
                object_name=unique_filename,
                data=file,
                length=size,
                content_type=content_type
            )
            return unique_filename
        except S3Error as err:
            raise Exception(f"Failed to upload to MinIO: {err}")

    def get_file_url(self, filename: str) -> str:
        """Trả về đường dẫn tĩnh (URL) để xem ảnh."""
        # Nếu MinIO không có SSL, dùng http://
        protocol = "https" if settings.MINIO_SECURE else "http"
        return f"{protocol}://{settings.MINIO_ENDPOINT}/{self.bucket_name}/{filename}"

    def delete_file(self, filename: str) -> bool:
        """Xóa file khỏi bucket."""
        try:
            self.client.remove_object(self.bucket_name, filename)
            return True
        except S3Error:
            return False

# Tạo sẵn 1 instance để dùng chung trong toàn bộ app
minio_storage = MinioStorage()
