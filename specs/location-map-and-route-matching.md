# Định Vị, Bản Đồ & Đối Chiếu Lộ Trình Thất Lạc (Point-to-Segment Route Matching)

- **Ngày tạo:** 2026-11-21
- **Phạm vi (Scope):** `fullstack`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
1. **Thiếu tọa độ thực tế và công cụ chọn điểm trực quan trên bản đồ:**
   - Hiện tại khi đăng bài (`CreatePostForm.jsx`), người dùng chỉ nhập chuỗi chữ `location_name`, bảng `posts` chưa lưu tọa độ `(latitude, longitude)`, bán kính nghi ngờ rơi `radius_meters` hay danh sách các điểm mốc trên quãng đường di chuyển `route_points`.
2. **Đặc thù khác biệt giữa người Nhặt đồ (`FOUND`) và người Mất đồ (`LOST`):**
   - Người nhặt đồ (`FOUND`) luôn biết chính xác **1 vị trí nhặt duy nhất**.
   - Người mất đồ (`LOST`) thường nhớ **1 khu vực kèm bán kính sai số** (`radius_meters`) hoặc chỉ nhớ **một lộ trình từ 2 đến 5 điểm mốc** đã đi qua mà không rõ rơi ở đoạn nào.
3. **So khớp vị trí trên lộ trình (Point-to-Segment Matching):**
   - Nếu chỉ đo khoảng cách từ điểm nhặt $F$ tới từng điểm mốc $P_i$, hệ thống sẽ bỏ sót trường hợp $F$ nằm giữa đoạn đường $P_1 P_2$ dài hàng km. Cần thuật toán chiếu vuông góc từ điểm $F$ xuống từng đoạn thẳng $P_i P_{i+1}$.

### Mục tiêu cần đạt (Goals):
- [x] **Bước 1 — Database & Model (`posts`):**
  - Bổ sung vào bảng `posts` các cột:
    - `latitude` (`Float`, nullable): Vĩ độ đại diện chính (luôn bằng `route_points[0].latitude`).
    - `longitude` (`Float`, nullable): Kinh độ đại diện chính (luôn bằng `route_points[0].longitude`).
    - `radius_meters` (`Float`, server_default `300.0`): Bán kính khoanh vùng hoặc bề rộng hành lang nghi ngờ rơi dọc theo lộ trình.
    - `route_points` (`JSONB`, nullable): Mảng từ 1 đến tối đa 5 điểm `[{"order": 1, "latitude": ..., "longitude": ..., "note": "..."}]`.
  - Tạo migration bằng `alembic revision --autogenerate -m "add_route_points_and_radius_to_posts"` và nâng cấp DB.
- [x] **Bước 2 — Thuật toán Point-to-Segment (`app/ai/matching/scorer.py` & TDD):**
  - Cài đặt thuật toán chiếu vuông góc từ điểm nhặt $F(\text{lat}_F, \text{lng}_F)$ xuống đoạn thẳng $AB$ quy đổi ra hệ tọa độ phẳng đơn vị **mét** (lấy $A$ làm gốc $(0,0)$, $1^\circ \text{lat} \approx 111320\text{m}$, $1^\circ \text{lng} \approx 111320 \times \cos(\text{lat}_A)\text{m}$), có xử lý suy biến khi $A \equiv B$.
  - Tính khoảng cách ngắn nhất $d_{\min} = \min_{i=1..n-1} d(F, P_i P_{i+1})$ (hoặc $d(F, P_1)$ nếu lộ trình chỉ có 1 điểm).
  - Xác định khớp vị trí khi $d_{\min} \le \text{radius\_meters}$ và tích hợp quy đổi điểm vào `compute_location_score` (có fallback về Sorensen-Dice cho các bài đăng cũ chỉ có `location_name`).
- [x] **Bước 3 — Backend Schemas, Services & REST API:**
  - Mở rộng `POST /api/posts` nhận thêm `latitude`, `longitude`, `radius_meters`, `route_points` (JSON string trong `FormData`).
  - Thêm `PUT /api/posts/{post_id}/location` để cập nhật tọa độ/lộ trình cho bài đăng.
  - Thêm `GET /api/posts/map` trả về danh sách bài đăng `active` có tọa độ để vẽ lên Bản đồ tổng (lọc theo `post_type`, `category_id`, `search`).
  - Thêm `GET /api/posts/{post_id}/route-matches` trả về lộ trình của bài đăng kèm danh sách bài đăng đối ứng khớp vị trí/lộ trình ($d_{\min} \le \text{radius\_meters}$), sắp xếp ưu tiên theo $d_{\min}$ tăng dần.
- [x] **Bước 4 — Tích hợp Leaflet & Reverse Geocoding (`frontend/src/api.js`):**
  - Cài đặt `leaflet` ở Frontend.
  - Thêm `reverseGeocode(lat, lng)` gọi Nominatim API (`https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=...&lon=...&accept-language=vi`) và các hàm API bản đồ tập trung tại `frontend/src/api.js`.
