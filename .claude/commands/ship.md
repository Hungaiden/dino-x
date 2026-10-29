---
description: "Chạy cổng kiểm định toàn diện trước khi bàn giao tính năng"
argument-hint: [feature-name]
---

# Lệnh /ship

Chạy quy trình kiểm tra cổng chốt trước khi hoàn thành:

1. **Chạy Reviewer:**
   - Kích hoạt role `reviewer` đánh giá code diff theo 5 trục.
2. **Chạy Verification Suite:**
   - Backend: `cd backend && make lint && make test`
   - Frontend: `cd frontend && npm run lint`
3. **Tổng hợp:**
   - Nếu có lỗi -> Thông báo `SHIP: BLOCKED` kèm chi tiết lỗi cần fix.
   - Nếu tất cả vượt qua -> Thông báo `SHIP: APPROVED` kèm kết quả test.
