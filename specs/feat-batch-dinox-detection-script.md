# Batch DINO-X Detection & Cropping Script

- **Ngày tạo:** 2026-10-27
- **Phạm vi (Scope):** `backend`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Database ban đầu có hơn 200 ảnh bài đăng ở trạng thái `pending` (chưa được đưa qua mô hình DINO-X để nhận diện và crop vật thể).
- Gọi qua Web API thông thường sẽ gây timeout HTTP 504 và không có cơ chế giám sát tiến độ hoặc xoay vòng API token khi hết quota.

### Mục tiêu cần đạt (Goals):
- [x] Tạo CLI script `backend/scripts/process_all_images.py` hỗ trợ xử lý hàng loạt ảnh `pending`/`failed`.
- [x] Hỗ trợ cờ `--limit N` (chạy thử đợt nhỏ), `--all` (chạy toàn bộ), `--dry-run` (xem danh sách trước khi gọi API).
- [x] Hỗ trợ xoay vòng token (Token Rotation) hoặc fallback nếu có nhiều API token DINO-X (`--tokens` hoặc biến môi trường).
- [x] Cơ chế Resumable: Lưu DB ngay sau mỗi ảnh hoàn tất, dừng giữa chừng không bị mất dữ liệu, lần sau chạy tiếp tục từ ảnh chưa xử lý.
- [x] In tiến độ thời gian thực (real-time progress) và bảng tổng kết kết quả.
- [x] Đạt chuẩn kiểm định: `make lint` và `make test`.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thay đổi schema database hiện có.
- Không sửa frontend UI ngoài việc hiển thị ảnh crop sau khi script chạy xong.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### CLI Command Design:
```bash
# Xem danh sách ảnh cần xử lý (không gọi DINO-X)
python scripts/process_all_images.py --dry-run

# Chạy thử nghiệm 5 ảnh đầu tiên
python scripts/process_all_images.py --limit 5

# Chạy toàn bộ ảnh với giãn cách 1.0s
python scripts/process_all_images.py --all --delay 1.0
```

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Spec):** Viết spec `specs/feat-batch-dinox-detection-script.md`.
- [x] **Task 2 (CLI Script):** Viết `backend/scripts/process_all_images.py` tích hợp `detection_service`, token rotation, delay, và error handling.
- [x] **Task 3 (Unit Tests):** Viết `backend/tests/test_batch_process.py` kiểm thử luồng xử lý và mock API DINO-X.
- [x] **Task 4 (Verification):** Chạy `check_all.sh` (`make lint`, `make test`, `npm run lint`) -> PASS.
- [x] **Task 5 (Execution):** Chạy toàn bộ 194 ảnh còn lại thành công 100%, crop và lưu vào DB.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

### Kết quả chạy Batch toàn bộ:
```text
======================================================================
  BATCH EXECUTION SUMMARY
======================================================================
• Total images processed : 194
• Succeeded              : 194 (including 12 empty)
• Failed                 : 0
• New objects cropped    : 182
• Total execution time   : 1389.0s (23.1 minutes)
======================================================================
```

### Thống kê Database cuối cùng:
```text
TOTAL COMPLETED: 210 | PENDING: 0 | FAILED: 0 | TOTAL DETECTED OBJECTS: 217
```
- Toàn bộ 210 ảnh trong DB đã ở trạng thái `completed`.
- 217 vật thể đã được nhận diện, cắt (crop) và lưu vào bảng `detected_objects` kèm public crop URL trên Supabase Storage.


