# Hệ Thống Thông Báo Trong Ứng Dụng (In-App Notifications)

- **Ngày tạo:** 2026-12-06
- **Phạm vi (Scope):** `fullstack` (`backend` + `frontend` + Alembic migration)
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Khi hệ thống AI chạy ngầm (`match_post`) và tìm thấy bài nhặt mới khớp với tin Báo mất, chủ bài Báo mất không được thông báo mà phải tự mở lại bài kiểm tra.
- Khi đối phương gửi yêu cầu xác nhận kèm ghi chú đối soát (`verification_note`), đồng ý xác nhận (mở khóa liên hệ), từ chối yêu cầu, hoặc hoàn tất trao trả đồ, người dùng liên quan không nhận được thông báo tập trung.
- Khi Admin ẩn/đóng hoặc mở lại bài đăng qua luồng kiểm duyệt (`review_report`, `bulk_update_post_status`, `update_post_status`), chủ bài viết không biết lý do/trạng thái thay đổi.

### Mục tiêu cần đạt (Goals):
- [x] Lưu trữ thông báo bền vững trong PostgreSQL (bảng `notifications`) có Alembic migration chuẩn.
- [x] Tự động tạo thông báo cho đúng người nhận, không tự bắn cho chính người thao tác (`actor_id != user_id`), và chống bắn trùng lặp (`dedupe_key`) khi chạy lại matching/backfill.
- [x] Giữ nguyên quy tắc bảo mật hiện tại: `match_suggested` chỉ gửi cho **chủ bài Báo mất (`lost`)** khi điểm khớp đạt ngưỡng hiển thị UI (`>= 0.55`); không lộ SĐT/Email trước khi `confirmed`.
- [x] Cung cấp bộ REST API quản lý thông báo (danh sách phân trang, đếm số chưa đọc, đánh dấu 1 hoặc tất cả đã đọc).
- [x] Giao diện chuông thông báo trên `Navbar` (Desktop & Mobile) dùng **Smart Polling (15 giây khi tab mở + refetch ngay khi focus tab)**, kèm Dropdown Popover và tab **Thông báo** trong `MyPostsPage` (hỗ trợ điều hướng thẳng tới bài viết hoặc thẻ yêu cầu tương ứng).

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không gửi Email/SMS/Web Push (FCM) bên ngoài.
- Không mở SSE/WebSocket (dùng Smart Polling theo phương án đã chốt).
- Không sửa bộ lọc danh sách yêu cầu ở `get_my_matches` (thông báo từ chối sẽ xuất hiện trực tiếp trong hộp thông báo).

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### Ma Trận Sự Kiện Bắn Thông Báo (`NotificationTypeEnum`):

