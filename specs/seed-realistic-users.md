# Seed & Backfill Dữ Liệu Người Dùng Thực Tế (`users`, `posts.user_id`, `post_reports`)

- **Ngày tạo:** 2026-11-29
- **Phạm vi (Scope):** `backend`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Hiện trạng khảo sát trên Database thực tế (2026-11-29):
- `users`: mới có **2** tài khoản thật (`phmtinghia@gmail.com` — `admin`, `hung@gmail.com` — `user`).
- `posts`: có **247** bài đăng, trong đó **245 bài** đang có `user_id IS NULL` (116 `lost` active, 129 `found` active) và **2 bài** đã có `user_id` (giữ nguyên tuyệt đối).
- `post_reports`: **0** bản ghi.
- `card_ocr_results`: **21** bản ghi (nhiều thẻ có `holder_name` tiếng Việt thật ở cả bài `lost` và `found`, tập trung tại PTIT, ĐH Bách Khoa TP.HCM, TP.HCM, Hà Nội, Cần Thơ).
- `ground_truths`: **68** cặp, `match_results`: **1798** cặp.

### Mục tiêu cần đạt (Goals):
- [x] Tạo script CLI idempotent `backend/scripts/seed_realistic_users.py` hỗ trợ `--dry-run` (mặc định) và `--apply` (ghi nguyên tử trong 1 transaction).
- [x] Sinh ~**75 tài khoản người dùng tiếng Việt chân thực** (Argon2id `password_hash`, họ tên tự nhiên, email khớp họ tên, SĐT chuẩn đầu số VN mô phỏng an toàn, có ~10% `phone = NULL`, có tài khoản bị khóa `is_active = False` và tài khoản chưa đăng bài).
- [x] Gán đầy đủ `posts.user_id` cho toàn bộ **245 bài đăng `user_id IS NULL`** thỏa mãn 100% ràng buộc nghiệp vụ:
  - **0 xung đột self-match:** mọi cặp `(lost_post_id, found_post_id)` trong `ground_truths` và `match_results` bắt buộc `lost_post.user_id != found_post.user_id`.
  - **Đồng bộ tên chủ thẻ OCR:** các bài `lost` có `card_ocr_results.holder_name` được gán cho user trùng tên chủ thẻ; bài `found` của thẻ đó bắt buộc thuộc về user khác (người nhặt).
  - **Phân bố Long-tail & gom theo khu vực thật:** nhóm tài khoản "đầu mối hay nhặt đồ" tại PTIT, ĐH Bách Khoa TP.HCM, Quận 7, Thủ Đức, Hà Nội, Cần Thơ giữ 6–14 bài `found`; người dùng phổ thông giữ 1–3 bài.
  - **Chuẩn mốc thời gian:** `user.created_at` luôn sớm hơn `MIN(post.created_at)` của user đó.
- [x] Tạo bộ **tài khoản Demo cố định** (`dieuphoi@timlai.vn`, `minhanh.demo@timlai.vn`, `quocbao.demo@timlai.vn`) có sẵn các cặp ghép cặp điểm cao để demo luồng *Xác nhận 2 chiều → Mở khóa SĐT/Email → Hoàn tất trao trả*.
- [x] Seed **8 bản ghi `post_reports` mẫu** (chỉ khi bảng đang trống: 5 `pending` + 3 `dismissed` đã có `reviewed_by` là admin, không ẩn/đổi `posts.status` để giữ nguyên dữ liệu đánh giá).
- [x] Viết bộ unit test TDD `backend/tests/test_seed_realistic_users.py` kiểm chứng toàn bộ ràng buộc.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- **Không** sửa hay xóa 2 tài khoản thật đã tồn tại (`phmtinghia@gmail.com`, `hung@gmail.com`) và 2 bài đăng đã có `user_id`.
- **Không** thay đổi schema DB / Alembic migration.
- **Không** chỉnh sửa `ground_truths`, `detected_objects`, `object_embeddings`, `card_ocr_results`, `post_images`, hoặc điểm số `match_results`.
- **Không** thay đổi trạng thái `posts.status` của các bài hiện có (tránh ảnh hưởng tập đánh giá `evaluation_service`).

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### 2.1. Cấu trúc tập người dùng (~75 user mới)

