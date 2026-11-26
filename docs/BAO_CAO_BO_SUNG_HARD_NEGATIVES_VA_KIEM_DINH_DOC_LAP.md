# BÁO CÁO LÀM RÕ CÁCH XÂY DỰNG GROUND TRUTH, TÁCH VALIDATION / TEST VÀ BẢO ĐẢM KHÔNG SỬ DỤNG TẬP TEST KHI THIẾT KẾ, CHỌN THAM SỐ

---

## 1. CÁCH XÂY DỰNG BỘ DỮ LIỆU VÀ 68 CẶP ĐỐI CHỨNG CHUẨN (*GROUND TRUTH CONSTRUCTION*)

Bộ dữ liệu thực nghiệm gồm **245 bài đăng** (`116` bài Báo mất — *Lost*, `129` bài Nhặt được — *Found*; tổng cộng `565` bức ảnh gốc, trung bình `2.31` ảnh/bài, trích xuất thành `583` vector đặc trưng CLIP ViT-B/32 `512` chiều chuẩn hóa $L_2$). Toàn bộ `245` bài đăng gồm **68 cặp chuẩn đối chứng (*Ground Truths* — `136` bài)** và **109 bài nhiễu lẻ không cặp (*Unpaired Distractors* — `48` bài *Lost* lẻ, `61` bài *Found* lẻ)**, được xây dựng theo **4 tiêu chuẩn**:

- **1. Định danh cá thể vật lý duy nhất & Ghép cặp 1–1 rời nhau (*Pairwise Disjointness*):** Mỗi cặp chuẩn $P_i = (L_i, F_i)$ ($i \in \{1 \dots 68\}$) đại diện cho đúng 1 đồ vật vật lý ngoài thực tế bị đánh rơi và được tìm thấy. Toàn bộ `68` bài *Lost* chuẩn và `68` bài *Found* chuẩn rời nhau tuyệt đối ($L_i \neq L_j$ và $F_i \neq F_j$ với mọi $i \neq j$), mỗi bài chỉ thuộc đúng 1 cặp duy nhất (`UniqueConstraint(lost-post-id, found-post-id)`).
- **2. Không dùng chung file ảnh giữa bài Mất và bài Nhặt (`0%` Duplicate Images):** Giữa $L_i$ và $F_i$ của cùng một cặp chuẩn **không có bất kỳ file ảnh nào trùng nhau** (`0/68` cặp trùng file ảnh). Ảnh của bài *Lost* là ảnh người chủ chụp khi đang sử dụng, còn ảnh của bài *Found* là ảnh người nhặt chụp tại hiện trường phát hiện đồ vật (trên mặt bàn, sàn hành lang, ghế đá, nhà xe) ở góc chụp, khoảng cách và ánh sáng khác biệt (`37` cặp đa ảnh $m \ge 2$ và `31` cặp đơn ảnh $m = 1$).
- **3. Độc lập mô tả văn bản và ngữ cảnh Địa điểm – Thời gian:** Tiêu đề, địa điểm và thời gian của $L_i$ (viết theo trí nhớ hồi tưởng của người mất: vị trí khái quát, có độ trễ phát hiện mất đồ) và $F_i$ (viết theo vị trí, thời điểm thực tế người nhặt phát hiện) được biên soạn độc lập, phản ánh đúng độ lệch tự nhiên trong thực tế.
- **4. Tách biệt `109` bài nhiễu độc lập (*Unpaired Distractors & Hard Negatives*):** `48` bài *Lost* lẻ và `61` bài *Found* lẻ không có bài đối ứng trong tập chuẩn, đóng vai trò các đồ vật cùng chủng loại, cùng màu sắc, cùng mẫu mã thương mại (trung bình `12.90` đối thủ cùng loại/truy vấn) hoặc trùng địa điểm/thời gian của người khác nhằm kiểm tra khả năng chống ghép nhầm.

---

## 2. CÁCH TÁCH DỮ LIỆU VALIDATION / TEST CÔ LẬP TUYỆT ĐỐI (*VALIDATION / TEST SPLITTING*)

Để bảo đảm Tập Test hoàn toàn độc lập với Tập Validation, dữ liệu được phân chia cố định một lần duy nhất trước khi tinh chỉnh theo **3 quy tắc**:

