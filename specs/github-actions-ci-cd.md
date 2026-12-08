# GitHub Actions CI/CD Pipeline (Phase 2 — Kiểm định tự động & Auto-Deploy lên VPS `timlai.io.vn`)

- **Ngày tạo:** 2026-12-07
- **Phạm vi (Scope):** `fullstack`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Hiện tại mỗi khi tạo Pull Request hoặc push code lên `main`, việc kiểm tra lint, 272 unit test, 6 integration test (PostgreSQL + PostGIS + pgvector + Redis) và build Frontend vẫn phải chạy thủ công trên máy cá nhân.
- Việc cập nhật bản mới lên VPS Google Cloud (`dinox-server` — `35.247.153.110`, domain `https://timlai.io.vn`) đang phải SSH bằng tay, dễ quên `FRONTEND_PORT=8080`, dễ build thừa container AI nặng (`gdino`/`ocr`) làm chậm hoặc đầy ổ đĩa, và không có bước smoke-test tự động sau deploy.

### Mục tiêu cần đạt (Goals):
- [x] Tạo workflow **CI** (`.github/workflows/ci.yml`) chạy tự động trên mọi `pull_request` và `push` vào `main` với 4 job song song:
  1. `backend-lint-and-unit`: `ruff check`, `ruff format --check`, `make test` (272+ unit tests).
  2. `backend-integration`: dựng `docker-compose.test.yml` (PostgreSQL 16 PostGIS+pgvector + Redis 7) rồi chạy `make test-integration` (6 integration tests thật).
  3. `frontend-lint-and-build`: `npm ci`, `npm run lint` (`oxlint`), `npm run build` (`vite build`).
  4. `docker-compose-validate`: kiểm tra cú pháp toàn bộ `docker-compose.yml`, `docker-compose.dev.yml`, `docker-compose.test.yml`.
- [x] Tạo workflow **CD** (`.github/workflows/deploy.yml`) và script triển khai an toàn trên VPS (`scripts/deploy_vps.sh`):
  - Chỉ tự động chạy khi workflow **CI** trên nhánh `main` đạt **`success`** (hoặc chạy thủ công qua `workflow_dispatch`).
  - Dùng **SSH Deploy Key** riêng lưu trong GitHub Secrets (`VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`, tùy chọn `VPS_PORT`, `VPS_APP_DIR`).
  - **Selective Rebuild:** chỉ build lại các service thực sự thay đổi (tránh rebuild vô ích `gdino`/`ocr` nặng trừ khi code trong `backend/gdino_service/` hoặc `backend/ocr_service/` đổi, hoặc bật cờ `rebuild_ai=true`).
  - Giữ cứng `FRONTEND_PORT=${FRONTEND_PORT:-8080}` để không bao giờ đụng cổng `80/443` của Caddy.
  - Chạy `alembic upgrade head` an toàn trong container `timlai_backend` (có cờ bật/tắt khi chạy tay).
  - **Post-deploy Smoke Test:** kiểm tra `http://127.0.0.1:8080/api/categories` và `https://timlai.io.vn/api/categories`; nếu lỗi sẽ in log container cuối cùng và đánh dấu workflow thất bại.
  - Dọn image dangling (`docker image prune -f`) sau khi deploy thành công.
- [x] Viết hướng dẫn cấu hình 1 lần (tạo SSH key trên VPS, khai báo GitHub Secrets, bật Branch Protection cho `main`) trong `docs/CI_CD_SETUP.md`.
- [x] Viết test xác thực cấu trúc YAML workflow & cú pháp `scripts/deploy_vps.sh` (`bash -n`).

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không build/push Docker image lên GitHub Container Registry (GHCR) trong đợt này — VPS `dinox-server` build trực tiếp có tận dụng Docker layer cache cục bộ, gọn và không phải quản lý thêm registry token/dung lượng ảnh AI lớn.
- Không tự động sửa cấu hình Caddy hay firewall VPS (đã cấu hình ổn định cho `https://timlai.io.vn`).
- Không chạy model AI thật (Grounding DINO / VietOCR weights) trong CI runner.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### 2.1. Kiến trúc CI (`.github/workflows/ci.yml`)
- **Triggers:**
  - `pull_request` (nhánh đích `main`)
  - `push` (nhánh `main`)
  - `workflow_dispatch`
- **Concurrency:** `group: ci-${{ github.ref }}`, `cancel-in-progress: true` (hủy lần chạy cũ khi push commit mới liên tiếp trên cùng PR).
- **4 Jobs chạy song song:**

| Job | Runner & Công cụ | Lệnh kiểm định |
| :--- | :--- | :--- |
| `backend-lint-and-unit` | `ubuntu-latest`, `astral-sh/setup-uv@v5` (cache `backend/uv.lock`), Python `3.12` | `uv sync --frozen` → `make lint` → `DATABASE_URL=... make test` |
| `backend-integration` | `ubuntu-latest`, Docker Compose + `uv` | `docker compose -f docker-compose.test.yml up -d --build --wait` → `cd backend && make test-integration` → `down -v` (`if: always()`) |
| `frontend-lint-and-build` | `ubuntu-latest`, `actions/setup-node@v4` (Node `22`, cache `frontend/package-lock.json`) | `npm ci` → `npm run lint` → `npm run build` |
| `docker-compose-validate` | `ubuntu-latest`, Docker Compose CLI | Copy `backend/.env.example` → `backend/.env` tạm → `docker compose config -q` cho cả 3 file compose |

