# Lost & Found Object Matching System - Backend

Backend services for the Lost & Found system, featuring AI-based image matching using DINO-X, vector embeddings with pgvector, and object storage via MinIO.

## Tech Stack
- **Framework**: FastAPI (Python 3.11+)
- **Database**: PostgreSQL on Supabase (using pgvector for embeddings)
- **Storage**: MinIO
- **ORM**: SQLAlchemy 2.0
- **Migrations**: Alembic
- **Package Manager**: uv

## Setup Instructions

1. **Install uv**
   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```
   *Or via pip: `pip install uv`*

2. **Setup Environment Variables**
   ```bash
   cp .env.example .env
   ```
   Fill in your Supabase database credentials.

3. **Install Dependencies & Virtual Env**
   ```bash
   uv venv
   source .venv/bin/activate
   uv pip install -e .
   ```

4. **Start MinIO Storage**
   ```bash
   docker-compose up -d minio
   ```
   Access MinIO console at `http://localhost:9001` (user: `minioadmin`, pass: `minioadmin`).

5. **Run the Development Server**
   ```bash
   uvicorn app.main:app --reload
   ```

## Cấu trúc thư mục (Project Structure)

Dự án được tổ chức theo mô hình phân tầng tiêu chuẩn của FastAPI nhằm đảm bảo tính dễ đọc và khả năng mở rộng (scalable). Dưới đây là giải thích chi tiết:

- **`app/api/`**: Nơi định nghĩa các Routes và Endpoints API (ví dụ: `/posts/`, `/users/`). Controller của ứng dụng.
- **`app/core/`**: Chứa các file cấu hình hệ thống, settings lấy từ file `.env` (`config.py`), xử lý bảo mật (security, JWT).
- **`app/db/`**: Chứa file cấu hình kết nối tới Database (`session.py`), cũng như định nghĩa Base model cho SQLAlchemy.
- **`app/models/`**: Nơi chứa toàn bộ SQLAlchemy ORM Models (ví dụ: `User`, `Post`, `Image`, `ObjectEmbedding`). Đây là các file trực tiếp ánh xạ tới các bảng trong database PostgreSQL của Supabase.
- **`app/schemas/`**: Chứa các Pydantic Models. Chúng được dùng để validate (kiểm tra tính hợp lệ) của dữ liệu đầu vào (Request) và định dạng dữ liệu đầu ra (Response).
- **`app/services/`**: Chứa "Business Logic" - những thuật toán và xử lý nghiệp vụ phức tạp. Việc tách logic ra khỏi thư mục `api` giúp dễ dàng viết Unit Test và tái sử dụng code.
- **`app/storage/`**: Chứa các đoạn code giao tiếp với hệ thống lưu trữ file (MinIO, S3...).
- **`app/ai/`**: Nơi sẽ chứa các module về Trí tuệ nhân tạo (AI) sau này như:
  - `detection/`: Code gọi model DINO-X để detect vật thể.
  - `crop/`: Code xử lý cắt ảnh từ bounding box.
  - `embedding/`: Code lấy vector embedding từ model AI.
  - `matching/`: Thuật toán so khớp vector.
- **`app/main.py`**: File gốc (entrypoint) để khởi chạy FastAPI Server, đăng ký các router và middleware.

**Các thư mục và file cấu hình khác:**
- **`alembic/` & `alembic.ini`**: Công cụ quản lý Database Migrations. Giúp theo dõi và tự động áp dụng các thay đổi trong thư mục `models/` lên database thực tế.
- **`docker-compose.yml`**: Dùng để dựng môi trường local nhanh chóng (hiện tại đang thiết lập MinIO Storage).
- **`Dockerfile`**: File định nghĩa các bước đóng gói (build image) backend này để đem đi deploy (triển khai) lên Server.
- **`pyproject.toml`**: Chứa cấu hình dự án và danh sách các thư viện (dependencies) cần cài đặt bằng công cụ `uv` (như fastapi, sqlalchemy, pgvector).
- **`.env.example`**: Chứa các ví dụ về tham số môi trường bí mật (Database URL, Access Key...). User cần đổi tên file này thành `.env` và điền giá trị thật để chạy project.
