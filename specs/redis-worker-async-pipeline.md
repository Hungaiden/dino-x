# Tách AI Pipeline Sang Hàng Đợi Bất Đồng Bộ (Redis + RQ Worker)

- **Ngày tạo:** 2026-12-03
- **Phạm vi (Scope):** `fullstack` (`backend`, `frontend`, `devops`)
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
1. Hiện tại [CreatePostPage.jsx](file:///home/hung/Projects/do-/frontend/src/pages/CreatePostPage.jsx#L129) gửi `run_async=false`, khiến request `POST /api/posts` phải chờ 3–10 giây để chạy xong toàn bộ pipeline Grounding DINO → Crop → CLIP → Card OCR → Matching trước khi phản hồi.
2. FastAPI `BackgroundTasks` chạy chung tiến trình Web API, không có retry tự động, và mất toàn bộ job nếu server restart.

### Mục tiêu cần đạt (Goals):
- [x] **Hạ tầng hàng đợi Redis + RQ (`backend/app/infrastructure/queue/`):**
  - Thêm container `timlai_redis` (`redis:7-alpine`) và `timlai_worker` (dùng chung image `timlai-backend`) vào `docker-compose.yml` và `docker-compose.dev.yml`.
  - Định danh job theo bài `post-ai-{post_id}` để tra cứu trạng thái job trực tiếp qua Redis, kèm auto-retry tối đa 3 lần (`10s -> 30s -> 60s`).
  - Hỗ trợ `QUEUE_BACKEND` (`redis` | `background_tasks` | `auto`) giúp dev local không bật Redis và 107 unit tests cũ vẫn chạy bình thường.
- [x] **API & Trạng thái xử lý AI:**
  - `POST /api/posts?run_async=true` và `POST /api/detection/process-post/{post_id}?run_async=true` enqueue job qua `ai_job_queue`, trả về `ai_job_id` và `ai_queue_backend`.
  - `GET /api/posts/{post_id}` trả thêm `ai_processing_status` (`pending` | `processing` | `completed` | `failed`) tổng hợp từ trạng thái Redis job và `images[].processing_status`.
- [x] **Cập nhật Frontend:**
  - `CreatePostPage.jsx` chuyển sang `runAsync: true` để đăng bài và chuyển trang tức thì (< 0.5s).
  - `PostDetailPage.jsx` hiển thị banner tiến trình AI khi `ai_processing_status` là `pending`/`processing`, tự động poll nhẹ mỗi 2.5 giây cho tới khi `completed` rồi tự tải lại gợi ý khớp mà không cần F5.
- [x] **Viết Unit Tests (`pytest`) đầy đủ** theo TDD trong `backend/tests/test_ai_job_queue.py`.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thay đổi schema Database PostgreSQL (không tạo Alembic migration mới).
- Không dùng WebSocket / SSE (polling mỗi 2.5s là đủ cho tác vụ 3–8 giây).

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### Cấu hình mới (`backend/app/core/config.py`):
```python
QUEUE_BACKEND: str = "auto"  # "redis" | "background_tasks" | "auto"
REDIS_URL: str = "redis://127.0.0.1:6379/0"
AI_QUEUE_NAME: str = "ai_pipeline"
AI_JOB_TIMEOUT_SECONDS: int = 300
AI_JOB_MAX_RETRIES: int = 3
```

### API Contract bổ sung:
- `PostResponse` (`POST /api/posts`):
  - `ai_job_id: str | None = None`
  - `ai_queue_backend: str | None = None`
- `PostDetailResponse` (`GET /api/posts/{post_id}`):
  - `ai_processing_status: str = "completed"` (`"pending" | "processing" | "completed" | "failed"`)

### Database Changes:
- Không thay đổi schema Database.

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (TDD Tests - RED):** Viết `backend/tests/test_ai_job_queue.py` kiểm thử `AIJobQueue` (3 chế độ `redis` / `background_tasks` / `auto`), `resolve_post_ai_processing_status`, và endpoint `create_post(run_async=True)`.
- [x] **Task 2 (Queue Infrastructure & Config):** Thêm `redis>=5.0.0`, `rq>=2.0.0` vào `backend/pyproject.toml`; cập nhật `config.py`, `.env.example`; tạo `backend/app/infrastructure/queue/{__init__,tasks,redis_queue,worker}.py`.
- [x] **Task 3 (API & Service Integration):** Cập nhật `schemas/post.py`, `services/post_service.py`, `api/routes/posts.py`, `api/routes/detection.py`, `main.py`.
- [x] **Task 4 (DevOps & Frontend):** Cập nhật `docker-compose.yml`, `docker-compose.dev.yml`, `backend/Makefile`, `README.md`, `frontend/src/api/client.js`, `frontend/src/pages/CreatePostPage.jsx`, `frontend/src/pages/PostDetailPage.jsx`.
- [x] **Task 5 (Verification Gates):** Chạy `make lint && make test`, `npm run lint`, `docker compose config -q`, build & chạy live 6 container kiểm tra `timlai_redis` + `timlai_worker`.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

### Lệnh chạy:
```bash
cd backend && make lint && make test
cd frontend && npm run lint
docker compose config -q && docker compose -f docker-compose.dev.yml config -q
FRONTEND_PORT=5173 docker compose up -d --build
```

### Kết quả:
```text
Running linter...
.venv/bin/ruff check app/
All checks passed!
Running tests...
.venv/bin/pytest tests/
114 passed, 2 warnings in 10.27s

> frontend@0.0.0 lint
> oxlint
Found 11 warnings and 0 errors.
Finished in 96ms on 24 files with 104 rules using 16 threads.

timlai_frontend   Up 10 seconds (healthy)   0.0.0.0:5173->80/tcp
timlai_backend    Up 16 seconds (healthy)   8000/tcp
timlai_worker     Up 16 seconds (healthy)   8000/tcp
timlai_gdino      Up 27 seconds (healthy)   8001/tcp
timlai_ocr        Up 27 seconds (healthy)   8002/tcp
timlai_redis      Up 27 seconds (healthy)   6379/tcp
Redis PING: PONG
Backend /health: {"status":"ok","queue":{"backend":"redis","redis_connected":true,"queue_name":"ai_pipeline","queued_jobs":0,"failed_jobs":0}}
```
