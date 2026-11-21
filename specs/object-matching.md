# Đặc Tả Thuật Toán So Khớp Bài Đăng & Giao Diện Top-K Matching (v2)

- **Ngày cập nhật:** 2026-11-02
- **Phạm vi (Scope):** `fullstack`
- **Trạng thái:** `verified`

---

## 1. Tổng Quan Kiến Trúc So Khớp Hai Bài Đăng ($A \leftrightarrow B$)

Một bài đăng **Bị mất (`Lost` - Bài $A$)** có $N$ vật thể phát hiện từ ảnh $\{a_1, a_2, \dots, a_N\}$ và một bài đăng **Nhặt được (`Found` - Bài $B$)** có $M$ vật thể phát hiện từ ảnh $\{b_1, b_2, \dots, b_M\}$.

Mục tiêu của thuật toán là tính ra **ĐÚNG 1 điểm tương đồng tổng hợp duy nhất `total_score(A, B)` $\in [0, 1]$** cho mỗi cặp bài đăng `(lost_post_id, found_post_id)` dựa trên **4 chỉ số thành phần**:

| STT | Chỉ số thành phần ($s_i$) | Trọng số chuẩn ($w_i$) | Cấp độ dữ liệu | Vai trò |
| :-: | :--- | :-: | :--- | :--- |
| 1 | **`image_score`** | **`0.60`** (60%) | Ma trận ảnh $N \times M$ | Độ tương đồng thị giác CLIP 512 chiều + thưởng đồng thuận đa góc chụp |
| 2 | **`category_score`** | **`0.25`** (25%) | Nhóm đồ vật (`ITEM_RULES`) + Danh mục | Đảm bảo đúng loại đồ vật, chặn ghép chéo khác loại (VD: Tai nghe $\ne$ USB/Ổ cứng) |
| 3 | **`location_score`** | **`0.08`** (8%) | Cấp bài đăng (`location_name`) | Ưu tiên cùng khu vực, tòa nhà, phòng học (Sorensen–Dice) |
| 4 | **`time_score`** | **`0.07`** (7%) | Cấp bài đăng (`event_time`) | Ưu tiên gần ngày và hợp lý nhân quả *Mất trước – Nhặt sau* (Exponential Decay) |

---

## 2. Công Thức Chi Tiết Từng Tiêu Chí

### Tiêu chí 1: Độ tương đồng hình ảnh cấp Bài đăng (`image_score` — Trọng số `0.60`)

Xử lý bài toán một bài đăng có từ $1$ đến nhiều ảnh ($N \times M$) theo quy trình **3 bước**:

1. **Bước 1 — Tính ma trận Cosine $S_{ij}$ ($N \times M$) giữa từng cặp ảnh lẻ:**
   Với mỗi ảnh hợp lệ $a_i \in A$ (vector chuẩn hóa L2 $\mathbf{u}_i \in \mathbb{R}^{512}$) và $b_j \in B$ ($\mathbf{v}_j \in \mathbb{R}^{512}$):
   $$S_{ij} = \max\bigl(0.0,\; \min(1.0,\; 1.0 - \text{cosine\_distance}(\mathbf{u}_i, \mathbf{v}_j))\bigr)$$

2. **Bước 2 — Rút trích $K = \min(N, M)$ cặp ảnh độc lập (Chọn Max & Gạch Hàng/Cột):**
   Để mỗi tấm ảnh chỉ được tính tối đa 1 lần (không trùng hàng, không trùng cột):
   - **Vòng 1:** Chọn ô lớn nhất toàn bảng $(i_1^*, j_1^*) = \arg\max_{i,j} S_{ij} \implies s_1 = S_{i_1^* j_1^*}$. Đây là **cặp ảnh đại diện**. Gạch bỏ Hàng $i_1^*$ và Cột $j_1^*$.
   - **Vòng $k$ ($k = 2, \dots, K$):** Trên các hàng và cột còn lại chưa bị gạch, chọn ô lớn nhất tiếp theo làm $s_k$, rồi gạch bỏ hàng và cột của ô đó.
   - Thu được dãy giảm dần gồm $K$ cặp góc chụp hoàn toàn độc lập: $s_1 \ge s_2 \ge \dots \ge s_K$.

