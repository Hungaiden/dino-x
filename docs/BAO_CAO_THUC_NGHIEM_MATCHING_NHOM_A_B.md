# BÁO CÁO THỰC NGHIỆM ĐỐI SÁNH ĐỒ THẤT LẠC ĐA PHƯƠNG THỨC (NHÓM A & NHÓM B)

---

## 1. Mô Tả Bộ Dữ Liệu Thực Nghiệm (Dataset)

Bộ dữ liệu thực nghiệm trong hệ thống hiện tại bao gồm các bài đăng báo mất (*Lost*) và nhặt được (*Found*) thuộc 12 danh mục đồ vật phổ biến: Điện thoại, Laptop, Tai nghe, Đồng hồ thông minh, Phụ kiện điện tử, Ví/Bóp, Chìa khóa, Balo/Túi xách, Quần áo, Giấy tờ tùy thân, Văn phòng phẩm và Đồ vật khác.

| Chỉ tiêu thống kê | Số lượng | Chi tiết trong bộ dữ liệu thực nghiệm |
| :--- | :---: | :--- |
| **Tổng số bài đăng** | **121 bài** | **56 bài Báo mất (*Lost*)** và **65 bài Nhặt được (*Found*)** |
| **Số cặp chuẩn đối chứng (*Ground Truths*)** | **37 cặp** | Gồm **37 bài *Lost* chuẩn** ghép với **37 bài *Found* chuẩn** (**74 bài**) |
| **Số bài nhiễu (*Distractors*)** | **47 bài** | Gồm **19 bài *Lost* nhiễu** và **28 bài *Found* nhiễu** (không thuộc tập đối chứng) |
| **Tổng số truy vấn đánh giá 2 chiều** | **74 truy vấn** | **37 truy vấn chiều $\text{Lost} \rightarrow \text{Found}$** + **37 truy vấn chiều $\text{Found} \rightarrow \text{Lost}$** |
| **Tổng số ảnh gốc** | **256 ảnh** | Trung bình **2.12 ảnh/bài** (mỗi bài từ 1 đến 5 ảnh chụp ở các góc độ khác nhau) |
| **Tổng số vùng vật thể phát hiện** | **270 vật thể** | **262 vùng cắt tự động từ DINO-X** ($97.04\%$ trên $117/121$ bài) + **8 ảnh dự phòng toàn khung** ($2.96\%$ trên $4/121$ bài có $0$ BBox) |
| **Tổng số vector đặc trưng** | **270 vectors** | Vector **CLIP ViT-B/32** ($512$ chiều) chuẩn hóa $L_2$ ($100\%$ bài đăng đều có vector) |

---

## 2. Thực Nghiệm Nhóm A — 5 Thuật Toán Ghép Đa Ảnh (Thuần Hình Ảnh)

### 2.1. Giải thích ý nghĩa các chỉ số đánh giá trong bảng thực nghiệm

Để người đọc dễ dàng theo dõi các bảng số liệu thực nghiệm, ý nghĩa của từng cột chỉ số được định nghĩa như sau:
- **Top-K ($\text{Hit@1}, \text{Hit@3}, \text{Hit@5}, \text{Hit@10}$):** Tỷ lệ phần trăm số truy vấn mà bài viết đúng (*Ground Truth*) xuất hiện trong $K$ kết quả gợi ý đầu tiên. Trong đó $\text{Hit@1}$ là tỷ lệ bài đúng đứng ngay vị trí số 1.
- **$\text{MRR}$ (*Mean Reciprocal Rank*):** Trung bình nghịch đảo thứ hạng của bài đúng ($\frac{1}{\text{rank}}$). Chỉ số $\text{MRR} \in (0, 1]$ càng tiến sát $1.0$ chứng tỏ bài đúng luôn nằm ở vị trí đầu bảng.
- **$\text{NDCG@5}$ (*Normalized Discounted Cumulative Gain at 5*):** Chỉ số đo chất lượng xếp hạng trong Top-5 có tính trọng số giảm dần theo hàm logarit của vị trí.
- **TB Cặp Đúng (*Mean True Pair Score*):** Điểm tương đồng trung bình của các cặp ghép đúng (*Ground Truth*).
- **TB Bài Sai #1 (*Mean Hardest Negative Score*):** Điểm tương đồng trung bình của **bài viết sai có điểm cao nhất** (đối thủ nhiễu nguy hiểm nhất) trong mỗi truy vấn.
- **$\text{Score Gap } (\Delta)$:** Độ chênh lệch giữa **TB Cặp Đúng** và **TB Bài Sai #1** ($\Delta = \text{TB Cặp Đúng} - \text{TB Bài Sai \#1}$). Biên độ $\Delta$ càng dương lớn thì ranh giới phân tách giữa bài đúng và bài nhiễu càng rõ ràng, hệ thống càng ít bị nhầm lẫn.

### 2.2. Bảng kết quả thực nghiệm 5 thuật toán Nhóm A (Thuần Hình Ảnh)

#### A. Chiều Thuận: $\text{Lost} \rightarrow \text{Found}$ (37 truy vấn tìm trong 65 bài Found)
| Thuật toán ghép đa ảnh (Nhóm A) | Top-1 (`Hit@1`) | Top-3 (`Hit@3`) | Top-5 (`Hit@5`) | Top-10 (`Hit@10`) | `MRR` | `NDCG@5` | TB Cặp Đúng | TB Bài Sai #1 | `Score Gap (Δ)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Max Cosine** | `64.86%` (24/37) | `83.78%` (31/37) | `86.49%` (32/37) | `91.89%` (34/37) | `0.7474` | `0.7714` | `83.27%` | `80.39%` | `+2.87%` |
| **2. Mean Embedding** | `67.57%` (25/37) | `83.78%` (31/37) | **`89.19%` (33/37)** | `91.89%` (34/37) | `0.7707` | **`0.7977`** | **`84.39%`** | `81.24%` | `+3.15%` |
| **3. Top-K Average** | `56.76%` (21/37) | `81.08%` (30/37) | `86.49%` (32/37) | `91.89%` (34/37) | `0.6899` | `0.7278` | `80.87%` | `78.37%` | `+2.51%` |
| **4. Greedy Bipartite** | `54.05%` (20/37) | `75.68%` (28/37) | `83.78%` (31/37) | `89.19%` (33/37) | `0.6619` | `0.6965` | `81.75%` | `79.82%` | `+1.93%` |
| **5. Greedy Bipartite + Bonus** | **`70.27%` (26/37)** | **`83.78%` (31/37)** | `86.49%` (32/37) | `89.19%` (33/37) | **`0.7742`** | `0.7913` | `83.95%` | `80.48%` | **`+3.47%`** |

