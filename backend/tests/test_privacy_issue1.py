import io
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
from PIL import Image

from app.ai.crop.cropper import crop_image_bbox
from app.ai.detection.dino_client import DinoDetectionResult
from app.ai.ocr.card_parser import OCRLine, parse_card_ocr_lines
from app.ai.privacy.card_redactor import (
    classify_sensitive_ocr_boxes,
    redact_card_on_full_image,
    resolve_public_crop_url,
    resolve_public_image_url,
)
from app.infrastructure.storage.s3 import S3Storage
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum, ProcessingStatusEnum
from app.services.admin_service import admin_service
from app.services.detection_service import detection_service
from app.services.matching_service import matching_service


def _poly(x1: float, y1: float, x2: float, y2: float) -> list[list[float]]:
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def _make_jpeg_with_exif_orientation_6(raw_w: int = 400, raw_h: int = 240) -> bytes:
    """
    Tạo ảnh JPEG lưu raw (400x240) gắn EXIF Orientation = 6 (Rotate 90 CW) + GPS/Software tags.
    Sau khi `ImageOps.exif_transpose()`, ảnh đứng thẳng có kích thước (240x400).
    """
    arr = np.full((raw_h, raw_w, 3), 210, dtype=np.uint8)
    # Vẽ caro rõ nét trên toàn bộ vùng ảnh để đo độ mịn sau làm mờ
    checker = ((np.indices((raw_h, raw_w)).sum(axis=0) // 4) % 2 * 255).astype(np.uint8)
    arr[:, :, 0] = checker
    arr[:, :, 1] = checker
    arr[:, :, 2] = checker

    pil_img = Image.fromarray(arr)
    exif = pil_img.getexif()
    exif[274] = 6  # Orientation: Rotate 90 CW
    exif[305] = "SecretPhoneCamera GPS-10.77,106.66"  # Software tag
    buf = io.BytesIO()
    pil_img.save(buf, format="JPEG", quality=96, exif=exif.tobytes())
    return buf.getvalue()


def test_resolve_public_image_url_two_bucket_and_legacy_compatibility():
    # 1. Bài mới dùng Private Bucket (`private://...`):
    #    - Chưa có thumbnail_url / blurred_url (Bước 2c) -> TUYỆT ĐỐI trả None
    img_private_pending = SimpleNamespace(
        original_url="private://new-cccd.jpg",
        thumbnail_url=None,
        blurred_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    assert resolve_public_image_url(img_private_pending) is None
    assert resolve_public_image_url(img_private_pending, is_card_post=False) is None

    #    - Đồ thường đã xuất bản sang Public Bucket (Bước 2a) -> trả thumbnail_url
    img_private_normal_done = SimpleNamespace(
        original_url="private://new-wallet.jpg",
        thumbnail_url="https://pub.supabase.co/storage/v1/object/public/lost-and-found/public_wallet.jpg",
        blurred_url=None,
        processing_status=ProcessingStatusEnum.completed,
    )
    assert (
        resolve_public_image_url(img_private_normal_done)
        == "https://pub.supabase.co/storage/v1/object/public/lost-and-found/public_wallet.jpg"
    )

    #    - Giấy tờ đã che thành công (Bước 2b) -> ưu tiên blurred_url kể cả khi có thumbnail_url
    img_private_card_done = SimpleNamespace(
        original_url="private://new-cccd.jpg",
        thumbnail_url="https://pub.supabase.co/storage/v1/object/public/lost-and-found/thumb.jpg",
        blurred_url="https://pub.supabase.co/storage/v1/object/public/lost-and-found/blurred_cccd.jpg",
        processing_status=ProcessingStatusEnum.completed,
    )
    assert (
        resolve_public_image_url(img_private_card_done, is_card_post=True)
        == "https://pub.supabase.co/storage/v1/object/public/lost-and-found/blurred_cccd.jpg"
    )

    #    - Admin xem ảnh gốc (`include_raw=True`) trên `private://...` -> trả Presigned URL
    with patch(
        "app.ai.privacy.card_redactor.storage_client.get_presigned_url",
        return_value="https://signed.supabase.co/lost-and-found-private/new-cccd.jpg?sig=ok",
    ) as mock_presign:
        assert (
            resolve_public_image_url(img_private_pending, include_raw=True)
            == "https://signed.supabase.co/lost-and-found-private/new-cccd.jpg?sig=ok"
        )
        mock_presign.assert_called_once_with("private://new-cccd.jpg")

    # 2. Bài cũ trên Supabase (`https://...`, không có `private://`):
    #    - Bài thẻ cũ đã completed (chưa có blurred_url) -> VẪN giữ nguyên hiển thị như hiện tại
    img_legacy_card_completed = SimpleNamespace(
        original_url="https://pub.supabase.co/storage/v1/object/public/lost-and-found/old_cccd.jpg",
        thumbnail_url=None,
        blurred_url=None,
        processing_status=ProcessingStatusEnum.completed,
    )
    assert (
        resolve_public_image_url(img_legacy_card_completed, is_card_post=True)
        == "https://pub.supabase.co/storage/v1/object/public/lost-and-found/old_cccd.jpg"
    )

    #    - Chế độ 1-bucket fallback: bài thẻ đang pending/processing/failed chưa có blurred_url -> trả None
    for st in (
        ProcessingStatusEnum.pending,
        ProcessingStatusEnum.processing,
        ProcessingStatusEnum.failed,
    ):
        img_single_bucket_card = SimpleNamespace(
            original_url="https://pub.supabase.co/storage/v1/object/public/lost-and-found/raw_cccd.jpg",
            thumbnail_url=None,
            blurred_url=None,
            processing_status=st,
        )
        assert resolve_public_image_url(img_single_bucket_card, is_card_post=True) is None

    #    - Bài đồ thường cũ (`is_card_post=False`) -> vẫn trả original_url bình thường
    img_legacy_normal = SimpleNamespace(
        original_url="https://pub.supabase.co/storage/v1/object/public/lost-and-found/old_bag.jpg",
        thumbnail_url=None,
        blurred_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    assert (
        resolve_public_image_url(img_legacy_normal, is_card_post=False)
        == "https://pub.supabase.co/storage/v1/object/public/lost-and-found/old_bag.jpg"
    )


def test_resolve_public_crop_url_never_leaks_private_or_pending_card_crop():
    private_parent_pending = SimpleNamespace(
        original_url="private://cccd.jpg",
        thumbnail_url=None,
        blurred_url=None,
        processing_status=ProcessingStatusEnum.processing,
    )
    private_crop = SimpleNamespace(crop_image_url="private://crop_cccd.jpg")
    assert resolve_public_crop_url(private_crop, private_parent_pending, is_card_post=True) is None

    private_parent_normal = SimpleNamespace(
        original_url="private://wallet.jpg",
        thumbnail_url="https://pub.example.com/public_wallet.jpg",
        blurred_url=None,
        processing_status=ProcessingStatusEnum.completed,
    )
    assert (
        resolve_public_crop_url(private_crop, private_parent_normal, is_card_post=False)
        == "https://pub.example.com/public_wallet.jpg"
    )

    single_bucket_card_pending = SimpleNamespace(
        original_url="https://pub.example.com/raw_cccd.jpg",
        thumbnail_url=None,
        blurred_url=None,
        processing_status=ProcessingStatusEnum.processing,
    )
    public_crop = SimpleNamespace(crop_image_url="https://pub.example.com/raw_crop.jpg")
    assert (
        resolve_public_crop_url(public_crop, single_bucket_card_pending, is_card_post=True) is None
    )


def test_s3_storage_private_bucket_upload_read_presign_and_delete():
    storage = S3Storage.__new__(S3Storage)
    storage.client = MagicMock()
    storage.bucket_name = "lost-and-found"
    storage.private_bucket_name = "lost-and-found-private"

    # Upload private -> vào đúng bucket riêng tư và trả `private://...`
    ref = storage.upload_private_file(io.BytesIO(b"hello"), "cccd.jpg", "image/jpeg")
    assert ref.startswith("private://")
    assert ref.endswith(".jpg")
    upload_args = storage.client.upload_fileobj.call_args
    assert upload_args[0][1] == "lost-and-found-private"

    # Đọc bytes từ `private://...` -> gọi get_object vào bucket riêng tư
    mock_body = MagicMock()
    mock_body.read.return_value = b"secret-bytes"
    storage.client.get_object.return_value = {"Body": mock_body}
    assert storage.get_file_bytes(ref) == b"secret-bytes"
    assert storage.client.get_object.call_args.kwargs["Bucket"] == "lost-and-found-private"

    # Tạo Presigned URL cho Admin
    storage.client.generate_presigned_url.return_value = "https://signed.example/item"
    signed = storage.get_presigned_url(ref, expires_in=600)
    assert signed == "https://signed.example/item"
    presign_kwargs = storage.client.generate_presigned_url.call_args.kwargs
    assert presign_kwargs["Params"]["Bucket"] == "lost-and-found-private"
    assert presign_kwargs["ExpiresIn"] == 600

    # Xóa ref private vs URL public -> xóa đúng bucket tương ứng
    storage.delete_file(ref)
    assert storage.client.delete_object.call_args.kwargs["Bucket"] == "lost-and-found-private"

    storage.delete_file("https://pub.supabase.co/storage/v1/object/public/lost-and-found/pub.jpg")
    assert storage.client.delete_object.call_args.kwargs["Bucket"] == "lost-and-found"
    assert storage.client.delete_object.call_args.kwargs["Key"] == "pub.jpg"


def test_get_my_matches_uses_blurred_url_and_hides_unredacted_private_card():
    my_user_id = uuid.uuid4()
    other_user_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    my_post_id = uuid.uuid4()
    cp_post_blurred_id = uuid.uuid4()
    cp_post_private_id = uuid.uuid4()

    my_post = SimpleNamespace(
        id=my_post_id,
        user_id=my_user_id,
        post_type=PostTypeEnum.lost,
        status=PostStatusEnum.active,
        title="Mất CCCD gắn chip",
        description="Mất gần thư viện",
        category_id=cat_id,
        location_name="Thư viện",
        created_at=None,
    )
    cp_post_blurred = SimpleNamespace(
        id=cp_post_blurred_id,
        user_id=other_user_id,
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        title="Nhặt được CCCD",
        description="CCCD có tên An",
        category_id=cat_id,
        location_name="Cổng chính",
        latitude=None,
        longitude=None,
        route_points=None,
        event_time=None,
        created_at=None,
    )
    cp_post_private = SimpleNamespace(
        id=cp_post_private_id,
        user_id=other_user_id,
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        title="Nhặt được thẻ ngân hàng",
        description="Thẻ ATM",
        category_id=cat_id,
        location_name="Canteen",
        latitude=None,
        longitude=None,
        route_points=None,
        event_time=None,
        created_at=None,
    )

    m1 = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=my_post_id,
        found_post_id=cp_post_blurred_id,
        status=MatchStatusEnum.pending,
        lost_confirmed=True,
        found_confirmed=False,
        confirmed_at=None,
        verification_note="Số cuối 9876",
        total_score=0.91,
        image_score=0.88,
        category_score=1.0,
        created_at=None,
    )
    m2 = SimpleNamespace(
        id=uuid.uuid4(),
        lost_post_id=my_post_id,
        found_post_id=cp_post_private_id,
        status=MatchStatusEnum.pending,
        lost_confirmed=True,
        found_confirmed=False,
        confirmed_at=None,
        verification_note="Thẻ Vietcombank",
        total_score=0.85,
        image_score=0.80,
        category_score=1.0,
        created_at=None,
    )

    img_blurred = SimpleNamespace(
        post_id=cp_post_blurred_id,
        original_url="private://raw_cccd.jpg",
        thumbnail_url=None,
        blurred_url="https://pub.example.com/blurred_cccd.jpg",
        processing_status=ProcessingStatusEnum.completed,
    )
    img_private_unredacted = SimpleNamespace(
        post_id=cp_post_private_id,
        original_url="private://raw_bank.jpg",
        thumbnail_url=None,
        blurred_url=None,
        processing_status=ProcessingStatusEnum.processing,
    )
    cat = SimpleNamespace(id=cat_id, name="id_card", name_vi="Giấy tờ / Thẻ")
    other_user = SimpleNamespace(
        id=other_user_id, full_name="Người nhặt", email="a@b.c", phone="0901"
    )

    mock_db = MagicMock()
    # Thứ tự query trong get_my_matches:
    # 1. my_posts
    # 2. match_rows
    # 3. cp_posts
    # 4. categories
    # 5. users
    # 6. images
    q_my_posts = MagicMock()
    q_my_posts.filter.return_value.all.return_value = [my_post]

    q_matches = MagicMock()
    q_matches.filter.return_value.order_by.return_value.limit.return_value.all.return_value = [
        m1,
        m2,
    ]

    q_cp_posts = MagicMock()
    q_cp_posts.filter.return_value.all.return_value = [cp_post_blurred, cp_post_private]

    q_cats = MagicMock()
    q_cats.filter.return_value.all.return_value = [cat]

    q_imgs = MagicMock()
    q_imgs.filter.return_value.order_by.return_value.all.return_value = [
        img_blurred,
        img_private_unredacted,
    ]

    mock_db.query.side_effect = [q_my_posts, q_matches, q_cp_posts, q_cats, q_imgs]

    current_user = SimpleNamespace(id=my_user_id, role="user")
    with patch(
        "app.services.matching_service.user_repo.get_by_ids",
        return_value={other_user_id: other_user},
    ):
        res = matching_service.get_my_matches(mock_db, current_user=current_user)
    assert res["total"] == 2

    by_post = {item["counterpart_post"]["id"]: item["counterpart_post"] for item in res["items"]}
    # Bài 1 có blurred_url -> phải trả blurred_url, không trả private://raw_cccd.jpg
    assert by_post[str(cp_post_blurred_id)]["image_urls"] == [
        "https://pub.example.com/blurred_cccd.jpg"
    ]
    assert (
        by_post[str(cp_post_blurred_id)]["primary_image_url"]
        == "https://pub.example.com/blurred_cccd.jpg"
    )
    # Bài 2 đang processing ở private bucket -> phải trả rỗng, không lộ ảnh gốc
    assert by_post[str(cp_post_private_id)]["image_urls"] == []
    assert by_post[str(cp_post_private_id)]["primary_image_url"] is None


def test_detection_pipeline_publishes_normal_private_image_and_redacts_card_even_if_ocr_fails():
    # Case A: Đồ vật thường ở private bucket -> AI xác nhận không phải thẻ -> xuất bản public copy vào `thumbnail_url`
    mock_db = MagicMock()
    post_id = uuid.uuid4()
    image_id = uuid.uuid4()
    cat_id = uuid.uuid4()

    normal_post = SimpleNamespace(
        id=post_id,
        title="Nhặt được balo đen",
        description="Balo vải đựng sách",
        category_id=cat_id,
    )
    normal_cat = SimpleNamespace(id=cat_id, name="bag", name_vi="Balo / Túi")
    mock_db.query.return_value.filter.return_value.first.side_effect = [normal_post, normal_cat]

    img_normal = SimpleNamespace(
        id=image_id,
        post_id=post_id,
        original_url="private://raw_balo.jpg",
        blurred_url=None,
        thumbnail_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    saved_obj = SimpleNamespace(
        id=uuid.uuid4(),
        image_id=image_id,
        label="backpack",
        confidence=0.9,
        bbox=[10.0, 10.0, 120.0, 120.0],
        crop_image_url="private://crop_balo.jpg",
        is_primary=True,
    )

    raw_jpeg_with_exif = _make_jpeg_with_exif_orientation_6(200, 140)
    uploaded_public_payloads: list[tuple[bytes, bool]] = []

    def _fake_upload_bytes(data, filename, content_type="image/jpeg", *, private=False):
        uploaded_public_payloads.append((data, private))
        return f"saved_{'priv' if private else 'pub'}_{filename}"

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=raw_jpeg_with_exif,
        ),
        patch(
            "app.services.detection_service.storage_client.upload_bytes",
            side_effect=_fake_upload_bytes,
        ),
        patch(
            "app.services.detection_service.storage_client.get_file_url",
            side_effect=lambda k: f"https://pub.example.com/{k}",
        ),
        patch(
            "app.services.detection_service.dino_client.detect_objects",
            return_value=[DinoDetectionResult("backpack", 0.9, [10.0, 10.0, 120.0, 120.0])],
        ),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=saved_obj,
        ),
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"total": 1, "embedded": 1, "skipped": 0, "failed": 0, "errors": []},
        ),
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            return_value={
                "total": 1,
                "processed": 0,
                "skipped": 0,
                "empty_skipped": 0,
                "non_card_skipped": 1,
                "failed": 0,
                "errors": [],
            },
        ),
    ):
        detection_service.process_single_image(mock_db, img_normal)

    # Ảnh đồ thường phải được xuất bản lên bucket công khai qua `thumbnail_url` và xóa sạch EXIF
    assert img_normal.thumbnail_url is not None
    assert img_normal.thumbnail_url.startswith("https://pub.example.com/")
    public_uploads = [data for data, is_priv in uploaded_public_payloads if not is_priv]
    assert len(public_uploads) == 1
    with Image.open(io.BytesIO(public_uploads[0])) as pub_pil:
        assert pub_pil.info.get("exif") is None
        # Ảnh đã được xoay đứng thẳng (từ 200x140 Orientation=6 -> 140x200)
        assert pub_pil.size == (140, 200)

    # Case B: Bài thẻ/giấy tờ khi OCR microservice bị lỗi (`failed=1`) -> VẪN phải gọi redact_image_safely
    #         và nếu không che được thì `thumbnail_url` vẫn là None (giữ kín trong private bucket)
    mock_db_b = MagicMock()
    card_post = SimpleNamespace(
        id=uuid.uuid4(),
        title="Nhặt được CCCD",
        description="Căn cước công dân",
        category_id=cat_id,
    )
    card_cat = SimpleNamespace(id=cat_id, name="documents", name_vi="Giấy tờ / Thẻ")
    mock_db_b.query.return_value.filter.return_value.first.side_effect = [card_post, card_cat]

    img_card = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=card_post.id,
        original_url="private://raw_cccd.jpg",
        blurred_url=None,
        thumbnail_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    card_obj = SimpleNamespace(
        id=uuid.uuid4(),
        image_id=img_card.id,
        label="id card",
        confidence=0.92,
        bbox=[10.0, 10.0, 120.0, 120.0],
        crop_image_url="private://crop_cccd.jpg",
        is_primary=True,
    )

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=raw_jpeg_with_exif,
        ),
        patch(
            "app.services.detection_service.storage_client.upload_bytes",
            return_value="crop_cccd.jpg",
        ),
        patch(
            "app.services.detection_service.dino_client.detect_objects",
            return_value=[DinoDetectionResult("id card", 0.92, [10.0, 10.0, 120.0, 120.0])],
        ) as card_detector,
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=card_obj,
        ),
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"total": 1, "embedded": 1, "skipped": 0, "failed": 0, "errors": []},
        ),
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            return_value={
                "total": 1,
                "processed": 0,
                "skipped": 0,
                "empty_skipped": 0,
                "non_card_skipped": 0,
                "failed": 1,
                "errors": [{"object_id": str(card_obj.id), "error": "OCR timeout"}],
            },
        ),
        patch(
            "app.services.detection_service.ocr_service.redact_image_safely",
            return_value={
                "status": "no_sensitive_regions",
                "blurred_url": None,
                "redacted_regions": 0,
            },
        ) as mock_redact,
    ):
        detection_service.process_single_image(mock_db_b, img_card)

    mock_redact.assert_called_once()
    assert card_detector.call_args.kwargs["local_only"] is True
    assert img_card.thumbnail_url is None
    assert img_card.blurred_url is None


