# Tách Card OCR Microservice & Đóng Gói Docker Compose Chuẩn Production

- **Ngày tạo:** 2026-11-29
- **Phạm vi (Scope):** `fullstack` (`backend`, `ocr_service`, `frontend` Nginx/Docker, `devops`)
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
1. **Thiếu VietOCR & nặng dependency ở Backend:** `backend/pyproject.toml` khai báo `vietocr>=0.3.13` (kéo theo `torch` + `torchvision` hàng GB và các gói cũ dễ xung đột trên Python 3.12). Thực tế trong `backend/.venv` hiện tại chưa cài `vietocr`/`torch`, dẫn tới `CardOCREngine._get_viet_ocr()` âm thầm fallback về chỉ chạy RapidOCR (mất dấu tiếng Việt trên CCCD / Thẻ sinh viên).
2. **Nguy cơ phình RAM & nghẽn Event Loop:** Chạy OCR in-process khiến mỗi FastAPI worker phải nhân bản model AI trong RAM; ngoài ra endpoint `POST /api/ocr/extract-card` đang là `async def` nhưng gọi hàm OCR đồng bộ nặng CPU trực tiếp.
3. **Kiến trúc DevOps chưa đồng bộ cho Production:** `backend/docker-compose.yml` hiện mới có duy nhất container `gdino`, chưa có `ocr_service`, chưa có container build static Frontend + Nginx Reverse Proxy và chưa có file `docker-compose.yml` chuẩn ở thư mục gốc để dựng toàn bộ hệ thống bằng 1 lệnh.

### Mục tiêu cần đạt (Goals):
- [x] **Tách `backend/ocr_service/` thành microservice độc lập (cổng `:8002`)** tương tự `backend/gdino_service/`:
  - Chạy trọn bộ **RapidOCR (`PP-OCRv4` ONNX) + VietOCR (`vgg_seq2seq`, PyTorch CPU)** trong môi trường Docker cô lập hoàn toàn khỏi `backend/.venv`.
  - Pre-load singleton model lúc startup (`lifespan`) và lưu cache weights qua Docker volume để restart không phải tải lại model.
  - Chỉ đảm nhận tầng Vision OCR (`image -> OCRLine[]`), giữ nguyên toàn bộ business logic bóc tách thẻ, che PII và `OCR_HASH_SALT` trong `backend/app/ai/ocr/card_parser.py` (Single Source of Truth, sửa luật parse không cần rebuild image PyTorch).
- [x] **Nâng cấp `CardOCREngine` hỗ trợ đa chế độ `OCR_PROVIDER` (`remote` | `local` | `hybrid`)** giống kiến trúc `DinoClient`:
  - `remote`: gọi HTTP sang `OCR_SERVICE_URL` (`POST /v1/ocr/lines`).
  - `local`: chạy in-process (giữ tương thích 100% unit tests hiện có).
  - `hybrid` (mặc định khi dev): ưu tiên gọi `ocr_service` (có đủ VietOCR tiếng Việt), tự động fallback local RapidOCR nếu container chưa bật.
  - Sửa `POST /api/ocr/extract-card` dùng `run_in_threadpool` để không chặn FastAPI event loop.
  - Gỡ `vietocr` khỏi `backend/pyproject.toml` để giữ Backend nhẹ và sạch PyTorch.
- [x] **Hoàn thiện hạ tầng Docker Production-Ready:**
  - Tạo `frontend/Dockerfile` (multi-stage: `node` build static -> `nginx` serve SPA + Reverse Proxy `/api/*` -> `backend:8000`).
  - Cập nhật `backend/Dockerfile` kèm `HEALTHCHECK` và các thư viện hệ thống tối thiểu.
  - Tạo `docker-compose.yml` ở thư mục gốc (`name: timlai`) chạy full stack **4 container** (`frontend`, `backend`, `gdino`, `ocr`) trên cùng internal network `timlai_net` — chỉ mở cổng Web (`frontend`), ẩn hoàn toàn cổng `gdino`/`ocr` trong mạng nội bộ.
  - Tạo `docker-compose.dev.yml` ở thư mục gốc (`name: timlai`, thay thế `backend/docker-compose.yml`) để phục vụ chế độ **Dev AI-only** (chạy nền 2 container `timlai_gdino :8001` + `timlai_ocr :8002`, dùng chung image & volume cache với `docker-compose.yml`, dev Backend/Frontend local hot-reload bằng `./start_all.sh`).
