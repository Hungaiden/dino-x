import io
import os

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError

MAX_POST_IMAGES = 10
MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB per image
_CHUNK_SIZE = 256 * 1024  # 256 KB chunked reads to prevent OOM

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_IMAGE_MIMES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
}

_FORMAT_TO_EXT_MIME: dict[str, tuple[str, str]] = {
    "JPEG": (".jpg", "image/jpeg"),
    "PNG": (".png", "image/png"),
    "WEBP": (".webp", "image/webp"),
}


def validate_image_bytes(
    data: bytes,
    *,
    filename: str | None = None,
    content_type: str | None = None,
) -> tuple[str, str]:
    """
    Xác thực dữ liệu ảnh tải lên bằng cả allowlist MIME/extension lẫn magic bytes (Pillow verify).
    Trả về `(safe_ext, safe_content_type)` dựa trên định dạng ảnh thật, tuyệt đối không tin `Content-Type` client.
    Ném `ValueError` nếu file rỗng, quá lớn, sai định dạng hoặc giả mạo (VD: HTML/SVG đổi đuôi).
    """
    if not data:
        raise ValueError("File ảnh rỗng.")
    if len(data) > MAX_IMAGE_SIZE_BYTES:
        max_mb = MAX_IMAGE_SIZE_BYTES // (1024 * 1024)
        raise ValueError(f"Kích thước mỗi ảnh không được vượt quá {max_mb}MB.")

    ext = os.path.splitext(filename or "")[1].lower()
    if ext and ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Chỉ hỗ trợ định dạng ảnh JPG, PNG hoặc WEBP.")

    clean_mime = (content_type or "").split(";")[0].strip().lower()
    if clean_mime and clean_mime not in ALLOWED_IMAGE_MIMES:
        raise ValueError("Chỉ hỗ trợ file ảnh (image/jpeg, image/png, image/webp).")

    try:
        with Image.open(io.BytesIO(data)) as img:
            detected_format = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError) as err:
        raise ValueError("File tải lên không phải là ảnh hợp lệ hoặc bị hỏng.") from err

    canonical = _FORMAT_TO_EXT_MIME.get(detected_format)
    if canonical is None:
        raise ValueError("Định dạng ảnh không được hỗ trợ. Vui lòng dùng JPG, PNG hoặc WEBP.")

    return canonical


def read_and_validate_upload_sync(file: UploadFile) -> tuple[bytes, str, str]:
    """Đọc giới hạn dung lượng (sync) và kiểm tra tính hợp lệ của `UploadFile`."""
    stream = file.file
    stream.seek(0)
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = stream.read(_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_IMAGE_SIZE_BYTES:
            max_mb = MAX_IMAGE_SIZE_BYTES // (1024 * 1024)
            raise ValueError(f"Kích thước mỗi ảnh không được vượt quá {max_mb}MB.")
        chunks.append(chunk)

    data = b"".join(chunks)
    safe_ext, safe_mime = validate_image_bytes(
        data,
        filename=file.filename,
        content_type=file.content_type,
    )
    return data, safe_ext, safe_mime


async def read_and_validate_upload_async(file: UploadFile) -> tuple[bytes, str, str]:
    """Đọc giới hạn dung lượng (async) và kiểm tra tính hợp lệ của `UploadFile`."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_IMAGE_SIZE_BYTES:
            max_mb = MAX_IMAGE_SIZE_BYTES // (1024 * 1024)
            raise ValueError(f"Kích thước mỗi ảnh không được vượt quá {max_mb}MB.")
        chunks.append(chunk)

    data = b"".join(chunks)
    safe_ext, safe_mime = validate_image_bytes(
        data,
        filename=file.filename,
        content_type=file.content_type,
    )
    return data, safe_ext, safe_mime
