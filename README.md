# Lost & Found AI System (DINO-X, Grounding DINO, CLIP ViT-B/32 & Card OCR)

Hệ thống tìm kiếm và đối sánh đồ thất lạc đa phương thức kết hợp phát hiện vật thể tự động **Grounding DINO / DINO-X**, trích xuất đặc trưng **CLIP ViT-B/32 (512D + L2)**, nhận dạng thẻ/giấy tờ **RapidOCR + VietOCR**, xử lý bất đồng bộ qua **Redis + RQ Worker**, và mô hình xếp hạng đa tín hiệu (**Nhóm A: 5 thuật toán ghép đa ảnh** × **Nhóm B: 8 tổ hợp tín hiệu**).

---

## 1. Cấu Trúc Dự Án

- **`backend/`**: FastAPI (Python 3.11+), SQLAlchemy 2.0, Alembic, PostgreSQL (`pgvector`), Supabase S3 Storage, FastEmbed CLIP, RQ Worker (`app.infrastructure.queue.worker`).
  - **`backend/gdino_service/`**: Microservice phát hiện vật thể Grounding DINO (`:8001`).
  - **`backend/ocr_service/`**: Microservice nhận dạng chữ thẻ RapidOCR + VietOCR (`:8002`).
- **`frontend/`**: React 19, Vite, TailwindCSS 4, Axios, Lucide React (kèm Nginx reverse proxy cho Production).
- **`docker-compose.yml`**: Full Production Stack (6 container: `frontend`, `backend`, `worker`, `redis`, `gdino`, `ocr`).
- **`docker-compose.dev.yml`**: Dev AI & Queue Stack (chạy nền `redis :6379`, `gdino :8001`, `ocr :8002`).
- **`docs/`**: Báo cáo thực nghiệm chính thức (`BAO_CAO_THUC_NGHIEM_MATCHING_NHOM_A_B.docx` & `.md`).

---

## 2. Khởi Chạy Hệ Thống

### Chế độ Dev (Redis + AI chạy nền bằng Docker; Backend/Worker/Frontend chạy trên host)
```bash
# 1. Bật Redis (:6379) + 2 container AI chạy nền (Grounding DINO :8001 + Card OCR :8002)
docker compose -f docker-compose.dev.yml up -d --build
# (hoặc: cd backend && make up)

# 2. Chạy AI Worker (terminal riêng nếu muốn test queue Redis local)
cd backend && make run-worker

# 3. Chạy Backend (:8000) & Frontend (:5173)
./start_all.sh       # Linux / macOS
# hoặc trên Windows: .\start_all.ps1  (hoặc .\start_all.bat)
```

### Chế độ Full Production (6 container, mở 1 cổng Web duy nhất qua Nginx)
```bash
# Mặc định mở cổng 80 (có thể đổi bằng FRONTEND_PORT=5173)
docker compose up -d --build
# (hoặc: cd backend && make up-full)
```

### Kiểm định chất lượng (Lint & Unit Tests)
```bash
# Backend
cd backend && make lint && make test

# Frontend
cd frontend && npm run lint
```