def test_exif_stripping_orientation_6_and_multi_card_redaction():
    exif_jpeg = _make_jpeg_with_exif_orientation_6(raw_w=400, raw_h=240)
    # Kiểm chứng ảnh input thực sự có EXIF Orientation=6
    with Image.open(io.BytesIO(exif_jpeg)) as orig_pil:
        assert orig_pil.info.get("exif") is not None
        assert orig_pil.size == (400, 240)

    # 1. `crop_image_bbox` phải gọi exif_transpose trước khi cắt (kích thước upright là 240x400)
    cropped_bytes = crop_image_bbox(exif_jpeg, [20.0, 220.0, 220.0, 380.0], padding_percent=0.0)
    with Image.open(io.BytesIO(cropped_bytes)) as crop_pil:
        assert crop_pil.size == (200, 160)
        assert crop_pil.info.get("exif") is None

    # 2. `redact_card_on_full_image`:
    #    - Xóa sạch toàn bộ EXIF/GPS khỏi ảnh blurred JPEG
    #    - Xử lý đúng ảnh EXIF Orientation=6 (upright 240x400)
    #    - Đa thẻ: thẻ #1 không có vùng nhạy cảm, thẻ #2 có số CCCD -> vẫn làm mờ thẻ #2
    lines_card1 = [OCRLine("CHỈ LÀ MẶT TRỐNG", 0.9, _poly(20, 20, 180, 50))]
    lines_card2 = [OCRLine("ID number: 079201001234", 0.95, _poly(40, 40, 860, 120))]
    parsed_card2 = parse_card_ocr_lines(lines_card2, post_title="CCCD")

    blurred_bytes, redacted_count = redact_card_on_full_image(
        exif_jpeg,
        card_items=[
            {"bbox": [10.0, 10.0, 230.0, 140.0], "ocr_lines": lines_card1, "parsed_card": None},
            {
                "bbox": [10.0, 220.0, 230.0, 380.0],
                "ocr_lines": lines_card2,
                "parsed_card": parsed_card2,
            },
        ],
    )
    assert blurred_bytes is not None
    assert redacted_count >= 1
    with Image.open(io.BytesIO(blurred_bytes)) as out_pil:
        assert out_pil.info.get("exif") is None
        assert out_pil.size == (240, 400)