- [x] **Bước 5 — Component `MapPicker` trong Form Đăng bài (`CreatePostForm.jsx`):**
  - Lấy GPS hiện tại 1 lần duy nhất (`navigator.geolocation.getCurrentPosition`) khi mở bản đồ hoặc bấm *"Vị trí của tôi"* (fallback về tọa độ trung tâm mặc định nếu từ chối quyền).
  - Chế độ `FOUND`: Chỉ chấm 1 điểm duy nhất.
  - Chế độ `LOST`: Chuyển đổi giữa **Chế độ 1 (1 điểm + vòng tròn bán kính `Circle`)** và **Chế độ 2 (Lộ trình 2–5 điểm nối `Polyline` đánh số `1..5`, có nút xóa điểm cuối & chọn lại)**.
  - Tự động điền ô địa chỉ (`location_name` / `addressText`) qua Reverse Geocoding khi chọn điểm chính.
- [x] **Bước 6 — Trang Bản đồ tổng & Đối chiếu lộ trình (`MapExplorer.jsx` & `App.jsx`):**
  - Hiển thị 1 Marker đại diện duy nhất cho mỗi bài đăng trên bản đồ tổng (Đỏ: `LOST`, Xanh lá: `FOUND`, Xanh dương: GPS của tôi).
  - Khi click vào Marker: Mở khung chi tiết bài đăng, vẽ `Circle` (nếu 1 điểm) hoặc `Polyline` `1 -> 2 -> ... -> n` (nếu nhiều điểm), đồng thời hiển thị danh sách bài đối ứng khớp lộ trình kèm khoảng cách thực tế $d_{\min}$ (mét).

### Những gì KHÔNG làm (Non-goals):
- Không sử dụng WebSocket hay theo dõi vị trí thời gian thực (`watchPosition`).
- Không yêu cầu Google Maps API Key trả phí.

---

## 2. Thiết Kế Kỹ Thuật (Technical Design)

### 2.1. Cấu trúc Dữ liệu Vị trí (`RoutePoint` & `Post`)
```json
{
  "post_type": "lost",
  "latitude": 10.7721,
  "longitude": 106.6579,
  "location_name": "268 Lý Thường Kiệt, Phường 14, Quận 10, TP.HCM",
  "radius_meters": 300.0,
  "route_points": [
    { "order": 1, "latitude": 10.7721, "longitude": 106.6579, "note": "Cổng 1 ĐH Bách Khoa" },
    { "order": 2, "latitude": 10.7755, "longitude": 106.6620, "note": "Ngã tư Lý Thường Kiệt - Tô Hiến Thành" }
  ]
}
```
- Quy tắc bất biến: `latitude = route_points[0].latitude`, `longitude = route_points[0].longitude`.
- Với `post_type == "found"`: `len(route_points) == 1`.
- Với `post_type == "lost"`: `1 <= len(route_points) <= 5`.

### 2.2. Công thức Toán học Point-to-Segment (Đơn vị: mét)
Cho điểm nhặt $F(\text{lat}_F, \text{lng}_F)$ và đoạn thẳng $AB$ với $A(\text{lat}_A, \text{lng}_A), B(\text{lat}_B, \text{lng}_B)$:
1. Quy đổi sang tọa độ phẳng gốc $A(0,0)$:
   - $k_{\text{lat}} = 111320.0$
   - $k_{\text{lng}} = 111320.0 \times \cos(\text{radians}(\text{lat}_A))$
   - $B_x = (\text{lng}_B - \text{lng}_A) \cdot k_{\text{lng}},\quad B_y = (\text{lat}_B - \text{lat}_A) \cdot k_{\text{lat}}$
   - $F_x = (\text{lng}_F - \text{lng}_A) \cdot k_{\text{lng}},\quad F_y = (\text{lat}_F - \text{lat}_A) \cdot k_{\text{lat}}$
2. Hệ số chiếu vuông góc $t \in [0, 1]$:
   - Nếu $B_x^2 + B_y^2 < 10^{-9}$: $t = 0.0$
   - Ngược lại: $t = \max\left(0.0,\ \min\left(1.0,\ \frac{F_x B_x + F_y B_y}{B_x^2 + B_y^2}\right)\right)$
3. Tọa độ hình chiếu $H(t B_x, t B_y)$ và khoảng cách:
   - $d(F, AB) = \sqrt{(F_x - H_x)^2 + (F_y - H_y)^2}$

---

