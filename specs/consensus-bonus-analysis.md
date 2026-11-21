# Phân Tích Riêng Đóng Góp Của Consensus Bonus & Đối Sánh Truy Vấn Tăng/Giảm Hạng So Với Greedy Bipartite Và Các Baseline Đơn Giản

- **Ngày tạo:** 2026-11-17
- **Phạm vi (Scope):** `fullstack`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
Từ nhận xét phản biện của giảng viên:
> *"Phân tích riêng đóng góp của Consensus Bonus. So sánh những truy vấn được cải thiện và bị giảm thứ hạng khi bổ sung Bonus so với Greedy Bipartite và các baseline đơn giản."*

### Mục tiêu cần đạt (Goals):
- [x] **An toàn dữ liệu 100% (Read-Only):** Không sửa đổi bất kỳ dữ liệu nào trong Database.
- [x] **Triển khai hàm phân tích chuyên sâu `run_consensus_bonus_study` trong `EvaluationService` (`backend/app/services/evaluation_service.py`):**
  1. **Tách bạch thành phần điểm đa ảnh:** Lưu trữ đầy đủ `independent_scores` ($[s_1, s_2, \dots, s_K]$), điểm nền $s_1$ (`best_pair_score`), và lượng điểm thưởng đồng thuận $\Delta_{\text{bonus}} = S_{\text{GB+Bonus}} - s_1$ cho mọi cặp bài đăng $(L, F)$.
  2. **Bảng thống kê Win / Tie / Loss (`comparisons_img_only`, `comparisons_full_model`):** Đối sánh trực tiếp `5. Greedy Bipartite + Bonus` với `4. Greedy Bipartite`, `1. Max Cosine` (khi $\Delta_{\text{bonus}} = 0$), `2. Mean Embedding`, và `3. Top-K Average` trên 37 truy vấn chiều $\text{L}\rightarrow\text{F}$, 37 truy vấn chiều $\text{F}\rightarrow\text{L}$ và 74 truy vấn 2 chiều (cả ở cấu hình `Image Only` và `Full Model`).
  3. **Danh sách truy vết từng truy vấn Tăng hạng (`Improved / Win`) và Giảm hạng (`Degraded / Loss`):** Trích xuất chi tiết điểm $s_1^{\text{GT}}, \Delta_{\text{bonus}}^{\text{GT}}$, các cặp độc lập $[s_1, s_2, \dots]$ của cặp đúng so với $s_1^{\text{neg}}, \Delta_{\text{bonus}}^{\text{neg}}$ của bài nhiễu đối thủ mạnh nhất.
  4. **Khảo sát độ nhạy tham số $(\tau, \alpha)$ của Consensus Bonus (`parameter_sensitivity`):** Đánh giá các cấu hình ngưỡng đồng thuận $\tau \in \{0.60, 0.65, 0.70, 0.75, 0.80\}$ và hệ số thưởng $\alpha \in \{0.00, 0.10, 0.15, 0.25\}$.
- [x] **Hiển thị trực quan trên giao diện `DetectionGallery.jsx`:** Bổ sung bảng phân tích Win / Tie / Loss và danh sách các truy vấn được cải thiện / bị giảm thứ hạng khi bổ sung Consensus Bonus.
- [x] **Xuất báo cáo độc lập `docs/BAO_CAO_PHAN_TICH_CONSENSUS_BONUS.md`:** Trình bày đầy đủ cơ sở toán học, bảng đối sánh Win/Tie/Loss, phân tích từng truy vấn được cải thiện và bị giảm thứ hạng kèm giải thích nguyên nhân gốc rễ.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### API Contract (`GET /api/matching/evaluate`):
Bổ sung trường `consensus_bonus_study` vào JSON trả về của `EvaluationService.evaluate_ground_truths`:
- `summary_stats`: Thống kê số lượng cặp bài đăng đa ảnh, số cặp nhận được $\Delta_{\text{bonus}} > 0$, trung bình $\Delta_{\text{bonus}}$ trên cặp đúng vs cặp nhiễu.
- `comparisons_img_only`: Bảng Win / Tie / Loss của `greedy_bipartite_bonus` so với 4 thuật toán còn lại ở Nhóm A (`Image Only`).
- `comparisons_full_model`: Bảng Win / Tie / Loss của `greedy_bipartite_bonus` so với 4 thuật toán còn lại ở Nhóm B (`Full Model`).
- `query_comparisons`: Danh sách các truy vấn có sự thay đổi thứ hạng (`Improved` hoặc `Degraded`) kèm giải phẫu điểm $s_1$, $[s_1, s_2, \dots]$, $\Delta_{\text{bonus}}$ của cặp đúng và bài nhiễu đối thủ.
- `parameter_sensitivity`: Bảng khảo sát ngưỡng $\tau$ và trọng số $\alpha$.

### Database Changes:
- **Không thay đổi Database** (100% Read-Only).

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (TDD Tests):** Viết unit test trong `backend/tests/test_matching_scorer.py` kiểm tra hàm `run_consensus_bonus_study` (thống kê Win/Tie/Loss, trích xuất truy vấn Improved/Degraded, khảo sát tham số $\tau, \alpha$).
- [x] **Task 2 (Backend Evaluation Service):** Triển khai `run_consensus_bonus_study` và cập nhật `evaluate_ground_truths` trong `backend/app/services/evaluation_service.py`.
- [x] **Task 3 (Frontend UI):** Cập nhật `frontend/src/components/DetectionGallery.jsx` hiển thị bảng phân tích Consensus Bonus.
- [x] **Task 4 (Standalone Markdown Report):** Chạy trích xuất số liệu thực tế từ Database và viết báo cáo hoàn chỉnh `docs/BAO_CAO_PHAN_TICH_CONSENSUS_BONUS.md`.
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
collected 25 items

tests/test_batch_process.py ......                                       [ 24%]
tests/test_dino_client_providers.py ....                                 [ 40%]
tests/test_matching_scorer.py ............                               [ 88%]
tests/test_post_upload_pipeline.py ..                                    [ 96%]
tests/test_smoke.py .                                                    [100%]

======================== 25 passed, 1 warning in 11.17s ========================

> frontend@0.0.0 lint
> oxlint
Found 3 warnings and 0 errors.
```