def test_classify_sensitive_ocr_boxes_split_pan_4digit_cvv_and_hyphenated_mssv():
    # 1. PAN ngân hàng bị OCR tách thành 4 box nằm cùng hàng ngang
    split_pan_lines = [
        OCRLine("Vietcombank", 0.96, _poly(40, 20, 260, 60)),
        OCRLine("4111", 0.95, _poly(60, 160, 150, 195)),
        OCRLine("2222", 0.95, _poly(170, 162, 260, 197)),
        OCRLine("3333", 0.95, _poly(280, 159, 370, 194)),
        OCRLine("4444", 0.95, _poly(390, 161, 480, 196)),
        OCRLine("NGUYEN VAN AN", 0.95, _poly(60, 260, 340, 295)),
    ]
    parsed_bank = SimpleNamespace(card_type="bank_card", card_number_masked=None)
    pan_boxes = classify_sensitive_ocr_boxes(split_pan_lines, parsed_bank)
    assert len(pan_boxes) >= 1
    # Toàn bộ 4 nhóm số x: 60..480 phải nằm trong vùng che
    min_x = min(b[0] for b in pan_boxes)
    max_x = max(b[2] for b in pan_boxes)
    assert min_x <= 60 and max_x >= 480

    # 2. CVV 4 chữ số (Amex) cả dạng inline (CID 4829) lẫn đứng độc lập (4829)
    amex_lines = [
        OCRLine("AMERICAN EXPRESS", 0.95, _poly(40, 20, 320, 60)),
        OCRLine("CID 4829", 0.93, _poly(420, 120, 540, 150)),
        OCRLine("7391", 0.91, _poly(450, 180, 520, 210)),
    ]
    amex_boxes = classify_sensitive_ocr_boxes(amex_lines, parsed_bank)
    assert len(amex_boxes) == 2

    # 3. MSSV có dấu gạch nối (VD: 21-10456 hoặc SV-20210456)
    mssv_lines = [
        OCRLine("MSSV: 21-10456", 0.94, _poly(80, 200, 360, 235)),
        OCRLine("SV-20210456", 0.92, _poly(80, 260, 300, 295)),
        OCRLine("Lớp: D23CQAT01-B", 0.92, _poly(80, 310, 340, 345)),
    ]
    parsed_sv = SimpleNamespace(card_type="student_card", card_number_masked=None)
    sv_boxes = classify_sensitive_ocr_boxes(mssv_lines, parsed_sv)
    assert len(sv_boxes) == 2


