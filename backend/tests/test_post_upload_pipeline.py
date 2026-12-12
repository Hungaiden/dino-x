import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from app.ai.detection.dino_client import DinoDetectionResult
from app.api.routes.posts import create_post
from app.models.enums import PostStatusEnum, PostTypeEnum, ProcessingStatusEnum
from app.services.detection_service import detection_service
from app.services.post_service import normalize_location_payload


def test_process_single_image_stops_at_embedding_and_uses_base64_for_local_minio():
    """
    Khi xử lý ảnh mới upload vào MinIO local (http://localhost:9000/...):
    1. Chuyển bytes ảnh thành data:image/jpeg;base64,... để gửi cho DINO.
    2. Crop vật thể và lưu vào detected_objects.
    3. Gọi embedding_service.embed_objects_safely để sinh vector 512 chiều.
    4. KHÔNG gọi matching_service.match_post_safely (dừng ở bước lưu vector 512D).
    """
    mock_db = MagicMock()
    post_id = uuid.uuid4()
    image_id = uuid.uuid4()
    category_id = uuid.uuid4()
    obj_id = uuid.uuid4()

    mock_post = MagicMock()
    mock_post.id = post_id
    mock_post.title = "Rơi ví da màu đen"
    mock_post.description = "Ví da nam"
    mock_post.category_id = category_id

    mock_category = MagicMock()
    mock_category.id = category_id
    mock_category.name = "wallet"
    mock_category.name_vi = "Ví / Bóp"

    mock_db.query.return_value.filter.return_value.first.side_effect = [
        mock_post,
        mock_category,
    ]

    mock_image = MagicMock()
    mock_image.id = image_id
    mock_image.post_id = post_id
    mock_image.original_url = "http://localhost:9000/lost-and-found/test_wallet.jpg"
    mock_image.processing_status = ProcessingStatusEnum.pending

    fake_saved_obj = MagicMock()
    fake_saved_obj.id = obj_id
    fake_saved_obj.label = "wallet"
    fake_saved_obj.confidence = 0.88
    fake_saved_obj.bbox = [10.0, 20.0, 120.0, 220.0]
    fake_saved_obj.crop_image_url = "http://localhost:9000/lost-and-found/crop_1.jpg"
    fake_saved_obj.is_primary = True

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=b"fake_jpeg_bytes",
        ) as mock_get_bytes,
        patch(
            "app.services.detection_service.storage_client.upload_bytes",
            return_value="crop_1.jpg",
        ),
        patch(
            "app.services.detection_service.storage_client.get_file_url",
            return_value="http://localhost:9000/lost-and-found/crop_1.jpg",
        ),
        patch(
            "app.services.detection_service.crop_image_bbox",
            return_value=b"cropped_jpeg_bytes",
        ),
        patch(
            "app.services.detection_service.dino_client.detect_objects",
            return_value=[DinoDetectionResult("wallet", 0.88, [10.0, 20.0, 120.0, 220.0])],
        ) as mock_detect,
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=fake_saved_obj,
        ),
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"total": 1, "embedded": 1, "skipped": 0, "failed": 0, "errors": []},
        ) as mock_embed,
        patch("app.services.detection_service.matching_service.match_post_safely") as mock_match,
    ):
        result = detection_service.process_single_image(mock_db, mock_image)

    # 1. Phải đọc bytes từ MinIO và truyền dạng data:image/jpeg;base64,... cho DINO
    mock_get_bytes.assert_called_once_with("http://localhost:9000/lost-and-found/test_wallet.jpg")
    called_img_arg = mock_detect.call_args.kwargs["image_url_or_base64"]
    assert called_img_arg.startswith("data:image/jpeg;base64,")

    # 2. Phải chạy bước Embedding 512 chiều
    mock_embed.assert_called_once()

    # 3. KHÔNG tự động chạy Matching khi lưu bài
    mock_match.assert_not_called()

    # 4. Kết quả trả về xác nhận đã có embedding
    assert result["status"] == "completed"
    assert result["embedding"]["embedded"] == 1
    assert result["objects"][0]["has_embedding"] is True


