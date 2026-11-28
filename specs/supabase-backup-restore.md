# Backup & Restore Supabase (PostgreSQL + Storage)

- **Ngày tạo:** 2026-11-28
- **Phạm vi (Scope):** `backend`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Toàn bộ dữ liệu hệ thống (10 bảng trong schema `public` kèm `pgvector` embeddings và PostGIS geometry trên PostgreSQL 17.6) và toàn bộ ảnh gốc/ảnh crop (bucket `lost-and-found` trên Supabase Storage, ~1.223 file / ~204 MB) hiện chỉ nằm trên Supabase cloud.
- Chưa có cơ chế backup cục bộ và restore chuẩn hóa để phòng ngừa sự cố mất dữ liệu, lỗi migration, hoặc thao tác nhầm.

### Mục tiêu cần đạt (Goals):
- [x] Tạo CLI script `backend/scripts/supabase_backup.py` hỗ trợ 4 lệnh: `backup`, `restore`, `verify`, `list`.
- [x] Backup PostgreSQL 17.6 từ Supabase bằng `pg_dump` (qua local `pg_dump` nếu tương thích version, tự động fallback sang Docker `postgres:<major>-alpine`), xuất file custom format `db.dump` (`public` schema, loại trừ `public.spatial_ref_sys`, kèm `--no-owner --no-privileges`).
- [x] Backup toàn bộ bucket Supabase Storage (`lost-and-found`) theo cơ chế incremental mirror (`backend/backups/storage/<bucket>/`) có tải song song đa luồng, kết hợp snapshot manifest (`storage_manifest.json`) và `metadata.json` (SHA-256, số dòng từng bảng, extensions).
- [x] Hỗ trợ `verify` kiểm tra tính toàn vẹn (`db.dump` SHA-256 + `pg_restore --list` + kiểm tra toàn bộ file trong `storage_manifest.json`).
- [x] Hỗ trợ `restore` an toàn (yêu cầu xác nhận hoặc `--yes`, hỗ trợ `--dry-run`, lọc bỏ `SCHEMA - public` khỏi TOC khi chạy `pg_restore --clean --if-exists` để không làm hỏng extension `postgis`/`vector` trên Supabase).
- [x] Bổ sung lệnh tiện dụng vào `backend/Makefile` và thêm `/backups/` vào `backend/.gitignore`.
- [x] Chạy backup thực tế lần đầu cho dự án và kiểm định tính toàn vẹn bản backup.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thiết lập lịch chạy tự động (cron/GitHub Actions) theo yêu cầu chạy thủ công của người dùng.
- Không backup các internal schema của Supabase (`auth`, `realtime`, `vault`, `storage` metadata).
- Không thay đổi database schema hoặc thêm API endpoint HTTP.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### Cấu trúc thư mục backup (`backend/backups/` — ignored bởi git):
```text
backend/backups/
├── snapshots/
│   └── 20261128_170000/
│       ├── db.dump                # PostgreSQL custom-format dump (public schema)
│       ├── metadata.json          # Metadata: timestamp, PG version, row counts, SHA-256
│       └── storage_manifest.json  # Danh sách object (key, size, etag, content_type)
└── storage/
    └── lost-and-found/            # Mirror cục bộ incremental (tránh nhân bản 204MB mỗi lần backup)
        └── <object_key>
```

### Kết nối & Bảo mật:
- Đọc cấu hình trực tiếp từ `backend/.env` qua `app.core.config.settings`.
- Chuyển đổi `DATABASE_URL` (`postgresql+psycopg://...`) thành các biến môi trường `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD`, `PGDATABASE`, `PGSSLMODE` khi gọi `pg_dump`/`pg_restore` (không truyền mật khẩu qua CLI argument để tránh lộ trong `ps` hoặc log).
- Cảnh báo rõ ràng nếu phát hiện Transaction Pooler (`*.pooler.supabase.com:6543`) vì `pg_dump` yêu cầu Session Pooler (port `5432`) hoặc Direct Connection.

### An toàn khi Restore:
- Trước khi `pg_restore`, đảm bảo extension `vector` và `postgis` đã được bật (`CREATE EXTENSION IF NOT EXISTS`).
- Sinh danh sách TOC bằng `pg_restore --list`, loại bỏ mục `SCHEMA - public` rồi truyền `--use-list` vào `pg_restore --clean --if-exists --no-owner --no-privileges --no-comments` để tránh lỗi `DROP SCHEMA public` trên Supabase.
- Mặc định yêu cầu nhập xác nhận `RESTORE` (hoặc truyền `--yes`), hỗ trợ `--dry-run` để xem trước.

### Database Changes:
- Không thay đổi schema database.

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Tests - RED):** Viết unit tests tại `backend/tests/test_supabase_backup.py` kiểm thử parse `DATABASE_URL`, cảnh báo pooler port 6543, lọc TOC `SCHEMA - public`, incremental storage sync, manifest/checksum verification, và restore dry-run/safety guard.
- [x] **Task 2 (Implementation - GREEN):** Triển khai `backend/scripts/supabase_backup.py` đạt toàn bộ unit tests.
- [x] **Task 3 (Integration Config):** Cập nhật `backend/.gitignore` (`/backups/`) và bổ sung targets `backup`, `backup-db`, `backup-storage`, `backup-list`, `backup-verify`, `restore` vào `backend/Makefile`.
- [x] **Task 4 (Quality Gates):** Chạy `make lint` và `make test` ở backend (và `npm run lint` ở frontend).
- [x] **Task 5 (Live Backup & Verification):** Chạy backup thực tế database + storage từ Supabase, sau đó chạy `verify` xác nhận tính toàn vẹn 100%.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

### Lệnh chạy:
```bash
cd backend && make lint && make test
cd frontend && npm run lint
make -C backend backup
make -C backend backup-list && make -C backend backup-verify
```

### Kết quả:
```text
# Backend lint & test:
.venv/bin/ruff check app/ -> All checks passed!
.venv/bin/ruff format app/ -> 57 files left unchanged
.venv/bin/pytest tests/ -> 31 passed, 1 warning in 14.19s

# Frontend lint:
oxlint -> Found 3 warnings and 0 errors.

# Live Backup & Verify (Snapshot 20261128_170347):
17:03:49 [INFO] Detected PostgreSQL 17 (10 application tables in public schema).
17:04:16 [INFO] Database dump saved: /home/hung/Projects/do-/backend/backups/snapshots/20261128_170347/db.dump (1.71 MB)
17:04:38 [INFO] ✅ Backup completed! Snapshot ID: 20261128_170347
17:04:38 [INFO]    Database: 1.71 MB (10 tables)
17:04:38 [INFO]    Storage : 1223 files, 203.81 MB (downloaded=1223, skipped=0)
17:04:49 [INFO] ✅ Snapshot 20261128_170347 is VALID and complete.
```
