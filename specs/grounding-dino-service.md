# Tích Hợp Grounding DINO Local Microservice (MMDetection CPU/GPU) & Cơ Chế Hybrid Detection

- **Ngày tạo:** 2026-11-11
- **Phạm vi (Scope):** `backend`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
1. Hệ thống hiện tại phụ thuộc 100% vào **DINO-X Cloud API** (`dds-cloudapi-sdk`), dẫn đến rủi ro hết hạn API Token, phụ thuộc kết nối mạng bên thứ ba và bỏ sót `13/219` ảnh (`5.94%`, gồm tai nghe AirPods, ổ cứng di động, chìa khóa).
2. Thực nghiệm trên Google Colab chứng minh mô hình **Grounding DINO (Swin-T, MMDetection v3.3.0)** đạt tỷ lệ phát hiện **`99.54%` (`218/219` ảnh)**, độ trùng khớp khung cắt **`Mean IoU = 0.8858`** so với DINO-X và **cứu sống `13/13` (`100%`)** số ảnh mà DINO-X bỏ sót.
3. Cần đưa **MMDetection Grounding DINO** (hỗ trợ cả trọng số **Pre-trained** lẫn trọng số **Fine-tuned `.pth`** đem từ Google Colab về) vào vận hành thực tế tại máy Local và sẵn sàng đóng gói Docker khi triển khai Web hoàn chỉnh.

### Mục tiêu cần đạt (Goals):
- [ ] **Xây dựng `backend/gdino_service/` (Local AI Microservice chạy tại cổng `:8001`):**
  - Sử dụng môi trường độc lập Python 3.10 (`.venv-gdino`) với `PyTorch 2.1.2`, `MMCV 2.1.0`, `MMDetection 3.3.0`.
  - Giữ sẵn đối tượng `DetInferencer` trong RAM khi khởi động (Singleton In-Memory Model), giúp thời gian nhận diện mỗi ảnh chỉ mất ~1.5 – 2.5 giây trên CPU mà không phải nạp lại model 690MB.
  - Hỗ trợ nạp trực tiếp cặp file `(config.py, weights.pth)` của cả bản **Pre-trained (`groundingdino_swint_ogc_mmdet-822d7e9d.pth`)** và bản **Fine-tuned (`best_coco_bbox_mAP_50_epoch_*.pth`)** tải từ Google Colab về.
- [ ] **Nâng cấp `DinoClient` (`backend/app/ai/detection/dino_client.py`) theo kiến trúc Đa Chế Độ (`DETECTION_PROVIDER`):**
  - `grounding_dino`: Gọi trực tiếp sang `gdino_service` (`http://127.0.0.1:8001/v1/detect`).
  - `dinox`: Gọi DINO-X Cloud API như cũ.
  - `hybrid`: Tự động dự phòng (Auto-Fallback) — nếu provider chính gặp lỗi kết nối/token hoặc trả về `0 objects`, tự động gọi provider thứ hai để cứu ảnh.
- [ ] **Hỗ trợ đóng gói Docker & Makefile:**
  - Cung cấp `backend/gdino_service/Dockerfile`, tích hợp vào `backend/docker-compose.yml` và thêm lệnh `make setup-gdino`, `make run-gdino` vào `backend/Makefile`.
- [ ] **Viết Unit Tests (`pytest`) đầy đủ** kiểm thử `DinoClient` ở cả 3 chế độ (`grounding_dino`, `dinox`, `hybrid`) theo kỷ luật TDD.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thay đổi cấu trúc bảng Database PostgreSQL hay giao diện Frontend.
- Không xóa bỏ logic `DINO-X Cloud API` hay logic `DetectionService` hiện có.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### 2.1. Cấu hình biến môi trường (`backend/app/core/config.py`)
Bổ sung các thiết lập sau vào `Settings` (có giá trị mặc định an toàn, không làm gãy `.env` hiện tại):
```python
DETECTION_PROVIDER: str = "hybrid"  # "grounding_dino" | "dinox" | "hybrid"
GDINO_SERVICE_URL: str = "http://127.0.0.1:8001"
GDINO_TIMEOUT_SECONDS: float = 30.0
```

### 2.2. API Contract của `gdino_service` (`POST http://127.0.0.1:8001/v1/detect`)
- **Healthcheck Endpoint:** `GET /health`
  ```json
  {
    "status": "ok",
    "model_loaded": true,
    "device": "cpu",
    "config_path": "...",
    "weights_path": "..."
  }
  ```
- **Detection Endpoint:** `POST /v1/detect`
  - **Request Body (JSON):**
    ```json
    {
      "image": "https://.../image.jpg (hoặc data:image/jpeg;base64,... hoặc đường dẫn file)",
      "prompt": "wallet . purse .",
      "bbox_threshold": 0.25
    }
    ```
  - **Response (200 OK):**
    ```json
    {
      "status": "success",
      "objects": [
        {
          "category": "wallet",
          "score": 0.3741,
          "bbox": [153.48, 436.0, 810.8, 1046.64]
        }
      ]
    }
    ```

### 2.3. Database Changes:
- Không thay đổi schema Database (`detected_objects` giữ nguyên cấu trúc).

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

Thực hiện theo thứ tự phụ thuộc:

- [x] **Task 1 (TDD Tests):** Viết unit tests trong `backend/tests/test_dino_client_providers.py` kiểm thử `DinoClient` với các chế độ `grounding_dino`, `dinox`, và `hybrid` (bao gồm kịch bản fallback khi `0 objects` hoặc khi lỗi API).
- [x] **Task 2 (Config & Adapter):** Cập nhật `backend/app/core/config.py` và `backend/app/ai/detection/dino_client.py` để hỗ trợ `DETECTION_PROVIDER` (`grounding_dino`, `dinox`, `hybrid`) và giao tiếp HTTP với `GDINO_SERVICE_URL`.
- [x] **Task 3 (Grounding DINO Microservice):** Tạo `backend/gdino_service/server.py`, `backend/gdino_service/setup_env.sh`, và `backend/gdino_service/Dockerfile`.
- [x] **Task 4 (DevOps & Docker Compose):** Cập nhật `backend/Makefile` (`make setup-gdino`, `make run-gdino`) và `backend/docker-compose.yml`.
- [x] **Task 5 (Verification Gates):** Chạy `make lint` và `make test` tại `backend/`, đảm bảo PASS 100%.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

*Ghi lại kết quả chạy lệnh kiểm tra thực tế (paste terminal output):*

### Lệnh chạy:
```bash
cd backend && make lint && make test
cd frontend && npm run lint
```

### Kết quả:
```text
Running linter...
.venv/bin/ruff check app/
All checks passed!
.venv/bin/ruff format app/
57 files left unchanged
Running tests...
.venv/bin/pytest tests/
tests/test_batch_process.py ......                                       [ 33%]
tests/test_dino_client_providers.py ....                                 [ 55%]
tests/test_matching_scorer.py .......                                    [ 94%]
tests/test_smoke.py .                                                    [100%]
======================== 18 passed, 3 warnings in 6.45s ========================
```