def test_create_post_runs_synchronously_to_embedding_and_matching():
    """
    Khi gọi create_post từ Form (mặc định run_async=False, run_matching=True):
    - Gắn user_id của người đang đăng nhập.
    - Chạy đồng bộ detection_service.process_post_images(..., run_matching=True).
    - Trả về bài đăng kèm pipeline_results.
    """
    mock_db = MagicMock()
    mock_bg = MagicMock()
    post_id = uuid.uuid4()
    cat_id = uuid.uuid4()
    user_id = uuid.uuid4()

    fake_user = MagicMock()
    fake_user.id = user_id
    fake_user.role = "user"

    fake_post = MagicMock()
    fake_post.id = post_id
    fake_post.user_id = user_id
    fake_post.title = "Nhặt được tai nghe AirPods"
    fake_post.description = "Hộp sạc màu trắng"
    fake_post.post_type = PostTypeEnum.found
    fake_post.category_id = cat_id
    fake_post.location_name = "Thư viện Tạ Quang Bửu"
    fake_post.event_time = datetime.now(timezone.utc)
    fake_post.status = PostStatusEnum.active
    fake_post.created_at = datetime.now(timezone.utc)

    fake_pipeline = [
        {
            "image_id": str(uuid.uuid4()),
            "status": "completed",
            "detected_count": 1,
            "objects": [
                {
                    "id": str(uuid.uuid4()),
                    "label": "airpods",
                    "confidence": 0.91,
                    "bbox": [15.0, 25.0, 150.0, 180.0],
                    "crop_image_url": "http://localhost:9000/lost-and-found/crop_airpods.jpg",
                    "is_primary": True,
                    "has_embedding": True,
                }
            ],
            "embedding": {"embedded": 1, "skipped": 0, "failed": 0},
            "matching": {"matches_created": 2, "matches_updated": 0},
        }
    ]

    dummy_file = MagicMock()
    dummy_file.filename = "airpods.jpg"

    with (
        patch(
            "app.api.routes.posts.post_service.create_post", return_value=fake_post
        ) as mock_create,
        patch(
            "app.api.routes.posts.detection_service.process_post_images",
            return_value=fake_pipeline,
        ) as mock_process,
    ):
        response = create_post(
            background_tasks=mock_bg,
            post_type=PostTypeEnum.found,
            title="Nhặt được tai nghe AirPods",
            category_id=cat_id,
            description="Hộp sạc màu trắng",
            location_name="Thư viện Tạ Quang Bửu",
            event_time=None,
            run_async=False,
            run_matching=True,
            files=[dummy_file],
            current_user=fake_user,
            db=mock_db,
        )

    assert mock_create.call_args.kwargs["user_id"] == user_id
    mock_process.assert_called_once_with(post_id, run_matching=True, db=mock_db)
    mock_bg.add_task.assert_not_called()
    assert response["id"] == post_id
    assert response["user_id"] == user_id
    assert response["pipeline_results"] == fake_pipeline


def test_normalize_location_payload_for_lost_and_found():
    # 1. Tin LOST có lộ trình 3 điểm -> latitude, longitude lấy từ điểm đầu tiên route_points[0]
    raw_json = '[{"order": 2, "latitude": 10.78, "longitude": 106.66}, {"order": 1, "latitude": 10.77, "longitude": 106.65}, {"order": 3, "latitude": 10.79, "longitude": 106.67}]'
    lat, lng, radius, pts = normalize_location_payload(
        PostTypeEnum.lost,
        radius_meters=450.0,
        route_points=raw_json,
    )
    assert lat == 10.77
    assert lng == 106.65
    assert radius == 450.0
    assert len(pts) == 3
    assert [p["order"] for p in pts] == [1, 2, 3]

    # 2. Tin FOUND luôn giới hạn đúng 1 điểm duy nhất dù truyền nhiều điểm
    lat_f, lng_f, radius_f, pts_f = normalize_location_payload(
        PostTypeEnum.found,
        route_points=raw_json,
    )
    assert lat_f == 10.77
    assert lng_f == 106.65
    assert radius_f == 300.0
    assert len(pts_f) == 1


def test_process_single_image_falls_back_to_full_frame_when_detector_offline():
    """
    Khi Grounding DINO service (:8001) chưa bật / lỗi kết nối:
    - Không đánh failed làm chết CLIP/OCR/Matching.
    - Tạo 1 DetectedObject dự phòng toàn khung (is_primary=True, crop_image_url=original_url).
    - Vẫn chạy đầy đủ CLIP 512D embedding và Card OCR.
    """
    mock_db = MagicMock()
    post_id = uuid.uuid4()
    image_id = uuid.uuid4()
    category_id = uuid.uuid4()
    obj_id = uuid.uuid4()

    mock_post = MagicMock()
    mock_post.id = post_id
    mock_post.title = "Nhặt được CCCD có tên Nguyễn Minh Quân"
    mock_post.description = "CCCD nhặt được tại Hà Đông"
    mock_post.category_id = category_id

    mock_category = MagicMock()
    mock_category.id = category_id
    mock_category.name = "id_card"
    mock_category.name_vi = "Giấy tờ / Thẻ"

    mock_db.query.return_value.filter.return_value.first.side_effect = [
        mock_post,
        mock_category,
    ]

    mock_image = MagicMock()
    mock_image.id = image_id
    mock_image.post_id = post_id
    mock_image.original_url = (
        "https://example.supabase.co/storage/v1/object/public/lost-and-found/cccd.jpg"
    )
    mock_image.processing_status = ProcessingStatusEnum.pending

    fake_saved_obj = MagicMock()
    fake_saved_obj.id = obj_id
    fake_saved_obj.label = "id card"
    fake_saved_obj.confidence = 0.5
    fake_saved_obj.bbox = None
    fake_saved_obj.crop_image_url = mock_image.original_url
    fake_saved_obj.auto_description = "[CCCD/CMND] Chủ thẻ: NGUYỄN MINH QUÂN"
    fake_saved_obj.is_primary = True

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=b"fake_cccd_bytes",
        ),
        patch(
            "app.services.detection_service.dino_client.detect_objects",
            side_effect=RuntimeError(
                "Cannot connect to Grounding DINO service at http://127.0.0.1:8001/v1/detect"
            ),
        ),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=fake_saved_obj,
        ) as mock_create_obj,
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"total": 1, "embedded": 1, "skipped": 0, "failed": 0, "errors": []},
        ) as mock_embed,
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            return_value={
                "total": 1,
                "processed": 1,
                "skipped": 0,
                "empty_skipped": 0,
                "non_card_skipped": 0,
                "failed": 0,
                "errors": [],
            },
        ) as mock_ocr,
    ):
        result = detection_service.process_single_image(mock_db, mock_image)

    assert result["status"] == "completed"
    assert result["fallback_mode"] == "full_frame"
    assert result["detected_count"] == 1
    assert mock_image.processing_status == ProcessingStatusEnum.completed
    assert mock_create_obj.call_args.kwargs["crop_image_url"] == mock_image.original_url
    assert mock_create_obj.call_args.kwargs["is_primary"] is True
    mock_embed.assert_called_once()
    mock_ocr.assert_called_once()


