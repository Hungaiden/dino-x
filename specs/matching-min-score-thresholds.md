# Chuẩn Hóa Ngưỡng Điểm Matching 2 Tầng (DB 0.45 / UI 0.55) & Nhãn Trực Quan

- **Ngày tạo:** 2026-11-29
- **Phạm vi (Scope):** `fullstack` (`backend` + `frontend`)
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Ngưỡng lưu DB mặc định hiện tại (`min_score = 0.30`) còn lưu nhiều cặp điểm thấp / nhiễu vào bảng `match_results`.
- Endpoint `GET /api/matching/post/{post_id}` mặc định `min_score = 0.0`, khiến UI hiển thị cả những gợi ý điểm thấp (< 55%) gây nhiễu cho người mất khi chưa có ai nhặt được đồ.
- Danh sách gợi ý trên `PostDetailPage` đang hiển thị toàn bộ tới 12 thẻ cùng lúc và dùng chung 1 màu badge, chưa phân biệt mức độ tin cậy trực quan.

### Mục tiêu cần đạt (Goals):
- [x] **Tầng Lưu DB (`DEFAULT_DB_MIN_SCORE = 0.45`, `top_k = 10`):** Áp dụng thống nhất cho `match_post`, `match_post_safely`, `backfill_matches` và các route `POST /api/matching/post/{id}`, `POST /api/matching/backfill` để cắt sạch vùng bị Semantic Gate (`< 0.32`) và OCR xung đột (`< 0.40`).
- [x] **Tầng Hiển thị UI (`DEFAULT_UI_MIN_SCORE = 0.55`):** Áp dụng mặc định cho `GET /api/matching/post/{post_id}` và badge `ai_match_count` trong `GET /api/posts/me`.
- [x] **Ngoại lệ bảo vệ giao dịch:** Các cặp đã `confirmed` **hoặc** đã có người mất gửi xác minh (`lost_confirmed = True`) **luôn luôn hiển thị** bất kể điểm số để không bị mất liên hệ/yêu cầu đang trao đổi.
- [x] **UI `PostDetailPage.jsx`:**
  - Mặc định hiển thị **Top 5** gợi ý khớp AI (với nút **"Xem thêm"** mở rộng tới **Top 10** và **"Thu gọn"**).
  - Gắn nhãn màu trực quan theo ngưỡng điểm thật:
    - `≥ 80%`: **Khớp rất cao** (xanh đậm)
    - `65%–79%`: **Khả năng cao** (xanh teal)
    - `55%–64%`: **Cần kiểm tra thêm** (vàng/hổ phách)

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thay đổi trọng số chấm điểm trong `scorer.py`.
- Không lọc ngưỡng `0.55` ở tab `Yêu cầu nhận / trả` (`MyPostsPage`) hay phần `Yêu cầu nhận đồ` của bài `found` (vì đây là các yêu cầu xác minh thật).

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

- Định nghĩa 2 hằng số chuẩn trong `backend/app/services/matching_service.py`:
  - `DEFAULT_DB_MIN_SCORE = 0.45`
  - `DEFAULT_UI_MIN_SCORE = 0.55`
- `matching_service.get_post_matches(...)`:
  - Mặc định `min_score = DEFAULT_UI_MIN_SCORE`.
  - Bỏ qua cặp có `final_total_score < min_score` **chỉ khi** `r.status != MatchStatusEnum.confirmed` và `not r.lost_confirmed`.
- `post_service.list_posts(..., include_match_counts=True)`:
  - `ai_match_count` của bài `lost` đếm các bản ghi `status != rejected` có `(total_score >= DEFAULT_UI_MIN_SCORE or lost_confirmed or status == confirmed)`.
- `frontend/src/pages/PostDetailPage.jsx`:
  - Gọi `getPostMatches(postId, { min_score: isPostLost ? 0.55 : 0, limit: 10 })`.
  - Dùng state `showAllMatches` (mặc định `false` -> cắt `matches.slice(0, 5)` cho bài `lost`, hiện nút mở rộng tới 10 khi `matches.length > 5`).
  - Helper `getConfidenceTier(score)` hiển thị nhãn + màu chuẩn 3 mức.

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Tests - RED):** Viết unit tests trong `backend/tests/test_matching_service.py` kiểm chứng hằng số `0.45` / `0.55`, ngoại lệ `confirmed` & `lost_confirmed=True` dưới `0.55`, và đồng bộ badge `ai_match_count >= 0.55`. Xác nhận RED.
- [x] **Task 2 (Backend):** Cập nhật `matching_service.py`, `routes/matching.py`, `post_service.py`.
- [x] **Task 3 (Tests - GREEN):** Chạy pytest xác nhận toàn bộ test PASS.
- [x] **Task 4 (Frontend):** Cập nhật `PostDetailPage.jsx` (Top 5 + nút Xem thêm tới Top 10, `min_score=0.55`, nhãn 3 mức màu, câu empty state mới).
- [x] **Task 5 (Verification Gates):** Chạy lint, pytest, oxlint, vite build và cập nhật `Verification Evidence`.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

```text
Backend ruff check: All checks passed!
Backend pytest: 99 passed, 3 warnings in 6.81s
Frontend oxlint: Found 11 warnings and 0 errors.
Frontend vite build: ✓ built in 503ms
```
