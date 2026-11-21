# [Tên Tính Năng / Thay Đổi]

- **Ngày tạo:** YYYY-MM-DD
- **Phạm vi (Scope):** `backend` | `frontend` | `fullstack`
- **Trạng thái:** `draft` | `approved` | `implementing` | `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Mô tả ngắn gọn vấn đề thực tế hoặc tính năng cần bổ sung.

### Mục tiêu cần đạt (Goals):
- [ ] Mục tiêu 1
- [ ] Mục tiêu 2

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Tránh làm lan man scope.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### API Contract (nếu có):
- **Endpoint:** `POST /api/v1/...`
- **Request Body (JSON / Form-data):**
  ```json
  {
    "example_field": "value"
  }
  ```
- **Response (200 OK):**
  ```json
  {
    "status": "success",
    "data": {}
  }
  ```

### Database Changes (nếu có):
- Bảng mới hoặc cột mới trong PostgreSQL / pgvector:
  - Cột `example_column`: kiểu dữ liệu, ràng buộc (constraints).

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

Thực hiện theo thứ tự phụ thuộc:

- [ ] **Task 1 (Database/Model):** Tạo model/migration.
- [ ] **Task 2 (Service Logic):** Viết logic xử lý nghiệp vụ tại `app/services/`.
- [ ] **Task 3 (API Endpoint):** Viết router tại `app/api/` kèm Pydantic schema validation.
- [ ] **Task 4 (Tests):** Viết test `pytest` cho router/service.
- [ ] **Task 5 (Frontend):** Gọi API và hiển thị lên giao diện UI.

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
(Dán kết quả PASS từ terminal vào đây)
```