## 3. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Bước 1 (Spec & DB Migration):** Tạo spec này, cập nhật `backend/app/models/post.py`, tạo và chạy Alembic migration bổ sung `latitude`, `longitude`, `radius_meters`, `route_points`.
- [x] **Bước 2 (TDD Point-to-Segment):** Viết unit test trong `backend/tests/test_matching_scorer.py` (RED) và cài đặt hàm tính khoảng cách Point-to-Segment trong `backend/app/ai/matching/scorer.py` (GREEN).
- [x] **Bước 3 (Backend Schemas, Services & Routes):** Cập nhật `schemas/post.py`, `services/post_service.py`, `api/routes/posts.py` và `services/matching_service.py`.
- [x] **Bước 4 (Frontend Map SDK & API Client):** Cài `leaflet`, thêm `reverseGeocode` và các hàm gọi API bản đồ trong `frontend/src/api.js`.
- [x] **Bước 5 (Frontend MapPicker trong CreatePostForm):** Xây dựng component chọn điểm/lộ trình `frontend/src/components/MapPicker.jsx` và tích hợp vào `CreatePostForm.jsx`.
- [x] **Bước 6 (Frontend MapExplorer & Verification Gates):** Xây dựng trang bản đồ tổng & đối chiếu lộ trình `frontend/src/components/MapExplorer.jsx`, gắn vào `App.jsx` và chạy kiểm định `make lint`, `make test`, `npm run lint`.

---

## 4. Hướng Dẫn Sử Dụng & Thử Nghiệm Nhanh (Usage Guide)

### 4.1. Khởi chạy hệ thống
1. **Backend FastAPI (`http://localhost:8000`):**
   ```powershell
   cd backend
   .\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
   ```
2. **Frontend React + Vite (`http://localhost:5173`):**
   ```powershell
   cd frontend
   npm run dev
   ```

### 4.2. Các kịch bản demo trực tiếp trên giao diện
1. **Đăng bài mới kèm chọn vị trí / lộ trình trên bản đồ (Tab 1 — `Đăng Tin Mới`):**
   - Chọn **Tôi nhặt được (`FOUND`)**: Click lên bản đồ sẽ đặt **1 ghim xanh lá duy nhất** và tự động gọi Nominatim Reverse Geocoding điền địa chỉ tiếng Việt vào ô *Địa điểm*.
   - Chọn **Tôi bị mất đồ (`LOST`)**:
     - *Chế độ 1 (1 điểm + Bán kính)*: Click đặt 1 ghim đỏ và kéo thanh trượt bán kính `100m – 2000m` (mặc định `300m`) để vẽ vòng tròn `Circle`.
     - *Chế độ 2 (Đi qua quãng đường 2 – 5 điểm mốc)*: Click liên tiếp từ 2 đến 5 điểm để vẽ lộ trình đánh số `1 -> 2 -> ... -> 5` nối bằng đường `Polyline`.
2. **Xem Bản đồ tổng & Đối chiếu lộ trình Point-to-Segment (Tab 2 — `Bản Đồ & Đối Chiếu Lộ Trình`):**
   - Trên bản đồ tổng, mỗi bài đăng chỉ hiển thị **1 Marker đại diện duy nhất** (Đỏ = `LOST`, Xanh lá = `FOUND`, Xanh dương = Vị trí GPS hiện tại của tôi).
   - Khi click vào 1 Marker bài đăng:
     - Bản đồ tự động bung vòng tròn `Circle` (nếu bài đăng có 1 điểm) hoặc đường nối `Polyline 1 -> n` (nếu bài đăng có lộ trình nhiều điểm).
     - Khung bên phải hiển thị danh sách **Bài đối ứng khớp vị trí / lộ trình** có khoảng cách chiếu vuông góc $d_{\min} \le \text{radiusMeters}$, sắp xếp theo $d_{\min}$ từ nhỏ đến lớn.
     - Bấm nút **"So trên bản đồ"** ở bất kỳ bài đối ứng nào để đánh dấu và đối chiếu trực quan ngay trên bản đồ.
   - **Gắn tọa độ cho 245 bài đăng cũ trong Database:** Tích chọn ô *"Hiển thị cả bài đăng cũ chưa có tọa độ trong danh sách để gắn vị trí"*, chọn một bài cũ rồi bấm **"Gắn tọa độ GPS"** để chấm điểm hoặc vẽ lộ trình 2–5 điểm cho bài đó.

---

## 5. Bằng Chứng Kiểm Định (Verification Evidence)

### Lệnh chạy:
```powershell
cd backend; .\.venv\Scripts\ruff.exe check app/ tests/; .\.venv\Scripts\ruff.exe format --check app/ tests/; .\.venv\Scripts\pytest.exe tests/
cd frontend; npm run lint
```

### Kết quả thực tế:
```text
All checks passed!
62 files left unchanged
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-9.1.1, pluggy-1.6.0
rootdir: D:\Đồ án\dino-x\backend
configfile: pyproject.toml
plugins: anyio-4.15.0
collected 24 items

tests\test_batch_process.py ......                                       [ 25%]
tests\test_dino_client_providers.py ....                                 [ 41%]
tests\test_matching_scorer.py ..........                                 [ 83%]
tests\test_post_upload_pipeline.py ...                                   [ 95%]
tests\test_smoke.py .                                                    [100%]

======================== 24 passed, 1 warning in 3.50s ========================

> frontend@0.0.0 lint
> oxlint
Found 3 warnings and 0 errors.
Finished in 108ms on 10 files with 104 rules using 8 threads.
```
