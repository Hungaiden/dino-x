# Thực Nghiệm Kiểm Tra Độ Phụ Thuộc Location (Shuffle, Missing, Noise) & Các Ca Đồ Vật Khác Nhau Cùng Địa Điểm - Thời Gian

- **Ngày tạo:** 2026-11-17
- **Phạm vi (Scope):** `fullstack`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
Từ nhận xét phản biện của giảng viên:
> *"1.- Kiểm tra độ phụ thuộc vào Location bằng ba thử nghiệm: Location Shuffle, Location Missing và Location Noise. Bổ sung các trường hợp hai đồ vật khác nhau nhưng cùng địa điểm và thời gian gần nhau."*

### Mục tiêu cần đạt (Goals):
- [x] **An toàn dữ liệu 100% (Read-Only / Non-Destructive):** Tuyệt đối không ghi đè hay sửa đổi dữ liệu trong Database (`posts`, `ground_truths`, `detected_objects`, `object_embeddings`). Toàn bộ phép biến đổi địa điểm và thời gian chỉ thực hiện trên các biến chuỗi/thời gian cục bộ trong RAM khi chấm điểm thực nghiệm.
- [x] **Triển khai hàm mô phỏng biến đổi & đánh giá Nhóm C trong `EvaluationService` (`backend/app/services/evaluation_service.py`):**
  1. `baseline`: Dữ liệu gốc (Giữ nguyên địa điểm và thời gian thực tế).
  2. `missing_50`: **Location Missing (50%)** — Khuyết ngẫu nhiên cố định (`seed=42`) 50% địa điểm bài đăng (`location_name = None`).
  3. `missing_100`: **Location Missing (100%)** — Khuyết toàn bộ 100% địa điểm bài đăng (`location_name = None`).
  4. `noise_partial`: **Location Noise (Nhiễu mô tả / Lệch cấp độ)** — Giữ lại tối đa 1 từ khóa chung và thêm từ khóa nhiễu vùng lân cận khiến điểm Sørensen–Dice $S_{\text{loc}}$ giảm còn $0.25 \sim 0.50$.
  5. `noise_corrupted_50`: **Location Noise (50% nhớ sai vị trí + 50% nhiễu từ khóa)** — 50% cặp bị nhớ nhầm sang địa điểm khác ($S_{\text{loc}} = 0.00$), 50% bị nhiễu từ khóa một phần.
  6. `shuffle_100`: **Location Shuffle (Tráo đổi hoàn toàn 100%)** — Hoán vị không điểm bất động (*derangement*, `seed=42`) cột địa điểm giữa các bài đăng để địa điểm trở thành tín hiệu gây nhiễu hoàn toàn.
  7. `co_located_hotspot`: **Co-located & Co-temporal Hotspot (Nhiều đồ vật khác nhau cùng địa điểm & thời gian gần nhau)** — Gom các cặp đồ vật khác nhau về cùng cụm địa điểm và thời gian sát nhau ($\pm 15$ phút, $S_{\text{loc}} = 1.00, S_{\text{time}} \approx 1.00$) để kiểm chứng khả năng phân biệt của `Image + Category + Semantic Gate` so với `Image + Location + Time`.
- [x] **Trích xuất danh sách `co_located_hard_cases` thực tế từ Database:** Tự động lọc các cặp (Bài truy vấn gốc vs Bài nhiễu khác loại đồ vật) có cùng địa điểm ($S_{\text{loc}} \ge 0.50$) và thời gian gần nhau ($S_{\text{time}} \ge 0.85$) nhưng khác nhóm vật thể chuẩn ($G_L \neq G_F$), xuất bảng so sánh điểm số trước và sau khi có `Category + Semantic Gate`.
- [x] **Hiển thị trực quan trên giao diện `DetectionGallery.jsx`:** Bổ sung **Bảng 3A (Nhóm C)** và **Bảng 3B (Các trường hợp 2 đồ vật khác nhau cùng địa điểm & thời gian gần nhau)** ngay trong báo cáo thực nghiệm.
- [x] **Cập nhật báo cáo `docs/BAO_CAO_THUC_NGHIEM_MATCHING_NHOM_A_B.md`:** Bổ sung mục 5 phân tích kết quả 3 thử nghiệm Location và các trường hợp trùng địa điểm - thời gian.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### API Contract (`GET /api/matching/evaluate`):
Bổ sung 2 trường mới vào JSON trả về của `EvaluationService.evaluate_ground_truths`:
- `location_robustness_study`: Danh sách 7 kịch bản (`baseline`, `missing_50`, `missing_100`, `noise_partial`, `noise_corrupted_50`, `shuffle_100`, `co_located_hotspot`), mỗi kịch bản chứa chỉ số đánh giá 2 chiều (`lost_to_found`, `found_to_lost`, `bidirectional`) của `full_model`, `img_loc_time`, và `img_loc`.
- `co_located_hard_cases`: Danh sách các ca điển hình có 2 đồ vật khác nhau (`canonical_lost_group != canonical_found_group`) nhưng cùng địa điểm (`location_score >= 0.5`) và thời gian gần nhau (`time_score >= 0.85`), kèm điểm số so sánh giữa `img_loc_time` và `full_model`.

### Database Changes:
- **Không có thay đổi Database** (100% Read-Only).

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (TDD Tests):** Viết unit test trong `backend/tests/test_matching_scorer.py` kiểm tra hàm tạo biến đổi địa điểm (`Missing`, `Noise`, `Shuffle`, `Co-located Hotspot`) và kiểm tra tính bất biến của dữ liệu gốc.
- [x] **Task 2 (Backend Evaluation Service):** Triển khai `build_location_perturbation_contexts` và `run_location_robustness_study` trong `backend/app/services/evaluation_service.py`.
- [x] **Task 3 (Frontend UI):** Cập nhật `frontend/src/components/DetectionGallery.jsx` hiển thị Bảng 3A (3 Thử nghiệm Location + Co-located Hotspot) và Bảng 3B (Danh sách các cặp bài thực tế khác đồ vật nhưng cùng địa điểm & thời gian gần nhau).
- [x] **Task 4 (Documentation & Report):** Cập nhật báo cáo thực nghiệm `docs/BAO_CAO_THUC_NGHIEM_MATCHING_NHOM_A_B.md`.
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
collected 24 items

tests/test_batch_process.py ......                                       [ 25%]
tests/test_dino_client_providers.py ....                                 [ 41%]
tests/test_matching_scorer.py ...........                                [ 87%]
tests/test_post_upload_pipeline.py ..                                    [ 95%]
tests/test_smoke.py .                                                    [100%]

======================== 24 passed, 1 warning in 6.12s =========================

> frontend@0.0.0 lint
> oxlint
Found 3 warnings and 0 errors.
Finished in 114ms on 8 files with 104 rules using 16 threads.
```