#### B. Chiều Ngược: $\text{Found} \rightarrow \text{Lost}$ (37 truy vấn tìm trong 56 bài Lost)
| Thuật toán ghép đa ảnh (Nhóm A) | Top-1 (`Hit@1`) | Top-3 (`Hit@3`) | Top-5 (`Hit@5`) | Top-10 (`Hit@10`) | `MRR` | `NDCG@5` | TB Cặp Đúng | TB Bài Sai #1 | `Score Gap (Δ)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Max Cosine** | **`62.16%` (23/37)** | `72.97%` (27/37) | `81.08%` (30/37) | `91.89%` (34/37) | **`0.7082`** | **`0.7212`** | `83.27%` | `82.18%` | `+1.09%` |
| **2. Mean Embedding** | **`62.16%` (23/37)** | `72.97%` (27/37) | `78.38%` (29/37) | `91.89%` (34/37) | `0.7025` | `0.7048` | **`84.39%`** | `82.72%` | `+1.67%` |
| **3. Top-K Average** | `56.76%` (21/37) | `72.97%` (27/37) | `78.38%` (29/37) | `89.19%` (33/37) | `0.6742` | `0.6849` | `80.87%` | `79.58%` | `+1.29%` |
| **4. Greedy Bipartite** | `54.05%` (20/37) | **`75.68%` (28/37)** | **`83.78%` (31/37)** | `91.89%` (34/37) | `0.6696` | `0.7001` | `81.75%` | `79.64%` | **`+2.10%`** |
| **5. Greedy Bipartite + Bonus** | `59.46%` (22/37) | **`75.68%` (28/37)** | `78.38%` (29/37) | `91.89%` (34/37) | `0.6940` | `0.7003` | `83.95%` | `82.63%` | `+1.32%` |

#### C. Trung Bình Cả 2 Chiều: $\text{Bidirectional}$ (74 truy vấn)
| Thuật toán ghép đa ảnh (Nhóm A) | Top-1 (`Hit@1`) | Top-3 (`Hit@3`) | Top-5 (`Hit@5`) | Top-10 (`Hit@10`) | `MRR` | `NDCG@5` | TB Cặp Đúng | TB Bài Sai #1 | `Score Gap (Δ)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Max Cosine** | `63.51%` (47/74) | `78.38%` (58/74) | `83.78%` (62/74) | **`91.89%` (68/74)** | `0.7278` | `0.7463` | `83.27%` | `81.29%` | `+1.98%` |
| **2. Mean Embedding** | **`64.86%` (48/74)** | `78.38%` (58/74) | **`83.78%` (62/74)** | **`91.89%` (68/74)** | **`0.7366`** | **`0.7513`** | **`84.39%`** | `81.98%` | **`+2.41%`** |
| **3. Top-K Average** | `56.76%` (42/74) | `77.03%` (57/74) | `82.43%` (61/74) | `90.54%` (67/74) | `0.6821` | `0.7063` | `80.87%` | `78.98%` | `+1.90%` |
| **4. Greedy Bipartite** | `54.05%` (40/74) | `75.68%` (56/74) | **`83.78%` (62/74)** | `90.54%` (67/74) | `0.6658` | `0.6983` | `81.75%` | `79.73%` | `+2.02%` |
| **5. Greedy Bipartite + Bonus** | **`64.86%` (48/74)** | **`79.73%` (59/74)** | `82.43%` (61/74) | `90.54%` (67/74) | `0.7341` | `0.7458` | `83.95%` | `81.55%` | `+2.40%` |

### 2.3. Đánh giá, nhận xét Nhóm A (2 chiều) & Định hướng cải tiến sang Nhóm B

1. **Đánh giá các thuật toán kém hiệu quả nhất (Thuật toán tệ):**
   - **4. Greedy Bipartite** ($\text{Hit@1} = 54.05\%$ ở cả chiều $\text{Lost} \rightarrow \text{Found}$ lẫn chiều $\text{Found} \rightarrow \text{Lost}$, $\text{MRR} = 0.6658$) và **3. Top-K Average** ($\text{Hit@1} = 56.76\%$ ở cả 2 chiều, $\text{MRR} = 0.6821$) có kết quả thấp nhất.
   - **Nguyên nhân:** Phép lấy trung bình cộng làm "pha loãng" điểm số của các bài đăng có nhiều ảnh chụp ở các góc khác nhau. Khi hai bài đăng cùng một vật thể có 1 cặp ảnh chụp chính diện rất giống nhau ($s_1 = 0.85$) nhưng ảnh thứ 2 chụp mặt sau hoặc góc nghiêng chỉ đạt $s_2 = 0.55$, trung bình cộng bị kéo tụt xuống $0.70$, thấp hơn các bài nhiễu chỉ đăng 1 ảnh đạt $0.78$.
2. **Đánh giá các thuật toán hiệu quả nhất (Thuật toán tốt):**
   - **Chiều $\text{Lost} \rightarrow \text{Found}$:** **5. Greedy Bipartite + Bonus** đứng đầu tuyệt đối trên các chỉ số quan trọng nhất: $\text{Hit@1} = 70.27\%$ ($26/37$), $\text{Hit@3} = 83.78\%$ ($31/37$), $\text{MRR} = 0.7742$ và biên độ phân tách $\text{Score Gap } (\Delta) = +3.47\%$ cao nhất bảng.
   - **Chiều $\text{Found} \rightarrow \text{Lost}$:** **1. Max Cosine** và **2. Mean Embedding** đạt $\text{Hit@1} = 62.16\%$ ($23/37$), trong khi **5. Greedy Bipartite + Bonus** dẫn đầu ở $\text{Hit@3} = 75.68\%$ ($28/37$, cao hơn Max Cosine và Mean Embedding $+2.71\%$).
   - **Tổng hợp cả 2 chiều ($\text{Bidirectional}$):** **5. Greedy Bipartite + Bonus** và **2. Mean Embedding** cùng dẫn đầu $\text{Hit@1} = 64.86\%$ ($48/74$), nhưng **5. Greedy Bipartite + Bonus** vươn lên dẫn đầu tuyệt đối về $\text{Hit@3} = 79.73\%$ ($59/74$). Cơ chế lấy cặp tốt nhất $s_1$ làm điểm nền và cộng thưởng khi các cặp ảnh độc lập tiếp theo vượt ngưỡng $\tau = 0.70$ giúp thuật toán số 5 vừa không bị phạt khi có góc chụp lệch, vừa tận dụng được lợi thế đồng thuận đa góc chụp.
