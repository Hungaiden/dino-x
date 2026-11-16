# Lost & Found AI System (DINO-X & CLIP ViT-B/32)

Hệ thống tìm kiếm và đối sánh đồ thất lạc đa phương thức kết hợp phát hiện vật thể tự động **DINO-X**, trích xuất đặc trưng **CLIP ViT-B/32 (512D + L2)** và mô hình xếp hạng đa tín hiệu (**Nhóm A: 5 thuật toán ghép đa ảnh** × **Nhóm B: 8 tổ hợp tín hiệu**).

---

## 1. Cấu Trúc Dự Án

- **`backend/`**: FastAPI (Python 3.11+), SQLAlchemy 2.0, Alembic, PostgreSQL (`pgvector`), S3/MinIO, DINO-X SDK, FastEmbed CLIP.
- **`frontend/`**: React 19, Vite, TailwindCSS 4, Axios, Lucide React.
- **`docs/`**: Báo cáo thực nghiệm chính thức (`BAO_CAO_THUC_NGHIEM_MATCHING_NHOM_A_B.docx` & `.md`).

---

## 2. Khởi Chạy Hệ Thống

### Chạy toàn bộ (Windows):
```powershell
.\start_all.ps1
# hoặc
.\start_all.bat
```

### Kiểm định chất lượng (Lint & Unit Tests):
```powershell
# Backend
cd backend
.\.venv\Scripts\ruff.exe check app/ tests/
.\.venv\Scripts\pytest.exe tests/

# Frontend
cd ../frontend
npm run lint
```
