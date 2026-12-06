import io
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient
from PIL import Image

from app.api import dependencies
from app.main import app
from app.models.enums import PostTypeEnum
from app.services.post_service import post_service


def _make_image_bytes(fmt: str = "JPEG", size: tuple[int, int] = (80, 60)) -> bytes:
    img = Image.new("RGB", size, color=(120, 180, 200))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _fake_user() -> SimpleNamespace:
    return SimpleNamespace(id=uuid.uuid4(), role="user", is_active=True)


def test_upload_validation_rejects_empty_fake_unsupported_and_oversized_files():
    from app.core.upload_validation import MAX_IMAGE_BYTES, read_and_validate_image_sync

    # 1. File rỗng 0 byte -> ValueError
    empty_file = UploadFile(file=io.BytesIO(b""), filename="empty.jpg")
    with pytest.raises(ValueError):
        read_and_validate_image_sync(empty_file)

    # 2. File text/HTML giả đuôi .jpg -> ValueError
    fake_jpg = UploadFile(
        file=io.BytesIO(b"<html><body>not an image</body></html>"), filename="ghichu.jpg"
    )
    with pytest.raises(ValueError):
        read_and_validate_image_sync(fake_jpg)

    # 3. Đuôi file không hỗ trợ (.txt / .gif) -> ValueError
    gif_file = UploadFile(file=io.BytesIO(_make_image_bytes("GIF")), filename="anim.gif")
    with pytest.raises(ValueError):
        read_and_validate_image_sync(gif_file)

    # 4. File vượt 10 MB -> ValueError
    oversized = UploadFile(
        file=io.BytesIO(b"\xff\xd8\xff" + b"0" * (MAX_IMAGE_BYTES + 10)), filename="huge.jpg"
    )
    with pytest.raises(ValueError):
        read_and_validate_image_sync(oversized)


def test_upload_validation_handles_missing_filename_and_normalizes_mime():
    from app.core.upload_validation import read_and_validate_image_sync

    png_bytes = _make_image_bytes("PNG")
    # Client bỏ trống filename và truyền Content-Type giả mạo 'text/html'
    no_name_file = UploadFile(
        file=io.BytesIO(png_bytes),
        filename="",
        headers={"content-type": "text/html"},
    )
    validated = read_and_validate_image_sync(no_name_file)
    assert validated.data == png_bytes
    assert validated.filename.endswith(".png")
    assert validated.content_type == "image/png"
    assert validated.image_format == "PNG"


def test_create_post_and_ocr_endpoints_return_400_on_invalid_uploads():
    mock_db = MagicMock()
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_user] = _fake_user
    try:
        client = TestClient(app)

        # 1. POST /api/posts với 11 ảnh (> MAX_IMAGES_PER_POST=10) -> HTTP 400
        jpg_bytes = _make_image_bytes("JPEG")
        eleven_files = [("files", (f"img_{i}.jpg", jpg_bytes, "image/jpeg")) for i in range(11)]
        resp_many = client.post(
            "/api/posts",
            data={
                "post_type": "lost",
                "title": "Mất ví da màu đen",
                "category_id": str(uuid.uuid4()),
            },
            files=eleven_files,
        )
        assert resp_many.status_code == 400

        # 2. POST /api/posts với file text giả .jpg -> HTTP 400 (không phải 500!)
        resp_fake = client.post(
            "/api/posts",
            data={
                "post_type": "lost",
                "title": "Mất ví da màu đen",
                "category_id": str(uuid.uuid4()),
            },
            files=[("files", ("fake.jpg", b"plain text not image", "image/jpeg"))],
        )
        assert resp_fake.status_code == 400

        # 3. POST /api/ocr/extract-card với file text giả .jpg -> HTTP 400
        resp_ocr_fake = client.post(
            "/api/ocr/extract-card",
            files={"file": ("fake.jpg", b"not a real jpeg", "image/jpeg")},
        )
        assert resp_ocr_fake.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_create_post_cleans_up_uploaded_storage_files_when_db_commit_fails():
    mock_db = MagicMock()
    mock_db.commit.side_effect = RuntimeError("PostgreSQL connection lost")

    file1 = UploadFile(file=io.BytesIO(_make_image_bytes("JPEG")), filename="a.jpg")
    file2 = UploadFile(file=io.BytesIO(_make_image_bytes("PNG")), filename="b.png")

    with (
        patch(
            "app.services.post_service.storage_client.upload_private_file",
            side_effect=["private://uploaded_1.jpg", "private://uploaded_2.png"],
        ) as mock_upload,
        patch("app.services.post_service.storage_client.delete_file") as mock_delete,
        patch("app.services.post_service.post_repo.create_post_with_images"),
    ):
        with pytest.raises(RuntimeError, match="PostgreSQL connection lost"):
            post_service.create_post(
                db=mock_db,
                post_type=PostTypeEnum.lost,
                title="Mất balo đen",
                category_id=uuid.uuid4(),
                files=[file1, file2],
                user_id=uuid.uuid4(),
            )

    assert mock_upload.call_count == 2
    mock_db.rollback.assert_called()
    deleted_args = [call.args[0] for call in mock_delete.call_args_list]
    assert "private://uploaded_1.jpg" in deleted_args
    assert "private://uploaded_2.png" in deleted_args
