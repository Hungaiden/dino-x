# Hoàn Thiện Backend Sản Phẩm, Xác Thực Người Dùng & Clean Code

- **Ngày tạo:** 2026-11-28
- **Phạm vi (Scope):** `backend`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
1. **Thiếu hệ thống Tài khoản & Phân quyền:** Bảng `users` mới chỉ có schema sơ khai (`email`, `password_hash`, `full_name`), chưa có thông tin liên hệ (`phone`), phân quyền (`role`), và chưa có bất kỳ API đăng ký / đăng nhập / hồ sơ người dùng nào.
2. **Thiếu CRUD bài đăng hoàn chỉnh:** `app/api/routes/posts.py` mới có tạo bài và các endpoint bản đồ, còn thiếu danh sách bài đăng phân trang/lọc (`GET /api/posts`), chi tiết bài đăng (`GET /api/posts/{id}`), bài đăng của tôi (`GET /api/posts/me`), chỉnh sửa bài (`PATCH /api/posts/{id}`), đổi trạng thái (`PATCH /api/posts/{id}/status`), và xóa bài (`DELETE /api/posts/{id}`).
3. **Matching chưa dùng cấu hình tốt nhất đã kiểm chứng & còn thiếu field ở response:**
   - `MatchingService` hiện chỉ chấm thuần `image_score` + OCR (chưa trộn Full Model 4 tín hiệu với bộ trọng số `0.55 / 0.25 / 0.12 / 0.08` + Semantic Gate `x0.35`).
   - `MatchScoreBreakdown` trong `app/schemas/matching.py` thiếu `ocr_score` và `ocr_identity_status`, khiến Pydantic tự cắt bỏ 2 trường này khỏi response.
   - `backfill_matches` chưa áp dụng `apply_card_ocr_adjustment` cho nhánh giấy tờ/thẻ.
   - Chưa có `GET /api/matching/my-matches` cho người dùng xem gợi ý ghép cặp của các bài mình đăng.
4. **Cần Clean Code & dọn script test tạm:**
   - `routes/detection.py` và `routes/embeddings.py` đang truy vấn DB trực tiếp trong router (kèm N+1 query), vi phạm ranh giới kiến trúc trong `AGENTS.md`.
   - Còn các script thử nghiệm cũ trong quá trình phát triển (`scripts/test_card_ocr_samples.py`, `scripts/process_all_images.py`), dependency thừa (`flask`), và một số file chưa format chuẩn `ruff`.

### Mục tiêu cần đạt (Goals):
- [x] **Auth & User Management:** Bổ sung `phone`, `role`, `is_active` vào bảng `users` (qua Alembic migration); triển khai Argon2id + JWT Bearer (`register`, `login`, `me`, `update profile`, `change-password`) và dependencies phân quyền (`get_current_user`, `get_optional_current_user`, `get_current_admin`).
- [x] **Posts CRUD hoàn chỉnh:** Bổ sung `GET /api/posts`, `GET /api/posts/me`, `GET /api/posts/{post_id}`, `PATCH /api/posts/{post_id}`, `PATCH /api/posts/{post_id}/status`, `DELETE /api/posts/{post_id}` (dọn ảnh Storage an toàn), gắn `user_id` khi đăng bài và hỗ trợ chạy tự động toàn bộ pipeline (Detection -> Crop -> CLIP 512D -> Card OCR nếu là giấy tờ -> Matching).
- [x] **Matching Production chuẩn báo cáo & Luồng xác nhận 2 chiều (Kiểu 2):**
  - Dùng thuật toán số **4 (`greedy_bipartite`)** làm mặc định cho ghép đa ảnh (Nhóm A).
  - Dùng **Full Model đa tín hiệu (Nhóm B)**: `Image (0.55)` + `Category (0.25)` + `Location Point-to-Segment / Text (0.12)` + `Time (0.08)` + `Semantic Gate (x0.35)`.
  - Tích hợp **nhánh riêng Card OCR** (giữ nguyên toàn bộ code OCR của đồng đội) đồng nhất trên `match_post`, `backfill_matches`, và `get_post_matches`; bổ sung `ocr_score`, `ocr_identity_status` vào schema trả về; thêm `GET /api/matching/my-matches`.
  - Bổ sung `lost_confirmed`, `found_confirmed`, `confirmed_at` vào `match_results`: cả 2 bên xác nhận (`confirmed`) mới mở khóa thông tin liên hệ (`phone`, `email`), sau đó gọi `POST /api/matching/{match_id}/resolve` để đóng cả 2 bài sang `resolved` và đóng các gợi ý `pending` còn lại.
