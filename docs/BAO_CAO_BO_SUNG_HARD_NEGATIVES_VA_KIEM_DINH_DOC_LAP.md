# BÁO CÁO BỔ SUNG DỮ LIỆU HARD NEGATIVES VÀ KIỂM ĐỊNH ĐỘC LẬP (VALIDATION / TEST SPLIT)

---

## PHẦN 1: BỔ SUNG DỮ LIỆU HARD NEGATIVES VÀ CƠ CHẾ PHÂN BIỆT VẬT THỂ CÙNG LOẠI – CÙNG MÀU – CÙNG MẪU

### 1.1. Bản chất *Hard Negatives* và quy mô dữ liệu bổ sung

Trong bài toán đối sánh đồ thất lạc, các bài đăng nhiễu (*Negatives*) chia làm hai nhóm:
- **Nhiễu dễ (*Easy Negatives*):** Đồ vật khác chủng loại nhưng trùng màu sắc/hình khối (ví dụ: *sạc laptop đen* và *ổ cứng đen*). Nhóm này đã bị loại bỏ triệt để bởi điểm danh mục ($S_{\text{cat}}$) và Cổng ngữ nghĩa (*Semantic Gate* $\gamma = 0.35$).
- **Nhiễu khó (*Hard Negatives*):** Đồ vật **cùng danh mục, cùng nhóm vật thể chuẩn ($G_L = G_F$), cùng màu sắc và cùng mẫu mã thương mại**, nhưng là **các cá thể vật lý khác nhau ngoài thực tế**. Khi đó, đối thủ nhiễu không bị Cổng ngữ nghĩa phạt ($\gamma = 1.00$), đạt điểm danh mục tuyệt đối ($S_{\text{cat}} = 1.00$) và có điểm tương đồng hình ảnh CLIP ($S_{\text{img}}$) rất cao.

Để kiểm chứng khả năng phân biệt cá thể của hệ thống, bộ dữ liệu đã được nâng cấp từ **121 bài đăng** lên **245 bài đăng** (bổ sung mới **124 bài đăng** và **309 ảnh** tập trung vào các cụm *Hard Negatives*):

| Chỉ tiêu thống kê | Trước bổ sung | Mới bổ sung | **Sau bổ sung** | Ý nghĩa thực nghiệm đối với bài toán *Hard Negatives* |
| :--- | :---: | :---: | :---: | :--- |
| **Tổng số bài đăng (*Posts*)** | `121` bài | `+124` bài | **`245` bài** | Gồm **`116` bài Báo mất (*Lost*)** và **`129` bài Nhặt được (*Found*)**. |
| **Số cặp chuẩn (*Ground Truths*)** | `37` cặp | `+31` cặp | **`68` cặp** | Tương ứng **`136` truy vấn 2 chiều** (`68` $\text{Lost} \rightarrow \text{Found}$ và `68` $\text{Found} \rightarrow \text{Lost}$). |
| **Số bài nhiễu lẻ (*Distractors*)** | `47` bài | `+62` bài | **`109` bài** | Tăng gấp `2.32` lần số bài nhiễu độc lập (`48` Lost nhiễu, `61` Found nhiễu). |
| **Tổng số ảnh & vector CLIP** | `256` ảnh | `+309` ảnh | **`565` ảnh (`583` vectors)** | Trung bình **`2.31` ảnh/bài**, cung cấp đa góc chụp cho từng vật thể. |
| **Số đối thủ cùng loại ($G_L = G_F$) / truy vấn** | `~5.8` bài | `+7.1` bài | **`12.90` bài/truy vấn** | Mỗi truy vấn phải cạnh tranh trực tiếp với trung bình **13 vật thể cùng loại**. |
| **Điểm ảnh CLIP của *Hard Negative* cùng loại** | — | — | **TB: `82.37%` (Max: `98.17%`)** | Đối thủ cùng loại có độ giống ảnh rất cao, không thể tách nếu chỉ dùng 1 ảnh đơn lẻ. |

**Phân bổ các cụm *Hard Negatives* (Cùng loại – Cùng màu – Cùng mẫu) trong 245 bài đăng:**

