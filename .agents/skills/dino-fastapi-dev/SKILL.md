---
name: dino-fastapi-dev
description: "Quy chuẩn kiến trúc và phát triển FastAPI cho dự án Lost & Found: phân lớp router, schemas, services, repositories, models, và tích hợp AI/MinIO."
---

# FastAPI Development Conventions

Dự án tuân thủ nghiêm ngặt mô hình kiến trúc phân lớp (Layered Architecture):

```text
[Client / Frontend]
        ↓
    [api/ (Routers)]        <─── Validate input/output qua schemas/
        ↓
   [services/]              <─── Business logic, xử lý luồng, gọi AI
      ↙    ↘
[repositories/]  [ai/ / infrastructure/] (MinIO, Vector DB, Grounding DINO)
      ↓
[models/ (DB ORM)]
```

## Ranh Giới Từng Lớp (Layer Responsibilities)

1. **`app/api/` (Routers):**
   - Chỉ chịu trách nhiệm: Nhận HTTP request, kiểm tra quyền (nếu có), validate input/output qua `schemas/`, gọi `services/`, trả về HTTP status code phù hợp.
   - **CẤM:** Không viết truy vấn database (query/session), không gọi trực tiếp MinIO/AI trong router.

2. **`app/schemas/` (Pydantic DTOs):**
   - Định nghĩa cấu trúc dữ liệu Request (Create, Update, Filter) và Response rõ ràng, có type hint.
   - Dùng `ConfigDict(from_attributes=True)` khi map từ SQLAlchemy Model sang Pydantic.

3. **`app/services/` (Business Logic):**
   - Xử lý nghiệp vụ chính: tạo bài đăng lost/found, điều phối upload ảnh, gọi module matching, tính điểm tương đồng.
   - Phối hợp giữa `repositories/`, `ai/` và `infrastructure/`.

4. **`app/repositories/` (Data Access Layer):**
   - Chịu trách nhiệm thực hiện các câu truy vấn SQLAlchemy / pgvector.
   - Nhận `db: Session`, trả về `models`.

5. **`app/models/` (SQLAlchemy Models):**
   - Định nghĩa các bảng Database, khóa chính, khóa ngoại, relationship và vector index.

6. **`app/ai/` & `app/infrastructure/`:**
   - Client MinIO (Object Storage), mô hình nhận diện vật thể (Object Detection), trích xuất vector embedding.

## Nguyên Tắc Code An Toàn
- **Dependencies Injection:** Luôn dùng `Depends()` của FastAPI để inject database session hoặc service.
- **Async/Sync:** Các thao tác I/O nặng (upload MinIO, gọi external AI API) cần sử dụng async hoặc xử lý background task phù hợp.
- **Environment:** Đọc cấu hình thông qua `app/core/config.py` (BaseSettings của Pydantic), không đọc trực tiếp `os.environ` rải rác.
