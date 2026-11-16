# Sửa Luồng Upload Bài Đăng Trên Form Hiện Tại Đến Bước Lưu Vector CLIP 512 Chiều

- **Ngày tạo:** 2026-11-11
- **Phạm vi (Scope):** `fullstack`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
1. **Khi điền Form hiện tại (`CreatePostForm.jsx`) và bấm "Đăng Tin Ngay", hệ thống cần chạy thật đến bước lưu Vector 512 chiều (`object_embeddings`) và dừng lại, chưa tính Matching:**
   - Hiện tại `POST /api/posts` (`app/api/routes/posts.py`) chỉ lưu bài và ảnh gốc rồi đẩy `detection_service.process_post_images` vào `BackgroundTasks` và trả về ngay khi chưa có kết quả nhận diện hay vector.
   - Trong `DetectionService.process_single_image` (`app/services/detection_service.py`), hệ thống đang truyền trực tiếp `image.original_url` (`http://localhost:9000/...` khi dùng MinIO local) sang AI khiến DINO-X Cloud không tải được ảnh local, đồng thời đang tự động gọi `matching_service.match_post_safely(db, post.id)` ở bước 9.

### Mục tiêu cần đạt (Goals):
- [x] **Sửa `DetectionService` (`app/services/detection_service.py`):**
  - Đọc `original_bytes` từ MinIO và chuyển thành `data:image/jpeg;base64,...` khi URL là local (`localhost` / `127.0.0.1`) trước khi gọi `dino_client.detect_objects` để cả Grounding DINO Local (`:8001`) lẫn DINO-X Cloud đều xử lý được.
  - Thêm cờ `run_matching: bool = False` (mặc định `False`) trong `process_single_image` và `process_post_images`: sau khi chạy xong `embedding_service.embed_objects_safely` (sinh vector CLIP 512 chiều lưu vào `object_embeddings`), dừng lại luôn mà **không gọi `matching_service.match_post_safely`**.
- [x] **Sửa `POST /api/posts` (`app/api/routes/posts.py`) và `PostResponse` (`app/schemas/post.py`):**
  - Mặc định chạy đồng bộ (`run_async: bool = False`) từ lúc tạo bài $\rightarrow$ upload ảnh gốc lên MinIO $\rightarrow$ chạy AI Detection & Crop (`detected_objects`) $\rightarrow$ chạy CLIP ViT-B/32 sinh vector 512 chiều (`object_embeddings`).
  - Trả về đầy đủ thông tin bài đăng kèm kết quả `pipeline_results` (danh sách vật thể phát hiện được, ảnh crop, nhãn, điểm confidence, trạng thái `has_embedding` / số vector 512 chiều đã lưu).
- [x] **Cập nhật trên Form hiện tại (`frontend/src/components/CreatePostForm.jsx`):**
  - Giữ nguyên giao diện Form hiện tại (không thêm danh sách bài cũ).
  - Hiển thị trạng thái khi đang xử lý luồng (tải ảnh $\rightarrow$ nhận diện & crop $\rightarrow$ trích xuất vector CLIP 512D).
  - Sau khi hoàn tất, hiển thị ngay trên Form thông tin các vật thể vừa được phát hiện, ảnh crop và trạng thái xác nhận đã lưu Vector 512 chiều vào Database.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thêm bảng hiển thị bài cũ trên màn hình Form.
- Không chạy tính điểm Matching khi submit Form tạo bài đăng.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### API Contract:
- **Endpoint:** `POST /api/posts`
- **Query Params:** `run_async: bool = False` (mặc định chạy đồng bộ đến hết bước lưu Vector 512D).
- **Response (200 OK - `PostResponse`):**
  ```json
  {
    "id": "uuid",
    "title": "Ví da màu đen",
    "post_type": "found",
    "category_id": "uuid",
    "location_name": "Cổng Parabol",
    "event_time": "2026-11-10T08:00:00Z",
    "status": "active",
    "created_at": "2026-11-11T15:00:00Z",
    "pipeline_results": [
      {
        "image_id": "uuid",
        "status": "completed",
        "detected_count": 1,
        "objects": [
          {
            "id": "uuid",
            "label": "wallet",
            "confidence": 0.85,
            "bbox": [10.0, 20.0, 200.0, 300.0],
            "crop_image_url": "http://localhost:9000/...",
            "is_primary": true,
            "has_embedding": true
          }
        ],
        "embedding": {
          "embedded": 1,
          "skipped": 0,
          "failed": 0
        }
      }
    ]
  }
  ```

### Database Changes:
- Không thay đổi cấu trúc bảng Database.

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

Thực hiện theo thứ tự phụ thuộc:

- [x] **Task 1 (TDD Tests):** Viết unit test trong `backend/tests/test_post_upload_pipeline.py` kiểm tra:
  - `DetectionService.process_single_image` mặc định dừng ở bước lưu vector CLIP 512 chiều (`run_matching=False`, không gọi `matching_service.match_post_safely`).
  - Khi URL ảnh là `http://localhost:9000/...`, tự động chuyển bytes ảnh từ MinIO thành chuỗi `data:image/jpeg;base64,...` khi truyền vào `dino_client.detect_objects`.
  - `POST /api/posts` chạy đồng bộ đến bước lưu vector 512 chiều và trả về `pipeline_results`.
- [x] **Task 2 (Service Logic):** Cập nhật `backend/app/services/detection_service.py`.
- [x] **Task 3 (Schema & Router):** Cập nhật `backend/app/schemas/post.py` và `backend/app/api/routes/posts.py`.
- [x] **Task 4 (Frontend Form):** Cập nhật `frontend/src/components/CreatePostForm.jsx` để hiển thị tiến trình và kết quả lưu vật thể + vector 512 chiều ngay sau khi submit Form.
- [x] **Task 5 (Verification Gates):** Chạy `make lint`, `make test` ở `backend/` và `npm run lint` ở `frontend/`.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

*Ghi lại kết quả chạy lệnh kiểm tra thực tế (paste terminal output):*

### Lệnh chạy:
```bash
cd backend && make lint && make test
cd frontend && npm run lint
```

### Kết quả:
```text
Running linter...
.venv/bin/ruff check app/
All checks passed!
.venv/bin/ruff format app/
57 files left unchanged
Running tests...
.venv/bin/pytest tests/
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.1.1, pluggy-1.6.0
rootdir: /home/hung/Projects/do-/backend
configfile: pyproject.toml
plugins: anyio-4.15.0
collected 20 items

tests/test_batch_process.py ......                                       [ 30%]
tests/test_dino_client_providers.py ....                                 [ 50%]
tests/test_matching_scorer.py .......                                    [ 85%]
tests/test_post_upload_pipeline.py ..                                    [ 95%]
tests/test_smoke.py .                                                    [100%]

======================= 20 passed, 2 warnings in 11.46s ========================

> frontend@0.0.0 lint
> oxlint
Found 2 warnings and 0 errors.
Finished in 55ms on 8 files with 104 rules using 16 threads.
```