3. **Hạn chế của đối sánh thuần hình ảnh & Phương pháp cải thiện tiếp theo (Chuyển sang Nhóm B):**
   - Khi chỉ dùng đặc trưng hình ảnh CLIP (*Image Only*), vẫn còn tới **18/37 cặp đối chứng** bị rớt khỏi vị trí Top-1 ở ít nhất một chiều truy vấn, và khoảng cách điểm $\text{Score Gap } (\Delta)$ giữa cặp đúng với bài sai cao nhất rất hẹp (chỉ từ $+1.90\%$ đến $+2.41\%$).
   - Mô hình thị giác đơn thuần chỉ so sánh hình khối và màu sắc nên không thể phân biệt được hai đồ vật **khác chủng loại nhưng có ngoại hình tương tự** (ví dụ: *sạc laptop màu đen* hình hộp chữ nhật có điểm tương đồng ảnh rất cao với *ổ cứng di động màu đen* hoặc *ví da màu đen*), cũng như không phân biệt được hai đồ vật **cùng loại nhưng thất lạc ở hai địa điểm và thời điểm hoàn toàn khác nhau**.
   - **Giải pháp cải tiến (Nhóm B):** Kết hợp điểm hình ảnh của thuật toán tốt nhất Nhóm A với **3 nhóm đặc trưng ngữ cảnh**: (1) **Danh mục & Nhóm vật thể ($S_{\text{cat}}$)** đi kèm **Cổng ngữ nghĩa (*Semantic Gate* $\times 0.35$)** để loại bỏ các cặp khác bản chất đồ vật; (2) **Địa điểm ($S_{\text{loc}}$)** để định vị không gian thất lạc; và (3) **Thời gian ($S_{\text{time}}$)** để kiểm tra tính hợp lý về trình tự thời gian.

---

## 3. Phương Pháp Nhóm B — Công Thức Tổng Quát & Cách Tính Điểm Từng Đặc Trưng Chi Tiết

### 3.1. Công thức tổng hợp trọng số thích nghi (*Adaptive Weighted Sum*)

Hệ thống thiết lập bộ trọng số chuẩn cho 4 đặc trưng thành phần thỏa mãn $\sum w_k = 1.00$:
- **Trọng số Hình ảnh ($w_{\text{img}}$):** $0.55$ ($55\%$ — giữ vai trò tín hiệu nhận diện cốt lõi).
- **Trọng số Danh mục & Nhóm vật thể ($w_{\text{cat}}$):** $0.25$ ($25\%$ — định danh chủng loại đồ vật).
- **Trọng số Địa điểm ($w_{\text{loc}}$):** $0.12$ ($12\%$ — thu hẹp phạm vi không gian rơi/nhặt).
- **Trọng số Thời gian ($w_{\text{time}}$):** $0.08$ ($8\%$ — ưu tiên các sự kiện gần nhau về mặt thời gian).

Gọi $\mathcal{A} \subseteq \{\text{img}, \text{cat}, \text{loc}, \text{time}\}$ là tập các đặc trưng đang được kích hoạt và có dữ liệu hợp lệ (khác rỗng). Điểm tổng hợp thô $S_{\text{raw}}(L, F)$ được tính bằng trung bình có trọng số tự chuẩn hóa:

$$S_{\text{raw}}(L, F) = \frac{\sum_{k \in \mathcal{A}} w_k \cdot S_k(L, F)}{\sum_{k \in \mathcal{A}} w_k} \in [0, 1]$$

- **Giải thích dễ hiểu:** Trong thực tế, người đăng bài có thể bỏ trống ô địa điểm hoặc quên nhập giờ mất đồ. Nhờ mẫu số $\sum_{k \in \mathcal{A}} w_k$ tự động co giãn theo các trường thực sự có dữ liệu, bài đăng bị khuyết thông tin sẽ được chia lại tỷ lệ trên các trường còn lại thay vì bị cộng điểm $0$ làm tụt điểm oan.

### 3.2. Chi tiết cách tính Điểm Danh Mục ($S_{\text{cat}}$) & Cổng Ngữ Nghĩa (*Semantic Gate*)

#### Bước 1: Chuẩn hóa nhóm vật thể (*Canonical Object Group*)
Từ tiêu đề bài đăng và nhãn vật thể do DINO-X phát hiện, hệ thống đối chiếu qua từ điển đồng nghĩa để quy về nhóm vật thể chuẩn hóa $G_L, G_F$ (ví dụ: *tai nghe*, *chuột*, *bàn phím*, *ổ cứng*, *usb*, *cccd/cmnd*, *thẻ sinh viên*, *hộ chiếu*, *sạc dự phòng*, *sạc laptop*, *sạc/cáp*, *ví/bóp*, *bút/hộp bút*, *chìa khóa*...), hoặc nhận giá trị $\varnothing$ (chưa xác định rõ nhóm con) nếu bài đăng chỉ có nhãn chung chung.

#### Bước 2: Chấm điểm tương đồng Danh mục & Nhóm vật thể ($S_{\text{cat}} \in [0, 1]$)
Gọi $G_L, G_F$ lần lượt là nhóm vật thể chuẩn của bài mất và bài nhặt; $C_L, C_F$ lần lượt là danh mục lớn người dùng chọn trên giao diện. Điểm $S_{\text{cat}}(L, F)$ được phân thành **5 mức rõ ràng**:

$$S_{\text{cat}}(L, F) = \begin{cases}
1.00, & \text{nếu } G_L = G_F \neq \varnothing \text{ và } C_L = C_F \quad \text{(Trùng khớp hoàn toàn vật thể và danh mục)} \\[4pt]
0.75, & \text{nếu } G_L = G_F \neq \varnothing \text{ và } C_L \neq C_F \quad \text{(Cùng vật thể nhưng người dùng chọn lệch danh mục)} \\[4pt]
0.50, & \text{nếu } (G_L = \varnothing \text{ hoặc } G_F = \varnothing) \text{ và } C_L = C_F \quad \text{(Chưa rõ nhóm con nhưng cùng danh mục lớn)} \\[4pt]
0.15, & \text{nếu } G_L \neq \varnothing, \; G_F \neq \varnothing, \; G_L \neq G_F \text{ và } C_L = C_F \quad \text{(Cùng danh mục lớn nhưng khác vật thể)} \\[4pt]
0.00, & \text{nếu } C_L \neq C_F \text{ và } G_L \neq G_F \quad \text{(Khác hoàn toàn cả danh mục lớn lẫn vật thể)}
\end{cases}$$