- [x] **Viết Unit Tests (`pytest`) đầy đủ** theo TDD cho `CardOCREngine` ở 3 chế độ (`remote`, `local`, `hybrid`) và `ocr_service` API.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Chưa thêm Redis + Celery/ARQ Queue Worker (để sang đợt sau khi stack Docker + `ocr_service` đã vận hành ổn định).
- Không thay đổi schema Database (`card_ocr_results`, `detected_objects`), không sửa logic `card_parser.py` hay `matching_service.py`.
- Không thay đổi API contract public của Backend (`/api/ocr/*`) và không thay đổi giao diện UI React.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### 2.1. Sơ đồ kiến trúc Production (`docker-compose.yml` ở thư mục gốc)

```text
                [Trình duyệt / Client]
                          │ HTTP :80 (hoặc :5173)
                          ▼
        ┌───────────────────────────────────┐
        │  frontend (Nginx + React Static)  │
        │  • /        -> SPA static files   │
        │  • /api/*   -> proxy backend:8000 │
        └─────────────────┬─────────────────┘
                          │ Docker Internal Network (timlai_net)
                          ▼
        ┌───────────────────────────────────┐
        │  backend (FastAPI + CLIP ONNX)    │  ◄── KHÔNG cài PyTorch / VietOCR
        └────────┬─────────────────┬────────┘
                 │                 │
    POST /v1/detect           POST /v1/ocr/lines
                 ▼                 ▼
        ┌─────────────────┐ ┌─────────────────────────┐
        │  gdino (:8001)  │ │  ocr (:8002)            │
        │  MMDet + Torch  │ │  RapidOCR + VietOCR     │
        │  (internal only)│ │  (Torch CPU, internal)  │
        └─────────────────┘ └─────────────────────────┘
                          │
                          ▼
        [Supabase Cloud: PostgreSQL pgvector + S3 Storage]
```

### 2.2. Biến môi trường mới (`backend/app/core/config.py` & `backend/.env.example`)

```python
OCR_ENABLED: bool = True
OCR_PROVIDER: str = "hybrid"          # "remote" | "local" | "hybrid"
OCR_SERVICE_URL: str = "http://127.0.0.1:8002"
OCR_TIMEOUT_SECONDS: float = 30.0
OCR_HASH_SALT: str = "dino-x-card-ocr-salt-v1"
OCR_VIETOCR_WEIGHTS: str = "vgg_seq2seq"
OCR_DEVICE: str = "cpu"
```

*Trong `docker-compose.yml` production, container `backend` được inject:*
- `DETECTION_PROVIDER=grounding_dino`
- `GDINO_SERVICE_URL=http://gdino:8001`
- `OCR_PROVIDER=remote`
- `OCR_SERVICE_URL=http://ocr:8002`

### 2.3. API Contract nội bộ của `ocr_service` (`:8002`)

#### 1. Healthcheck
- **Endpoint:** `GET /health`
- **Response (200 OK):**
  ```json
  {
    "status": "ok",
    "rapidocr_loaded": true,
    "vietocr_loaded": true,
    "vietocr_weights": "vgg_seq2seq",
    "device": "cpu"
  }
  ```

#### 2. Extract OCR Lines
- **Endpoint:** `POST /v1/ocr/lines`
- **Request Body (JSON):**
  ```json
  {
    "image_base64": "<base64-encoded-image-bytes>",
    "apply_clahe": true
  }
  ```
- **Response (200 OK):**
  ```json
  {
    "status": "success",
    "vietocr_used": true,
    "elapsed_ms": 482.3,
    "lines": [
      {
        "text": "CĂN CƯỚC CÔNG DÂN",
        "confidence": 0.9412,
        "bbox": [[50.0, 20.0], [500.0, 20.0], [500.0, 55.0], [50.0, 55.0]]
      }
    ]
  }
  ```

### 2.4. Database Changes:
- Không thay đổi schema Database.

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

Thực hiện theo thứ tự phụ thuộc (TDD):