| Nhóm vật thể chuẩn ($G$) | Tổng số bài | Thuộc GT | Nhiễu lẻ | Các cụm *Hard Negatives* điển hình (Cùng loại, cùng màu, cùng mẫu mã nhưng khác cá thể) |
| :--- | :---: | :---: | :---: | :--- |
| **1. Ví / Bóp (`ví/bóp`)** | **`46` bài** | `34` (17 cặp) | `12` bài | Cụm ví da nam màu đen dáng gập, cụm ví da bò màu nâu đỏ, cụm ví nữ dáng dài màu kem be. |
| **2. Điện thoại (`điện thoại`)** | **`27` bài** | `14` (7 cặp) | `13` bài | Cụm Samsung/Xiaomi/Realme lưng đen nhám và xanh nhạt, cụm iPhone trắng/ốp hồng, ốp chống sốc đen. |
| **3. Tai nghe (`tai nghe`)** | **`26` bài** | `14` (7 cặp) | `12` bài | Cụm hộp sạc AirPods trắng bóng, cụm AirPods Pro bọc vỏ silicon đen, cụm tai nghe chụp tai Sony đen. |
| **4. Ổ cứng di động (`ổ cứng`)** | **`24` bài** | `16` (8 cặp) | `8` bài | Cụm HDD WD/Toshiba/ORICO đen, cụm 3 ổ SSD SanDisk đen viền cam khác cá thể, ổ Seagate bạc. |
| **5. Chìa khóa (`chìa khóa`)** | **`23` bài** | `14` (7 cặp) | `9` bài | Cụm Smartkey Honda màu đen, cụm chùm chìa khóa gắn móc hình thú, cụm chìa khóa gắn thẻ nhựa. |
| **6. USB (`usb`)** | **`18` bài** | `10` (5 cặp) | `8` bài | Cụm USB SanDisk đen đỏ, cụm USB vỏ kim loại bạc nguyên khối, cụm USB Kingston đen/xanh. |
| **7. Thẻ SV & CCCD** | **`18` bài** | `12` (6 cặp) | `6` bài | Cụm thẻ sinh viên cùng phôi trường PTIT/Bách Khoa và cụm thẻ CCCD gắn chip cùng bố cục, màu sắc. |
| **8. Sạc laptop, Sạc dự phòng & Khác** | **`63` bài** | `22` (11 cặp) | `41` bài | Cụm sạc laptop 65W khối đen (`17` bài), pin dự phòng đen/trắng (`13` bài), củ sạc Type-C, balo, chuột đen. |

### 1.2. Kết quả thực nghiệm và 3 cơ chế phân biệt *Hard Negatives*

