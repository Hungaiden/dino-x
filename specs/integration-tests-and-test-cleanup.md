# Integration Tests, Route Coverage & Test Hygiene (Phase 1 trước CI/CD)

- **Ngày tạo:** 2026-12-06
- **Phạm vi (Scope):** `backend`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Hiện tại toàn bộ 204 test trong `backend/tests/` đều là **Unit Test** (mock `get_db`, mock Redis, mock S3). Chưa có bất kỳ test nào chạy trên **PostgreSQL thật (`pgvector` + `PostGIS`)** và **Redis + RQ Worker thật**, dẫn đến các lỗi tích hợp thực tế (như định dạng `job_id` của RQ 3.x, migration Alembic trên DB trống, truy vấn `pgvector`/SQLAlchemy thực tế, ràng buộc unique/foreign key) chỉ bị phát hiện khi deploy.
- Một số endpoint đã có RBAC test nhưng chưa có functional route test đầy đủ: `backend/app/api/routes/embeddings.py` (`/stats`, `/generate/{object_id}`, `/backfill`, `/object/{object_id}`) và 2 endpoint vị trí trong `backend/app/api/routes/posts.py` (`PUT /{post_id}/location`, `GET /{post_id}/route-matches`).
- Cần chuẩn hóa cách phân tách **Unit test** (chạy nhanh, không cần Docker) và **Integration test** (chạy được giống hệt nhau trên cả máy local và GitHub Actions CI sau này) với cơ chế bảo vệ tuyệt đối không bao giờ chạm vào Supabase production.

### Mục tiêu cần đạt (Goals):
- [x] Tạo hạ tầng test cô lập `docker-compose.test.yml` (PostgreSQL 16 + `postgis` + `pgvector` tại cổng `5439`, Redis 7 tại cổng `6389`) dùng chung cho cả Local và CI.
- [x] Phân tách rõ `unit` vs `integration` bằng `pytest` marker trong `backend/pyproject.toml` và bổ sung lệnh `make test-db-up`, `make test-db-down`, `make test-integration`, `make test-all` trong `backend/Makefile`.
- [x] Xây dựng `backend/tests/integration/conftest.py` với **safety guard** bắt buộc (`TEST_DATABASE_URL` phải trỏ tới DB test cục bộ/CI, cấm tuyệt đối mọi URL chứa `supabase`).
- [x] Viết **Integration Test cho Alembic Migration** (`test_alembic_migrations_integration.py`): chạy `alembic upgrade head` trên PostgreSQL trống và xác minh bảng, cột, constraints và indexes.
- [x] Viết **Integration Test End-to-End toàn luồng nghiệp vụ** (`test_e2e_lost_found_flow.py`): chạy `TestClient(app)` + PostgreSQL (`pgvector` + `PostGIS`) thật + Redis + RQ `SimpleWorker(burst=True)` thật từ đăng ký → tạo bài LOST/FOUND (`run_async=True`) → Worker xử lý AI/OCR/pgvector matching → sinh Notification → xem Route Matches → xác nhận 2 chiều → bàn giao (`resolved`).
- [x] Bổ sung Unit Tests cho các endpoint còn thiếu coverage: `test_embeddings_api.py` và `test_post_location_routes.py`.
- [x] Không gây xung đột (conflict) với các file `test_*_issue*.py` đang được phát triển trên nhánh `fix/audit-findings`.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Chưa cấu hình `.github/workflows/ci.yml` và `.github/workflows/deploy.yml` (sẽ làm ở Phase 2 ngay sau khi Phase 1 đạt `verified`).
- Không tải và chạy trọng số model AI thật (Grounding DINO / CLIP / VietOCR) trong integration test — chỉ mock tầng S3 bytes và HTTP response của GDINO/OCR + vector đầu ra CLIP để test chạy nhanh, ổn định (< 20s) và dùng được trên GitHub Actions runner không có GPU.
- Không thêm test runner mới (`vitest`/`playwright`) cho Frontend trong đợt này (giữ cổng `npm run lint` và `npm run build`).
- Không tự ý xóa hoặc chỉnh sửa các file `test_*_issue*.py` của đồng đội trừ khi người dùng xác nhận rõ ràng.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### 2.1. Hạ tầng DB & Redis cô lập cho Integration Test
Schema hiện tại (`backend/alembic/versions/f021e6e29623_init_fresh_tables_with_uuids.py`) sử dụng đồng thời 2 PostgreSQL extensions:
- **`postgis`** (`geoalchemy2.types.Geometry(geometry_type='POINT', ...)` trên bảng `posts`)
- **`vector`** (`pgvector.sqlalchemy.vector.VECTOR(dim=512)` trên bảng `object_embeddings`)