3. **Bước 3 — Công thức tổng quát tính `image_score(A, B)`:**
   Lấy $s_1$ làm điểm nền và cộng thưởng đồng thuận nếu các góc chụp độc lập tiếp theo ($s_2, \dots, s_K$) cũng vượt ngưỡng khớp $\tau = 0.70$:
   $$\text{image\_score}(A, B) = \min\left(1.0,\; s_1 + \sum_{k=2}^{K} \frac{0.15}{2^{k-2}} \cdot \max(0,\; s_k - 0.70)\right)$$
   - *Nếu 1 trong 2 bài chỉ có 1 ảnh ($K = 1$):* $\text{image\_score}(A, B) = s_1$.
   - *Nếu khớp từ 2–3 góc chụp trở lên ($s_2, s_3 > 0.70$):* Được cộng thưởng theo hệ số giảm dần một nửa (`0.15` cho góc thứ 2, `0.075` cho góc thứ 3, ...).

---

### Tiêu chí 2: Độ tương đồng Danh mục & Nhóm đồ vật (`category_score` — Trọng số `0.25`)

Kết hợp `category_id` (danh mục lớn người dùng chọn) và **Nhóm đồ vật chuẩn hóa (`canonical_group`)** từ 24 nhóm `ITEM_RULES` trong `app/ai/detection/prompt_builder.py`:

1. **Bước 1 — Chuẩn hóa về Nhóm đồ vật (`canonical_group`):**
   - Ánh xạ nhãn DINO-X (`label`) và từ khóa tiêu đề (`title`) về 1 trong 24 nhóm chuẩn của `ITEM_RULES`:
     - `{"headphones", "earphones", "earbuds", "airpods"}` $\rightarrow$ **`"tai nghe"`**
     - `{"charger", "charging cable", "power bank", "adapter"}` $\rightarrow$ **`"sạc/cáp"`**
     - `{"usb flash drive", "hard drive", "memory card"}` $\rightarrow$ **`"usb/ổ cứng"`**
     - `{"computer mouse", "mouse"}` $\rightarrow$ **`"chuột"`**
     - `{"wallet", "purse"}` $\rightarrow$ **`"ví/bóp"`**
   - Nếu nhãn chỉ là từ chung chung (`"item"`, `"object"`, `"lost item"`, `"electronic accessory"`, `"stationery"`) và tiêu đề không nêu tên đồ vật cụ thể $\rightarrow$ **`group = None`** (chưa rõ nhóm con).

2. **Bước 2 — Bảng chấm điểm `category_score(A, B)` (4 trường hợp):**

   | Trường hợp | Điều kiện giữa Bài Lost ($A$) và Bài Found ($B$) | Điểm `category_score` | Hành vi lọc |
   | :--- | :--- | :-: | :--- |
   | **TH 1: Trùng nhóm đồ vật + Cùng danh mục** | `group_A == group_B != None` **và** `category_A == category_B` | **`1.0` (100%)** | Khớp tuyệt đối về loại đồ vật |
   | **TH 2: Trùng nhóm đồ vật + Khác danh mục** | `group_A == group_B != None` **nhưng** `category_A != category_B` | **`0.8` (80%)** | Người đăng chọn nhầm danh mục nhưng AI nhận ra cùng loại đồ vật |
   | **TH 3: Chưa rõ nhóm con + Cùng danh mục** | (`group_A is None` hoặc `group_B is None`) **và** `category_A == category_B` | **`0.5` (50%)** | Nhường quyền quyết định cho `image_score` khi 1 bên viết tiêu đề chung chung |
   | **TH 4: Khác nhóm đồ vật cụ thể (Hoặc khác cả hai)** | `group_A != group_B` (khi cả 2 đều `!= None`) **hoặc** khác cả danh mục lẫn nhóm | **`0.0` (0%)** | **Chốt chặn ngữ nghĩa (Semantic Gate):** Chặn ghép chéo khác loại đồ vật (VD: Tai nghe $\ne$ USB/Ổ cứng/Sạc) |

---

### Tiêu chí 3: Độ tương đồng Địa điểm (`location_score` — Trọng số `0.08`)

