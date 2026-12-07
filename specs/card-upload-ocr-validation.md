# Pre-Upload Card OCR Quality Validation (Cách 1)

- **Ngày tạo:** 2026-12-07
- **Phạm vi (Scope):** `fullstack` (`backend` + `frontend`)
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Khi người dùng đăng tin **nhặt được giấy tờ/thẻ (`found`)** với ảnh quá nhỏ, mờ hoặc lóa sáng (ví dụ thẻ sinh viên `267x205 px`), OCR chỉ đọc ra ký tự vỡ (`holder_name=None`, `card_number=None`), bước làm mờ bảo mật trả về `no_sensitive_regions` (`blurred_url=None`).
- Hệ quả:
  1. Ảnh bị giữ kín trong kho riêng tư khiến bài đăng không hiển thị ảnh công khai và người đăng không biết ảnh bị mờ cần chụp lại.
  2. Do thiếu cả họ tên và số thẻ/MSSV, cổng xung đột định danh (`identity_conflict`) không kích hoạt được khi matching hai thẻ cùng phôi trường/loại, dễ gây khớp nhầm điểm cao.

### Mục tiêu cần đạt (Goals):
- [x] Xây dựng bộ đánh giá chất lượng OCR thẻ tập trung theo đúng tiêu chí Mục 4 (`ocr_confidence >= 0.70`, trích được trường định danh tối thiểu theo `card_type`, và xác định được vùng che mờ khi có bounding box OCR).
- [x] Chặn ngay tại cửa vào `POST /api/posts` trước khi ghi DB và trước khi upload lên Storage đối với bài thẻ thuộc phạm vi kiểm duyệt (mặc định `found`, cấu hình được qua `CARD_UPLOAD_VALIDATION_SCOPE`), trả về HTTP `422` kèm thông báo hướng dẫn chụp lại ảnh rõ nét.
- [x] Bổ sung trường đánh giá chất lượng (`is_quality_valid`, `quality_reason_code`, `quality_message`) vào `POST /api/ocr/extract-card` để người dùng biết sớm ngay khi bấm "Quét OCR" trên form đăng tin.
- [x] Cập nhật `CreatePostPage.jsx` hiển thị hướng dẫn chụp ảnh thẻ rõ nét, trạng thái đang kiểm tra ảnh thẻ khi submit, và cảnh báo rõ ràng khi ảnh không đạt chuẩn mà không làm mất dữ liệu form đã nhập.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thay đổi schema database, không thêm migration Alembic, không thêm trạng thái `needs_retake` vào `ProcessingStatusEnum`.
- Không thay đổi luồng đăng bài bất đồng bộ của các món đồ thường (không phải giấy tờ/thẻ).
- Không khóa cứng bài mất đồ (`lost`) mặc định để tránh chặn người bị mất chỉ còn ảnh cũ.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### Cấu hình (`backend/app/core/config.py`):
- `CARD_UPLOAD_VALIDATION_ENABLED: bool = True`
- `CARD_UPLOAD_MIN_OCR_CONFIDENCE: float = 0.70`
- `CARD_UPLOAD_VALIDATION_SCOPE: str = "found"` (`"found"` | `"all"` | `"off"`)

### Quy tắc đánh giá chất lượng (`ocr_service.evaluate_card_ocr_quality`):
1. Không có tín hiệu OCR (text/tên/số thẻ đều trống) → `is_valid=False`, `reason_code="ocr_unreadable"`.
2. `ocr_confidence < CARD_UPLOAD_MIN_OCR_CONFIDENCE` (`0.70`) → `is_valid=False`, `reason_code="low_ocr_confidence"`.
3. Kiểm tra trường định danh tối thiểu theo `card_type`:
   - Nhóm thẻ chuyên biệt (`cccd`, `student_card`, `bank_card`, `driver_license`):
     - Bắt buộc có `card_number_hash`. Nếu thiếu → `reason_code="missing_card_number"`.
     - Nếu `extracted_metadata["lines"]` có dữ liệu bbox mà `classify_sensitive_ocr_boxes(ocr_lines, parsed)` trả về rỗng → `reason_code="no_sensitive_region_to_redact"`.
   - Nhóm `other_card` (hoặc chưa phân loại):
     - Bắt buộc có ít nhất 1 trong 2: `card_number_hash` hoặc `holder_name_norm`. Nếu thiếu cả 2 → `reason_code="missing_card_identity"`.

