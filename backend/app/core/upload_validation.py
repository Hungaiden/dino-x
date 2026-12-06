import io
import os
import struct
from dataclasses import dataclass

from fastapi import UploadFile
from PIL import Image

MAX_IMAGES_PER_POST = 10
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB
READ_CHUNK_BYTES = 64 * 1024  # 64 KB

ALLOWED_IMAGE_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})
ALLOWED_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
FORMAT_TO_MIME = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}
FORMAT_TO_EXT = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
}


@dataclass(frozen=True)
class ValidatedImage:
    data: bytes
    filename: str
    content_type: str
    image_format: str


def _validate_image_bytes(data: bytes, raw_filename: str | None) -> ValidatedImage:
    if not data:
        raise ValueError("File ảnh rỗng (0 byte).")
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(f"Ảnh vượt quá dung lượng tối đa {MAX_IMAGE_BYTES // (1024 * 1024)} MB.")

    cleaned_name = os.path.basename((raw_filename or "").strip())
    ext = os.path.splitext(cleaned_name)[1].lower() if cleaned_name else ""
    if ext and ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Định dạng tệp '{ext}' không được hỗ trợ. Chỉ chấp nhận JPG, JPEG, PNG hoặc WEBP."
        )

    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            img_format = (img.format or "").upper()
    except (OSError, SyntaxError, ValueError, struct.error, Image.DecompressionBombError) as err:
        raise ValueError("Tệp tải lên không phải ảnh hợp lệ hoặc ảnh đã bị hỏng.") from err

    if img_format not in ALLOWED_IMAGE_FORMATS:
        raise ValueError(
            f"Định dạng ảnh thực tế '{img_format or 'UNKNOWN'}' không được hỗ trợ. "
            "Chỉ chấp nhận JPEG, PNG hoặc WEBP."
        )

    canonical_ext = FORMAT_TO_EXT[img_format]
    canonical_mime = FORMAT_TO_MIME[img_format]
    if not cleaned_name:
        safe_filename = f"upload{canonical_ext}"
    elif not ext:
        safe_filename = f"{cleaned_name}{canonical_ext}"
    else:
        stem = os.path.splitext(cleaned_name)[0] or "upload"
        safe_filename = f"{stem}{canonical_ext}"

    return ValidatedImage(
        data=data,
        filename=safe_filename,
        content_type=canonical_mime,
        image_format=img_format,
    )


def read_and_validate_image_sync(upload_file: UploadFile) -> ValidatedImage:
    """Đọc ảnh theo chunk 64KB (đồng bộ), chặn ngay khi vượt 10 MB và xác minh nội dung thực bằng Pillow."""
    chunks: list[bytes] = []
    total = 0
    file_obj = upload_file.file
    file_obj.seek(0)
    while True:
        chunk = file_obj.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_IMAGE_BYTES:
            raise ValueError(
                f"Ảnh vượt quá dung lượng tối đa {MAX_IMAGE_BYTES // (1024 * 1024)} MB."
            )
        chunks.append(chunk)
    return _validate_image_bytes(b"".join(chunks), upload_file.filename)


async def read_and_validate_image(upload_file: UploadFile) -> ValidatedImage:
    """Đọc ảnh theo chunk 64KB (bất đồng bộ), chặn ngay khi vượt 10 MB và xác minh nội dung thực bằng Pillow."""
    chunks: list[bytes] = []
    total = 0
    await upload_file.seek(0)
    while True:
        chunk = await upload_file.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_IMAGE_BYTES:
            raise ValueError(
                f"Ảnh vượt quá dung lượng tối đa {MAX_IMAGE_BYTES // (1024 * 1024)} MB."
            )
        chunks.append(chunk)
    return _validate_image_bytes(b"".join(chunks), upload_file.filename)
