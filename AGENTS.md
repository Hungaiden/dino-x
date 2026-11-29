# Agent Instructions — Lost & Found AI System (Dino-X)

Tài liệu này là "Hiến pháp" hướng dẫn mọi AI Agent (Antigravity, Claude Code, Cursor, Windsurf) khi làm việc trong repository này.

---

## 1. Nguyên Tắc Cốt Lõi (Golden Rules)

1. **Compound Engineering (Càng làm càng tinh gọn):** Codebase phải ngày càng đơn giản và dễ mở rộng khi thêm tính năng. Không thêm logic rẽ nhánh tạm bợ (`if/else` chắp vá).
2. **Spec First (Quy hoạch trước, code sau):** Mọi tính năng mới hoặc thay đổi kiến trúc/database đều phải có spec và task checklist rõ ràng trong thư mục `specs/` trước khi viết code.
3. **TDD & Bugfix có bằng chứng:** Khi sửa bug, bắt buộc phải viết test tái hiện lỗi (RED) trước khi fix (GREEN). Không bao giờ tuyên bố "đã xong" nếu chưa chạy lệnh kiểm thử thực tế.
4. **Không đoán mò:** Thiếu thông tin về schema, luồng AI hoặc logic matching phải đọc `docs/PROJECT_CONTEXT.md` hoặc hỏi lại người dùng, không tự tiện bịa spec.

---

## 2. Kiến Trúc & Ranh Giới (Architecture & Boundaries)

Dự án gồm 2 phần độc lập: **Backend (FastAPI)** và **Frontend (React + Vite)**.

### Backend (`backend/`)
- **Stack:** Python 3.11+, FastAPI, SQLAlchemy, Alembic, PostgreSQL + pgvector, MinIO (Object Storage).
- **Ranh giới (Boundaries):**
  - `app/api/`: Chỉ nhận HTTP request, validate input/output bằng Pydantic schemas, gọi Services. **Tuyệt đối không viết raw SQL hoặc logic xử lý ảnh nặng trong router.**
  - `app/services/`: Chứa toàn bộ business logic (object matching, detection, MinIO upload, embedding extraction).
  - `app/models/`: SQLAlchemy ORM models.
  - `app/schemas/`: Pydantic models (Request/Response DTOs).
  - **Database Migration:** Không sửa tay file migration SQL/Python của Alembic. Luôn dùng `alembic revision --autogenerate -m "..."`.

### Frontend (`frontend/`)
- **Stack:** React 19, Vite, TailwindCSS 4, Axios, Lucide React.
- **Ranh giới (Boundaries):**
  - Các lệnh gọi API phải đi qua tầng client tập trung (ví dụ: `src/api/client.js` hoặc tương đương). Không dùng `axios.get/post` trực tiếp rải rác trong UI components.
  - UI Components nhận dữ liệu qua props và phát sự kiện qua callbacks.

---

## 3. Cổng Kiểm Định Bắt Buộc (Verification Gates)

Trước khi thông báo hoàn thành một task, Agent **BẮT BUỘC** phải chạy và kiểm tra kết quả các lệnh sau:

### Backend Check:
```bash
cd backend
make lint    # Chạy ruff check & ruff format
make test    # Chạy pytest tests/
```

### Frontend Check:
```bash
cd frontend
npm run lint # Chạy oxlint
```

---

## 4. Quy Ước Git (Git Conventions)

- **Commit Format:** `feat(scope): ...`, `fix(scope): ...`, `refactor(scope): ...`, `test(scope): ...`, `docs(scope): ...`
- **Ví dụ:**
  - `feat(backend): add image upload endpoint with MinIO integration`
  - `fix(matching): resolve cosine similarity threshold calculation`
  - `feat(frontend): create post creation wizard component`

---

## 5. Danh Sách Skills Khả Dụng (.agents/skills/)

| Skill | Trách nhiệm |
| :--- | :--- |
| `dino-flow` | Quy trình vòng đời tính năng: Spec -> Code -> Verify -> Deliver |
| `dino-tdd` | Kỷ luật viết test trước khi viết code |
| `dino-bugfix` | Quy trình tìm nguyên nhân gốc rễ và sửa lỗi |
| `dino-fastapi-dev` | Chuẩn mực code FastAPI, Pydantic, SQLAlchemy & MinIO |
| `ui-ux-pro-max` | Design intelligence cho UI/UX: lên Design System, bảng màu, font, UX guidelines & anti-patterns |
| `design-system` | Kiến trúc design tokens (primitive → semantic → component) và đặc tả component |
| `ui-styling` | Triển khai giao diện responsive, accessible với Tailwind CSS & component patterns |
| `design` | Bộ công cụ thiết kế tổng hợp (brand, icon, mockup, social assets) |
| `brand` | Định hướng nhận diện thương hiệu, tone of voice và style guide |
| `banner-design` | Thiết kế banner cho hero web, social và marketing |
| `slides` | Tạo slide thuyết trình HTML có biểu đồ và layout chuẩn |
