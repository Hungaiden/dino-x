---
name: dino-bugfix
description: "Quy trình điều tra và khắc phục lỗi có bằng chứng: Tái hiện lỗi -> Xác định nguyên nhân gốc rễ -> Viết test chứng minh -> Sửa lỗi -> Kiểm định."
---

# Bugfix Procedure

Cấm sửa bug bằng cách "thử nghiệm may rủi" (guess-and-check). Bắt buộc tuân theo chu trình 5 bước:

## 1. Inspect (Kiểm tra)
- Đọc kỹ log lỗi (FastAPI traceback, Uvicorn log, browser console log).
- Xác định môi trường xảy ra lỗi (Database, MinIO connection, AI matching logic, hoặc client request sai format).

## 2. Debug & Trace (Truy vết)
- Tìm chính xác file và dòng code phát sinh lỗi.
- Đặt breakpoint hoặc log có mục đích để kiểm tra dữ liệu đầu vào thực tế.

## 3. Reproduce (Tái hiện lỗi qua Test)
- Viết một test case trong `tests/` tái hiện đúng điều kiện gây lỗi.
- Chạy test để thấy lỗi xuất hiện (RED).

## 4. Fix (Khắc phục)
- Sửa lỗi tại đúng nơi bắt nguồn (Root Cause), không bọc `try/catch` qua loa để giấu lỗi.
- Đảm bảo tuân thủ nguyên tắc: Không tạo ra special case thừa thãi.

## 5. Verify (Kiểm định)
- Chạy lại test tái hiện để chứng minh test đã PASS.
- Chạy toàn bộ test suite (`make test` và `make lint`) để chứng minh không gây lỗi dây chuyền (regression).