| Nhóm | Số lượng | `role` | `is_active` | Đặc điểm phân bổ bài đăng |
| :--- | :---: | :---: | :---: | :--- |
| **Điều phối viên (Admin demo)** | 1 | `admin` | `True` | `dieuphoi@timlai.vn` — hỗ trợ duyệt `post_reports` mẫu (cùng admin hiện có `phmtinghia@gmail.com`). |
| **Tài khoản Demo 2 chiều** | 2 | `user` | `True` | `minhanh.demo@timlai.vn` (4–5 bài `lost` thuộc `ground_truths`) & `quocbao.demo@timlai.vn` (4–5 bài `found` tương ứng của các cặp đó). |
| **Chủ thẻ OCR (bài `lost`)** | ~8 | `user` | `True` | Tự động tạo theo `holder_name` của các bài `lost` trong `card_ocr_results` (VD: `Nguyễn Minh Quân`, `Trần Văn Minh`, `Trần Minh Hiếu`, `Phan Quang Minh`, `Trần Thu Hường`...). Email trường PTIT dùng `@stu.ptit.edu.vn`. |
| **Đầu mối hay nhặt đồ (Hubs)** | 8 | `user` | `True` | Gom các bài `found` theo cụm khu vực thật: PTIT (2 người), ĐH Bách Khoa TP.HCM (2 người), Thủ Đức / Khu CNC (1 người), Quận 7 / Crescent Mall (1 người), Hà Nội (1 người), Cần Thơ / khu vực khác (1 người). Mỗi người 6–14 bài `found`. |
| **Người dùng phổ thông** | ~53 | `user` | `True` | Tên tiếng Việt đa dạng, email khớp họ tên (`@gmail.com`, `@hust.edu.vn`, `@vnu.edu.vn`, `@fpt.edu.vn`, `@outlook.com`, `@icloud.com`), ~10% `phone = NULL`. Phân bố 1–3 bài/người, kèm ~6 tài khoản `0` bài đăng. |
| **Tài khoản bị khóa** | 3 | `user` | `False` | `0` bài đăng (hoặc bài không thuộc `ground_truths`), giúp màn Admin Quản lý người dùng có `locked_count = 3`. |

> **Mật khẩu mặc định (demo):** `TimLai@2026` — hash 1 lần bằng `app.core.security.hash_password` (Argon2id) để đảm bảo mọi tài khoản đều đăng nhập thật qua `POST /api/auth/login` và tốc độ chạy script < 2 giây.

### 2.2. Thuật toán gán `posts.user_id` không xung đột
1. Xây đồ thị xung đột `conflict_posts: dict[UUID, set[UUID]]` từ **tất cả** cặp `(lost_post_id, found_post_id)` trong `ground_truths` và `match_results`.
2. Khởi tạo `assigned_user[post_id] = post.user_id` cho các bài đã có `user_id` sẵn.
3. **Pha 1 (Demo 2 chiều):** Chọn 4–5 cặp `ground_truths` (chưa có `user_id`, không phải bài OCR có tên riêng) → gán `lost` cho `minhanh.demo@timlai.vn`, `found` cho `quocbao.demo@timlai.vn`.
4. **Pha 2 (OCR Card Holders):** Với các bài `lost` có `card_ocr_results.holder_name` và `user_id IS NULL` → gán về đúng user trùng `holder_name` (kiểm tra không xung đột với `conflict_posts`).
5. **Pha 3 (Regional Found Hubs):** Với các bài `found` còn `NULL` khớp từ khóa khu vực (PTIT, Bách Khoa, Thủ Đức, Quận 7, Hà Nội, Cần Thơ) → gán lần lượt cho hub khu vực đó (tối đa quota 6–14 bài/hub và không vi phạm `conflict_posts`).
6. **Pha 4 (Long-tail Regular Users):** Các bài còn lại gán cho nhóm người dùng phổ thông theo phân bố trọng số tự nhiên (1–3 bài/người), chọn ứng viên có `user_id` chưa xuất hiện trong `conflict_posts[post_id]`.
7. **Pha 5 (Đồng bộ `created_at`):** Tính `user.created_at = MIN(post.created_at của user) - delta(6h..14d)`; với user `0` bài đăng, đặt ngẫu nhiên trong khoảng `[min_post_time, max_post_time]`.
8. **Pha 6 (Seed `post_reports`):** Nếu `COUNT(post_reports) == 0`, tạo 8 báo cáo mẫu (5 `pending`, 3 `dismissed` có `reviewed_by = admin.id`, `reporter_id != post.user_id`, dùng đúng mã lý do trong `REPORT_REASON_LABELS`: `pii_exposure`, `spam`, `false_info`, `inappropriate`, `other`).