1. **Trường hợp thiếu dữ liệu:** Nếu 1 trong 2 bài không có `location_name` $\rightarrow$ trả về **`None`** (rút khỏi mẫu số trọng số để không phạt điểm oan).
2. **Trường hợp cả 2 bài có `location_name`:**
   - Chuẩn hóa chữ thường, tách từ và loại bỏ từ dừng chỉ vị trí chung (*"ở", "tại", "khu", "vực", "tòa", "nhà", "phòng", "tầng", "lầu", "dãy", "cổng", "gần", "trước", "sau", "cạnh", "bên", "trong", "ngoài", "sân", "đường"*).
   - Tính hệ số trùng lặp từ khóa **Sorensen–Dice** giữa tập từ khóa $L_A$ và $L_B$:
     $$\text{location\_score}(A, B) = \frac{2 \times |L_A \cap L_B|}{|L_A| + |L_B|}$$

---

### Tiêu chí 4: Độ hợp lý về Thời gian (`time_score` — Trọng số `0.07`)

1. **Trường hợp thiếu dữ liệu:** Nếu 1 trong 2 bài không có `event_time` $\rightarrow$ trả về **`None`**.
2. **Trường hợp cả 2 bài có `event_time`:**
   Gọi $\Delta_{\text{days}} = \frac{(t_{\text{found}} - t_{\text{lost}}).\text{total\_seconds}()}{86400}$ là số ngày chênh lệch từ lúc mất đến lúc nhặt được:
   - **Hợp lý nhân quả ($\Delta_{\text{days}} \ge -1.0$ ngày — nhặt được sau khi mất, cho phép sai số nhớ nhầm 1 ngày):**
     $$\text{time\_score}(A, B) = e^{-0.05 \times |\Delta_{\text{days}}|}$$
   - **Vô lý nhân quả ($\Delta_{\text{days}} < -1.0$ ngày — nhặt được trước khi mất nhiều ngày):**
     $$\text{time\_score}(A, B) = 0.1$$

---

## 3. Công Thức Tổng Hợp `total_score(A, B)` & Quy Tắc Lưu Trữ

### 3.1. Chốt chặn Ngữ nghĩa (Semantic Hard Filter)
- Nếu `category_score == 0.0` (do 2 bài đã rõ nhóm đồ vật nhưng `group_A != group_B`, hoặc khác cả danh mục lẫn nhóm) $\implies$ **Bỏ qua cặp bài đăng này**, không lưu vào bảng `match_results`.

### 3.2. Trọng số thích nghi (Adaptive Weighted Sum)
Với các chỉ số đang có mặt ($\text{Active} = \{i \mid s_i \ne \text{None}\}$):
$$\text{total\_score}(A, B) = \frac{\sum_{i \in \text{Active}} w_i \cdot s_i}{\sum_{i \in \text{Active}} w_i}$$

### 3.3. Quy tắc Lưu trữ & Hiển thị Khử trùng lặp (`1 Bài Đối Ứng = 1 Kết Quả`)
- Trong bảng `match_results`, khóa `upsert` là **cặp bài đăng `(lost_post_id, found_post_id)`** (không lưu trùng nhiều dòng cho cùng một cặp bài đăng).
- Hai trường `lost_object_id` và `found_object_id` lưu **cặp ảnh đạt điểm cao nhất ($s_1$)** ở Vòng 1 của ma trận $N \times M$.

---

## 4. Danh Sách Công Việc Cập Nhật (Tasks Checklist — v2)

Kế hoạch thực thi chi tiết từ Backend đến Frontend theo đúng thứ tự phụ thuộc:

### Task 1: Nâng cấp bộ tính điểm `backend/app/ai/matching/scorer.py` (Multi-Image & Canonical Groups)
- [x] **1.1. Ánh xạ Nhóm đồ vật chuẩn (`resolve_canonical_group`):**
  - Import `ITEM_RULES` và `extract_object_from_title` từ `app/ai/detection/prompt_builder.py`.
  - Xây dựng bảng tra cứu nhanh `DINO_LABEL_TO_GROUP`: tách các nhãn tiếng Anh trong `prompt` của `ITEM_RULES` (theo dấu `.`) ánh xạ về tên nhóm chuẩn tiếng Việt (ví dụ: `"headphones"`, `"earphones"`, `"earbuds"` $\rightarrow$ `"tai nghe"`; `"usb flash drive"`, `"hard drive"` $\rightarrow$ `"usb/ổ cứng"`).
  - Viết hàm `resolve_canonical_group(dino_label: str | None, post_title: str | None = None) -> str | None`:
    - Ưu tiên tra `dino_label` trong `DINO_LABEL_TO_GROUP` (bỏ qua các nhãn chung: `"item"`, `"object"`, `"lost item"`, `"electronic accessory"`, `"stationery"`).
    - Nếu `dino_label` chưa rõ, fallback gọi `extract_object_from_title(post_title)` để lấy nhóm chuẩn từ tiêu đề.