### 2.2. Kiến trúc CD (`.github/workflows/deploy.yml` + `scripts/deploy_vps.sh`)
- **Triggers:**
  - `workflow_run`: `workflows: ["CI"]`, `types: [completed]`, `branches: [main]` — job chỉ chạy khi `github.event.workflow_run.conclusion == 'success'`.
  - `workflow_dispatch`: cho phép deploy tay với 2 input tùy chọn:
    - `rebuild_ai` (`boolean`, mặc định `false`): ép build lại `gdino` và `ocr`.
    - `run_migrations` (`boolean`, mặc định `true`): chạy `alembic upgrade head` sau khi `backend` khởi động.
- **Concurrency:** `group: production-deploy`, `cancel-in-progress: false` (xếp hàng tuần tự, tuyệt đối không ngắt giữa chừng lúc đang deploy).
- **GitHub Repository Secrets cần khai báo (1 lần duy nhất):**
  - `VPS_HOST`: IP VPS (`35.247.153.110`)
  - `VPS_USER`: tài khoản SSH trên VPS (ví dụ `hung` / user đang sở hữu `~/dino-x`)
  - `VPS_SSH_KEY`: nội dung private key ed25519 dành riêng cho GitHub Actions Deploy
  - `VPS_PORT` *(tùy chọn, mặc định `22`)*
  - `VPS_APP_DIR` *(tùy chọn, mặc định `~/dino-x`)*
- **Luồng thực thi trên VPS (`scripts/deploy_vps.sh`):**
  1. Kiểm tra tồn tại `backend/.env` (nếu thiếu dừng ngay để tránh start lỗi).
  2. Ghi nhận `PREV_SHA`, thực hiện `git fetch origin main && git checkout main && git reset --hard origin/main`.
  3. Phân tích `git diff --name-only "$PREV_SHA" HEAD`:
     - Thay đổi trong `backend/gdino_service/` (hoặc `REBUILD_AI=true`) → đưa `gdino` vào danh sách build.
     - Thay đổi trong `backend/ocr_service/` (hoặc `REBUILD_AI=true`) → đưa `ocr` vào danh sách build.
     - Thay đổi trong `backend/` (ngoài `gdino_service`/`ocr_service`) hoặc `docker-compose.yml` → đưa `backend` và `worker` vào danh sách build.
     - Thay đổi trong `frontend/` hoặc `docker-compose.yml` → đưa `frontend` vào danh sách build.
     - Nếu `PREV_SHA == NEW_SHA` (deploy tay để restart/refresh) → build `backend worker frontend`.
  4. Thực thi `FRONTEND_PORT="${FRONTEND_PORT:-8080}" docker compose build <changed_services>` (nếu có) rồi `FRONTEND_PORT="${FRONTEND_PORT:-8080}" docker compose up -d --remove-orphans`.
  5. Chờ container `timlai_backend` healthy; nếu `RUN_MIGRATIONS=true` chạy `docker compose exec -T backend alembic upgrade head`.
  6. **Post-deploy Smoke Test** (retry tối đa 15 lần × 4s):
     - `curl -fsS http://127.0.0.1:${FRONTEND_PORT}/api/categories`
     - `curl -fsS https://timlai.io.vn/api/categories`
     - Nếu thất bại: in `docker compose ps` + log cuối của `backend`, `worker`, `frontend` và thoát mã lỗi khác 0.
  7. Dọn rác Docker an toàn: `docker image prune -f`.

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (CI Workflow):** Tạo `.github/workflows/ci.yml` với 4 job kiểm định song song (`backend-lint-and-unit`, `backend-integration`, `frontend-lint-and-build`, `docker-compose-validate`).
- [x] **Task 2 (VPS Deploy Script):** Tạo `scripts/deploy_vps.sh` thực hiện pull, selective rebuild, giữ `FRONTEND_PORT=8080`, migration, smoke test và dọn image thừa.
- [x] **Task 3 (CD Workflow):** Tạo `.github/workflows/deploy.yml` kích hoạt sau khi `CI` xanh trên `main` hoặc chạy tay qua `workflow_dispatch`, kết nối SSH bằng `openssh-client` thuần.
- [x] **Task 4 (Setup Guide):** Viết `docs/CI_CD_SETUP.md` hướng dẫn từng bước tạo SSH deploy key trên VPS, thêm GitHub Secrets và bật Branch Protection cho `main`.
- [x] **Task 5 (Tests & Verification):** Viết unit test kiểm tra cấu trúc YAML của workflow và kiểm tra cú pháp `bash -n scripts/deploy_vps.sh`; chạy đầy đủ Verification Gates (`make lint`, `make test`, `npm run lint`).

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

### Lệnh chạy:
```bash
bash -n scripts/deploy_vps.sh
docker compose -f docker-compose.yml config -q && docker compose -f docker-compose.dev.yml config -q && docker compose -f docker-compose.test.yml config -q
cd backend && make lint && make test
cd frontend && npm run lint && npm run build
```

### Kết quả:
```text
$ bash -n scripts/deploy_vps.sh && docker compose ... config -q
All compose configs valid (exit 0)

$ cd backend && make lint && make test
.venv/bin/ruff check app/ tests/ -> All checks passed!
.venv/bin/ruff format --check app/ -> 86 files already formatted
.venv/bin/pytest tests/ -m "not integration" -> 276 passed, 6 deselected, 3 warnings in 18.38s

$ cd frontend && npm run lint && npm run build
oxlint -> Found 0 warnings and 0 errors. Finished in 150ms on 29 files
vite build -> ✓ 1923 modules transformed, built in 644ms
```