- **Quy tắc 1 — Chia theo đơn vị Cặp chuẩn $P_i = (L_i, F_i)$:** Đơn vị phân chia là từng cặp chuẩn $P_i$ (không chia rời từng bài đăng hay từng chiều truy vấn). Khi cặp $P_i$ thuộc tập nào thì cả bài $L_i$, bài $F_i$ và cả hai chiều truy vấn đối xứng ($L_i \rightarrow F_i$, $F_i \rightarrow L_i$) đều nằm hoàn toàn trong tập đó.
- **Quy tắc 2 — Chia phân tầng cố định 50% / 50% theo nhóm vật thể chuẩn (*Deterministic Stratified 50/50 Split*):** `68` cặp chuẩn được gom theo **8 nhóm vật thể chuẩn ($G$)**, sắp xếp cố định theo thứ tự mã cặp (`#01` đến `#68`) và chia luân phiên chẵn/lẻ cố định thành **Tập Validation (`Val-34`: `34` cặp = `68` truy vấn)** và **Tập Hold-out Test (`Test-34`: `34` cặp = `68` truy vấn)**.
- **Quy tắc 3 — Cô lập hoàn toàn cả Bể ứng viên tìm kiếm (`Val-Pool` $\cap$ `Test-Pool` = `0` bài đăng):**
  Để các bài đăng của Tập Test không xuất hiện làm ứng viên âm (*negative candidates*) trong bể tìm kiếm khi đang chọn tham số trên Tập Validation, toàn bộ `109` bài nhiễu lẻ cũng được chia phân tầng 50% / 50% theo loại bài và nhóm vật thể thành `55` bài nhiễu thuộc Validation và `54` bài nhiễu thuộc Test:

| Nhóm vật thể chuẩn ($G$) / Thành phần bể dữ liệu | Tổng số | **Tập Validation (`Val-34` / `Val-Pool`)** | **Tập Hold-out Test (`Test-34` / `Test-Pool`)** |
| :--- | :---: | :--- | :--- |
| **1. Ví / Bóp (`ví/bóp`)** | `17` cặp | **`9` cặp:** `#15, #17, #19, #21, #23, #25, #27, #29, #65` | **`8` cặp:** `#16, #18, #20, #22, #24, #26, #28, #30` |
| **2. Ổ cứng di động (`ổ cứng`)** | `8` cặp | **`4` cặp:** `#03, #06, #13, #63` | **`4` cặp:** `#05, #08, #14, #67` |
| **3. Điện thoại (`điện thoại`)** | `7` cặp | **`3` cặp:** `#46, #48, #51` | **`4` cặp:** `#45, #47, #49, #57` |
| **4. Tai nghe (`tai nghe`)** | `7` cặp | **`3` cặp:** `#02, #52, #54` | **`4` cặp:** `#01, #50, #53, #55` |
| **5. Chìa khóa (`chìa khóa`)** | `7` cặp | **`4` cặp:** `#31, #39, #42, #44` | **`3` cặp:** `#38, #40, #43` |
| **6. USB (`usb`)** | `5` cặp | **`2` cặp:** `#11, #62` | **`3` cặp:** `#10, #12, #66` |
| **7. Thẻ SV & CCCD/Giấy tờ** | `7` cặp | **`4` cặp:** `#32, #34, #36, #41` | **`3` cặp:** `#33, #35, #37` |
| **8. Sạc laptop, Pin DP, Cáp, Laptop** | `10` cặp | **`5` cặp:** `#09, #56, #60, #61, #64` | **`5` cặp:** `#04, #07, #58, #59, #68` |
| **Tổng số cặp chuẩn (*Ground Truths*)** | **`68` cặp** | **`34` cặp (`68` bài = `68` truy vấn: `19` đơn, `15` đa ảnh)** | **`34` cặp (`68` bài = `68` truy vấn: `12` đơn, `22` đa ảnh)** |
| **Số bài nhiễu lẻ (*Unpaired Distractors*)** | **`109` bài** | **`55` bài nhiễu** (`24` Lost lẻ + `31` Found lẻ) | **`54` bài nhiễu** (`24` Lost lẻ + `30` Found lẻ) |
| **Tổng quy mô Bể Cô Lập (*Disjoint Pool*)** | **`245` bài** | **`Val-Pool`: `123` bài (`58` Lost, `65` Found)** | **`Test-Pool`: `122` bài (`58` Lost, `64` Found) — `0` bài trùng Val** |

---

## 3. BẢO ĐẢM TẬP TEST KHÔNG ĐƯỢC SỬ DỤNG KHI THIẾT KẾ VÀ LỰA CHỌN THAM SỐ (*ZERO TEST-SET LEAKAGE*)