Do đó tạo:
- `backend/docker/test-db/Dockerfile`: Kế thừa `postgis/postgis:16-3.4`, cài thêm gói `postgresql-16-pgvector` (nhỏ gọn, build nhanh) và kèm script `init.sql` bật sẵn `CREATE EXTENSION IF NOT EXISTS postgis; CREATE EXTENSION IF NOT EXISTS vector;`.
- `docker-compose.test.yml` (ở root):
  - Service `test-db`: chạy trên cổng host `5439:5432`, DB `timlai_test`, user/pass `postgres/postgres`, lưu dữ liệu trong `tmpfs` (RAM) để chạy cực nhanh và sạch sẽ.
  - Service `test-redis`: `redis:7-alpine`, chạy trên cổng host `6389:6379`.

### 2.2. Cấu hình Pytest & Cơ chế an toàn (Safety Guard)
- Trong `backend/pyproject.toml`:
  ```toml
  [tool.pytest.ini_options]
  testpaths = ["tests"]
  markers = [
      "integration: tests requiring live test PostgreSQL (PostGIS + pgvector) and Redis containers",
  ]
  ```
- Trong `backend/Makefile`:
  - `make test`: chạy `pytest tests/ -m "not integration"` (nhanh, chỉ chạy unit tests — tương thích tuyệt đối với Verification Gate hiện tại).
  - `make test-db-up` / `make test-db-down`: bật/tắt `docker-compose.test.yml`.
  - `make test-integration`: truyền `TEST_DATABASE_URL`, `DATABASE_URL`, `TEST_REDIS_URL`, `REDIS_URL`, `QUEUE_BACKEND=redis` rồi chạy `pytest tests/integration/ -m integration`.
  - `make test-all`: chạy cả unit + integration tests.
- Trong `backend/tests/integration/conftest.py`:
  - Kiểm tra `TEST_DATABASE_URL` bắt buộc phải tồn tại và **không chứa** `supabase.co`, `supabase.com`, `pooler.supabase`, đồng thời tên DB phải chứa `test` và host nằm trong danh sách cho phép (`127.0.0.1`, `localhost`, `test-db`, `postgres`). Nếu vi phạm → `pytest.exit(..., returncode=2)` ngay lập tức.
  - Đảm bảo `engine`, `SessionLocal`, `settings.DATABASE_URL`, `settings.REDIS_URL` đều trỏ sang test DB & test Redis trước khi chạy test; sau mỗi test function sẽ `TRUNCATE` sạch các bảng nghiệp vụ và `flushdb()` Redis test DB để mọi test độc lập hoàn toàn.

### 2.3. Kịch bản Integration Tests (`backend/tests/integration/`)
1. **`test_alembic_migrations_integration.py`** (`@pytest.mark.integration`):
   - Reset schema `public` (giữ extensions `postgis`, `vector`) → chạy `alembic upgrade head` thật qua `alembic.command.upgrade`.
   - Kiểm tra sự tồn tại của toàn bộ bảng cốt lõi (`users`, `categories`, `posts`, `post_images`, `detected_objects`, `object_embeddings`, `card_ocr_results`, `match_results`, `notifications`, `post_reports`, `ground_truths`).
   - Kiểm tra các unique constraints quan trọng (`uq_match_results_lost_found_post`, `uq_object_embeddings_object_id`) và cột `users.token_version`, `post_images.blurred_url`.
