# Bổ Sung API Admin, Báo Cáo Vi Phạm, Danh Mục & Ghi Chú Đối Soát

- **Ngày tạo:** 2026-11-28
- **Phạm vi (Scope):** `backend`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
Đối chiếu 10 màn hình Figma **TìmLại** (7 màn Người dùng + 3 màn Admin) với Backend hiện tại phát hiện các API cần bổ sung để toàn bộ 10 màn hình chạy 100% dữ liệu thật từ PostgreSQL:
- Chưa có bảng & API **báo cáo vi phạm bài đăng** (`post_reports`) phục vụ nút Báo cáo trên chi tiết bài và màn Admin Quản lý bài đăng & báo cáo.
- Chưa có trường `verification_note` trên `match_results` để lưu *"Đặc điểm bí mật đối soát"* khi gửi yêu cầu xác nhận nhận đồ.
- Chưa có bộ API `/api/admin/*` (Tổng quan KPI + biểu đồ 30 ngày + xuất CSV, Quản lý báo cáo/ẩn bài hàng loạt, Quản lý người dùng khóa/phân quyền, Quản lý CRUD danh mục).

### Mục tiêu cần đạt (Goals):
- [x] Tạo model `PostReport` (`post_reports`) và bổ sung `MatchResult.verification_note` qua Alembic migration (`ab398f3e3f2c`).
- [x] Bổ sung `POST /api/posts/{post_id}/report` cho người dùng đã đăng nhập.
- [x] Bổ sung `verification_note` tùy chọn vào `POST /api/matching/{match_id}/confirm` và trả ra trong response matching / `my-matches`.
- [x] Triển khai bộ API `/api/admin/*` bảo vệ bằng `get_current_admin`:
  - `GET /api/admin/overview`
  - `GET /api/admin/export/posts.csv`
  - `GET /api/admin/reports`, `PATCH /api/admin/reports/{report_id}`
  - `POST /api/admin/posts/bulk-status`
  - `GET /api/admin/users`, `PATCH /api/admin/users/{user_id}`
  - `GET /api/admin/categories` và `POST/PATCH/DELETE /api/categories`
- [x] Viết đầy đủ unit & integration test TDD (`tests/test_admin_and_reports.py`) và vượt qua `ruff check` + `pytest`.

---

## 2. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Models & Migration):** Tạo `app/models/post_report.py`, thêm `verification_note` vào `app/models/match_result.py`, chạy `alembic revision --autogenerate` và `alembic upgrade head`.
- [x] **Task 2 (Tests - RED):** Viết `tests/test_admin_and_reports.py` kiểm thử phân quyền admin (403 với user thường), báo cáo bài đăng, duyệt/ẩn bài, khóa/phân quyền user (chặn tự khóa chính mình), CRUD danh mục, xuất CSV và `verification_note`.
- [x] **Task 3 (Implementation - GREEN):** Triển khai `schemas/admin.py`, `schemas/category.py`, `services/admin_service.py`, `services/category_service.py`, `routes/admin.py`, cập nhật `routes/categories.py`, `routes/posts.py`, `routes/matching.py`, `services/matching_service.py`, `router.py`.
- [x] **Task 4 (Verification Gates):** Chạy `ruff check app/ tests/`, `pytest tests/` và ghi bằng chứng.

---

## 3. Bằng Chứng Kiểm Định (Verification Evidence)

```text
ab398f3e3f2c (head)
All checks passed!
86 passed, 3 warnings in 12.50s
OpenAPI OK: 52 endpoints
```