### 2.3. CLI Interface
```bash
# Chạy thử (mặc định - chỉ đọc, in báo cáo kiểm tra toàn vẹn)
backend/.venv/bin/python backend/scripts/seed_realistic_users.py --dry-run

# Chạy ghi thật (1 transaction nguyên tử, idempotent)
backend/.venv/bin/python backend/scripts/seed_realistic_users.py --apply

# Tùy chọn nâng cao
# --seed 20261129   (deterministic RNG seed)
# --no-reports      (bỏ qua seed bảng post_reports)
```

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Tests - RED):** Tạo `backend/tests/test_seed_realistic_users.py` kiểm thử đầy đủ nhóm user, Argon2id, không ghi đè dữ liệu cũ, 0 self-match, OCR holder sync, timestamp và idempotency.
- [x] **Task 2 (Script Implementation - GREEN):** Viết `backend/scripts/seed_realistic_users.py` sạch sẽ, type hint đầy đủ, hỗ trợ `--dry-run` và `--apply`.
- [x] **Task 3 (Verification Gates):** Chạy `ruff check`, `ruff format --check`, `pytest tests/` ở `backend/` và `npm run lint` ở `frontend/`.
- [x] **Task 4 (Dry-run & Apply trên Supabase):** Chạy `--dry-run` rà soát báo cáo → chạy `--apply` → hậu kiểm trực tiếp số liệu DB & kiểm chứng idempotency lần 2.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

### Lệnh chạy:
```bash
cd backend
.venv/bin/ruff format --check scripts/seed_realistic_users.py tests/test_seed_realistic_users.py
.venv/bin/ruff check app/ scripts/seed_realistic_users.py tests/test_seed_realistic_users.py
.venv/bin/pytest tests/ -q
cd ../frontend && npm run lint

# Apply & Post-seed Verification trên Supabase:
backend/.venv/bin/python backend/scripts/seed_realistic_users.py --apply
backend/.venv/bin/python backend/scripts/seed_realistic_users.py --dry-run
```

### Kết quả:
```text
# Backend lint & test:
2 files already formatted
All checks passed!
92 passed, 3 warnings in 13.55s

# Frontend lint:
Found 11 warnings and 0 errors.

# Supabase post-seed verification:
users_total: 76
users_by_role_active: [('admin', True, 2), ('user', False, 3), ('user', True, 71)]
posts_null / posts_non_null: 0 / 247
gt_self_matches: 0
mr_self_matches: 0
time_violations: 0
reports_breakdown: [('dismissed', 3, 0, 0), ('pending', 5, 0, 5)]
demo_login_argon2_ok: {'dieuphoi@timlai.vn': True, 'minhanh.demo@timlai.vn': True, 'quocbao.demo@timlai.vn': True}

# Idempotency dry-run lần 2:
existing_users: 76, new_users: 0, posts_backfilled: 0, self_match_conflicts: 0, new_reports: 0
```