#### Bước 3: Cổng Ngữ Nghĩa (*Semantic Gate* — Hệ số phạt $\gamma = 0.35$)
Khi cả hai bài đăng đều đã xác định rõ nhóm vật thể chuẩn ($G_L \neq \varnothing$ và $G_F \neq \varnothing$) nhưng **khác bản chất vật thể ($G_L \neq G_F$)** (ví dụ: một bài là *"ổ cứng"* còn bài kia là *"sạc laptop"*, hoặc một bài là *"thẻ sinh viên"* còn bài kia là *"cccd/cmnd"*), điểm tổng hợp cuối cùng $S_{\text{final}}(L, F)$ lập tức bị nhân hệ số phạt $\gamma = 0.35$:

$$S_{\text{final}}(L, F) = \gamma(G_L, G_F) \cdot S_{\text{raw}}(L, F), \quad \text{với } \gamma(G_L, G_F) = \begin{cases}
0.35, & \text{nếu } G_L \neq \varnothing, \; G_F \neq \varnothing \text{ và } G_L \neq G_F \\[4pt]
1.00, & \text{ngược lại}
\end{cases}$$

- **Tại sao cần Cổng Ngữ Nghĩa ($\times 0.35$) và chỉ áp dụng cho Danh mục?**
  - Nếu chỉ dùng phép cộng tuyến tính thông thường, một cặp bài đăng **khác loại đồ vật** nhưng có ảnh chụp màu đen giống nhau ($S_{\text{img}} = 0.85$) và rơi cùng một tòa nhà ($S_{\text{loc}} = 1.00, S_{\text{time}} = 1.00$) vẫn đạt $S_{\text{raw}} = 0.55(0.85) + 0.25(0) + 0.12(1.0) + 0.08(1.0) = 0.6675$ (xếp thứ hạng rất cao). Khi đi qua Cổng ngữ nghĩa $\gamma = 0.35$, tổng điểm bị nén xuống $0.35 \times 0.6675 = 0.2336$, loại bỏ triệt để hiện tượng ghép nhầm vật thể khác loại.
  - Cổng ngữ nghĩa chỉ áp dụng cho **Danh mục vật thể** vì chủng loại đồ vật là **ràng buộc cứng bất biến** (chiếc *USB* không bao giờ biến thành *củ sạc*), trong khi **Địa điểm** và **Thời gian** là **tín hiệu ngữ cảnh mềm** có độ sai lệch tự nhiên do trí nhớ của người mất đồ.

### 3.3. Chi tiết cách tính Điểm Địa Điểm ($S_{\text{loc}}$)

Điểm tương đồng địa điểm được tính toán trên tập từ khóa địa danh sau khi chuẩn hóa văn bản qua 2 bước:
1. **Bước 1 — Tách từ và lọc từ dừng địa giới (*Location Stopwords Filtering*):** Chuẩn hóa chuỗi địa điểm về chữ thường, tách từ và loại bỏ các hư từ/danh từ chung chỉ vị trí (*ở, tại, khu, vực, tòa, nhà, phòng, tầng, lầu, dãy, cổng, gần, trước, sau, sân, đường, trạm, xe, buýt, tp, hcm, quận, sảnh...*) để thu được tập từ khóa định danh cốt lõi $T_L$ và $T_F$. Nếu $T_L = \varnothing$ hoặc $T_F = \varnothing$ thì trả về giá trị rỗng (để công thức tổng tự động bỏ qua trọng số địa điểm).
2. **Bước 2 — Tính hệ số tương đồng Sørensen–Dice:**

$$S_{\text{loc}}(L, F) = \frac{2 \, |T_L \cap T_F|}{|T_L| + |T_F|} \in [0, 1]$$

- **Ví dụ minh họa:** Bài mất ghi *"Tòa B1 - Phòng 302"* $\rightarrow T_L = \{\text{b1}, \text{302}\}$; bài nhặt ghi *"Phòng 302 khu nhà B1"* $\rightarrow T_F = \{\text{302}, \text{b1}\}$. Số từ khóa chung là $|T_L \cap T_F| = 2$, suy ra $S_{\text{loc}} = \frac{2 \times 2}{2 + 2} = 1.00$. Nếu bài nhặt chỉ ghi *"Sảnh tòa B1"* $\rightarrow T_F = \{\text{b1}\}$, thì $S_{\text{loc}} = \frac{2 \times 1}{2 + 1} = 0.6667$.

### 3.4. Chi tiết cách tính Điểm Thời Gian ($S_{\text{time}}$)

Gọi $t_L$ và $t_F$ lần lượt là thời điểm xảy ra sự việc của bài mất và bài nhặt (quy chuẩn về múi giờ UTC). Độ lệch thời gian tính theo ngày là:

$$\Delta d = \frac{t_F - t_L}{86400} \quad (\text{ngày})$$

Điểm hợp lý về thời gian $S_{\text{time}}(L, F)$ được xác định theo hàm suy giảm mũ (*Exponential Time Decay*) với tốc độ suy giảm $\lambda = 0.05$:

$$S_{\text{time}}(L, F) = \begin{cases}
e^{-\lambda |\Delta d|}, & \text{nếu } \Delta d \ge -4.5 \text{ ngày} \quad (\text{với } \lambda = 0.05) \\[4pt]
0.10, & \text{nếu } \Delta d < -4.5 \text{ ngày}
\end{cases}$$

- **Giải thích dễ hiểu:**
  - Về nguyên tắc tự nhiên, đồ vật phải bị đánh rơi trước hoặc cùng ngày được nhặt ($\Delta d \ge 0$). Tuy nhiên, người mất đồ thường chỉ phát hiện mất sau vài ngày và ước lượng nhầm ngày rơi, nên công thức cho phép **dung sai hồi tưởng $\Delta d \ge -4.5$ ngày**.
  - Khi hai bài đăng cùng ngày ($\Delta d = 0$), điểm đạt tối đa $e^0 = 1.00$; cách nhau $2$ ngày đạt $e^{-0.10} \approx 0.9048$; cách nhau $10$ ngày đạt $e^{-0.50} \approx 0.6065$.
  - Ngược lại, nếu bài nhặt xuất hiện **trước thời điểm mất quá $4.5$ ngày** ($\Delta d < -4.5$, vi phạm trình tự nhân quả), điểm thời gian bị phạt xuống mức sàn $0.10$.

