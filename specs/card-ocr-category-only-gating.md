# Chỉ Kích Hoạt Card OCR & Bảo Vệ Thẻ Theo Danh Mục

- **Ngày tạo:** 2026-12-12
- **Phạm vi (Scope):** `fullstack`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Hiện tại `is_card_candidate()` (`app/ai/ocr/card_parser.py`), `is_card_post_context()` (`app/ai/privacy/card_redactor.py`) và `CARD_CONTEXT_REGEX` (`CreatePostPage.jsx`) đang kích hoạt nhánh OCR thẻ dựa trên cả từ khóa trong `title`, `description` và nhãn detector (`CARD_LABELS`), bất kể bài đăng thuộc danh mục nào.
- Hệ quả: các bài đăng ở danh mục khác nhưng có chữ `"thẻ"` trong tiêu đề/mô tả (ví dụ *"Thẻ nhớ"*, *"SSD mỏng như thẻ ATM"*, *"Ví bên trong có thẻ"*, *"Thẻ gửi xe"*) bị kích hoạt nhầm cổng kiểm tra ảnh thẻ 422, chạy OCR rác hoặc làm mờ nhầm.

### Mục tiêu cần đạt (Goals):
- [x] Chuẩn hóa 1 nguồn sự thật duy nhất (`is_card_category`) trong `app/ai/ocr/card_parser.py`: chỉ nhận diện bài đăng thẻ/giấy tờ khi **danh mục bài đăng** thuộc nhóm Thẻ / Giấy tờ (`documents`, `id_card`, `Giấy tờ / Thẻ`, ...).
- [x] Cập nhật `is_card_candidate()`, `is_card_post_context()` và `extract_card_info_from_post_text()` để không kích hoạt chỉ vì `title`, `description` hoặc `label` khi danh mục không phải thẻ/giấy tờ.
- [x] Truyền đầy đủ `category.name` và `category.name_vi` ở mọi service (`ocr_service`, `detection_service`, `post_service`, `matching_service`).
- [x] Cập nhật `CreatePostPage.jsx`: chỉ bật banner kiểm tra chất lượng OCR (422) khi chọn danh mục Thẻ / Giấy tờ; nếu người dùng chọn danh mục khác nhưng tiêu đề nhắc rõ giấy tờ (`CCCD`, `thẻ sinh viên`, `GPLX`, ...) thì chỉ hiện gợi ý nhẹ kèm nút 1-click chuyển sang danh mục Thẻ / Giấy tờ.
- [x] Cập nhật & bổ sung unit tests theo kỷ luật TDD (RED -> GREEN).

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thay đổi schema cơ sở dữ liệu hay tạo Alembic migration mới.
- Không thay đổi công thức chấm điểm matching ngoài việc siết điều kiện kích hoạt nhánh Card OCR.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### Backend:
1. **`app/ai/ocr/card_parser.py`:**
   - Thêm hằng `CARD_CATEGORY_NAMES` và hàm `is_card_category(category_name, category_name_vi=None) -> bool`.
   - `is_card_candidate(...)`: nếu `not is_card_category(category_name, category_name_vi)` trả về `False` ngay; khi đã thuộc danh mục thẻ, chỉ bỏ qua crop nếu `label` là đồ chứa rõ ràng (`wallet`, `backpack`, ...) **và** `title` nhắc tới đồ chứa mà không nhắc tới thẻ.
   - `extract_card_info_from_post_text(title, description=None, *, category_name=None, category_name_vi=None)`: trả về `None` ngay nếu `not is_card_category(category_name, category_name_vi)`.
2. **`app/ai/privacy/card_redactor.py`:**
   - `is_card_post_context(title=None, description=None, category_name=None, category_name_vi=None)` gọi thẳng `is_card_category(category_name, category_name_vi)` (giữ nguyên tham số cũ để tương thích chữ ký gọi hàm).
3. **Services (`ocr_service.py`, `detection_service.py`, `post_service.py`, `matching_service.py`):**
   - Truyền đủ `category_name` và `category_name_vi` vào `is_card_candidate`, `is_card_post_context`, và `extract_card_info_from_post_text`.

### Frontend:
1. **`frontend/src/pages/CreatePostPage.jsx`:**
   - `isCardCategory` chỉ kiểm tra `selectedCategory.name` / `selectedCategory.name_vi`.
   - Banner nhắc chuẩn OCR 70% & kiểm tra 422 chỉ hiển thị khi `isCardCategory && postType === 'found'`.
   - Khi `!isCardCategory` mà `title` chứa từ khóa giấy tờ rõ ràng (`cccd`, `cmnd`, `căn cước`, `thẻ sinh viên`, `thẻ sv`, `thẻ ngân hàng`, `thẻ atm`, `gplx`, `bằng lái`, `hộ chiếu`, `passport`), hiển thị gợi ý chuyển nhanh sang danh mục `documents` (nếu tìm thấy trong danh sách danh mục).

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Spec):** Tạo file đặc tả `specs/card-ocr-category-only-gating.md`.
- [x] **Task 2 (Tests - RED):** Cập nhật & bổ sung unit tests trong `backend/tests/` chứng minh danh mục phi-thẻ không kích hoạt OCR dù có chữ `"thẻ"`.
- [x] **Task 3 (Backend - GREEN):** Cài đặt `is_card_category`, cập nhật `card_parser.py`, `card_redactor.py`, và các services liên quan.
- [x] **Task 4 (Frontend):** Cập nhật `CreatePostPage.jsx` theo thiết kế mới.
- [x] **Task 5 (Verify):** Chạy `ruff check`, `ruff format --check`, `pytest` và `npm run lint` + `npm run build`.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

### Lệnh chạy:
```bash
cd backend && ruff check app/ tests/ && ruff format --check app/ tests/
cd backend && python -X utf8 -m pytest tests/ --ignore=tests/integration -q
cd frontend && npm run lint && npm run build
```

### Kết quả:
```text
Backend Ruff:
  All checks passed!
  130 files already formatted

Backend Unit Tests:
  299 passed, 3 warnings in 14.54s (integration tests in tests/integration/ not run in local unit pass)

Frontend Lint & Build:
  oxlint: Found 0 warnings and 0 errors. Finished in 98ms on 29 files.
  vite build: built in 8.97s (dist/assets/index-B6OWpnFL.js 671.55 kB)
```
