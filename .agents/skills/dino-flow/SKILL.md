---
name: dino-flow
description: "Vòng đời triển khai tính năng: Nhận yêu cầu -> Tạo spec -> Review spec -> Viết code theo TDD -> Kiểm định với test/lint -> Báo cáo hoàn thành."
---

# Feature Delivery Flow

Quy trình chuẩn cho mọi yêu cầu phát triển tính năng trong dự án Lost & Found:

## Giai đoạn 1: Đặc tả (Specify)
1. Xác định phạm vi ảnh hưởng (Backend, Frontend, hay cả hai).
2. Tạo file spec mới từ `specs/TEMPLATE.md` vào `specs/<feature-name>.md`.
3. Xác định rõ:
   - Request/Response schema (Pydantic).
   - Logic service & storage (MinIO / PostgreSQL pgvector).
   - Giao diện UI cần tương tác.
4. **Dừng lại xin xác nhận của người dùng** trước khi tiến hành viết code.

## Giai đoạn 2: Thực thi (Implement)
1. Đi theo thứ tự checklist trong file `specs/<feature-name>.md`.
2. Tuân thủ ranh giới trong `AGENTS.md`:
   - Router chỉ nhận request và validate.
   - Service xử lý logic và gọi database/MinIO.
   - Frontend gọi API qua client tập trung.
3. Kích hoạt skill `dino-tdd` hoặc `dino-bugfix` tương ứng khi code logic phức tạp.

## Giai đoạn 3: Kiểm định (Verify)
1. Chạy các lệnh verification gates bắt buộc:
   - Backend: `make lint` và `make test`.
   - Frontend: `npm run lint`.
2. Dán kết quả output vào mục `Verification Evidence` trong file spec.
3. Nếu có lỗi, sửa ngay tại chỗ trước khi thông báo hoàn tất.

## Giai đoạn 4: Bàn giao (Deliver)
1. Cập nhật trạng thái spec sang `verified`.
2. Tóm tắt các file đã thay đổi, các endpoint mới và hướng dẫn người dùng cách chạy thử tính năng.