---

## 4. Kết Quả Thực Nghiệm Nhóm B — Thuật Toán Tốt Nhất Nhóm A (`5. Greedy Bipartite + Bonus`) Với 8 Tổ Hợp Tín Hiệu

Để đánh giá chính xác vai trò của từng đặc trưng ngữ cảnh, thuật toán ghép đa ảnh tốt nhất ở Nhóm A là **`5. Greedy Bipartite + Consensus Bonus`** được chạy thử nghiệm qua **8 tổ hợp tín hiệu** từ đơn lẻ đến đầy đủ:
1. **1. Image Only:** Chỉ dùng $S_{\text{img}}$ (Cơ sở đối chiếu từ Nhóm A).
2. **2. Image + Category:** Kết hợp $(w_{\text{img}}, w_{\text{cat}}) + \text{Semantic Gate } (\times 0.35)$.
3. **3. Image + Location:** Kết hợp $(w_{\text{img}}, w_{\text{loc}})$.
4. **4. Image + Time:** Kết hợp $(w_{\text{img}}, w_{\text{time}})$.
5. **5. Image + Category + Location:** Kết hợp $(w_{\text{img}}, w_{\text{cat}}, w_{\text{loc}}) + \text{Semantic Gate } (\times 0.35)$.
6. **6. Image + Category + Time:** Kết hợp $(w_{\text{img}}, w_{\text{cat}}, w_{\text{time}}) + \text{Semantic Gate } (\times 0.35)$.
7. **7. Image + Location + Time:** Kết hợp $(w_{\text{img}}, w_{\text{loc}}, w_{\text{time}})$.
8. **8. Full Model (All):** Kết hợp toàn bộ $(w_{\text{img}}, w_{\text{cat}}, w_{\text{loc}}, w_{\text{time}}) + \text{Semantic Gate } (\times 0.35)$.

### 4.1. Bảng chỉ số thực nghiệm của `5. Greedy Bipartite + Bonus` trên 8 tổ hợp (2 Chiều)

#### A. Chiều Thuận: $\text{Lost} \rightarrow \text{Found}$ (37 truy vấn tìm trong 65 bài Found)
| Tổ hợp tín hiệu (Nhóm B) | Top-1 (`Hit@1`) | Top-3 (`Hit@3`) | Top-5 (`Hit@5`) | Top-10 (`Hit@10`) | `MRR` | `NDCG@5` | TB Cặp Đúng | TB Bài Sai #1 | `Score Gap (Δ)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Image Only (Thuần hình ảnh)** | `70.27%` (26/37) | `83.78%` (31/37) | `86.49%` (32/37) | `89.19%` (33/37) | `0.7742` | `0.7913` | `83.95%` | `80.48%` | `+3.47%` |
| **2. Image + Category (Ảnh + Danh mục)** | `78.38%` (29/37) | `89.19%` (33/37) | `97.30%` (36/37) | `97.30%` (36/37) | `0.8592` | `0.8857` | `88.97%` | `85.18%` | `+3.79%` |
| **3. Image + Location (Ảnh + Địa điểm)** | `86.49%` (32/37) | `94.59%` (35/37) | `97.30%` (36/37) | `100.00%` (37/37) | `0.9052` | `0.9194` | `82.78%` | `72.97%` | `+9.81%` |
| **4. Image + Time (Ảnh + Thời gian)** | `75.68%` (28/37) | `83.78%` (31/37) | `89.19%` (33/37) | `91.89%` (34/37) | `0.8092` | `0.8253` | `84.69%` | `80.74%` | `+3.95%` |
| **5. Image + Category + Location** | `94.59%` (35/37) | **`100.00%` (37/37)** | **`100.00%` (37/37)** | **`100.00%` (37/37)** | `0.9685` | `0.9765` | `87.46%` | `76.80%` | `+10.66%` |
| **6. Image + Category + Time** | `81.08%` (30/37) | `89.19%` (33/37) | `97.30%` (36/37) | `100.00%` (37/37) | `0.8698` | `0.8933` | `89.04%` | `84.77%` | `+4.27%` |
| **7. Image + Location + Time** | `86.49%` (32/37) | `97.30%` (36/37) | `97.30%` (36/37) | `100.00%` (37/37) | `0.9189` | `0.9295` | `83.53%` | `73.94%` | `+9.58%` |
| **8. Full Model (All)** | **`97.30%` (36/37)** | **`100.00%` (37/37)** | **`100.00%` (37/37)** | **`100.00%` (37/37)** | **`0.9865`** | **`0.9900`** | `87.64%` | `76.81%` | **`+10.84%`** |

#### B. Chiều Ngược: $\text{Found} \rightarrow \text{Lost}$ (37 truy vấn tìm trong 56 bài Lost)
| Tổ hợp tín hiệu (Nhóm B) | Top-1 (`Hit@1`) | Top-3 (`Hit@3`) | Top-5 (`Hit@5`) | Top-10 (`Hit@10`) | `MRR` | `NDCG@5` | TB Cặp Đúng | TB Bài Sai #1 | `Score Gap (Δ)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Image Only (Thuần hình ảnh)** | `59.46%` (22/37) | `75.68%` (28/37) | `78.38%` (29/37) | `91.89%` (34/37) | `0.6940` | `0.7003` | `83.95%` | `82.63%` | `+1.32%` |
| **2. Image + Category (Ảnh + Danh mục)** | `72.97%` (27/37) | `91.89%` (34/37) | `97.30%` (36/37) | `100.00%` (37/37) | `0.8333` | `0.8653` | `88.97%` | `84.50%` | `+4.46%` |
| **3. Image + Location (Ảnh + Địa điểm)** | `86.49%` (32/37) | `94.59%` (35/37) | `94.59%` (35/37) | `100.00%` (37/37) | `0.9133` | `0.9160` | `82.78%` | `72.85%` | `+9.93%` |
| **4. Image + Time (Ảnh + Thời gian)** | `64.86%` (24/37) | `75.68%` (28/37) | `86.49%` (32/37) | `91.89%` (34/37) | `0.7328` | `0.7563` | `84.69%` | `81.52%` | `+3.16%` |
| **5. Image + Category + Location** | `91.89%` (34/37) | **`97.30%` (36/37)** | **`100.00%` (37/37)** | **`100.00%` (37/37)** | `0.9527` | `0.9647` | `87.46%` | `75.95%` | `+11.51%` |
| **6. Image + Category + Time** | `78.38%` (29/37) | `94.59%` (35/37) | `100.00%` (37/37) | `100.00%` (37/37) | `0.8694` | `0.9023` | `89.04%` | `83.59%` | `+5.45%` |
| **7. Image + Location + Time** | `91.89%` (34/37) | **`97.30%` (36/37)** | `97.30%` (36/37) | **`100.00%` (37/37)** | `0.9505` | `0.9530` | `83.53%` | `73.12%` | `+10.41%` |
| **8. Full Model (All)** | **`94.59%` (35/37)** | **`97.30%` (36/37)** | **`100.00%` (37/37)** | **`100.00%` (37/37)** | **`0.9662`** | **`0.9746`** | `87.64%` | `75.70%` | **`+11.94%`** |