### 3.1. Nguyên tắc cô lập quy trình thiết kế và chọn tham số

- **Quy tắc miền cố định trước thực nghiệm:** Các hàm tính điểm thành phần gồm thang bậc danh mục $S_{\text{cat}} \in \{1.0, 0.75, 0.50, 0.15, 0.0\}$, độ đo từ khóa địa điểm Sørensen–Dice ($S_{\text{loc}}$), hàm suy giảm thời gian $S_{\text{time}} = e^{-\lambda |\Delta d|}$ ($\lambda = 0.05$, dung sai hồi tưởng $\Delta d \ge -4.5$ ngày) và ngưỡng hiển thị $\tau_{\text{display}} = 0.30$ được cố định theo quy tắc nghiệp vụ từ giai đoạn thiết kế ban đầu.
- **Lựa chọn mô hình & tham số độc quyền trên Tập Validation (`Val-34`):** Cả 3 quyết định gồm **(1) Chọn thuật toán ghép đa ảnh Nhóm A**, **(2) Chọn ngưỡng Cổng ngữ nghĩa ($\gamma$)** và **(3) Chọn bộ trọng số $(w_{\text{img}}, w_{\text{cat}}, w_{\text{loc}}, w_{\text{time}})$** đều chỉ được khảo sát trên **`Val-34`**. Tập **`Test-34`** bị khóa kín hoàn toàn và chỉ chạy đánh giá **1 lần duy nhất** sau khi đã chốt mọi tham số.

### 3.2. Ba bước lựa chọn thuật toán và tham số độc quyền trên Tập Validation (`Val-34`)

**Bước 1 — Chọn thuật toán ghép đa ảnh Nhóm A (Thuần hình ảnh — `1. Image Only`) trên Tập Validation (`Val-34` — `68` truy vấn):**