2. **`test_e2e_lost_found_flow.py`** (`@pytest.mark.integration`):
   - **Mock tối thiểu tại biên ngoài (External I/O boundaries):**
     - Storage S3 (`storage_client.upload_bytes` / `download_bytes` / `delete_file` / `get_public_url`): lưu trong dictionary in-memory.
     - AI HTTP/Model inference: mock `dino_client.detect_objects`, `clip_embedder.encode_image` (trả vector 512D chuẩn hóa L2 có kiểm soát để kiểm chứng cosine similarity trong `pgvector` thật!), và `card_ocr_engine` (trả dòng text thẻ giả lập để kiểm chứng parser + PII masking + blur).
   - **Chạy THẬT 100% các thành phần nội bộ:** FastAPI routing & Pydantic validation, JWT auth + `token_version`, SQLAlchemy ORM + PostgreSQL (`pgvector` `<=>` cosine distance & `PostGIS`), Redis + RQ `Queue.enqueue` + `SimpleWorker(..., burst=True)`, `detection_service`, `matching_service`, `notification_service`, `post_service`.
   - **Các chặng kiểm thử:**
     1. Auth & Category: Đăng ký/đăng nhập `User A`, `User B`, `Admin`; kiểm tra `token_version` vô hiệu hóa token cũ sau khi đổi mật khẩu.
     2. Tạo bài `LOST` (`run_async=True`) kèm ảnh + `route_points` → API trả trạng thái `pending` + job tồn tại trong Redis thật → chạy `SimpleWorker(burst=True)` → kiểm tra DB có `PostImage(completed)` + `blurred_url`, `DetectedObject`, `ObjectEmbedding(512D)`, `CardOCRResult` (không lộ số CCCD/MSSV thô).
     3. Tạo bài `FOUND` (`run_async=True`) kèm ảnh trùng khớp + vị trí gần → chạy `SimpleWorker(burst=True)` → kiểm tra `MatchResult` được tạo tự động trong PostgreSQL + `Notification` được gửi cho `User A`.
     4. `GET /api/posts/{lost_post_id}/route-matches` trả kết quả khớp tuyến đường; `PUT /api/posts/{lost_post_id}/location` cập nhật tọa độ/tuyến đường thật trong DB.
     5. Claim & Handover 2 chiều: `User A` đọc thông báo & gửi xác nhận (`confirm` kèm `verification_note`) → `User B` chấp thuận (mở khóa thông tin liên hệ) → hoàn tất bàn giao (`resolved`) → xác nhận trạng thái cuối của `MatchResult` và `Post` trong PostgreSQL.

### 2.4. Bổ sung Unit Tests cho các API thiếu coverage
- **`backend/tests/test_embeddings_api.py`:**
  - `GET /api/embeddings/stats` (trả tổng số objects, số đã có embedding, coverage %).
  - `POST /api/embeddings/generate/{object_id}` (200 happy path, 404 không tìm thấy object, xử lý khi ảnh tải lỗi).
  - `POST /api/embeddings/backfill` (200 với tham số `limit`, xử lý danh sách rỗng).
  - `GET /api/embeddings/object/{object_id}` (200 đã có embedding, 404 chưa có).
- **`backend/tests/test_post_location_routes.py`:**
  - `PUT /api/posts/{post_id}/location`: 200 chủ bài cập nhật tọa độ + `route_points` + `radius_meters`, 403 người khác không được sửa, 404 bài không tồn tại, 422 dữ liệu tọa độ không hợp lệ.
  - `GET /api/posts/{post_id}/route-matches`: 200 trả danh sách bài đối ứng theo khoảng cách tuyến đường, 404 bài không tồn tại.