- [x] **1.2. Cập nhật `compute_category_score` theo 4 trường hợp:**
  - Nhận đầu vào `(lost_category_id, found_category_id, lost_label, found_label, lost_title=None, found_title=None)`.
  - Tính `group_lost = resolve_canonical_group(lost_label, lost_title)` và `group_found = resolve_canonical_group(found_label, found_title)`.
  - Áp dụng đúng 4 mức điểm:
    - Nếu `group_lost is not None` và `group_found is not None`:
      - Nếu `group_lost == group_found`: trả về `1.0` (nếu `same_category`) hoặc `0.8` (nếu khác `category_id`).
      - Nếu `group_lost != group_found`: trả về **`0.0`** (chặn ghép chéo khác loại đồ vật dù cùng `category_id`).
    - Nếu 1 trong 2 (hoặc cả 2) có `group is None`:
      - Trả về `0.5` nếu `same_category`, ngược lại `0.0`.
- [x] **1.3. Viết hàm gộp ma trận nhiều ảnh `aggregate_multi_image_scores(similarity_matrix)`:**
  - Đầu vào: Danh sách các phần tử `(row_idx, col_idx, pair_sim, meta)` biểu diễn ma trận $N \times M$ giữa các ảnh của Bài $A$ và Bài $B$.
  - Thực hiện vòng lặp **Chọn Max & Gạch Hàng/Cột** tối đa $K = \min(N, M)$ lần:
    - Lần 1: Lấy phần tử có `pair_sim` lớn nhất làm $s_1$ (lưu lại cặp `best_pair` đại diện). Đánh dấu hàng `row_idx` và cột `col_idx` đã sử dụng.
    - Lần $k = 2 \dots K$: Trong các phần tử có hàng chưa dùng và cột chưa dùng, lấy phần tử lớn nhất làm $s_k$, đánh dấu hàng và cột đó đã dùng.
  - Tính điểm `image_score` cấp bài đăng:
    $$\text{image\_score} = \min\left(1.0,\; s_1 + \sum_{k=2}^{K} \frac{0.15}{2^{k-2}} \cdot \max(0.0,\; s_k - 0.70)\right)$$
  - Trả về `{"image_score": image_score, "best_pair_score": s_1, "independent_pairs": [s_1, s_2, ...], "best_meta": best_meta}`.

---

### Task 2: Nâng cấp Repository `backend/app/repositories/match_result_repo.py` (Khử trùng lặp cấp Bài đăng)
- [x] **2.1. Đổi khóa `upsert` từ cấp Object sang cấp Post `(lost_post_id, found_post_id)`:**
  - Thêm hàm `get_by_post_pair(db, *, lost_post_id, found_post_id) -> list[MatchResult]`.
  - Sửa `upsert_match_result`:
    - Tìm tất cả bản ghi hiện có của cặp `(lost_post_id, found_post_id)`.
    - Nếu có nhiều hơn 1 bản ghi (dữ liệu trùng lặp cũ), giữ lại bản ghi đầu tiên (ưu tiên bản ghi đã `confirmed`/`rejected`) và xóa các bản ghi dư thừa.
    - Cập nhật `lost_object_id`, `found_object_id`, `total_score`, `image_score`, `category_score` vào bản ghi duy nhất đó.
- [x] **2.2. Thêm hàm dọn dẹp dữ liệu cũ `cleanup_duplicate_and_invalid_matches(db)`:**
  - Xóa các dòng trùng lặp `(lost_post_id, found_post_id)` và các dòng có `category_score == 0.0` (như các cặp ghép nhầm `AirPod ↔ USB/Ổ cứng` trước đây) trước khi chạy Backfill mới.

---