def test_admin_list_reports_resolves_private_original_images_to_presigned_urls():
    report_id = uuid.uuid4()
    post_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    user_id = uuid.uuid4()

    report = SimpleNamespace(
        id=report_id,
        post_id=post_id,
        reporter_id=user_id,
        reason="spam",
        details="test",
        status="pending",
        reviewed_at=None,
        created_at=None,
    )
    post = SimpleNamespace(
        id=post_id,
        title="Nhặt được CCCD",
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        category_id=cat_id,
        location_name="Cổng A",
        user_id=user_id,
        created_at=None,
    )
    img = SimpleNamespace(
        post_id=post_id,
        original_url="private://secret_cccd.jpg",
        blurred_url="https://pub.example.com/blurred_cccd.jpg",
        thumbnail_url=None,
        processing_status=ProcessingStatusEnum.completed,
    )

    mock_db = MagicMock()
    q_reports = MagicMock()
    q_joined = q_reports.join.return_value
    q_joined.count.return_value = 1
    q_joined.order_by.return_value.offset.return_value.limit.return_value.all.return_value = [
        report
    ]

    q_pending = MagicMock()
    q_pending.filter.return_value.count.return_value = 1

    q_posts = MagicMock()
    q_posts.filter.return_value.all.return_value = [post]

    q_cats = MagicMock()
    q_cats.filter.return_value.all.return_value = [
        SimpleNamespace(id=cat_id, name="id_card", name_vi="Giấy tờ")
    ]

    q_imgs = MagicMock()
    q_imgs.filter.return_value.order_by.return_value.all.return_value = [img]

    mock_db.query.side_effect = [q_reports, q_pending, q_posts, q_cats, q_imgs]

    with (
        patch(
            "app.services.admin_service.user_repo.get_by_ids",
            return_value={user_id: SimpleNamespace(id=user_id, full_name="User A", email="a@b.c")},
        ),
        patch("app.services.admin_service.card_ocr_repo.get_by_post_ids", return_value={}),
        patch(
            "app.ai.privacy.card_redactor.storage_client.get_presigned_url",
            return_value="https://signed.example.com/secret_cccd.jpg?sig=1",
        ),
    ):
        res = admin_service.list_reports(mock_db)

    assert res["total"] == 1
    post_summary = res["items"][0]["post"]
    assert post_summary["raw_image_urls"] == ["https://signed.example.com/secret_cccd.jpg?sig=1"]
    assert post_summary["blurred_image_urls"] == ["https://pub.example.com/blurred_cccd.jpg"]