| `type` | Thời điểm kích hoạt | Người nhận | Chống trùng & Quy tắc | Link điều hướng |
| :--- | :--- | :--- | :--- | :--- |
| `match_suggested` | `matching_service.match_post()` tạo mới `MatchResult` có `total_score >= 0.55` | Chủ bài `lost` (`lost_post.user_id`) | `dedupe_key = "match_suggested:{lost_post_id}:{found_post_id}"`. Nếu đăng bài `lost` mới ra nhiều gợi ý trong 1 lượt, bắn 1 thông báo gom nhóm hoặc từng cặp mới chưa từng báo. | `/posts/{lost_post_id}` |
| `claim_received` | `confirm_match()` khi mới chỉ 1 bên xác nhận (`status == pending`, chưa mở khóa) | Chủ bài đối ứng (người chưa xác nhận) | Kèm trích đoạn ngắn `verification_note` (tối đa 120 ký tự) nếu có. | `/my-posts?tab=matches&match={match_id}` |
| `match_confirmed` | `confirm_match()` chuyển trạng thái sang `confirmed` (cả 2 bên đã xác nhận, mở khóa liên hệ) | Chủ bài đối ứng (bên đã xác nhận trước đó) | Không chèn trực tiếp SĐT/Email vào text thông báo, hướng dẫn mở chi tiết để xem liên hệ. | `/my-posts?tab=matches&match={match_id}` |
| `claim_rejected` | `reject_match()` khi cặp trước đó **đã có xác nhận/claim** (`was_claimed = lost_confirmed or found_confirmed or status == confirmed`) | Chủ bài đối ứng | Nếu chỉ bỏ qua gợi ý AI thô chưa gửi claim → **không** bắn thông báo. | `/my-posts?tab=matches` |
| `handover_resolved` | `resolve_match()` đánh dấu trao trả thành công | Chủ bài đối ứng | Báo giao dịch đã hoàn tất. | `/posts/{recipient_post_id}` |
| `claim_closed_by_other` | `resolve_match()` tự động đóng các `competing_matches` đang có claim của người khác | Chủ bài đối ứng ở mỗi `competing_match` đang có claim | Chỉ bắn nếu cặp cạnh tranh trước đó đã có `lost_confirmed` hoặc `found_confirmed`. | `/my-posts?tab=matches` |
| `post_moderated` | Admin ẩn/đóng (`closed`) hoặc mở lại (`active`) bài của người dùng khác qua `review_report`, `bulk_update_post_status`, hoặc `update_post_status` | Chủ bài viết (`post.user_id != admin.id`) | Nêu rõ hành động (đã ẩn do vi phạm báo cáo / bị đóng / đã mở lại). | `/posts/{post_id}` hoặc `/my-posts` |

### Database Changes (PostgreSQL + Alembic):
- Bảng mới `notifications`:
  - `id`: `UUID`, Primary Key, default `uuid.uuid4`
  - `user_id`: `UUID`, `ForeignKey("users.id", ondelete="CASCADE")`, `nullable=False`
  - `actor_id`: `UUID`, `ForeignKey("users.id", ondelete="SET NULL")`, `nullable=True`
  - `type`: `String(50)`, `nullable=False`
  - `title`: `String(200)`, `nullable=False`
  - `message`: `Text`, `nullable=False`
  - `post_id`: `UUID`, `ForeignKey("posts.id", ondelete="CASCADE")`, `nullable=True`
  - `match_id`: `UUID`, `ForeignKey("match_results.id", ondelete="CASCADE")`, `nullable=True`
  - `link`: `String(255)`, `nullable=True`
  - `dedupe_key`: `String(180)`, `nullable=True`
  - `is_read`: `Boolean`, `nullable=False`, `server_default="false"`
  - `read_at`: `DateTime(timezone=True)`, `nullable=True`
  - `created_at`: `DateTime(timezone=True)`, `nullable=False`, `server_default=func.now()`
- Indexes & Constraints:
  - `ix_notifications_user_read_created` trên `(user_id, is_read, created_at)`
  - `uq_notifications_user_dedupe_key` (`UniqueConstraint` hoặc unique partial index trên `(user_id, dedupe_key)` khi `dedupe_key IS NOT NULL`)

### API Contract:
Tất cả endpoint yêu cầu JWT (`Depends(dependencies.get_current_user)`):

1. **`GET /api/notifications`**
   - Query params: `unread_only: bool = False`, `skip: int = 0`, `limit: int = 20` (1..50)
   - Response (`200 OK`):
     ```json
     {
       "total": 12,
       "unread_count": 3,
       "skip": 0,
       "limit": 20,
       "items": [
         {
           "id": "uuid",
           "type": "claim_received",
           "title": "Có yêu cầu xác nhận đồ mới",
           "message": "Nguyễn Văn A đã gửi yêu cầu xác nhận cho tin \"Ví da nâu\" kèm ghi chú đối soát.",
           "post_id": "uuid",
           "match_id": "uuid",
           "link": "/my-posts?tab=matches&match=uuid",
           "is_read": false,
           "read_at": null,
           "created_at": "2026-12-06T06:00:00Z"
         }
       ]
     }
     ```
2. **`GET /api/notifications/unread-count`**
   - Response (`200 OK`): `{ "unread_count": 3 }`