| Cấu hình đối sánh (Trên 245 bài, thuật toán đa ảnh `Greedy Bipartite`) | `L→F Hit@1` *(68 truy vấn)* | `F→L Hit@1` *(68 truy vấn)* | `2 Chiều Hit@1` *(136 truy vấn)* | Top-3 (`Hit@3`) | Top-5 (`Hit@5`) | Top-10 (`Hit@10`) | `MRR` | `Score Gap (Δ)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Thuần hình ảnh (`Image Only`)** | `48.53%` (33/68) | `47.06%` (32/68) | `47.79%` (65/136) | `68.38%` | `76.47%` | `86.76%` | `0.6061` | **`+0.04%`** |
| **2. Hình ảnh + Danh mục + Gate (`Image + Category`)** | `60.29%` (41/68) | `60.29%` (41/68) | `60.29%` (82/136) | `85.29%` | `92.65%` | `97.06%` | `0.7380` | **`+1.87%`** |
| **3. Đa phương thức đầy đủ (`Full Model`)** | **`94.12%` (64/68)** | **`92.65%` (63/68)** | **`93.38%` (127/136)** | **`97.79%`** | **`99.26%`** | **`100.00%`** | **`0.9603`** | **`+9.04%`** |

Hệ thống nâng độ chính xác `Hit@1` từ **`47.79%`** lên **`93.38%`** (và biên độ tách điểm $\Delta$ từ `+0.04%` lên **`+9.04%`**) trước các cụm *Hard Negatives* nhờ **3 cơ chế cốt lõi**:
- **Cơ chế 1 — Phân biệt bằng Địa điểm ($S_{\text{loc}}$) và Thời gian ($S_{\text{time}}$) cho vật thể sản xuất hàng loạt:** Khi hai đồ vật cùng mẫu mã có ngoại hình giống hệt nhau ($S_{\text{img}}$ và $S_{\text{cat}}$ ngang nhau), nơi rơi và thời điểm rơi là yếu tố tách biệt hai cá thể. *Dẫn chứng:* Ở **Cặp #67 (Ổ cứng SSD SanDisk đen viền cam tại Landmark 81)**, có 2 bài *Hard Negatives* cùng mẫu SSD SanDisk đen viền cam đạt điểm ảnh cao hơn cả bài đúng ($0.8695$ và $0.9428$ so với $0.8565$), nhưng 1 chiếc rơi ở *Đà Nẵng* và 1 chiếc rơi vào *cuối tháng 11*; nhờ $S_{\text{loc}}$ và $S_{\text{time}}$, hệ thống loại cả 2 bài nhiễu và đưa cặp đúng lên **`Rank #1` ở cả 2 chiều**. Tương tự ở **Cặp #50 (Tai nghe chụp tai Sony đen)**, bài nhiễu trùng cả địa điểm *Thư viện ĐH Bách Khoa* nhưng khác tháng rơi nên bị $S_{\text{time}}$ loại bỏ.
- **Cơ chế 2 — Ghép cặp độc lập đa góc chụp (`Greedy Bipartite` — $S_{\text{bipartite}} = \frac{1}{m}\sum_{k=1}^m s_k$):** Mỗi góc chụp của bài báo mất chỉ được ghép 1–1 với tối đa một góc chụp của bài nhặt được (Gạch Hàng/Cột). Do đó, đối thủ *Hard Negative* muốn đạt điểm cao bắt buộc phải giống đều ở **mọi góc chụp** (cả góc chính lẫn góc chụp phụ kiện, móc khóa, bề mặt vỏ), đồng thời không cộng điểm thưởng khống làm thiệt thòi các bài đúng chỉ có 1 ảnh ($m = 1$). *Dẫn chứng:* **Cặp #62 (USB SanDisk tại Phòng máy 602 PTIT)** và **Cặp #44 (Chùm chìa khóa gắn móc thú)** đều vượt qua các đối thủ cùng phòng/cùng loại để đạt **`Rank #1` ở cả 2 chiều**.
- **Cơ chế 3 — Đưa đồng thời vào `Top-2 / Top-3` khi hai vật cùng mẫu rơi tại đúng cùng một vị trí và cùng khung giờ:** Khi hai vật thể cùng mẫu bị đánh rơi tại **cùng một phòng học/cổng trường trong cùng ca học** ($S_{\text{cat}}, S_{\text{loc}}, S_{\text{time}}$ trùng khít 100%), hệ thống xếp cả hai sát nhau ở **`Rank #1` và `Rank #2`** (chênh lệch $< 1.6\%$, như **Cặp #53** AirPods tại *Phòng 401 PTIT* và **Cặp #46** Điện thoại tại *cổng ĐH Bách Khoa*), bảo đảm người dùng nhìn thấy ngay trong **`Top-3` (`Hit@3 = 97.79%`)**.

---

## PHẦN 2: PHÂN CHIA DỮ LIỆU (VALIDATION / TEST) VÀ LỰA CHỌN THAM SỐ KHÔNG DÙNG TẬP TEST

### 2.1. Quy trình phân chia dữ liệu chống rò rỉ tham số (*Zero Test-Set Leakage*)

Để bảo đảm không sử dụng Tập Test cho việc tinh chỉnh tham số, **68 cặp chuẩn (*Ground Truths*)** được chia phân tầng cân bằng 50% – 50% theo từng nhóm vật thể (*Stratified 50/50 Split*):
- **Tập Tinh Chỉnh (*Validation Set* — `Val-34`):** Gồm **`34` cặp chuẩn (`68` truy vấn 2 chiều)** phân bổ đều ở tất cả các nhóm vật thể. Tập này được dùng **độc quyền** để khảo sát và chọn ngưỡng Cổng ngữ nghĩa ($\gamma$) cùng bộ trọng số $(w_{\text{img}}, w_{\text{cat}}, w_{\text{loc}}, w_{\text{time}})$.
- **Tập Kiểm Định Độc Lập (*Hold-out Test Set* — `Test-34`):** Gồm **`34` cặp chuẩn còn lại (`68` truy vấn 2 chiều)**, tách biệt hoàn toàn với `Val-34` và được khóa kín trong suốt quá trình dò tham số. Sau khi chốt tham số từ `Val-34`, hệ thống chỉ chạy đánh giá **1 lần duy nhất** trên `Test-34`.
- *(Mọi truy vấn ở cả hai tập đều tìm kiếm trên toàn bộ bể ứng viên **245 bài đăng**, giữ nguyên 100% áp lực của **109 bài Hard Negatives**).*

### 2.2. Lựa chọn ngưỡng Semantic Gate ($\gamma$) và Trọng số trên Tập Validation (`Val-34`)

**Bước 1 — Chọn ngưỡng Cổng ngữ nghĩa ($\gamma$) trên `Val-34`:** Khi hai bài đăng khác nhóm vật thể chuẩn ($G_L \neq \varnothing, G_F \neq \varnothing$ và $G_L \neq G_F$), điểm tổng hợp bị nén theo công thức $S_{\text{final}} = \gamma \cdot S_{\text{raw}}$. Kết quả khảo sát $\gamma$ trên Tập Validation `Val-34` (với điểm cặp đúng thấp nhất $\min S_{\text{true}} = 68.92\%$):

| Ngưỡng phạt $\gamma$ | Điểm Cặp Đúng Thấp Nhất ($\min S_{\text{true}}$) | Điểm Sai Khác Loại Cao Nhất (`Full Model`) | Điểm Sai Khác Loại Cao Nhất (`Image + Category`) | Số cặp sai khác loại vượt ngưỡng hiển thị $\ge 0.30$ | Đánh giá trên Tập Validation (`Val-34`) |
| :---: | :---: | :---: | :---: | :---: | :--- |
| **$\gamma = 1.00$ *(Không phạt)*** | `68.92%` | `68.66%` | `63.76%` | `3,267` cặp | Cặp sai khác loại nhưng trùng màu và địa điểm đạt `68.66%`, sát cặp đúng (`68.92%`). |
| **$\gamma = 0.70$** | `68.92%` | `48.06%` | `44.63%` | `1,404` cặp | Phạt nhẹ, vẫn còn `1,404` cặp khác loại vượt ngưỡng hiển thị `0.30`. |
| **$\gamma = 0.50$** | `68.92%` | `34.33%` | `31.88%` | `18` cặp | Vẫn lọt `18` cặp sai khác loại có điểm ảnh và địa điểm cao vượt ngưỡng `0.30`. |
| **$\gamma = 0.35$ *(Được chọn)*** | **`68.92%`** | **`24.03%`** | **`22.31%`** | **`0` cặp (`100%` bị chặn)** | **Tối ưu trên `Val-34`:** Ép toàn bộ cặp khác loại xuống $\le 24.03\%$, chặn `100%` nhiễu khác loại. |
| **$\gamma = 0.25$** | `68.92%` | `17.16%` | `15.94%` | `0` cặp | Nén quá gắt đối với các bài đăng mô tả kèm phụ kiện trong tiêu đề. |

**Bước 2 — Chọn bộ trọng số $(w_{\text{img}}, w_{\text{cat}}, w_{\text{loc}}, w_{\text{time}})$ trên `Val-34`:** Cố định $\gamma = 0.35$ và thuật toán `Greedy Bipartite`, khảo sát các cấu hình trọng số ($\sum w_k = 1.00$) trên `Val-34` (`68` truy vấn):

| Bộ trọng số $(w_{\text{img}}, w_{\text{cat}}, w_{\text{loc}}, w_{\text{time}})$ | `Val-34` `Hit@1` | `Val-34` `Hit@3` | `Val-34` `Hit@5` | `Val-34` `MRR` | `Val-34` `NDCG@5` | `Val-34` `Score Gap (Δ)` | Đánh giá trên Tập Validation (`Val-34`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **1. Thiên lệch Hình ảnh `(0.75, 0.15, 0.06, 0.04)`** | `88.24%` (60/68) | `94.12%` | `97.06%` | `0.9192` | `0.9296` | `+7.07%` | Trọng số Địa điểm/Thời gian quá nhỏ, không tách được *Hard Negatives* cùng mẫu. |
| **2. Ưu tiên Hình ảnh cao `(0.65, 0.20, 0.10, 0.05)`** | `91.18%` (62/68) | `97.06%` | `98.53%` | `0.9456` | `0.9546` | `+8.77%` | Cải thiện thứ hạng nhưng biên độ tách điểm $\Delta$ vẫn dưới $+9.00\%$. |
| **3. Trung dung `(0.60, 0.20, 0.12, 0.08)`** | `91.18%` (62/68) | `97.06%` | `98.53%` | `0.9463` | `0.9552` | `+9.78%` | Trọng số Danh mục $0.20$ hơi thấp khi phân biệt các nhóm con cùng danh mục. |
| **4. Cân bằng Chuẩn `(0.55, 0.25, 0.12, 0.08)` *(Chọn)*** | **`92.65%` (63/68)** | **`97.06%`** | **`98.53%`** | **`0.9537`** | **`0.9606`** | **`+9.53%`** | **Đạt đỉnh tối ưu đồng thời** cả `Hit@1` (`92.65%`), `MRR` (`0.9537`) và `NDCG@5` (`0.9606`). |
| **5. Thiên lệch Ngữ cảnh `(0.35, 0.35, 0.20, 0.10)`** | `89.71%` (61/68) | `98.53%` | `100.00%` | `0.9449` | `0.9591` | `+11.82%` | Giảm ảnh xuống $35\%$ làm tụt `Hit@1` và `MRR` khi người dùng ghi địa điểm chung chung. |

$\Rightarrow$ **Khóa cứng bộ tham số từ Tập Validation (`Val-34`):** **$(w_{\text{img}} = 0.55, \; w_{\text{cat}} = 0.25, \; w_{\text{loc}} = 0.12, \; w_{\text{time}} = 0.08)$** và **$\gamma = 0.35$**.

### 2.3. Kết quả kiểm định độc lập trên Tập Hold-out Test (`Test-34`)

Áp dụng bộ tham số đã khóa cứng $(0.55, 0.25, 0.12, 0.08; \; \gamma = 0.35)$ chạy đánh giá **1 lần duy nhất** trên **Tập Test Độc Lập (`Test-34` — 34 cặp chuẩn = 68 truy vấn chưa từng xuất hiện khi chọn tham số)**:

| Tập dữ liệu đánh giá (Bể 245 bài) | Cấu hình đối sánh | `L→F Hit@1` | `F→L Hit@1` | `2 Chiều Hit@1` | Top-3 (`Hit@3`) | Top-5 (`Hit@5`) | Top-10 (`Hit@10`) | `MRR` | `NDCG@5` | `Score Gap (Δ)` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Tập Validation (`Val-34`, 68 truy vấn)** | `1. Image Only` | `50.00%` (17/34) | `55.88%` (19/34) | `52.94%` (36/68) | `72.06%` | `79.41%` | `88.24%` | `0.6443` | `0.6650` | `+0.42%` |
| **1. Tập Validation (`Val-34`, 68 truy vấn)** | **`8. Full Model`** | **`91.18%` (31/34)** | **`94.12%` (32/34)** | **`92.65%` (63/68)** | **`97.06%`** | **`98.53%`** | **`100.00%`** | **`0.9537`** | **`0.9606`** | **`+9.53%`** |
| **2. Tập Test Độc Lập (`Test-34`, 68 truy vấn)** | `1. Image Only` | `47.06%` (16/34) | `38.24%` (13/34) | `42.65%` (29/68) | `64.71%` | `73.53%` | `85.29%` | `0.5678` | `0.5978` | `-0.34%` |
| **2. Tập Test Độc Lập (`Test-34`, 68 truy vấn)** | **`8. Full Model`** | **`97.06%` (33/34)** | **`91.18%` (31/34)** | **`94.12%` (64/68)** | **`98.53%`** | **`100.00%`** | **`100.00%`** | **`0.9669`** | **`0.9753`** | **`+8.54%`** |
| **3. Toàn Bộ Tập Mở Rộng (`Full-68`, 136 truy vấn)** | `1. Image Only` | `48.53%` (33/68) | `47.06%` (32/68) | `47.79%` (65/136) | `68.38%` | `76.47%` | `86.76%` | `0.6061` | `0.6314` | `+0.04%` |
| **3. Toàn Bộ Tập Mở Rộng (`Full-68`, 136 truy vấn)** | **`8. Full Model`** | **`94.12%` (64/68)** | **`92.65%` (63/68)** | **`93.38%` (127/136)** | **`97.79%`** | **`99.26%`** | **`100.00%`** | **`0.9603`** | **`0.9680`** | **`+9.04%`** |

- **Kết luận:** Trên **Tập Test Độc Lập (`Test-34`)**, dù các bài *Hard Negatives* kéo độ chính xác thuần hình ảnh (`Image Only`) xuống `42.65%` (`Score Gap Δ = -0.34%`), mô hình `8. Full Model` với bộ tham số khóa cứng từ Tập Validation vẫn đạt **`Hit@1 = 94.12%` (`64/68`, chiều $\text{L}\rightarrow\text{F}$ đạt `97.06%`)**, **`Hit@3 = 98.53%` (`67/68`)**, **`Hit@5 = 100.00%` (`68/68`)** và **`MRR = 0.9669`**. Kết quả trên Tập Test (`94.12%`) cao tương đương Tập Validation (`92.65%`), chứng minh bộ trọng số $(0.55, 0.25, 0.12, 0.08)$ và ngưỡng $\gamma = 0.35$ hoàn toàn không bị quá khớp (*Overfitting*).
