# Quy Chuẩn Xây Dựng Ground Truth, Tách Validation/Test Cô Lập & Đánh Giá Không Rò Rỉ Tham Số

- **Ngày tạo:** 2026-11-22
- **Phạm vi (Scope):** `fullstack`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Làm rõ trong báo cáo và đồng bộ hóa 100% trong source code theo yêu cầu rà soát của giảng viên hướng dẫn:
  1. Quy trình xây dựng bộ dữ liệu và 68 cặp đối chứng chuẩn (*Ground Truth Construction Protocol*).
  2. Quy tắc tách tập `Validation / Test` (`Val-34` / `Test-34`) theo đơn vị cặp chuẩn phân tầng 50/50 và cô lập hoàn toàn cả bể ứng viên tìm kiếm (`Val-Pool = 123 bài` vs `Test-Pool = 122 bài`, giao nhau = `0` bài).
  3. Bảo đảm Tập Test không được sử dụng khi thiết kế thuật toán (`4. Greedy Bipartite`) và lựa chọn siêu tham số ($\gamma = 0.35$, trọng số $0.55, 0.25, 0.12, 0.08$).

### Mục tiêu cần đạt (Goals):
- [x] Viết báo cáo khoa học, ngắn gọn, dễ hiểu, giải thích tường minh 3 nội dung trên tại `docs/BAO_CAO_BO_SUNG_HARD_NEGATIVES_VA_KIEM_DINH_DOC_LAP.md` và `.docx`.
- [x] Đồng bộ thuật toán ghép đa ảnh mặc định là `greedy_bipartite` (`4. Greedy Bipartite` — thuật toán đạt đỉnh trên Tập Validation `Val-34`) trong `scorer.py`, `matching_service.py`, `evaluation_service.py`, `routes/matching.py` và `frontend`.
- [x] Loại bỏ hoàn toàn biểu thức ưu tiên ID đáp án đúng khi đồng điểm (*Fair Tie-Breaking*) trong `evaluation_service.py`.
- [x] Tích hợp hàm tách phân tầng xác định `partition_validation_test_sets` và tham số `split` (`all` | `val_disjoint` | `test_disjoint` | `val_open` | `test_open`) vào `evaluation_service.py`, API `GET /api/matching/evaluate` và giao diện `DetectionGallery.jsx`.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### API Contract:
- **Endpoint:** `GET /api/matching/evaluate`
- **Query Params:**
  - `algorithm`: `greedy_bipartite` (default) | `max_cosine` | `mean_embedding` | `topk_average` | `greedy_bipartite_bonus`
  - `combo`: `full_model` (default) | `img_only` | `img_cat` | `img_loc` | `img_time` | `img_cat_loc` | `img_cat_time` | `img_loc_time`
  - `split`: `all` (default) | `val_disjoint` | `test_disjoint` | `val_open` | `test_open`

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (Report):** Biên soạn báo cáo `.md` và `.docx` chuẩn hóa OMML giải thích rõ cách xây dựng Ground Truth, cách tách Validation/Test và kiểm toán không rò rỉ Tập Test.
- [x] **Task 2 (Tests - TDD):** Bổ sung unit tests kiểm tra hàm tách phân tầng `Val / Test` cô lập 100% (`0` bài giao nhau), fair tie-breaking và thuật toán mặc định `greedy_bipartite`.
- [x] **Task 3 (Backend Service & Router):** Cập nhật `scorer.py`, `evaluation_service.py`, `matching_service.py` và `routes/matching.py`.
- [x] **Task 4 (Frontend UI):** Cập nhật `api.js` và `DetectionGallery.jsx` để chọn và hiển thị trực tiếp các chế độ tách `Validation / Hold-out Test`.
- [x] **Task 5 (Verification):** Chạy `ruff check`, `pytest`, `npm run lint` và kiểm chứng API thực tế trên 245 bài đăng.
