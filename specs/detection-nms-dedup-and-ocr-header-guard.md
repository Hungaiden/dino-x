# Detection NMS Deduplication & OCR Header Stop-Phrase Guard

- **Ngày tạo:** 2026-12-12
- **Phạm vi (Scope):** `backend`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
1. Khi bài đăng thuộc danh mục giấy tờ (`documents`) không khớp từ khóa cụ thể trong `ITEM_RULES` (`is_specific_extracted = False`), prompt gửi tới Grounding DINO gồm nhiều nhãn đồng nghĩa (`id card.citizen identity card.card.student card.driver license.passport.document`).
2. Nhánh Local Grounding DINO (`_detect_via_grounding_dino` / `gdino_service`) không áp dụng Non-Maximum Suppression (NMS) giữa các nhãn khác nhau và `detection_service` giữ lại toàn bộ bounding boxes trả về → 1 tấm GPLX bị cắt thành 3 box trùng toàn thẻ + 1 sub-box góc trên-trái (`BỘ GTVT`), khiến `ocr_service` tạo 4 `CardOCRResult` lặp trên cùng 1 ảnh.
3. Sub-box chứa dòng chữ `BỘ GTVT` (không có tiêu đề thẻ) vượt qua `HEADER_STOP_PHRASES` trong `card_parser.py` và bị nhận nhầm làm `holder_name = "BỘ GTVT"`.

### Mục tiêu cần đạt (Goals):
- [x] Thêm hàm `deduplicate_detections` (class-agnostic IoU NMS + nested containment suppression) trong `app/ai/detection/dino_client.py` và áp dụng trước khi lưu `DetectedObject` ở cả `DinoClient.detect_objects` lẫn `detection_service.process_single_image`.
- [x] Giữ nguyên toàn bộ các vật thể thực sự tách biệt (ví dụ 2 thẻ đặt cạnh nhau trong 1 ảnh, IoU thấp và không nằm lọt trong nhau).
- [x] Bổ sung các cụm từ cơ quan nhà nước (`bo gtvt`, `so gtvt`, `gtvt`, `giao thong van tai`, `bo cong an`, `bo giao duc`, `bo quoc phong`, `bo y te`, `uy ban nhan dan`, `ubnd`) vào `HEADER_STOP_PHRASES` tại `app/ai/ocr/card_parser.py` để không bao giờ nhận nhầm tên cơ quan cấp thành `holder_name`.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thay đổi schema database hay tạo migration mới.
- Không ép toàn bộ fallback danh mục xuống còn `top-1` (tránh làm mất các vật thể thực sự tách biệt trong cùng 1 ảnh).
- Không sửa giao diện frontend (`PostDetailPage.jsx`).

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### 2.1. Deduplication cho Bounding Boxes (`app/ai/detection/dino_client.py` & `app/services/detection_service.py`)
Tạo 1 helper dùng chung `deduplicate_detections(detections, *, iou_threshold=0.50, containment_threshold=0.75)`:
1. **Bỏ qua hình học không hợp lệ ở bước so sánh:** Tính `(area, IoU, IoS)` an toàn với các bbox 4 phần tử `[x1, y1, x2, y2]` (`area > 0`).
2. **Bước 1 — Class-agnostic IoU NMS (`IoU >= 0.50`):**
   - Sắp xếp theo `(score DESC, area DESC)`.
   - Giữ ứng viên đầu tiên; loại các ứng viên sau có `IoU(cand, kept) >= iou_threshold` bất kể `category`.
3. **Bước 2 — Nested Sub-Box Suppression (`IoS >= 0.75`):**
   - Với các cặp `(L, S)` còn lại mà `area(L) > area(S)` và tỷ lệ lọt lòng `inter(L, S) / area(S) >= containment_threshold`:
     - Loại `S` nếu `L.score >= S.score`, HOẶC (`L.score >= 0.40`, `S.score - L.score <= 0.15`, `inter(L, S) / area(S) >= 0.85` và `area(L) >= 2.5 * area(S)`).
     - Quy tắc bảo vệ này vừa khử góc/logo nằm gọn trong thẻ (ngay cả khi góc có điểm nhỉnh hơn chút), vừa tránh để 1 box nền khổng lồ điểm thấp (VD: mặt bàn score 0.30) nuốt mất vật thể nổi bật (score 0.85).
4. **Áp dụng:**
   - Gọi `deduplicate_detections` cuối `DinoClient.detect_objects(...)`.
   - Gọi lại `deduplicate_detections` ở `detection_service.process_single_image(...)` trước nhánh `is_specific_extracted` (tính bất biến / idempotent, bảo vệ cả trường hợp mock hoặc adapter bên ngoài trả kết quả thô).

### 2.2. OCR Header Stop-Phrase Guard (`app/ai/ocr/card_parser.py`)
- Thêm vào `HEADER_STOP_PHRASES`:
  `"bo gtvt"`, `"so gtvt"`, `"gtvt"`, `"giao thong van tai"`, `"bo cong an"`, `"bo giao duc"`, `"bo quoc phong"`, `"bo y te"`, `"uy ban nhan dan"`, `"ubnd"`.

### Database Changes:
- Không thay đổi DB schema.

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Tests - RED):** Viết unit test chứng minh lỗi lặp box / box con trong `test_dino_client_providers.py`, `test_post_upload_pipeline.py` và lỗi `BỘ GTVT` thành `holder_name` trong `test_card_ocr_parser.py`.
- [x] **Task 2 (Detection Deduplication):** Cài đặt `deduplicate_detections` trong `app/ai/detection/dino_client.py` và gọi tại `DinoClient.detect_objects` + `detection_service.process_single_image`.
- [x] **Task 3 (OCR Parser Guard):** Bổ sung cụm từ cơ quan nhà nước vào `HEADER_STOP_PHRASES` trong `app/ai/ocr/card_parser.py`.
- [x] **Task 4 (Verify - GREEN):** Chạy `ruff check`, `ruff format --check` và `pytest`.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

### Lệnh chạy:
```bash
cd backend
.\.venv\Scripts\ruff.exe check app/ tests/
.\.venv\Scripts\ruff.exe format --check app/ tests/
pytest tests/ --ignore=tests/integration -m "not integration"
```

### Kết quả:
```text
ruff check app/ tests/: All checks passed!
ruff format --check app/ tests/: 130 files already formatted
pytest (filtered targeted tests): 4 passed, 33 deselected in 2.04s
pytest (tests/ --ignore=tests/integration -m "not integration"):
  302 passed, 1 failed in 16.49s
  (1 failure duy nhất không liên quan đến code sửa:
   tests/test_ci_cd_configs.py::test_deploy_vps_script_syntax_and_safety_invariants
   do shutil.which("bash") trỏ tới C:\WINDOWS\system32\bash.EXE WSL stub thiếu distro)
```
