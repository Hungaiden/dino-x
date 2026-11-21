# Tab Studio Nhập Dữ Liệu Thực Nghiệm Mức 1 (Ground Truth Pairs & Hard-Negative Distractors)

- **Ngày tạo:** 2026-11-17
- **Phạm vi (Scope):** `fullstack`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
1. Hiện tại bộ dữ liệu thực nghiệm có 121 bài (37 cặp Ground Truth + 47 bài nhiễu), trong đó nhiều nhóm vật thể chuẩn (`Chìa khóa`, `Điện thoại`, `Tai nghe`, `Sạc/Cáp`, `USB`, `CCCD/Thẻ SV`) chỉ có 1–3 bài `Found` cùng loại, khiến các chỉ số `Hit@3`, `Hit@5` và `Hit@1` tại cấu hình `Full Model` bị bão hòa cao.
2. Người dùng cần một **Tab chuyên dụng ("3. Studio Nhập Data Mức 1")** đã sinh sẵn toàn bộ các trường thông tin văn bản (`post_type`, `category`, `title`, `description`, `location_name`, `event_time` và gợi ý ảnh `photo_hint`) cho **35 cặp Ground Truth mới (70 bài)** và **70 bài nhiễu đơn lẻ (`Distractors`)** theo đúng 4 lớp bẫy kiểm thử.
3. Khi mở giao diện, chưa có dữ liệu nào bị ghi tự động vào Database. Chỉ khi người dùng chọn ảnh (1 hoặc nhiều ảnh) vào thẻ bài và ấn nút **Upload / OK**, hệ thống mới chạy 100% luồng thật (`POST /api/posts` $\rightarrow$ MinIO $\rightarrow$ DINO-X Detection & Crop $\rightarrow$ CLIP 512D Embedding) và nối cặp vào bảng `ground_truths` (đối với các cặp GT).
4. Mỗi bài sau khi Upload có nút **`🗑️ Xóa bài vừa nhập & Chọn lại ảnh`** để xóa ngay bài đó khỏi DB nếu lỡ chọn nhầm ảnh.

### Mục tiêu cần đạt (Goals):
- [x] **Backend (`backend/app/`):**
  - Thêm endpoint `DELETE /api/posts/{post_id}` trong `app/api/routes/posts.py` và logic `post_service.delete_post(db, post_id)` để xóa bài đăng theo ID (tự động cascade xóa `post_images`, `detected_objects`, `object_embeddings`, `ground_truths`, `match_results`).
  - Thêm endpoint `POST /api/matching/ground-truths` trong `app/api/routes/matching.py` để liên kết cặp `(lost_post_id, found_post_id, notes)` vào bảng `ground_truths` (idempotent: nếu cặp đã tồn tại thì trả về bản ghi hiện có).
- [x] **Bộ dữ liệu kịch bản sinh sẵn (`frontend/src/data/level1DatasetPresets.js`):**
  - **Phần A — 35 Cặp Ground Truth Mới (70 bài: 35 `LOST` + 35 `FOUND`):** Bổ sung vào các nhóm đang mỏng (`Chìa khóa`: +7 cặp, `Điện thoại`: +7 cặp, `Tai nghe`: +5 cặp, `Sạc laptop/Sạc ĐT/Dự phòng`: +6 cặp, `USB/Ổ cứng`: +4 cặp, `Thẻ SV/CCCD`: +4 cặp, `Ví/Bóp & Túi`: +2 cặp), kèm hướng dẫn tải 2–3 ảnh đa góc chụp để đánh giá chính xác `Consensus Bonus`.
  - **Phần B — 70 Bài Nhiễu Đơn Lẻ (`Distractors`: 35 `LOST` + 35 `FOUND`):** Bao phủ đủ 4 lớp bẫy (Khác loại đồng vị trí; Cùng loại khác địa điểm; Cùng loại lệch thời gian/vi phạm nhân quả; Cùng loại + cùng điểm nóng địa điểm + cùng tuần).
