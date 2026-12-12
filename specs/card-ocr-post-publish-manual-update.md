# Cho Phép Đăng Ảnh Thẻ Mờ (Lost & Found) & Yêu Cầu Bổ Sung OCR Sau Khi Đăng (Phương Án A)

- **Ngày tạo:** 2026-12-12
- **Phạm vi (Scope):** `fullstack`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
1. Hiện tại với tin Nhặt được (`found`) thuộc danh mục thẻ/giấy tờ, cổng `validate_card_images_before_upload` chặn HTTP `422` nếu ảnh mờ/không đọc đủ OCR và bắt người dùng chụp lại trước khi đăng.
2. Khi ảnh mờ đọc rỗng (`empty_text`) hoặc độ tin cậy thấp không có trường định danh, `ocr_service` bỏ qua không lưu dòng `CardOCRResult`, khiến trang chi tiết bài đăng không có bản ghi OCR (`ocr.id`) để chủ bài bấm cập nhật thủ công.
3. Trên giao diện `PostDetailPage.jsx`, khi OCR chưa đọc đủ thông tin thẻ, hệ thống chưa phân biệt trạng thái `needs_manual_update` và chưa tự động mở form nhắc chủ bài cập nhật.

### Mục tiêu cần đạt (Goals):
- [x] **Không chặn lúc đăng bài (cả `lost` và `found`):** Bỏ chặn HTTP `422` tiền kiểm trong `post_service.create_post` và đặt mặc định `CARD_UPLOAD_VALIDATION_ENABLED = False`; ảnh thẻ mờ vẫn được lưu và chạy pipeline AI (Detection → Crop → CLIP → OCR → Privacy Blur → Matching) bình thường.
- [x] **Hai nhánh rõ ràng sau khi OCR chạy cho cả `lost` và `found`:**
  - **TH1 (OCR đạt chuẩn theo `evaluate_card_ocr_quality`):** Lưu `CardOCRResult` bình thường (`needs_manual_update: False`).
  - **TH2 (Ảnh mờ / OCR rỗng / thiếu số thẻ hoặc độ tin cậy < 70%):** Vẫn tạo/cập nhật bản ghi `CardOCRResult` gắn với `DetectedObject` thẻ kèm cờ `extracted_metadata["needs_manual_update"] = True`, `ocr_status = "needs_manual_update"`, `quality_reason_code`, `quality_message` (không ghi chuỗi rác vào `detected_objects.auto_description`).
- [x] **Cập nhật thủ công & chạy lại Matching (`update_card_ocr_record`):** Bắt buộc có ít nhất `holder_name` hoặc `card_number` khi hoàn tất bản ghi đang ở trạng thái `needs_manual_update`; khi lưu xong thì gỡ cờ `needs_manual_update`, đánh dấu `manually_edited = True` và chạy lại `matching_service.match_post_safely`.
- [x] **Frontend (`CreatePostPage.jsx` & `PostDetailPage.jsx`):**
  - Bỏ cảnh báo bắt chụp lại khi đăng; giải thích rõ có thể bổ sung OCR sau khi đăng cho cả `lost` và `found`.
  - Trên `PostDetailPage.jsx`, nếu chủ bài đăng hoặc Admin mở bài có bản ghi `needs_manual_update === true`, hiển thị banner cảnh báo nổi bật và tự động mở form cập nhật thông tin OCR đầu tiên; sau khi lưu xong tự làm mới danh sách gợi ý khớp.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thay đổi schema bảng `card_ocr_results` / không tạo migration Alembic (tận dụng cột JSON `extracted_metadata`).
- Không chặn hiển thị bài đăng trên Feed hay chặn CLIP matching trong lúc chủ bài chưa bổ sung OCR (theo Phương án A).

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### Backend:
- `app/core/config.py`: Đặt mặc định `CARD_UPLOAD_VALIDATION_ENABLED: bool = False`.
- `app/services/post_service.py`: Bỏ bước gọi chặn `ocr_service.validate_card_images_before_upload(...)` trong `create_post`.
- `app/services/ocr_service.py`:
  - `process_detected_object`: Chấm `quality = self.evaluate_card_ocr_quality(parsed)` cho mọi vật thể thẻ (`is_card_candidate == True`). Nếu `not has_signal` hoặc `(not has_identity and is_low_conf)`, vẫn upsert `CardOCRResult` placeholder (`holder_name=None`, `card_number_*=None`, `auto_description=None` trên `DetectedObject`) với `extracted_metadata["needs_manual_update"] = True`; nếu có tín hiệu định danh nhưng `!quality["is_valid"]` cũng gắn `needs_manual_update = True`.
  - `update_card_ocr_record`: Khi `was_pending_manual` là `True`, kiểm tra sau cập nhật phải có ít nhất `holder_name` hoặc `card_number_hash` / `card_number_masked` (không cho lưu rỗng), sau đó set `needs_manual_update = False`, `manually_edited = True`, `ocr_status = "manually_verified"`, xóa `quality_reason_code`/`quality_message`, và kích hoạt `matching_service.match_post_safely`.

### Frontend:
- `frontend/src/pages/CreatePostPage.jsx`: Cập nhật banner cho `isCardContext` (cả `lost` và `found`) giải thích không chặn ảnh mờ và có thể bổ sung sau; gỡ tiêu đề báo lỗi "chụp lại ảnh khác" đặc thù của cổng 422 cũ.
- `frontend/src/pages/PostDetailPage.jsx`:
  - Phát hiện bản ghi `needs_manual_update === true` → hiển thị banner cảnh báo + tự động mở form chỉnh sửa lần đầu cho `ocr.id` cần bổ sung.
  - Validate client tối thiểu có `Họ tên` hoặc `Số thẻ/MSSV` khi hoàn tất bản ghi `needs_manual_update`.

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Tests - RED):** Cập nhật/bổ sung test chứng minh ảnh thẻ mờ (cả `lost` và `found`) vẫn tạo bài không bị 422, pipeline vẫn lưu `CardOCRResult` kèm `needs_manual_update=True` kể cả khi OCR rỗng/rác, và `update_card_ocr_record` yêu cầu ít nhất tên hoặc số rồi xóa cờ `needs_manual_update`.
- [x] **Task 2 (Backend):** Cập nhật `config.py`, `post_service.py`, `ocr_service.py`.
- [x] **Task 3 (Frontend):** Cập nhật `CreatePostPage.jsx`, `PostDetailPage.jsx`.
- [x] **Task 4 (Verify - GREEN):** Chạy `ruff check`, `ruff format --check`, `pytest` và `npm run lint` + `vite build`.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

```text
Backend:
- ruff check app/ tests/: All checks passed!
- ruff format --check app/ tests/: 130 files already formatted
- pytest (3 card OCR & upload validation test files): 33 passed in 2.75s
- pytest tests/ --ignore=tests/integration -m "not integration":
  304 passed, 1 failed in 17.18s
  (1 failure duy nhất không liên quan đến code sửa:
   tests/test_ci_cd_configs.py::test_deploy_vps_script_syntax_and_safety_invariants
   do shutil.which("bash") trên Windows trỏ tới C:\WINDOWS\system32\bash.EXE WSL stub thiếu distro)

Frontend:
- npm run lint (oxlint): Found 0 warnings and 0 errors (29 files)
- npm run build (vite build): built in 567ms
```