### 2.5. Về các test dễ vỡ / dư thừa đã phát hiện (Cần xác nhận của người dùng)
| File | Nhận xét | Đề xuất mặc định |
| :--- | :--- | :--- |
| `test_alembic_and_models_issue12.py` | Hardcode head `["ca34123e11f7"]` (thuộc nhánh `fix/audit-findings` của đồng đội) | **Giữ nguyên** để không conflict; có thể sửa sau khi merge |
| `test_infra_issue16.py` | Assert chuỗi cứng trong `docker-compose.yml` & `nginx.conf` (thuộc nhánh đồng đội) | **Giữ nguyên** để không conflict |
| `test_seed_realistic_users.py` | Test script seed dữ liệu demo (4 test, chạy rất nhanh) | **Giữ nguyên** hoặc xóa nếu bạn xác nhận |
| `test_smoke.py` | 8 dòng gọi trực tiếp `health_check()` | **Giữ nguyên** hoặc nâng cấp dùng `TestClient` |

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

Thực hiện theo thứ tự phụ thuộc:

- [x] **Task 1 (Test Infrastructure):** Tạo `backend/docker/test-db/Dockerfile`, `backend/docker/test-db/init.sql`, và `docker-compose.test.yml`.
- [x] **Task 2 (Pytest & Makefile Config):** Cập nhật `[tool.pytest.ini_options]` trong `backend/pyproject.toml` và thêm các target `test-db-up`, `test-db-down`, `test-integration`, `test-all` trong `backend/Makefile`. (Đồng thời sửa bug thụt Tab trong khối `ifeq ($(OS),Windows_NT)` khiến `VENV_BIN_DIR` bị rỗng trên POSIX).
- [x] **Task 3 (Integration Harness & Safety Guard):** Tạo `backend/tests/integration/__init__.py`, `backend/tests/integration/safety.py` và `backend/tests/integration/conftest.py` (kèm unit test `backend/tests/test_integration_safety_guard.py`).
- [x] **Task 4 (Alembic Integration Test):** Viết `backend/tests/integration/test_alembic_migrations_integration.py` và chạy xác minh trên container Postgres+PostGIS+pgvector thật.
- [x] **Task 5 (Full E2E Integration Test):** Viết `backend/tests/integration/test_e2e_lost_found_flow.py` phủ toàn luồng Auth → Post Async → RQ Worker → pgvector Matching → Notification → Route Matches → 2-way Claim/Resolve.
- [x] **Task 6 (Missing Route Unit Tests):** Viết `backend/tests/test_embeddings_api.py` và `backend/tests/test_post_location_routes.py`.
- [x] **Task 7 (Verification Gates):** Chạy đầy đủ `make lint`, `make test`, `make test-db-up && make test-all && make test-db-down`, và `cd frontend && npm run lint`.
- [x] **Task 8 (Moderation, Delete & Reject Match Integration Test):** Viết `backend/tests/integration/test_moderation_and_lifecycle_integration.py` kiểm thử toàn bộ luồng báo cáo vi phạm → Admin ẩn bài (`closed`) → khóa user chặn JWT `401` → xóa bài hủy job Redis RQ + dọn S3 → từ chối match (`reject`) vẫn giữ bài `active`.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

### Lệnh chạy:
```bash
cd backend && make lint && make test
cd backend && make test-db-up && make test-all && make test-db-down
cd frontend && npm run lint
```

### Kết quả:
```text
$ cd backend && make lint && make test
.venv/bin/ruff check app/ tests/ -> All checks passed!
.venv/bin/ruff format --check app/ -> 86 files already formatted
.venv/bin/pytest tests/ -m "not integration" -> 217 passed, 5 deselected, 3 warnings in 18.25s

$ cd backend && make test-all
.venv/bin/pytest tests/ -> 222 passed, 11 warnings in 8.70s (5 integration tests trên PostgreSQL 16 PostGIS+pgvector :5439 & Redis 7 :6389)

$ cd frontend && npm run lint
oxlint -> Found 0 warnings and 0 errors. Finished in 103ms on 29 files with 104 rules using 16 threads.
```