#### C. Trung Bình Cả 2 Chiều: $\text{Bidirectional}$ (74 truy vấn)
| Tổ hợp tín hiệu (Nhóm B) | Top-1 (`Hit@1`) | Top-3 (`Hit@3`) | Top-5 (`Hit@5`) | Top-10 (`Hit@10`) | `MRR` | `NDCG@5` | TB Cặp Đúng | TB Bài Sai #1 | `Score Gap (Δ)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Image Only (Thuần hình ảnh)** | `64.86%` (48/74) | `79.73%` (59/74) | `82.43%` (61/74) | `90.54%` (67/74) | `0.7341` | `0.7458` | `83.95%` | `81.55%` | `+2.40%` |
| **2. Image + Category (Ảnh + Danh mục)** | `75.68%` (56/74) | `90.54%` (67/74) | `97.30%` (72/74) | `98.65%` (73/74) | `0.8463` | `0.8755` | `88.97%` | `84.84%` | `+4.13%` |
| **3. Image + Location (Ảnh + Địa điểm)** | `86.49%` (64/74) | `94.59%` (70/74) | `95.95%` (71/74) | `100.00%` (74/74) | `0.9092` | `0.9177` | `82.78%` | `72.91%` | `+9.87%` |
| **4. Image + Time (Ảnh + Thời gian)** | `70.27%` (52/74) | `79.73%` (59/74) | `87.84%` (65/74) | `91.89%` (68/74) | `0.7710` | `0.7908` | `84.69%` | `81.13%` | `+3.56%` |
| **5. Image + Category + Location** | `93.24%` (69/74) | **`98.65%` (73/74)** | **`100.00%` (74/74)** | **`100.00%` (74/74)** | `0.9606` | `0.9706` | `87.46%` | `76.38%` | `+11.08%` |
| **6. Image + Category + Time** | `79.73%` (59/74) | `91.89%` (68/74) | `98.65%` (73/74) | `100.00%` (74/74) | `0.8696` | `0.8978` | `89.04%` | `84.18%` | `+4.86%` |
| **7. Image + Location + Time** | `89.19%` (66/74) | `97.30%` (72/74) | `97.30%` (72/74) | `100.00%` (74/74) | `0.9347` | `0.9413` | `83.53%` | `73.53%` | `+9.99%` |
| **8. Full Model (All)** | **`95.95%` (71/74)** | **`98.65%` (73/74)** | **`100.00%` (74/74)** | **`100.00%` (74/74)** | **`0.9764`** | **`0.9823`** | `87.64%` | `76.25%` | **`+11.39%`** |

### 4.2. Đánh giá và nhận xét sự đóng góp của 8 tổ hợp tín hiệu

1. **Khi bổ sung từng đặc trưng đơn lẻ vào Hình ảnh (Tổ hợp 2, 3, 4):**
   - **4. Image + Time ($w_{\text{time}} = 0.08$):** Tăng $\text{Hit@1}$ trung bình 2 chiều từ $64.86\%$ lên **$70.27\%$** ($+5.41\%$) và $\text{Hit@5}$ lên $87.84\%$ nhờ đẩy lùi các bài đăng lệch xa ngày sự việc hoặc vi phạm trình tự nhân quả.
   - **2. Image + Category ($w_{\text{cat}} = 0.25$ kết hợp $\text{Semantic Gate } \times 0.35$):** Tăng mạnh $\text{Hit@1}$ hai chiều lên **$75.68\%$** ($+10.82\%$), đồng thời kéo $\text{Hit@3}$ từ $79.73\%$ lên **$90.54\%$** và $\text{Hit@5}$ đạt **$97.30\%$** ($72/74$). Nhờ Cổng ngữ nghĩa ($\times 0.35$) phạt trực tiếp vào tổng điểm khi $G_L \neq G_F$, toàn bộ các bài nhiễu khác loại đồ vật nhưng có hình dáng tương tự trên ảnh bị loại khỏi nhóm đầu.
   - **3. Image + Location ($w_{\text{loc}} = 0.12$):** Tạo bước nhảy lớn nhất trong các tín hiệu đơn lẻ khi đưa $\text{Hit@1}$ hai chiều lên **$86.49\%$** ($+21.63\%$), đồng thời kéo giảm điểm trung bình của bài sai cao nhất từ $81.55\%$ xuống $72.91\%$, giúp biên độ phân tách $\text{Score Gap } (\Delta)$ mở rộng gấp $4$ lần (từ $+2.40\%$ lên **$+9.87\%$**).
2. **Khi kết hợp từng cặp 2 đặc trưng ngữ cảnh với Hình ảnh (Tổ hợp 5, 6, 7):**
   - **6. Image + Category + Time** đạt $\text{Hit@1} = 79.73\%$ và $\text{Hit@5} = 98.65\%$.
   - **7. Image + Location + Time** đạt $\text{Hit@1} = 89.19\%$ và $\text{Hit@3} = 97.30\%$.
   - **5. Image + Category + Location** đạt $\text{Hit@1} = 93.24\%$ ($69/74$), $\text{Hit@3} = 98.65\%$ ($73/74$) và **$\text{Hit@5} = 100.00\%$ ($74/74$)** ở cả 2 chiều.
3. **Khi kết hợp đầy đủ tại `8. Full Model (All)`:**
   - Đạt kết quả cao nhất trên mọi thước đo: **$\text{Hit@1} = 97.30\%$ ($36/37$) ở chiều $\text{Lost} \rightarrow \text{Found}$**, **$\text{Hit@1} = 94.59\%$ ($35/37$) ở chiều $\text{Found} \rightarrow \text{Lost}$**, **$\text{Hit@1} = 95.95\%$ ($71/74$) trung bình 2 chiều**, **$\text{Hit@3} = 100.00\%$ chiều $\text{L}\rightarrow\text{F}$**, **$\text{Hit@5} = 100.00\%$ trên cả 2 chiều**, $\text{MRR} = 0.9764$, $\text{NDCG@5} = 0.9823$ và biên độ phân tách **$\text{Score Gap } (\Delta) = +11.39\%$**.