def test_processing_status_stays_processing_until_after_ocr_and_blur_finish():
    """
    Tái hiện lỗi thực tế ở chế độ 1-bucket:
    - Trong suốt thời gian CLIP + OCR + Blur đang chạy, `image.processing_status` PHẢI giữ ở `processing`
      (KHÔNG được đổi sang `completed` ngay sau Detection), để `resolve_public_image_url` không bị lộ
      ảnh thẻ gốc trong 5–60 giây chờ OCR/Blur.
    - Chỉ sau khi Blur xong mới chuyển sang `completed`.
    """
    mock_db = MagicMock()
    post_id = uuid.uuid4()
    image_id = uuid.uuid4()
    cat_id = uuid.uuid4()

    card_post = SimpleNamespace(
        id=post_id,
        title="test1",
        description=None,
        category_id=cat_id,
    )
    card_cat = SimpleNamespace(id=cat_id, name="documents", name_vi="Giấy tờ / Thẻ")
    mock_db.query.return_value.filter.return_value.first.side_effect = [card_post, card_cat]

    img = SimpleNamespace(
        id=image_id,
        post_id=post_id,
        original_url="https://pub.supabase.co/storage/v1/object/public/lost-and-found/raw_sv.jpg",
        blurred_url=None,
        thumbnail_url=None,
        processing_status=ProcessingStatusEnum.pending,
    )
    saved_obj = SimpleNamespace(
        id=uuid.uuid4(),
        image_id=image_id,
        label="id card",
        confidence=0.9,
        bbox=[10.0, 10.0, 100.0, 100.0],
        crop_image_url="https://pub.supabase.co/crop.jpg",
        auto_description=None,
        is_primary=True,
    )

    observed_status_during_ocr: list[ProcessingStatusEnum] = []
    observed_public_url_during_blur: list[str | None] = []

    def _fake_ocr(*args, **kwargs):
        observed_status_during_ocr.append(img.processing_status)
        return {
            "total": 1,
            "processed": 1,
            "skipped": 0,
            "empty_skipped": 0,
            "non_card_skipped": 0,
            "failed": 0,
            "errors": [],
        }

    def _fake_redact(*args, **kwargs):
        # Đúng thời điểm trước khi blur xong: API công khai KHÔNG ĐƯỢC trả về original_url!
        observed_public_url_during_blur.append(resolve_public_image_url(img, is_card_post=True))
        img.blurred_url = (
            "https://pub.supabase.co/storage/v1/object/public/lost-and-found/blurred_sv.jpg"
        )
        return {
            "status": "blurred",
            "blurred_url": img.blurred_url,
            "redacted_regions": 2,
        }

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=b"fake_bytes",
        ),
        patch(
            "app.services.detection_service.storage_client.upload_bytes", return_value="crop.jpg"
        ),
        patch(
            "app.services.detection_service.storage_client.get_file_url",
            return_value="https://pub.supabase.co/crop.jpg",
        ),
        patch("app.services.detection_service.crop_image_bbox", return_value=b"crop_bytes"),
        patch(
            "app.services.detection_service.dino_client.detect_objects",
            return_value=[DinoDetectionResult("id card", 0.9, [10.0, 10.0, 100.0, 100.0])],
        ),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=saved_obj,
        ),
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"total": 1, "embedded": 1, "skipped": 0, "failed": 0, "errors": []},
        ),
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            side_effect=_fake_ocr,
        ),
        patch(
            "app.services.detection_service.ocr_service.redact_image_safely",
            side_effect=_fake_redact,
        ),
    ):
        detection_service.process_single_image(mock_db, img)

    assert observed_status_during_ocr == [ProcessingStatusEnum.processing]
    assert observed_public_url_during_blur == [None]
    assert img.processing_status == ProcessingStatusEnum.completed
    assert resolve_public_image_url(img, is_card_post=True) == img.blurred_url