- [x] **Giao diện Frontend (`frontend/src/components/DatasetStudioTab.jsx` & `frontend/src/App.jsx`):**
  - Thêm Tab thứ 3 trên thanh điều hướng: **`3. Studio Nhập Data (Mức 1)`**.
  - Thiết kế phân biệt cực rõ giữa bài **`LOST` (Tone Đỏ Rose `🔴 BÁO MẤT`)** và **`FOUND` (Tone Xanh Lá Emerald `🟢 NHẶT ĐƯỢC`)**.
  - Có 2 chế độ xem:
    1. **Chế độ Cặp Ground Truth (Split-View 2 cột Trái `LOST` – Phải `FOUND`):** Cho phép kéo thả ảnh vào từng bên, ấn Upload từng bên hoặc **"Upload Cả Cặp & Ghi Nhận Ground Truth"** (tự động lưu cả 2 bài và nối vào bảng `ground_truths`).
    2. **Chế độ Bài Nhiễu (`Distractors`):** Hiển thị lưới thẻ phân màu Đỏ (`LOST`) / Xanh lá (`FOUND`), ấn Upload lưu vào bảng `posts`.
  - Cho phép chỉnh sửa nhanh (inline edit) các trường `title`, `category_id`, `description`, `location_name`, `event_time` ngay trên thẻ trước khi ấn Upload.
  - Sau khi Upload xong: hiển thị ngay ảnh đã crop từ DINO-X, nhãn vật thể, điểm tự tin, trạng thái `✓ Đã lưu Vector CLIP 512D`, trạng thái `✓ Đã nối Ground Truth` và nút **`🗑️ Xóa bài này & Nhập lại`** (lưu tiến độ vào `localStorage`).

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### API Contract:
1. **`DELETE /api/posts/{post_id}`**
   - **Response (`200 OK`):**
     ```json
     {
       "deleted": true,
       "post_id": "uuid"
     }
     ```
2. **`POST /api/matching/ground-truths`**
   - **Request Body (`GroundTruthCreateRequest`):**
     ```json
     {
       "lost_post_id": "uuid",
       "found_post_id": "uuid",
       "notes": "GT Pair #01 - Chìa khóa"
     }
     ```
   - **Response (`200 OK` - `GroundTruthResponse`):**
     ```json
     {
       "id": "uuid",
       "lost_post_id": "uuid",
       "found_post_id": "uuid",
       "notes": "GT Pair #01 - Chìa khóa",
       "created_at": "2026-11-17T22:50:00Z"
     }
     ```

### Database Changes:
- Không thay đổi cấu trúc bảng Database (bảng `posts` và `ground_truths` đã có sẵn đầy đủ cột và ràng buộc `ON DELETE CASCADE`).

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (TDD Backend Tests):** Viết unit tests kiểm tra `DELETE /api/posts/{post_id}` và `POST /api/matching/ground-truths` trong `backend/tests/test_post_upload_pipeline.py`.
- [x] **Task 2 (Backend Implementation):**
  - Bổ sung `delete_post` trong `app/services/post_service.py` và route `DELETE /api/posts/{post_id}` trong `app/api/routes/posts.py`.
  - Bổ sung schema `GroundTruthCreateRequest`, `GroundTruthResponse` trong `app/schemas/matching.py`, hàm `create_ground_truth` trong `app/services/matching_service.py`, và route `POST /api/matching/ground-truths` trong `app/api/routes/matching.py`.
- [x] **Task 3 (Frontend API & Preset Data):**
  - Cập nhật `frontend/src/api.js` thêm `deletePost(postId)` và `createGroundTruth(payload)`.
  - Tạo `frontend/src/data/level1DatasetPresets.js` chứa 35 cặp Ground Truth mới (70 bài) + 70 bài nhiễu đơn lẻ được chuẩn hóa từ khóa theo `ITEM_RULES` và `resolve_canonical_group`.
- [x] **Task 4 (Frontend UI Component):**
  - Xây dựng `frontend/src/components/DatasetStudioTab.jsx` với giao diện phân màu `LOST` (Đỏ Rose) / `FOUND` (Xanh Emerald), bộ lọc nhóm/trạng thái, inline edit, upload chạy luồng AI thật, tự động nối Ground Truth và nút xóa làm lại từng bài.
  - Tích hợp Tab thứ 3 vào `frontend/src/App.jsx`.
- [x] **Task 5 (Verification Gates):** Chạy `make lint`, `make test` ở `backend/` và `npm run lint` ở `frontend/`.

---

## 4. Bằng Chứng Kiểm Định (Verification Evidence)

```text
Running linter...
.venv/bin/ruff check app/
All checks passed!
.venv/bin/ruff format app/
57 files left unchanged
Running tests...
.venv/bin/pytest tests/
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.1.1, pluggy-1.6.0
rootdir: /home/hung/Projects/do-/backend
configfile: pyproject.toml
plugins: anyio-4.15.0
collected 27 items

tests/test_batch_process.py ......                                       [ 22%]
tests/test_dino_client_providers.py ....                                 [ 37%]
tests/test_matching_scorer.py ............                               [ 81%]
tests/test_post_upload_pipeline.py ....                                  [ 96%]
tests/test_smoke.py .                                                    [100%]

======================== 27 passed, 1 warning in 6.34s =========================

> frontend@0.0.0 lint
> oxlint
Found 3 warnings and 0 errors.
Finished in 97ms on 10 files with 104 rules using 16 threads.
```
