# Hướng Dẫn Spec-Driven Development (SDD)

Thư mục `specs/` lưu trữ đặc tả kỹ thuật trước khi thực thi cho mọi tính năng mới, tái cấu trúc hoặc sửa bug phức tạp.

## Quy Trình Làm Việc

1. **Khởi tạo Spec:**
   - Copy file [TEMPLATE.md](TEMPLATE.md) thành file mới: `specs/<tên-thay-đổi>.md` (ví dụ: `specs/lost-item-image-upload.md`).
2. **Soạn thảo Đặc tả (AI làm, Người duyệt):**
   - Điền đầy đủ: Mục tiêu, Ranh giới, API Contract, DB Schema và Danh sách Task.
   - **Tạm dừng để Người dùng review và xác nhận trước khi viết code.**
3. **Thực thi (Implementation):**
   - Check từng task khi hoàn thành (`- [x]`).
4. **Kiểm định (Verification):**
   - Chạy các lệnh kiểm thử và dán output thực tế vào mục `4. Bằng Chứng Kiểm Định`.