### 4.3. Bảng đối sánh 5 thuật toán tại cấu hình `8. Full Model` & Kết luận đề xuất

| Thuật toán (Nhóm A) + `8. Full Model` | `L→F Hit@1` | `L→F Hit@3` | `F→L Hit@1` | `F→L Hit@3` | `2 Chiều Hit@1` | `2 Chiều Hit@3` | `2 Chiều Hit@5` | `MRR (2 Chiều)` | `NDCG@5` | `Score Gap (Δ)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Max Cosine** | **`97.30%` (36/37)** | **`100.00%`** | **`94.59%` (35/37)** | **`97.30%`** | **`95.95%` (71/74)** | **`98.65%`** | **`100.00%`** | **`0.9764`** | **`0.9823`** | `+11.12%` |
| **2. Mean Embedding** | **`97.30%` (36/37)** | **`100.00%`** | **`94.59%` (35/37)** | **`97.30%`** | **`95.95%` (71/74)** | **`98.65%`** | **`100.00%`** | **`0.9764`** | **`0.9823`** | `+10.72%` |
| **3. Top-K Average** | **`97.30%` (36/37)** | **`100.00%`** | **`94.59%` (35/37)** | **`97.30%`** | **`95.95%` (71/74)** | **`98.65%`** | **`100.00%`** | **`0.9764`** | **`0.9823`** | `+10.89%` |
| **4. Greedy Bipartite** | `94.59%` (35/37) | **`100.00%`** | **`94.59%` (35/37)** | **`97.30%`** | `94.59%` (70/74) | **`98.65%`** | **`100.00%`** | `0.9696` | `0.9773` | `+10.88%` |
| **5. Greedy Bipartite + Bonus** | **`97.30%` (36/37)** | **`100.00%`** | **`94.59%` (35/37)** | **`97.30%`** | **`95.95%` (71/74)** | **`98.65%`** | **`100.00%`** | **`0.9764`** | **`0.9823`** | **`+11.39%`** |

- **Kết luận lựa chọn thuật toán và phương pháp đề xuất:**
  1. **Thuật toán ghép đa ảnh đề xuất:** **`5. Greedy Bipartite + Consensus Bonus`** là thuật toán duy nhất vừa đứng đầu khi chạy độc lập thuần hình ảnh ở Nhóm A ($\text{Hit@1} = 70.27\%$ chiều $\text{L}\rightarrow\text{F}$, $\text{Hit@3} = 79.73\%$ hai chiều), vừa đứng đầu khi kết hợp đa phương thức ở Nhóm B với độ chính xác Top-1 hai chiều đạt **$95.95\%$ ($71/74$)** và biên độ phân tách **$\text{Score Gap } (\Delta) = +11.39\%$ cao nhất toàn bộ thực nghiệm**.
  2. **Phương pháp kết hợp tín hiệu đề xuất:** **`8. Full Model`** với bộ trọng số $(0.55, 0.25, 0.12, 0.08)$ và Cổng ngữ nghĩa ($\gamma = 0.35$) giúp nâng tỷ lệ tìm đúng ngay vị trí Top-1 hai chiều tăng thêm **$+31.09\%$** so với thuần hình ảnh ($64.86\% \rightarrow 95.95\%$), đồng thời mở rộng khoảng cách an toàn trước các bài nhiễu gần gấp $5$ lần ($+2.40\% \rightarrow +11.39\%$).

---

## 5. Phân Tích Các Bài Viết Ghép Cặp Thất Bại (Failure Cases Analysis)

### 5.1. Sự khắc phục các trường hợp thất bại từ Nhóm A sang Nhóm B

Khi chỉ dùng điểm hình ảnh ở Nhóm A (`1. Image Only`), có **18/37 cặp đối chứng** bị trượt khỏi vị trí Top-1 ở ít nhất một chiều truy vấn (tiêu biểu như cặp `#01` *Tai nghe AirPods*, cặp `#10, #11` *USB*, cặp `#13, #14` *Ổ cứng di động*, cặp `#31` *Chìa khóa nhà* bị các bài nhiễu *Sạc laptop* hoặc *Ví da* cùng tông màu vượt điểm). Khi áp dụng **`8. Full Model`** ở Nhóm B, **15/18 cặp này đã được giải cứu hoàn toàn lên vị trí `Rank #1` ở cả 2 chiều**.

### 5.2. Phân tích 3 truy vấn duy nhất chưa đạt Top-1 tại `8. Full Model`

Trên tổng số **74 truy vấn hai chiều** của `8. Full Model`, có **71/74 truy vấn ($95.95\%$) đạt `Rank #1`**. Chỉ còn đúng **3 truy vấn ($4.05\%$)** thuộc 3 cặp bài viết dưới đây chưa đạt `Rank #1` (nhưng vẫn nằm ở **`Rank #2`** và **`Rank #4`**, đảm bảo $100\%$ nằm trong Top-5):

