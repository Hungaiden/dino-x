---
name: dino-tdd
description: "Kỷ luật Test-Driven Development: Viết test thất bại (RED) trước khi viết code triển khai (GREEN), bảo đảm không suy diễn và chống hồi quy (regression)."
---

# Test-Driven Development (TDD) Discipline

Trong dự án Lost & Found, logic so khớp ảnh và vector similarity rất nhạy cảm với lỗi logic. Quy trình TDD giúp bảo đảm độ tin cậy tuyệt đối:

## Chu Trình RED → GREEN → REFACTOR

```text
[1. Viết Test Fails] ──(RED)──> [2. Viết Code tối thiểu] ──(GREEN)──> [3. Tối ưu & Dọn dẹp]
```

### Bước 1: RED (Viết test trước)
- Tạo hoặc cập nhật file test trong `backend/tests/` (hoặc frontend tương ứng).
- Định nghĩa rõ input, mock dependency nếu cần (MinIO, external AI API), và giá trị kỳ vọng (assert).
- Chạy test và **chứng minh rằng test đang fail (RED)** do logic chưa được cài đặt:
  ```bash
  pytest tests/test_feature.py
  ```

### Bước 2: GREEN (Viết code vừa đủ để pass)
- Viết lượng code tối thiểu trong Service / Router để test vượt qua.
- Chạy lại test và quan sát kết quả **PASS (GREEN)**.

### Bước 3: REFACTOR (Tối ưu hóa)
- Tái cấu trúc code cho sạch, tuân thủ `AGENTS.md` (tách hàm, type hint đầy đủ).
- Chạy lại toàn bộ test suite để đảm bảo không làm gãy các tính năng cũ:
  ```bash
  make test
  ```