- [x] **Clean Code & Dọn dẹp an toàn:**
  - Tách sạch toàn bộ DB query ra khỏi `routes/detection.py` và `routes/embeddings.py` về tầng `services/` + tối ưu hết N+1 query.
  - Gỡ bỏ script batch DINO-X cũ (`scripts/process_all_images.py` cùng `tests/test_batch_process.py`), gỡ `flask` thừa khỏi `pyproject.toml`, chuẩn hóa `ruff check` + `ruff format` toàn bộ Backend.
  - **Giữ nguyên hoàn toàn** nhánh OCR (`app/ai/ocr/`, `services/ocr_service.py`, `routes/ocr.py`, `scripts/test_card_ocr_samples.py`, 4 file test OCR) và hệ thống đánh giá (`evaluation_service.py`, `GET /api/matching/evaluate`, `ground_truths`).

### Những gì GIỮ NGUYÊN (Explicitly Preserved):
- **Giữ nguyên 100% hệ thống Đánh giá thực nghiệm:** `app/services/evaluation_service.py`, `GET /api/matching/evaluate`, `app/models/ground_truth.py`, bảng `ground_truths` trong PostgreSQL, và toàn bộ tài liệu trong `docs/` phục vụ viết báo cáo.
- **Giữ nguyên nhánh riêng Card OCR cho giấy tờ:** `app/ai/ocr/`, `app/services/ocr_service.py`, `app/api/routes/ocr.py`, `app/models/card_ocr_result.py`.
- **Giữ nguyên công cụ vận hành Supabase Backup/Restore:** `backend/scripts/supabase_backup.py` và `backend/tests/test_supabase_backup.py`.
- **Không sửa Frontend trong đợt này** (để triển khai FE ở bước tiếp theo sau khi BE hoàn chỉnh).

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### 2.1. Database Changes (`users`)
Thêm migration bằng `alembic revision --autogenerate -m "add_phone_role_is_active_to_users"`:
- `users.phone`: `String(32)`, `nullable=True`
- `users.role`: `String(16)`, `nullable=False`, `server_default="user"` (`"user"` | `"admin"`)
- `users.is_active`: `Boolean`, `nullable=False`, `server_default=sa.text("true")`

*(Tương thích hoàn toàn với 245 bài đăng hiện có đang có `user_id = NULL`.)*

### 2.2. API Contract tổng thể sau khi hoàn thiện

#### A. Auth & Users (`/api/auth`)
- `POST /api/auth/register` -> `201 Created` (`{access_token, token_type, user}`)
- `POST /api/auth/login` -> `200 OK` (`{access_token, token_type, user}`)
- `GET /api/auth/me` *(Bearer)* -> `200 OK` (`UserResponse`)
- `PATCH /api/auth/me` *(Bearer)* -> `200 OK` (`UserResponse`: cập nhật `full_name`, `phone`)
- `POST /api/auth/change-password` *(Bearer)* -> `200 OK` (`{message}`)

#### B. Categories (`/api/categories`)
- `GET /api/categories` -> Danh sách 12 danh mục đồ vật.

#### C. Posts (`/api/posts`)
- `GET /api/posts` -> Danh sách bài đăng phân trang (`skip`, `limit`, `post_type`, `category_id`, `status`, `search`).
- `GET /api/posts/me` *(Bearer)* -> Danh sách bài đăng của người dùng hiện tại.
- `GET /api/posts/map` -> Danh sách bài đăng kèm tọa độ/lộ trình cho bản đồ tổng.
- `GET /api/posts/{post_id}` -> Chi tiết bài đăng đầy đủ (ảnh, `detected_objects`, `card_ocr_results` đã che PII nếu là giấy tờ, vị trí/lộ trình, thông tin tác giả).
- `POST /api/posts` *(Bearer)* -> Tạo bài đăng mới + upload MinIO + chạy pipeline AI (Detection -> Crop -> CLIP -> Card OCR nếu là giấy tờ -> Matching nếu `run_matching=true`).
- `PATCH /api/posts/{post_id}` *(Bearer - chủ bài / admin)* -> Chỉnh sửa thông tin bài đăng.
- `PATCH /api/posts/{post_id}/status` *(Bearer - chủ bài / admin)* -> Cập nhật trạng thái (`active` | `resolved` | `closed`).
- `PUT /api/posts/{post_id}/location` *(Bearer - chủ bài / admin)* -> Cập nhật tọa độ/lộ trình.
- `GET /api/posts/{post_id}/route-matches` -> Đối chiếu lộ trình Point-to-Segment.
- `DELETE /api/posts/{post_id}` *(Bearer - chủ bài / admin)* -> Xóa bài đăng + dọn ảnh Storage.