| Thuật toán ghép đa ảnh Nhóm A *(Thuần hình ảnh `Image Only` trên `Val-34`)* | `Val-34` `Hit@1` | `Val-34` `Hit@3` | `Val-34` `Hit@5` | `Val-34` `MRR` | `Val-34` `NDCG@5` | `Val-34` `Score Gap (Δ)` | Quyết định chỉ từ Tập Validation (`Val-34`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **1. Max Cosine ($s_1$)** | `58.82%` (40/68) | `77.94%` | `86.76%` | `0.6991` | `0.7366` | `+1.97%` | Chỉ xét 1 cặp ảnh lớn nhất, không phạt góc chụp phụ sai khác. |
| **2. Mean Embedding** | `61.76%` (42/68) | `75.00%` | `80.88%` | `0.6981` | `0.7162` | `+1.72%` | Trộn lẫn vector các góc chụp khác nhau làm nhòe đặc trưng. |
| **3. Top-K Average** | `57.35%` (39/68) | `72.06%` | `79.41%` | `0.6711` | `0.6916` | `+1.22%` | Vi phạm ràng buộc ghép 1–1 giữa các góc chụp. |
| **4. Greedy Bipartite *(Được chọn)*** | **`63.24%` (43/68)** | **`82.35%`** | **`88.24%`** | **`0.7321`** | **`0.7642`** | **`+3.23%`** | **Đứng #1 tuyệt đối ở cả 6 chỉ số Thuần ảnh trên `Val-34`**, phi tham số. |
| **5. Greedy Bipartite + Bonus** | `60.29%` (41/68) | `77.94%` | `86.76%` | `0.7009` | `0.7375` | `+2.28%` | Kém `4. Greedy Bipartite` `+2.95%` trên `Val-34` do thiên vị bài đa ảnh. |

$\Rightarrow$ **Chốt từ Bước 1 (Thuần hình ảnh trên `Val-34`):** Chọn **`4. Greedy Bipartite`** làm thuật toán ghép đa ảnh chính thức để đưa sang Nhóm B (Bước 2 & Bước 3).

**Bước 2 — Chọn ngưỡng Cổng ngữ nghĩa ($\gamma$) trên Tập Validation (`Val-34`):**
Khi hai bài đăng khác nhóm vật thể chuẩn ($G_L \neq \varnothing, G_F \neq \varnothing, G_L \neq G_F$), điểm tổng hợp bị nén theo $S_{\text{final}} = \gamma \cdot S_{\text{raw}}$ (trên `Val-34`, điểm cặp đúng thấp nhất là $\min S_{\text{true}} = 68.92\%$):

| Ngưỡng phạt $\gamma$ | Điểm Cặp Đúng Thấp Nhất ($\min S_{\text{true}}$) | Điểm Sai Khác Loại Cao Nhất (`Full Model`) | Điểm Sai Khác Loại Cao Nhất (`Image + Category`) | Số cặp sai khác loại vượt ngưỡng hiển thị $\ge 0.30$ | Quyết định chỉ từ Tập Validation (`Val-34`) |
| :---: | :---: | :---: | :---: | :---: | :--- |
| **$\gamma = 1.00$ *(Không phạt)*** | `68.92%` | `68.66%` | `63.76%` | `3,267` cặp | Cặp sai khác loại đạt `68.66%`, sát cặp đúng (`68.92%`). |
| **$\gamma = 0.70$** | `68.92%` | `48.06%` | `44.63%` | `1,404` cặp | Vẫn còn `1,404` cặp khác loại vượt ngưỡng hiển thị `0.30`. |
| **$\gamma = 0.50$** | `68.92%` | `34.33%` | `31.88%` | `18` cặp | Vẫn lọt `18` cặp sai khác loại vượt ngưỡng hiển thị `0.30`. |
| **$\gamma = 0.35$ *(Được chọn)*** | **`68.92%`** | **`24.03%`** | **`22.31%`** | **`0` cặp (`100%` bị chặn)** | **Tối ưu trên `Val-34`:** Chặn đứng `100%` nhiễu khác loại ($\le 24.03\% < 0.30$). |
| **$\gamma = 0.25$** | `68.92%` | `17.16%` | `15.94%` | `0` cặp | Nén quá gắt với bài đăng mô tả kèm phụ kiện trong tiêu đề. |

**Bước 3 — Chọn bộ trọng số $(w_{\text{img}}, w_{\text{cat}}, w_{\text{loc}}, w_{\text{time}})$ trên Tập Validation (`Val-34`):**
Cố định `4. Greedy Bipartite` và $\gamma = 0.35$, khảo sát các cấu hình trọng số ($\sum w_k = 1.00$) trên Tập Validation `Val-34`:

| Bộ trọng số $(w_{\text{img}}, w_{\text{cat}}, w_{\text{loc}}, w_{\text{time}})$ | `Val-34` `Hit@1` | `Val-34` `Hit@3` | `Val-34` `Hit@5` | `Val-34` `MRR` | `Val-34` `NDCG@5` | `Val-34` `Score Gap (Δ)` | Quyết định chỉ từ Tập Validation (`Val-34`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **1. Thiên lệch Ảnh `(0.75, 0.15, 0.06, 0.04)`** | `88.24%` (60/68) | `94.12%` | `97.06%` | `0.9192` | `0.9296` | `+7.07%` | Trọng số Địa điểm/Thời gian quá nhỏ, không tách được *Hard Negatives*. |
| **2. Ưu tiên Ảnh cao `(0.65, 0.20, 0.10, 0.05)`** | `91.18%` (62/68) | `97.06%` | `98.53%` | `0.9456` | `0.9546` | `+8.77%` | Biên độ phân tách $\Delta$ vẫn dưới $+9.00\%$. |
| **3. Trung dung `(0.60, 0.20, 0.12, 0.08)`** | `91.18%` (62/68) | `97.06%` | `98.53%` | `0.9463` | `0.9552` | `+9.78%` | Trọng số Danh mục $0.20$ hơi thấp khi tách nhóm con cùng danh mục. |
| **4. Chuẩn `(0.55, 0.25, 0.12, 0.08)` *(Chọn)*** | **`92.65%` (63/68)** | **`97.06%`** | **`98.53%`** | **`0.9537`** | **`0.9606`** | **`+9.53%`** | **Đạt đỉnh tối ưu đồng thời** cả `Hit@1`, `MRR` và `NDCG@5` trên `Val-34`. |
| **5. Thiên lệch Ngữ cảnh `(0.35, 0.35, 0.20, 0.10)`** | `89.71%` (61/68) | `98.53%` | `100.00%` | `0.9449` | `0.9591` | `+11.82%` | Giảm ảnh xuống $35\%$ làm tụt `Hit@1` khi địa điểm ghi chung chung. |

$\Rightarrow$ **Khóa cứng toàn bộ cấu hình từ `Val-34`:** Thuật toán **`4. Greedy Bipartite`**, ngưỡng **$\gamma = 0.35$**, bộ trọng số **$(0.55, 0.25, 0.12, 0.08)$**.

### 3.3. Kết quả kiểm định độc lập 1 lần duy nhất trên Tập Hold-out Test (`Test-34`)

Áp dụng cấu hình đã khóa cứng chạy kiểm định **1 lần duy nhất** trên Tập Hold-out Test (`Test-34`) ở cả chế độ **Bể Cô Lập Tuyệt Đối (`Test-Pool` 122 bài, `0` bài trùng Val)** và **Bể Ứng Viên Mở (`245` bài)**:

| Chế độ bể tìm kiếm & Tập dữ liệu | Cấu hình đối sánh | `L→F Hit@1` | `F→L Hit@1` | `2 Chiều Hit@1` | Top-3 (`Hit@3`) | Top-5 (`Hit@5`) | `MRR` | `NDCG@5` | `Score Gap (Δ)` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1A. Bể Cô Lập — `Val-34` *(Bể Val 123 bài)*** | `1. Image Only` | `67.65%` (23/34) | `58.82%` (20/34) | `63.24%` (43/68) | `83.82%` | `88.24%` | `0.7321` | `0.7582` | `+2.91%` |
| **1A. Bể Cô Lập — `Val-34` *(Bể Val 123 bài)*** | **`8. Full Model`** | **`94.12%` (32/34)** | **`100.00%` (34/34)** | **`97.06%` (66/68)** | **`98.53%`** | **`100.00%`** | **`0.9809`** | **`0.9856`** | **`+13.64%`** |
| **1B. Bể Cô Lập — `Test-34` *(Bể Test 122 bài, 0 trùng Val)*** | `1. Image Only` | `55.88%` (19/34) | `44.12%` (15/34) | `50.00%` (34/68) | `75.00%` | `88.24%` | `0.6535` | `0.6952` | `+1.17%` |
| **1B. Bể Cô Lập — `Test-34` *(Bể Test 122 bài, 0 trùng Val)*** | **`8. Full Model`** | **`97.06%` (33/34)** | **`97.06%` (33/34)** | **`97.06%` (66/68)** | **`100.00%`** | **`100.00%`** | **`0.9853`** | **`0.9891`** | **`+11.52%`** |
| **2A. Bể Mở — `Val-34` *(Bể 245 bài)*** | `1. Image Only` | `50.00%` (17/34) | `55.88%` (19/34) | `52.94%` (36/68) | `72.06%` | `79.41%` | `0.6443` | `0.6650` | `+0.42%` |
| **2A. Bể Mở — `Val-34` *(Bể 245 bài)*** | **`8. Full Model`** | **`91.18%` (31/34)** | **`94.12%` (32/34)** | **`92.65%` (63/68)** | **`97.06%`** | **`98.53%`** | **`0.9537`** | **`0.9606`** | **`+9.53%`** |
| **2B. Bể Mở — `Test-34` *(Bể 245 bài)*** | `1. Image Only` | `47.06%` (16/34) | `38.24%` (13/34) | `42.65%` (29/68) | `64.71%` | `73.53%` | `0.5678` | `0.5978` | `-0.34%` |
| **2B. Bể Mở — `Test-34` *(Bể 245 bài)*** | **`8. Full Model`** | **`97.06%` (33/34)** | **`91.18%` (31/34)** | **`94.12%` (64/68)** | **`98.53%`** | **`100.00%`** | **`0.9669`** | **`0.9753`** | **`+8.54%`** |
| **3. Toàn Bộ Tập Dữ Liệu — `Full-68` *(136 truy vấn / 245 bài)*** | **`8. Full Model`** | **`94.12%` (64/68)** | **`92.65%` (63/68)** | **`93.38%` (127/136)** | **`97.79%`** | **`99.26%`** | **`0.9603`** | **`0.9680`** | **`+9.04%`** |

- **Kết luận:** Trên Tập Test cô lập tuyệt đối (`Test-Pool` `122` bài, `0%` trùng bài với Validation), mô hình đạt **`Hit@1 = 97.06%` (`66/68`)**, **`Hit@3 = 100.00%` (`68/68`)** và **`MRR = 0.9853`**; trên bể mở `245` bài, Tập Test đạt **`Hit@1 = 94.12%` (`64/68`, chiều $\text{L}\rightarrow\text{F}$ đạt `97.06%`)** và **`Hit@5 = 100.00%`**. Hiệu năng trên Tập Test giữ ổn định tương đương Tập Validation (`97.06%` vs `97.06%` ở bể cô lập; `94.12%` vs `92.65%` ở bể mở), cho thấy không ghi nhận dấu hiệu quá khớp (*Overfitting*) hay rò rỉ Tập Test trên bộ dữ liệu kiểm định hiện có.

---

## 4. BỔ SUNG ĐÁNH GIÁ TÁC ĐỘNG CỦA NGƯỠNG SEMANTIC GATE ($\gamma$) ĐẾN `Hit@1`, `MRR` VÀ PHỄU LỌC 3 VÒNG TRÊN TẬP VALIDATION (`Val-34`)

Để khẳng định việc chốt $\gamma = 0.35$ không chỉ dựa vào ngưỡng hiển thị $\tau_{\text{display}} = 0.30$, hệ thống đánh giá toàn diện `8` ứng viên $\gamma \in \{1.00, 0.85, 0.70, 0.50, 0.35, 0.25, 0.10, 0.00\}$ trên **Tập Validation Cô Lập (`Val-34` / `Val-Pool` `123` bài, `55` bài nhiễu Val)** theo quy trình **Phễu lọc 3 vòng**:

- **Vòng 1 — Lọc theo hiệu năng xếp hạng (`Hit@1`, `MRR`, `Score Gap`):** Khi tách riêng tác động của Cổng ngữ nghĩa ($w_{\text{cat}} = 0$), việc không phạt ($\gamma = 1.00$) làm `Hit@1` giảm từ `97.06%` xuống `94.12%` và `MRR` giảm từ `0.9809` xuống `0.9543`. Từ $\gamma \le 0.70$ trở xuống, cả `Hit@1`, `MRR` và `Score Gap` đều đạt vùng đỉnh $\rightarrow$ **Loại `1.00` và `0.85`**, còn `6` ứng viên `{0.70, 0.50, 0.35, 0.25, 0.10, 0.00}`.
- **Vòng 2 — Lọc theo độ an toàn khi AI nhận nhầm nhãn (`10%` – `15%` Label Noise, `200` lần lặp):** Với `6` ứng viên còn lại, mức chặn cứng $\gamma = 0.00$ xóa sạch điểm của bài đúng bị nhận nhầm nhãn về `0.00`, làm `Hit@10` tụt **`-6.35%`** (ở lỗi `10%`) và **`-10.61%`** (ở lỗi `15%`), kéo `MRR` giảm theo. Ngược lại, các mức phạt mềm `{0.70, 0.50, 0.35, 0.25, 0.10}` vẫn giữ được `Hit@10 = 97.53%` / `95.90%` và `MRR` cao hơn hẳn $\rightarrow$ **Loại `0.00`**, còn `5` ứng viên `{0.70, 0.50, 0.35, 0.25, 0.10}`.
- **Vòng 3 — Chốt 1 giá trị duy nhất bằng kiểm soát tỷ lệ lọt đồ khác loại vào Top-5 ($\ge 0.30$) trên `55` bài nhiễu `Val-Pool`:** Ở $\gamma = 0.70$ còn **`43.6%` (`24/55`)** truy vấn nhiễu lọt đồ khác loại vào Top-5; ở $\gamma = 0.50$ vẫn còn **`14.5%` (`8/55`)**; chỉ từ $\gamma \le 0.35$ (`0.35, 0.25, 0.10`) tỷ lệ lọt mới giảm về **`0.0%` (`0/55`)**. Trong `3` mức sạch, chọn giá trị lớn nhất (phạt nhẹ tay nhất) là **$\gamma = 0.35$**.

| Ứng viên $\gamma$ | **Vòng 1: Hiệu năng xếp hạng trên `Val-34`** *(Full Model / Tách riêng Gate $w_{\text{cat}}=0$)* | **Vòng 2: Độ an toàn khi lỗi nhãn `10%` / `15%`** *(`Avg Hit@10` & `Avg MRR`)* | **Vòng 3: Lọt đồ khác loại vào Top-5 ($\ge 0.30$)** *(Trên `55` nhiễu `Val-Pool`)* | Kết luận qua Phễu lọc 3 vòng |
| :---: | :--- | :--- | :---: | :--- |
| **`1.00`** | Full: `97.06%`, `MRR=0.9809`, `Gap=+13.01%`<br>$w_{\text{cat}}=0$: **`94.12%`**, **`MRR=0.9543`**, `Gap=+11.10%` | — | — | **Loại ở Vòng 1** *(Tụt `Hit@1` & `MRR` khi tách Gate)* |
| **`0.85`** | Full: `97.06%`, `MRR=0.9809`, `Gap=+13.25%`<br>$w_{\text{cat}}=0$: `97.06%`, `MRR=0.9809`, `Gap=+16.10%` | — | — | **Loại ở Vòng 1** *(`Score Gap` chưa đạt vùng đỉnh)* |
| **`0.70`** | Full: `97.06%`, `MRR=0.9809`, `Gap=+13.36%`<br>$w_{\text{cat}}=0$: `97.06%`, `MRR=0.9809`, `Gap=+16.97%` | `10%`: `Hit@10=97.53%`, `MRR=0.9132`<br>`15%`: `Hit@10=95.90%`, `MRR=0.8678` | **`24/55` (`43.6%`)** *(Max: `48.06%`)* | **Loại ở Vòng 3** *(Lọt `43.6%` rác khác loại vào Top-5)* |
| **`0.50`** | Full: `97.06%`, `MRR=0.9809`, `Gap=+13.52%`<br>$w_{\text{cat}}=0$: `97.06%`, `MRR=0.9809`, `Gap=+17.33%` | `10%`: `Hit@10=97.53%`, `MRR=0.9132`<br>`15%`: `Hit@10=95.90%`, `MRR=0.8678` | **`8/55` (`14.5%`)** *(Max: `34.33%`)* | **Loại ở Vòng 3** *(Vẫn lọt `14.5%` rác vào Top-5)* |
| **`0.35`** | Full: `97.06%`, `MRR=0.9809`, `Gap=+13.64%`<br>$w_{\text{cat}}=0$: `97.06%`, `MRR=0.9809`, `Gap=+17.48%` | `10%`: `Hit@10=97.53%`, `MRR=0.9132`<br>`15%`: `Hit@10=95.90%`, `MRR=0.8678` | **`0/55` (`0.0%`)** *(Max: `24.03%`)* | **ĐƯỢC CHỌN** *(Sạch `0%` Top-5 & phạt nhẹ tay nhất)* |
| **`0.25`** | Full: `97.06%`, `MRR=0.9809`, `Gap=+13.72%`<br>$w_{\text{cat}}=0$: `97.06%`, `MRR=0.9809`, `Gap=+17.58%` | `10%`: `Hit@10=97.53%`, `MRR=0.9132`<br>`15%`: `Hit@10=95.90%`, `MRR=0.8678` | **`0/55` (`0.0%`)** *(Max: `17.16%`)* | Dự phòng *(Nén sâu hơn `0.35` nhưng hiệu năng bằng nhau)* |
| **`0.10`** | Full: `97.06%`, `MRR=0.9809`, `Gap=+13.83%`<br>$w_{\text{cat}}=0$: `97.06%`, `MRR=0.9809`, `Gap=+17.72%` | `10%`: `Hit@10=97.53%`, `MRR=0.9132`<br>`15%`: `Hit@10=95.90%`, `MRR=0.8678` | **`0/55` (`0.0%`)** *(Max: `6.87%`)* | Dự phòng *(Nén quá cực đoan về sát `0`)* |
| **`0.00`** | Full: `97.06%`, `MRR=0.9809`, `Gap=+13.91%`<br>$w_{\text{cat}}=0$: `97.06%`, `MRR=0.9809`, `Gap=+17.82%` | `10%`: **`91.18%`** (`-6.35%`), `MRR=0.8946`<br>`15%`: **`85.29%`** (`-10.61%`), `MRR=0.8371` | — | **Loại ở Vòng 2** *(Chặn cứng làm chết oan bài đúng khi lỗi nhãn)* |

---

## 5. RÀ SOÁT THỐNG KÊ THEO ĐƠN VỊ CẶP ĐỘC LẬP, SỐ LƯỢNG TRUY VẤN VÀ NHẬN ĐỊNH VỀ OVERFITTING

### 5.1. Chuẩn hóa đơn vị cặp độc lập ($N$) và số lượng truy vấn ($Q = 2N$)

- **Phân biệt rạch ròi 2 đơn vị thống kê (khắc phục lỗi nhân đôi cỡ mẫu *Pseudoreplication*):**
  - **Đơn vị lấy mẫu độc lập ($N$):** Là từng **Cặp đối chứng chuẩn** $P_i = (L_i, F_i)$ ($N = 68$ cặp trên toàn tập `Full-68`; $N = 34$ cặp trên mỗi tập `Val-34` và `Test-34`). Do hai truy vấn đối xứng ($L_i \rightarrow F_i$ và $F_i \rightarrow L_i$) của cùng một cặp chia sẻ chung đặc trưng vật lý và tương quan thuận nội cặp ($\rho_{\text{intra}} > 0$), mọi sai số chuẩn (`SE`) và khoảng tin cậy (`95% Cluster Bootstrap CI`, `2,000` lần rút mẫu có hoàn lại theo đơn vị cặp, `seed = 42`) đều được tính trên đại lượng trung bình cấp cặp $m_i = \frac{1}{2}(m_{i,\text{L}\rightarrow\text{F}} + m_{i,\text{F}\rightarrow\text{L}})$ với đúng $N$ mẫu độc lập.
  - **Số lượt truy vấn hai chiều ($Q = 2N$):** Là tổng số lượt tìm kiếm thực tế (`Q = 136` lượt trên `Full-68`; `Q = 68` lượt trên `Val-34` và `Q = 68` lượt trên `Test-34`).

### 5.2. Bảng thống kê độ ổn định trên bộ `Val-34 / Test-34` mới chia (`4. Greedy Bipartite + Full Model`)

| Tập dữ liệu & Chế độ bể | Đơn vị cặp độc lập ($N$) | Số lượt truy vấn ($Q = 2N$) | `Hit@1` (`Mean ± SE`) | `Hit@1` (`95% Cluster CI`) | `MRR` (`Mean ± SE`) | `MRR` (`95% Cluster CI`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. `Val-34` — Bể Cô Lập (`123` bài)** | **$N = 34$ cặp** | **$Q = 68$ truy vấn** | `97.06% ± 2.05%` | `[92.65%, 100.00%]` | `0.9809 ± 0.0137` | `[0.9500, 1.0000]` |
| **2. `Test-34` — Bể Cô Lập (`122` bài)** | **$N = 34$ cặp** | **$Q = 68$ truy vấn** | `97.06% ± 2.05%` | `[92.65%, 100.00%]` | `0.9853 ± 0.0102` | `[0.9632, 1.0000]` |
| **3. `Val-34` — Bể Mở (`245` bài)** | **$N = 34$ cặp** | **$Q = 68$ truy vấn** | `92.65% ± 3.74%` | `[83.82%, 98.53%]` | `0.9537 ± 0.0247` | `[0.9000, 0.9926]` |
| **4. `Test-34` — Bể Mở (`245` bài)** | **$N = 34$ cặp** | **$Q = 68$ truy vấn** | `94.12% ± 2.80%` | `[88.24%, 98.53%]` | `0.9669 ± 0.0161` | `[0.9301, 0.9926]` |
| **5. `Full-68` — Toàn Bộ (`245` bài)** | **$N = 68$ cặp** | **$Q = 136$ truy vấn** | `93.38% ± 2.32%` | `[88.24%, 97.79%]` | `0.9603 ± 0.0146` | `[0.9305, 0.9853]` |

### 5.3. Nhận định khoa học và thận trọng về *Overfitting*

1. **Không ghi nhận dấu hiệu quá khớp trên tập kiểm định hiện có:** Trên cả Bể Cô Lập lẫn Bể Mở, hiệu năng của `Test-34` (`97.06%` và `94.12%`) đều giữ ổn định tương đương `Val-34` (`97.06%` và `92.65%`), khoảng tin cậy `95% Cluster CI` của hai tập giao thoa gần như trùng khít. Mức chênh `1.47%` ở Bể Mở thực chất chỉ là **`1` lượt truy vấn (`64/68` so với `63/68`)**, nằm hoàn toàn trong biên độ sai số chuẩn (`SE = 2.80% – 3.74%`).
2. **Giới hạn cỡ mẫu & phạm vi tổng quát hóa (tránh kết luận tuyệt đối):** Do cỡ mẫu kiểm định độc lập còn khiêm tốn ($N = 34$ cặp trên mỗi tập, độ rộng `95% CI` khoảng `7.4% – 14.7%`), một số nhóm đồ vật có ít mẫu (`laptop` chỉ có `1` cặp, `cccd/cmnd` có `2` cặp) và dữ liệu thu thập chủ yếu tại bối cảnh một số trường đại học; kết quả hiện tại là bằng chứng thực nghiệm tích cực trong phạm vi tập dữ liệu thu thập, cần tiếp tục mở rộng dữ liệu đa bối cảnh ngoài thực tế để kiểm chứng độ ổn định dài hạn.