### Task 3: Nâng cấp Service & Schema `backend/app/services/matching_service.py` & `backend/app/schemas/matching.py`
- [x] **3.1. Sửa thuật toán `match_post` trong `matching_service.py` sang gộp cấp Bài đăng:**
  - Bước 1: Lấy toàn bộ các `detected_objects` có vector CLIP của Bài gốc $A$.
  - Bước 2: Truy vấn `pgvector` cho từng ảnh $a_i \in A$, thu thập tất cả các ảnh ứng viên $b_j$ và **gom nhóm theo bài đăng đối ứng `cand_post.id`**.
  - Bước 3: Với mỗi bài đăng ứng viên $B$ (`cand_post`):
    - Kiểm tra `compute_category_score` giữa Bài $A$ và Bài $B$. Nếu **`category_score == 0.0`** $\rightarrow$ **bỏ qua ngay Bài $B$** (Semantic Gate).
    - Nếu `category_score > 0.0`: Đưa toàn bộ các cặp $(a_i, b_j)$ giữa Bài $A$ và Bài $B$ vào `aggregate_multi_image_scores` để tính `image_score(A, B)` tổng quát và chọn cặp `(best_lost_obj, best_found_obj)` đạt $s_1$.
    - Tính `location_score(A, B)`, `time_score(A, B)` và tổng hợp `total_score(A, B)`.
  - Bước 4: Sắp xếp các bài đăng ứng viên theo `total_score` giảm dần, lấy **Top-K bài đăng (`top_k=10`)** vượt ngưỡng `min_score` và gọi `upsert_match_result` (mỗi bài đối ứng lưu đúng 1 dòng).
- [x] **3.2. Mở rộng `get_post_matches` và `MatchingSuggestionItem` Schema để phục vụ Giao diện mới:**
  - Trong `CandidatePostSummary` (`schemas/matching.py`), bổ sung đầy đủ thông tin hiển thị bài đăng:
    - `id`, `title`, `description`, `post_type`, `category_name`, `canonical_group` (nhóm đồ vật chuẩn), `location_name`, `event_time`, `created_at`, `primary_image_url`, và danh sách `image_urls: list[str]` (các ảnh gốc của bài đăng đó).
  - Trong `MatchScoreBreakdown` (`schemas/matching.py`), trả về đầy đủ tất cả các chỉ số đã tính:
    - `total_score`: Điểm tổng hợp cuối cùng
    - `image_score`: Điểm tương đồng hình ảnh cấp bài đăng (sau khi cộng thưởng đa góc chụp)
    - `best_pair_image_score`: Điểm Cosine của cặp ảnh đại diện $s_1$
    - `matched_views_count`: Số cặp góc chụp độc lập đạt ngưỡng khớp ($s_k \ge 0.70$)
    - `category_score`: Điểm danh mục & nhóm vật thể
    - `location_score`: Điểm địa điểm (`float | None`)
    - `time_score`: Điểm thời gian (`float | None`)
    - `active_weights_sum`: Tổng trọng số các chỉ số có mặt (ví dụ `1.00` hoặc `0.85`)

---

### Task 4: Thiết kế lại Giao diện `frontend/src/components/DetectionGallery.jsx` (Hiển thị Bài đăng dễ nhìn + Bảng Top-K Bài Viết Tương Đồng)
- [x] **4.1. Sửa lại bố cục hiển thị mỗi Bài đăng (Post Card gọn gàng, dễ nhìn, không bày la liệt ảnh crop to chiếm chỗ):**
  - Mỗi bài đăng hiển thị theo bố cục **Thẻ Bài Đăng (Clean Post Card)**:
    - **Cột trái (Thumbnail Bài Đăng gọn đẹp):** Hiển thị 1 ảnh đại diện chính của bài đăng (`w-28 h-28` hoặc `w-32 h-32` bo góc sắc nét, kèm badge số lượng ảnh `+3 ảnh`, bấm vào để xem phóng to) thay vì dàn trải lưới ảnh khổng lồ.
    - **Cột giữa (Thông tin Bài Đăng rõ ràng):**
      - Badge loại tin (`🔴 BỊ MẤT ĐỒ` / `🟢 NHẶT ĐƯỢC`), Danh mục (`Category`), Nhãn AI đã nhận diện (`canonical_group` / `label` + trạng thái `✓ Đã nhúng CLIP 512D`).
      - Tiêu đề bài đăng lớn, dễ đọc (`title`), mô tả (`description`), Địa điểm (`location_name`), Ngày xảy ra (`event_time`).
      - Nút thu gọn *"Xem chi tiết kỹ thuật DINO-X & ảnh crop"* (mặc định đóng để giao diện sạch sẽ, chỉ mở ra khi người dùng muốn soi tọa độ bounding box).
    - **Cột phải (Nút hành động chính):**
      - Nút nổi bật **"🔍 Tìm Top-K Bài Tương Đồng"** (chạy matching và mở ngay danh sách kết quả bên dưới) và nút phụ *"Chạy lại AI"*.