### Luồng xử lý `POST /api/posts`:
1. Validate form & định dạng file ảnh như hiện tại (`read_and_validate_image_sync`).
2. Nếu bài đăng thuộc ngữ cảnh thẻ (`is_card_post_context`) và thuộc `CARD_UPLOAD_VALIDATION_SCOPE` (và `OCR_ENABLED=True`, `CARD_UPLOAD_VALIDATION_ENABLED=True`):
   - Chạy `ocr_service.validate_card_images_before_upload(...)` trên danh sách ảnh trước khi upload lên Storage và trước khi insert `Post`.
   - Với từng ảnh: gọi `dino_client.detect_objects` để cắt vùng thẻ (fallback full-frame nếu detector không trả box hoặc tạm lỗi), sau đó chạy `card_ocr_engine.extract_card` và đánh giá qua `evaluate_card_ocr_quality`.
   - Short-circuit ngay khi có **ít nhất 1 ảnh** đạt chuẩn (`is_valid=True`).
   - Nếu **tất cả ảnh đều không đạt**:
     - Nếu toàn bộ lỗi do OCR service mất kết nối/timeout → raise `CardValidationServiceUnavailableError` → HTTP **`503 Service Unavailable`**.
     - Ngược lại → raise `CardImageValidationError` → HTTP **`422 Unprocessable Entity`** với thông điệp tiếng Việt chi tiết yêu cầu chụp lại ảnh.
3. Nếu đạt chuẩn (hoặc là đồ thường / nằm ngoài scope): tiếp tục upload Storage, lưu DB và đẩy pipeline AI như hiện tại.

### API Contract:
- **`POST /api/posts`**:
  - Không đổi request/response `201 Created`.
  - Bổ sung phản hồi `422 Unprocessable Entity` (`{"detail": "..."}`) khi ảnh thẻ không đạt chuẩn OCR/che mờ, và `503 Service Unavailable` khi OCR service tạm gián đoạn.
- **`POST /api/ocr/extract-card`**:
  - Giữ nguyên toàn bộ trường hiện có trên `CardOCRExtractResponse`, bổ sung 3 trường tương thích ngược:
    - `is_quality_valid: bool = True`
    - `quality_reason_code: str | None = None`
    - `quality_message: str | None = None`

### Database Changes:
- Không có thay đổi database.

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Spec):** Tạo spec `specs/card-upload-ocr-validation.md`.
- [x] **Task 2 (Tests - RED):** Viết unit tests trong `backend/tests/test_card_upload_ocr_validation.py` kiểm chứng quy tắc Mục 4, `POST /api/posts` chặn `422`/`503` không upload Storage & không tạo Post, trường hợp đạt chuẩn cho qua, đồ thường bỏ qua, `lost` vs `found` theo scope, và `POST /api/ocr/extract-card` trả quality flags.
- [x] **Task 3 (Backend Implementation - GREEN):**
  - Thêm cấu hình `CARD_UPLOAD_VALIDATION_*` trong `backend/app/core/config.py`.
  - Thêm `CardImageValidationError`, `CardValidationServiceUnavailableError`, `evaluate_card_ocr_quality`, và `validate_card_images_before_upload` trong `backend/app/services/ocr_service.py`.
  - Tích hợp pre-check trong `post_service.create_post` (`backend/app/services/post_service.py`) và map lỗi `422`/`503` trong `backend/app/api/routes/posts.py`.
  - Bổ sung `is_quality_valid`, `quality_reason_code`, `quality_message` vào `CardOCRExtractResponse` (`backend/app/schemas/ocr.py`) và `backend/app/api/routes/ocr.py`.
- [x] **Task 4 (Frontend UI):** Cập nhật `frontend/src/pages/CreatePostPage.jsx` hiển thị lưu ý chụp ảnh thẻ rõ nét, cảnh báo kết quả quét OCR chưa đạt chuẩn, trạng thái nút submit khi đang kiểm tra ảnh thẻ, và cuộn/nhấn mạnh lỗi khi bị từ chối chụp lại ảnh.
- [x] **Task 5 (Verify & Docker):** Chạy `ruff check`, `ruff format --check`, `pytest`, `npm run lint`, `npm run build`, rebuild Docker containers và xác minh live.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

```text
Backend Ruff:
All checks passed!
127 files already formatted

Backend Pytest (unit suite):
262 passed, 6 deselected, 3 warnings in 19.02s

Frontend Lint & Build:
oxlint: Found 0 warnings and 0 errors (29 files)
vite build: built in 1.64s

Docker Stack & Live Smoke Test on Real Cards:
6/6 containers Up (healthy) | http://localhost/ -> 200 | http://localhost/api/categories -> 200
BLURRY_CARD (9feafed0...) -> REJECTED (422): missing_card_number
SHARP_CARD  (2ab50e6b...) -> ACCEPTED: {'is_valid': True, 'ocr_confidence': 0.9307, 'card_type': 'student_card', 'has_card_number': True, 'has_holder_name': True}
```