def test_process_single_image_deduplicates_generic_category_multi_box_detections():
    """
    Khi bài đăng thuộc danh mục 'documents' có tiêu đề chung chung (is_specific_extracted=False)
    nhưng detector trả về 3 box trùng lặp + 1 sub-box góc thẻ:
    - detection_service phải khử trùng lặp còn đúng 1 DetectedObject (is_primary=True).
    """
    mock_db = MagicMock()
    post_id = uuid.uuid4()
    image_id = uuid.uuid4()
    category_id = uuid.uuid4()
    obj_id = uuid.uuid4()

    mock_post = MagicMock()
    mock_post.id = post_id
    mock_post.title = "Nhặt được đồ ở cổng trường"
    mock_post.description = "Ai làm rơi liên hệ nhận lại"
    mock_post.category_id = category_id

    mock_category = MagicMock()
    mock_category.id = category_id
    mock_category.name = "documents"
    mock_category.name_vi = "Giấy tờ / Thẻ"

    mock_db.query.return_value.filter.return_value.first.side_effect = [
        mock_post,
        mock_category,
    ]

    mock_image = MagicMock()
    mock_image.id = image_id
    mock_image.post_id = post_id
    mock_image.original_url = (
        "https://example.supabase.co/storage/v1/object/public/lost-and-found/gplx.jpg"
    )
    mock_image.processing_status = ProcessingStatusEnum.pending

    fake_saved_obj = MagicMock()
    fake_saved_obj.id = obj_id
    fake_saved_obj.label = "driver license"
    fake_saved_obj.confidence = 0.78
    fake_saved_obj.bbox = [10.0, 10.0, 590.0, 390.0]
    fake_saved_obj.crop_image_url = "private://crop_gplx.jpg"
    fake_saved_obj.auto_description = None
    fake_saved_obj.is_primary = True

    raw_detections = [
        DinoDetectionResult("driver license", 0.78, [10.0, 10.0, 590.0, 390.0]),
        DinoDetectionResult("id card", 0.66, [12.0, 14.0, 586.0, 386.0]),
        DinoDetectionResult("document", 0.55, [8.0, 12.0, 592.0, 392.0]),
        DinoDetectionResult("card", 0.42, [20.0, 15.0, 140.0, 85.0]),
    ]

    with (
        patch(
            "app.services.detection_service.storage_client.get_file_bytes",
            return_value=b"fake_gplx_bytes",
        ),
        patch(
            "app.services.detection_service.storage_client.upload_bytes",
            return_value="private://crop_gplx.jpg",
        ),
        patch("app.services.detection_service.storage_client.get_file_url", return_value=""),
        patch(
            "app.services.detection_service.crop_image_bbox",
            return_value=b"cropped_gplx_bytes",
        ),
        patch(
            "app.services.detection_service.dino_client.detect_objects",
            return_value=raw_detections,
        ),
        patch("app.services.detection_service.detected_object_repo.delete_by_image_id"),
        patch(
            "app.services.detection_service.detected_object_repo.create_detected_object",
            return_value=fake_saved_obj,
        ) as mock_create_obj,
        patch(
            "app.services.detection_service.embedding_service.embed_objects_safely",
            return_value={"total": 1, "embedded": 1, "skipped": 0, "failed": 0, "errors": []},
        ),
        patch(
            "app.services.detection_service.ocr_service.process_objects_safely",
            return_value={
                "total": 1,
                "processed": 1,
                "skipped": 0,
                "empty_skipped": 0,
                "non_card_skipped": 0,
                "failed": 0,
                "errors": [],
            },
        ),
        patch(
            "app.services.detection_service.ocr_service.redact_image_safely",
            return_value={"status": "blurred", "redacted_regions": 1},
        ),
    ):
        result = detection_service.process_single_image(mock_db, mock_image)

    assert result["status"] == "completed"
    assert result["detected_count"] == 1
    assert mock_create_obj.call_count == 1
    assert mock_create_obj.call_args.kwargs["label"] == "driver license"
    assert mock_create_obj.call_args.kwargs["is_primary"] is True