#### D. Matching (`/api/matching`)
- `GET /api/matching/evaluate` *(Giữ nguyên cho đánh giá & báo cáo)*
- `GET /api/matching/stats` -> Thống kê match theo trạng thái.
- `GET /api/matching/my-matches` *(Bearer)* -> Toàn bộ gợi ý khớp cho các bài đăng của người dùng hiện tại.
- `POST /api/matching/post/{post_id}` -> Kích hoạt chấm điểm & lưu Top-K ghép cặp (mặc định thuật toán #5 `greedy_bipartite_bonus` + Full Model 55/25/12/8 + Semantic Gate + Card OCR nhánh giấy tờ).
- `GET /api/matching/post/{post_id}` -> Danh sách gợi ý ghép cặp đầy đủ breakdown điểm (`total_score`, `image_score`, `category_score`, `location_score`, `time_score`, `ocr_score`, `ocr_identity_status`, `distance_meters`, `is_location_matched`, thông tin tác giả bài đối ứng).
- `PATCH /api/matching/{match_id}/status` *(Bearer - chủ 1 trong 2 bài / admin)* -> Xác nhận (`confirmed`) hoặc từ chối (`rejected`).
- `POST /api/matching/backfill` -> Chạy matching hàng loạt đồng nhất công thức với `match_post`.

#### E. Card OCR — Nhánh riêng cho giấy tờ (`/api/ocr`)
- `POST /api/ocr/extract-card` -> Đọc OCR trực tiếp ảnh thẻ (CCCD, Thẻ SV, Thẻ ngân hàng, GPLX), trả dữ liệu đã che PII để auto-fill form.
- `GET /api/ocr/posts/{post_id}` -> Lấy kết quả OCR (đã che PII) của một bài đăng.
- `POST /api/ocr/backfill` -> Chạy OCR hàng loạt cho các bài nhóm giấy tờ/thẻ.

#### F. Detection & Embeddings (`/api/detection`, `/api/embeddings`)
- Refactor sạch toàn bộ DB query về `detection_service.py` và `embedding_service.py`, loại bỏ N+1 query ở `detection/feed`, `detection/stats`, `detection/status/{post_id}`.

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Auth - DB, Security, Service, Router & TDD):**
  - Cập nhật `app/core/config.py`, tạo `app/core/security.py`, cập nhật `app/models/user.py` & `app/models/match_result.py`, chạy `alembic revision --autogenerate` (`1012f84d7366`) & `alembic upgrade head`.
  - Tạo `app/repositories/user_repo.py`, `app/schemas/auth.py`, `app/services/auth_service.py`, `app/api/routes/auth.py`, cập nhật `app/api/dependencies.py` và `app/api/router.py`.
  - Viết test `tests/test_auth.py` theo TDD (8/8 pass).
- [x] **Task 2 (Posts CRUD - Repository, Schema, Service, Router & TDD):**
  - Hoàn thiện `GET /api/posts`, `GET /api/posts/me`, `GET /api/posts/{id}`, `PATCH /api/posts/{id}`, `PATCH /api/posts/{id}/status`, `DELETE /api/posts/{id}`, gắn `user_id` & `run_matching=True` ở `POST /api/posts` (chạy matching đúng 1 lần sau khi toàn bộ ảnh hoàn tất Detect + CLIP + OCR).
  - Kiểm tra quyền sở hữu bài đăng ở các thao tác ghi/xóa.
  - Viết test `tests/test_posts_crud.py` & cập nhật `tests/test_post_upload_pipeline.py` (7/7 pass).
- [x] **Task 3 (Matching Full Model `greedy_bipartite` + Card OCR Branch + Kiểu 2 Handover & TDD):**
  - Nâng cấp `MatchingService` (`match_post`, `backfill_matches`, `get_post_matches`) dùng `greedy_bipartite` + bộ trọng số `0.55 / 0.25 / 0.12 / 0.08` (Point-to-Segment GPS / text fallback) + `Semantic Gate x0.35` + nhánh `Card OCR`.
  - Sửa `app/schemas/matching.py` bổ sung `ocr_score`, `ocr_identity_status`, thông tin xác nhận 2 chiều & liên hệ chỉ mở khi `confirmed`.
  - Thêm `GET /api/matching/my-matches`, `POST /api/matching/{match_id}/confirm`, `POST /api/matching/{match_id}/reject`, `POST /api/matching/{match_id}/resolve` và kiểm tra quyền ở `PATCH /api/matching/{match_id}/status`.
  - Viết test `tests/test_matching_service.py` (8/8 pass).
- [x] **Task 4 (Clean Code & Refactor Architecture):**
  - Refactor `routes/detection.py` và `routes/embeddings.py` chuyển toàn bộ DB queries về `services/` (khử N+1 query).
  - Xóa script batch DINO-X cũ (`scripts/process_all_images.py`, `tests/test_batch_process.py`), dọn `flask` khỏi `pyproject.toml`, giữ nguyên toàn bộ nhánh OCR & Evaluation.
  - Chạy `ruff check` & `ruff format` sạch toàn bộ các file triển khai.
- [x] **Task 5 (Verification Gates):**
  - Chạy `ruff check app/ tests/`, `pytest tests/` ở Backend và `npm run lint` ở Frontend.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

### Lệnh chạy:
```powershell
cd backend
.venv\Scripts\alembic.exe current
.venv\Scripts\ruff.exe check app/ tests/
.venv\Scripts\pytest.exe tests/
cd ..\frontend
npm run lint
```

### Kết quả:
```text
# Alembic migration:
1012f84d7366 (head)

# Backend lint & test:
All checks passed!
81 passed, 3 warnings in 8.41s

# Frontend lint:
oxlint -> Found 3 warnings and 0 errors.
```
