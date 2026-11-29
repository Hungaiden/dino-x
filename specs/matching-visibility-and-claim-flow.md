# Phân Quyền Hiển Thị Matching AI & Luồng Claim Bất Đối Xứng (Lost → Found)

- **Ngày tạo:** 2026-11-29
- **Phạm vi (Scope):** `fullstack` (`backend` + `frontend`)
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Hiện tại `GET /api/matching/post/{post_id}` và trang chi tiết bài đăng (`PostDetailPage`) không nên công khai danh sách gợi ý AI cho người lạ hay hiển thị gợi ý AI tự động cho bài Nhặt được (`found`).
- Ở trang `/my-posts`, việc đổ toàn bộ gợi ý AI thô của các bài Báo mất vào tab *"Yêu cầu nhận / trả"* gây thừa và khó quan sát (vì người dùng đã có thể bấm vào từng bài trong *"Tin đã đăng của tôi"* để xem gợi ý AI của riêng món đó).
- Chủ bài Nhặt (`found`) cần có cách xem và duyệt yêu cầu nhận đồ từ người mất một cách trực quan ở cả 2 nơi: trong chính bài Nhặt của mình và gom tập trung ở hộp thư yêu cầu.

### Mục tiêu cần đạt (Goals):
- [x] **Trang chi tiết bài `lost`:** Chỉ chủ bài `lost` (hoặc Admin) thấy mục **Gợi ý khớp thông minh bằng AI** + nút Quét lại; khách và người lạ bị ẩn & chặn `403`.
- [x] **Trang chi tiết bài `found`:** Không hiển thị gợi ý AI tự động và không cho quét lại; riêng **chủ bài `found` (hoặc Admin)** thấy mục **Yêu cầu nhận đồ gửi tới bài này** (chỉ gồm các ca người mất đã chủ động gửi xác minh `lost_confirmed=True` hoặc `confirmed`). Khách và người lạ bị ẩn & chặn `403`.
- [x] **Tab "Yêu cầu nhận / trả" (`GET /api/matching/my-matches`):** Lọc bỏ sạch gợi ý AI thô chưa xác minh cho **cả `lost` lẫn `found`**; chỉ giữ các ca đã có xác minh và tách thành 2 tab con: **"Người mất xin nhận đồ"** (`found`) và **"Đồ tôi đã gửi xác minh"** (`lost`).
- [x] **Trang `/my-posts` mở mặc định tab "Tin đã đăng của tôi"** (mục #1) kèm badge số gợi ý AI (`ai_match_count` cho bài `lost`) và số yêu cầu nhận đồ (`claim_request_count` cho bài `found`) từ `GET /api/posts/me`.
- [x] **Giữ nguyên việc chạy matching tự động khi tạo bài `found`** để đẩy gợi ý về tất cả bài `lost` đạt ngưỡng `min_score`, và không bao giờ xóa match đã có xác nhận 1 chiều.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thay đổi công thức chấm điểm AI (`scorer.py`), OCR, hay EXIF cropper.
- Không thay đổi bảng DB / Alembic migration.
- Không thay đổi tính năng tra cứu bản đồ `MapRoutePage` (`/api/posts/{id}/route-matches`).

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### API Contract:
- **`GET /api/matching/post/{post_id}`**
  - Điều kiện hợp lệ: `post.post_type == "lost"` **VÀ** `current_user` đã đăng nhập với `(current_user.id == post.user_id or current_user.role == "admin")`.
  - Nếu vi phạm: trả `403 Forbidden` kèm thông báo rõ ràng.
- **`POST /api/matching/post/{post_id}`**
  - Yêu cầu `Depends(dependencies.get_current_user)`.
  - Điều kiện hợp lệ: `post.post_type == "lost"` **VÀ** `(current_user.id == post.user_id or current_user.role == "admin")`.
  - Nếu vi phạm: trả `403 Forbidden`.
- **`GET /api/matching/my-matches`**
  - Với các bài `lost` của `current_user`: giữ nguyên trả tất cả `MatchResult` theo `status` filter.
  - Với các bài `found` của `current_user`: chỉ trả các `MatchResult` có `lost_confirmed == True` hoặc `status == confirmed`.

### Service Logic (`matching_service.py`):
- Tách helper `_assert_can_access_post_matches(post, current_user)` dùng chung cho `get_post_matches` và `trigger_post_matching`.
- Trong `match_post()`:
  - Nếu `post.post_type == lost`: giữ `scored_post_candidates[:top_k]`; chỉ xóa `pending` ngoài `kept_match_ids` khi `not rec.lost_confirmed and not rec.found_confirmed`.
  - Nếu `post.post_type == found`: upsert toàn bộ `scored_post_candidates` đạt `min_score` (không cắt `top_k` theo chiều `found`), và chỉ xóa `pending` chưa ai xác nhận nếu cặp đó không còn đạt `min_score`.

### Frontend UI:
- **`PostDetailPage.jsx`**:
  - `canViewAiMatches = Boolean(post && post.post_type === 'lost' && (isOwner || isAdmin))`.
  - Chỉ gọi `getPostMatches(postId)` và chỉ render section Gợi ý khớp AI khi `canViewAiMatches === true`.
  - Cập nhật nội dung hộp khóa liên hệ theo từng trường hợp (`canViewAiMatches`, khách xem bài `lost`, chủ bài `found`, khách xem bài `found`).
- **`MyPostsPage.jsx`**:
  - Cập nhật copy/badge phân biệt rõ 2 vai trò: *"Gợi ý khớp AI cho đồ bạn báo mất"* (`my_post_type === 'lost'`) vs *"Yêu cầu nhận đồ từ người mất"* (`my_post_type === 'found'`).

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Tests - RED):** Viết unit tests trong `backend/tests/test_matching_service.py` cho phân quyền `get_post_matches`, `POST /matching/post/{id}`, lọc claim trong `get_my_matches`, và bảo vệ match khi `match_post` chạy cho bài `found`. Chạy pytest xác nhận RED.
- [x] **Task 2 (Backend Service):** Cập nhật `backend/app/services/matching_service.py` (`get_post_matches`, `get_my_matches`, `match_post`, helper phân quyền).
- [x] **Task 3 (Backend Router):** Cập nhật `backend/app/api/routes/matching.py` bắt `PermissionError` -> `403` cho `GET` và yêu cầu auth + kiểm tra quyền cho `POST /post/{post_id}`.
- [x] **Task 4 (Tests - GREEN):** Chạy lại `pytest` xác nhận toàn bộ test cũ + mới PASS.
- [x] **Task 5 (Frontend):** Cập nhật `frontend/src/pages/PostDetailPage.jsx` và `frontend/src/pages/MyPostsPage.jsx`.
- [x] **Task 6 (Verification Gates):** Chạy `make lint`, `make test` ở Backend và `npm run lint`, `npm run build` ở Frontend; cập nhật `Verification Evidence` và trạng thái `verified`.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

### Lệnh chạy:
```bash
backend/.venv/bin/ruff check backend/app/ backend/tests/test_matching_service.py
backend/.venv/bin/ruff format --check backend/app/api/routes/matching.py backend/app/services/matching_service.py backend/tests/test_matching_service.py
cd backend && make test
cd frontend && npm run lint && npm run build
```

### Kết quả:
```text
All checks passed!

backend pytest: 98 passed, 3 warnings in 6.68s (bao gồm 6 test cho phân quyền, claim flow & badge counts)
frontend oxlint: Found 11 warnings and 0 errors.
frontend vite build: ✓ built in 372ms
```