- [x] **4.2. Thiết kế lại khu vực Kết quả Matching: Hiển thị Danh sách Top-K Bài Viết Tương Đồng Nhất:**
  - Khi matching xong, hiển thị danh sách **Top-K bài viết tương đồng nhất** (xếp hạng `#1`, `#2`, ..., `#K`), mỗi kết quả là một **Thẻ Bài Viết Đối Ứng Hoàn Chỉnh**:
    1. **Huy hiệu Thứ hạng & Tổng điểm (`total_score`):**
       - Badge thứ hạng (`TOP #1`, `TOP #2`, ...) và **Điểm Tổng Hợp `TOTAL SCORE: XX.X%`** kèm thanh tiến trình màu trực quan (Xanh lá $\ge 80\%$, Xanh dương $65\%–79\%$, Vàng $< 65\%$).
    2. **Thông tin Bài Viết Đối Ứng (Hiển thị ảnh gốc bài đăng rõ nét, không dùng ảnh crop mờ):**
       - Ảnh gốc của bài viết đối ứng (`primary_image_url`, có thể bấm xem các ảnh khác của bài đó).
       - Tiêu đề bài viết (`title`), Mô tả (`description`), Danh mục & Nhóm đồ vật (`canonical_group`), Địa điểm (`location_name`), Thời gian (`event_time`).
    3. **Bảng Chi Tiết Tất Cả Các Chỉ Số Đã Tính (Full Metrics Breakdown Bar):**
       Hiển thị rõ cả **5 ô chỉ số** có trọng số và giá trị thực tế:
       - **`TOTAL SCORE` (Tổng điểm chung cuộc):** Hiển thị `%` chính xác (VD: `86.4%`) + tổng trọng số kích hoạt (`Active W: 1.00`).
       - **`IMAGE SCORE` (Trọng số `60%`):** Hiển thị `%` (VD: `84.2%`) + ghi chú số góc chụp khớp (VD: `s1: 82.0% | Khớp 2 góc chụp`).
       - **`CATEGORY SCORE` (Trọng số `25%`):** Hiển thị `%` (`100%` / `80%` / `50%`) + tên nhóm đồ vật khớp (VD: `Cùng nhóm: Tai nghe`).
       - **`LOCATION SCORE` (Trọng số `8%`):** Hiển thị `%` (VD: `100%` / `67%` / `0%`) hoặc `Không nhập (Bỏ qua)`.
       - **`TIME SCORE` (Trọng số `7%`):** Hiển thị `%` (VD: `82%`) hoặc `Không nhập (Bỏ qua)`.
    4. **Nút thao tác nhanh:** `✓ Xác nhận đúng đồ` / `✕ Từ chối`.

---

### Task 5: Kiểm thử & Cổng Kiểm Định (Verification Gates)
- [x] **5.1.** Cập nhật unit tests trong `backend/tests/test_matching_scorer.py` để kiểm tra:
  - `resolve_canonical_group` và `compute_category_score` (đảm bảo `earbuds ↔ earphones = 1.0`, `earbuds ↔ hard drive = 0.0`, `earbuds ↔ electronic accessory = 0.5`).
  - `aggregate_multi_image_scores` (kiểm tra ma trận $1 \times 1$, $2 \times 3$, $3 \times 3$ với quy tắc Chọn Max & Gạch Hàng/Cột).
- [x] **5.2.** Chạy kiểm định bắt buộc:
  - Backend: `59 files already formatted`, `All checks passed!`, `pytest tests/ -v` (`13 passed in 3.17s`)
  - Frontend: `npm run lint` (`0 errors`)