| Cặp GT | Chiều bị trượt & Thứ hạng | Cặp bài viết đúng (Ground Truth) | Bài đối thủ chiếm `Rank #1` | Nguyên nhân gốc rễ (Giải thích ngắn gọn) |
| :---: | :---: | :--- | :--- | :--- |
| **Cặp #34** | $\text{L}\rightarrow\text{F}$: **`Rank #2`** *(Chiều $\text{F}\rightarrow\text{L}$ đạt `Rank #1`)* | **Lost:** *"Mất thẻ sinh viên : Trần Minh Hiếu"* (`"Cổng trường PTIT"`)<br>**Found:** *"Nhặt được thẻ sinh viên"* (`"phòng thực hành tầng 3"`)<br>Điểm cặp đúng: **$0.8461$** | *"Nhặt được thẻ sinh viên"* tại `"Trường PTIT"`<br>Điểm đối thủ: **$0.8846$** | Cặp đúng có $S_{\text{img}} = 1.00, S_{\text{cat}} = 1.00$, nhưng người mất đoán rơi ở *"Cổng trường PTIT"* còn người nhặt ghi *"phòng thực hành tầng 3"* nên không trùng từ khóa địa điểm ($S_{\text{loc}} = 0.00$). Bài đối thủ cũng là thẻ SV cùng trường nhưng ghi *"Trường PTIT"* (trùng từ khóa `ptit`, $S_{\text{loc}} = 0.6667$) nên vượt lên $+0.0385$ điểm. |
| **Cặp #33** | $\text{F}\rightarrow\text{L}$: **`Rank #2`** *(Chiều $\text{L}\rightarrow\text{F}$ đạt `Rank #1`)* | **Found:** *"nhặt được thẻ sinh viên"* (`"Phòng học 602 - PTIT"`)<br>**Lost:** *"Tôi bị rơi thẻ sinh viên"* (`"phòng thực hành tầng 3"`)<br>Điểm cặp đúng: **$0.8485$** | *"Rơi thẻ sinh viên"* tại `"Phòng học 602 - PTIT"`<br>Điểm đối thủ: **$0.8757$** | Tương tự cặp #34, người mất và người nhặt ghi 2 phòng khác nhau trong trường ($S_{\text{loc}} = 0.00$). Trong khi đó, có một bài báo mất thẻ SV khác ghi địa điểm trùng khít 100% là *"Phòng học 602 - PTIT"* ($S_{\text{loc}} = 1.00$) nên được cộng tối đa điểm vị trí và chiếm `Rank #1`. |
| **Cặp #37** | $\text{F}\rightarrow\text{L}$: **`Rank #4`** *(Chiều $\text{L}\rightarrow\text{F}$ đạt `Rank #1`)* | **Found:** *"Tìm thấy thẻ CCCD bị đánh rơi trên đường Nguyễn Trãi"*<br>**Lost:** *"Làm rơi thẻ căn cước công dân gần Đại học Sài Gòn"*<br>Điểm cặp đúng: **$0.7719$** | *"Thất lạc căn cước công dân khi di chuyển tại Bình Thạnh"*<br>Điểm đối thủ: **$0.8155$** | Cặp đúng khớp hoàn hảo về ngữ cảnh ($S_{\text{cat}} = 1.00, S_{\text{loc}} = 1.00, S_{\text{time}} = 0.9971$), nhưng 2 ảnh chụp thẻ CCCD ở góc/nền khác nhau khiến điểm ảnh CLIP chỉ đạt $S_{\text{img}} = 0.5856$. Do mọi thẻ CCCD đều dùng chung một mẫu phôi quốc gia, bài đối thủ có góc chụp phôi thẻ giống hơn ($S_{\text{img}} = 0.9095$) nên đạt điểm tổng cao hơn. |

- **Quy luật chung của các ca thất bại Top-1:** Cả 3 trường hợp duy nhất không đạt `Rank #1` đều thuộc danh mục **Giấy tờ / Thẻ** (*Thẻ sinh viên* và *CCCD*), nơi các thẻ cùng loại có thiết kế phôi đồng nhất về mặt thị giác toàn cục (mô hình CLIP không đọc trực tiếp từng dòng chữ nhỏ in trên thẻ) kết hợp với việc người mất nhớ lệch phòng học làm rơi đồ.

---

## 6. Kết Luận Chung & Hướng Phát Triển Tiếp Theo

### 6.1. Kết luận chung

1. **Hiệu quả của quy trình tiền xử lý DINO-X + CLIP:** Cơ chế phát hiện vật thể tự động của DINO-X kết hợp dự phòng toàn ảnh (*Full-Image Fallback*) giúp trích xuất chính xác $262$ vùng cắt BBox trên $117/121$ bài đăng và bảo toàn $100\%$ khả năng sinh vector đặc trưng ($270$ vectors CLIP $512$ chiều chuẩn hóa $L_2$) trên toàn bộ $121$ bài đăng.
2. **Hiệu quả của thuật toán đề xuất (`5. Greedy Bipartite + Consensus Bonus` kết hợp `8. Full Model`):** Sự kết hợp giữa thuật toán ghép cặp độc lập có thưởng đồng thuận đa góc chụp với công thức trọng số thích nghi $(0.55, 0.25, 0.12, 0.08)$ và Cổng ngữ nghĩa ($\gamma = 0.35$) đã giải quyết triệt để hạn chế của phương pháp thuần thị giác — nâng độ chính xác $\text{Hit@1}$ hai chiều từ **$64.86\%$ lên $95.95\%$ ($71/74$ truy vấn)**, $\text{Hit@3}$ đạt **$98.65\%$ ($73/74$)**, **$\text{Hit@5}$ đạt tuyệt đối $100.00\%$ ($74/74$)** và mở rộng khoảng cách phân tách $\text{Score Gap } (\Delta)$ lên **$+11.39\%$**.

### 6.2. Hướng phát triển tiếp theo (Future Work)

1. **Mở rộng quy mô dữ liệu và các trường hợp biên (*Edge Cases*):**
   - Tăng quy mô bộ dữ liệu thực nghiệm lên hàng trăm bài đăng với mật độ bài nhiễu (*Distractors*) cao hơn trên mỗi danh mục.
   - Bổ sung các tình huống thực tế phức tạp: ảnh chụp thiếu sáng, bị che khuất một phần, góc chụp xiên mạnh; nhiều đồ vật cùng loại (nhiều thẻ sinh viên, nhiều chùm chìa khóa, nhiều hộp tai nghe trắng) thất lạc tại cùng một tòa nhà trong cùng một tuần; và các mô tả văn bản viết tắt, không dấu.
2. **Tích hợp nhận diện ký tự quang học (OCR) cho danh mục Giấy tờ / Thẻ:**
   - Từ phân tích 3 trường hợp thất bại ở Mục 5, hệ thống sẽ bổ sung một nhánh trích xuất văn bản (**OCR**) chuyên đọc thông tin định danh in trên bề mặt thẻ (Họ tên, Mã số sinh viên, Số cuối CCCD) khi phát hiện nhóm vật thể thuộc danh mục *Giấy tờ / Thẻ* để phân biệt tuyệt đối các thẻ có cùng phôi thiết kế.
3. **Chuẩn hóa địa điểm phân cấp theo khuôn viên (*Hierarchical Location Mapping*):**
   - Xây dựng bản đồ ánh xạ địa danh phân cấp (ví dụ: tự động nhận biết *"Phòng thực hành tầng 3"* hay *"Phòng 602"* thuộc cùng *"Trường PTIT"*) để khắc phục sai số khi người mất và người nhặt mô tả vị trí ở các cấp độ chi tiết khác nhau trong cùng một khu vực.