3. **`PATCH /api/notifications/{notification_id}/read`**
   - Chỉ cho phép chủ sở hữu thông báo đánh dấu đã đọc (404 nếu không tồn tại hoặc không thuộc user).
   - Response (`200 OK`): object `NotificationItemResponse` đã cập nhật `is_read: true`.
4. **`POST /api/notifications/read-all`**
   - Đánh dấu toàn bộ thông báo chưa đọc của user hiện tại thành đã đọc.
   - Response (`200 OK`): `{ "updated_count": 3, "unread_count": 0 }`

### Frontend Design:
- **API Client (`frontend/src/api/client.js`):** Thêm `notificationsApi` (`list`, `getUnreadCount`, `markAsRead`, `markAllAsRead`).
- **Notification Bell & Dropdown (`frontend/src/components/NotificationBell.jsx`):**
  - Tích hợp vào `Navbar.jsx` (cả desktop và mobile header).
  - Smart Polling: gọi `getUnreadCount()` mỗi **15 giây** khi `document.visibilityState === 'visible'`; refetch ngay khi quay lại tab (`visibilitychange` / `focus`) và khi đăng nhập.
  - Bấm chuông → tải 10 thông báo mới nhất; hỗ trợ đóng bằng `Esc` hoặc click ra ngoài; nút "Đánh dấu tất cả đã đọc"; link "Xem tất cả thông báo" dẫn tới `/my-posts?tab=notifications`.
  - Bấm vào 1 thông báo → gọi `markAsRead` (cập nhật optimistic `unread_count`) + `navigate(item.link)`.
- **Tab "Thông báo" trong `MyPostsPage.jsx`:**
  - Hỗ trợ `?tab=notifications` với bộ lọc `Tất cả / Chưa đọc`, phân trang 20 mục/trang, nút "Đánh dấu tất cả đã đọc".
  - Hỗ trợ `?tab=matches&match={match_id}` tự động highlight (viền nổi bật tạm thời) và cuộn tới đúng thẻ yêu cầu tương ứng.

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Model & Migration):** Tạo `NotificationTypeEnum`, `Notification` model, export ở `app/models/__init__.py`, chạy `alembic revision --autogenerate` và `alembic upgrade head`.
- [x] **Task 2 (Repository & Service):** Tạo `app/repositories/notification_repo.py`, `app/schemas/notification.py`, và `app/services/notification_service.py` (có hỗ trợ chống trùng `dedupe_key` và helper chuẩn hóa từng sự kiện).
- [x] **Task 3 (Hook nghiệp vụ):** Tích hợp bắn thông báo vào `matching_service.py` (`match_post`, `confirm_match`, `reject_match`, `resolve_match`), `admin_service.py` (`review_report`, `bulk_update_post_status`), và `post_service.py` (`update_post_status`).
- [x] **Task 4 (API Router):** Tạo `app/api/routes/notifications.py` và đăng ký tại `app/api/router.py` (`/api/notifications`).
- [x] **Task 5 (Backend TDD Tests):** Viết `backend/tests/test_notifications.py` bao phủ toàn bộ 7 loại sự kiện, chống trùng `dedupe_key`, phân quyền 401/404, và mark-read / read-all.
- [x] **Task 6 (Frontend UI):** Thêm `notificationsApi`, tạo `NotificationBell.jsx` (Smart Polling 15s + Dropdown), tích hợp vào `Navbar.jsx` và bổ sung tab "Thông báo" + highlight `?match=` ở `MyPostsPage.jsx`.
- [x] **Task 7 (Verify):** Chạy `ruff check`, `ruff format --check`, `pytest tests/`, `npm run lint`, `npm run build` và cập nhật mục Verification Evidence.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

```text
# Alembic migration
INFO  [alembic.runtime.migration] Running upgrade f4dc9972233e -> ca34123e11f7, add notifications table
ca34123e11f7 (head)

# Backend verification
All checks passed! (ruff check app/ tests/)
86 files already formatted (ruff format --check app/)
202 passed, 3 warnings in 7.51s

# Frontend verification
oxlint: Found 0 warnings and 0 errors. (29 files)
vite build: built in 767ms
```