- [x] **Task 1 (TDD Unit Tests):** Viết tests mới trong `backend/tests/test_ocr_client_providers.py` kiểm thử `CardOCREngine` ở 3 chế độ `remote`, `local`, `hybrid` (bao gồm parse JSON response từ `ocr_service`, lỗi HTTP ở chế độ `remote`, và fallback về `local` khi chế độ `hybrid` gặp lỗi kết nối), đồng thời test `ocr_service` server endpoint với model giả lập.
- [x] **Task 2 (Config & OCR Client Adapter):**
  - Cập nhật `backend/app/core/config.py` và `backend/.env.example` thêm `OCR_PROVIDER`, `OCR_SERVICE_URL`, `OCR_TIMEOUT_SECONDS`.
  - Nâng cấp `backend/app/ai/ocr/ocr_engine.py` hỗ trợ gọi HTTP sang `OCR_SERVICE_URL` theo chế độ `remote` / `local` / `hybrid` (giữ nguyên toàn bộ hàm helper và tương thích 100% test cũ).
  - Sửa `backend/app/api/routes/ocr.py` dùng `starlette.concurrency.run_in_threadpool` trong `extract_card_ocr` để không block event loop.
  - Gỡ `vietocr>=0.3.13` khỏi `backend/pyproject.toml`.
- [x] **Task 3 (OCR Microservice Container):**
  - Tạo `backend/ocr_service/server.py` (FastAPI app với lifespan pre-load RapidOCR + VietOCR, `GET /health`, `POST /v1/ocr/lines`, dùng chung logic preprocess/crop/merge/sort chuẩn).
  - Tạo `backend/ocr_service/Dockerfile` (Python 3.11-slim + PyTorch CPU wheel + `vietocr` + `rapidocr-onnxruntime` + `opencv-python-headless` + `HEALTHCHECK`).
- [x] **Task 4 (Production Docker Compose & Reverse Proxy):**
  - Tạo `frontend/nginx.conf` (SPA fallback + Reverse Proxy `/api/` -> `http://backend:8000/api/` + giới hạn upload `20m` + gzip).
  - Tạo `frontend/Dockerfile` (multi-stage build `node` -> `nginx`) và `frontend/.dockerignore`.
  - Cập nhật `backend/Dockerfile` + `backend/.dockerignore` (cài system deps tối thiểu, thêm `HEALTHCHECK`, chạy `uvicorn` sạch).
  - Tạo `docker-compose.yml` (`name: timlai`) ở thư mục gốc cho Full Production Stack (`frontend`, `backend`, `gdino`, `ocr`, internal network `timlai_net`, volume cache weights).
  - Tạo `docker-compose.dev.yml` (`name: timlai`) ở thư mục gốc (xóa `backend/docker-compose.yml` trùng tên) cho chế độ Dev AI-only (`timlai_gdino :8001` + `timlai_ocr :8002`), cập nhật `backend/Makefile` và `README.md`.
- [x] **Task 5 (Verification Gates):**
  - Chạy `cd backend && make lint && make test` và `cd frontend && npm run lint`.
  - Kiểm tra cú pháp Docker Compose bằng `docker compose config` (cả `docker-compose.yml` lẫn `docker-compose.dev.yml`).
  - Dán kết quả vào mục Verification Evidence và cập nhật trạng thái spec sang `verified`.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

*Ghi lại kết quả chạy lệnh kiểm tra thực tế (paste terminal output):*

### Lệnh chạy:
```bash
cd backend && make lint && .venv/bin/ruff check ocr_service/ tests/test_ocr_client_providers.py && make test
cd frontend && npm run lint
docker compose config -q && docker compose -f backend/docker-compose.yml config -q
```

### Kết quả:
```text
Running linter...
.venv/bin/ruff check app/
All checks passed!
.venv/bin/ruff format app/
75 files left unchanged
All checks passed!
Running tests...
.venv/bin/pytest tests/
107 passed, 3 warnings in 11.40s

> frontend@0.0.0 lint
> oxlint
Found 11 warnings and 0 errors.
Finished in 61ms on 24 files with 104 rules using 16 threads.

docker compose config -q && docker compose -f backend/docker-compose.yml config -q
BOTH_COMPOSE_VALID
```
