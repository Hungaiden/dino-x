# Kế Hoạch Khắc Phục 16 Nhóm Lỗi Toàn Diện — Nhánh `fix/audit-findings` (Codex-Ready Plan)

- **Ngày lập:** 2026-12-05
- **Nhánh mục tiêu:** `fix/audit-findings` (base commit `535604c` — `Merge pull request #20 from Hungaiden/feat/architechture`)
- **Phạm vi:** Fullstack (`backend/`, `frontend/`, `backend/gdino_service/`, `backend/ocr_service/`, `docker-compose.yml`, `frontend/nginx.conf`, root scripts & config)
- **Trạng thái baseline hiện tại:**
  - `git status`: sạch (`535604c`).
  - Backend `ruff check app/ tests/`: PASS; `pytest -q tests/`: `123 passed`.
  - Backend `alembic heads`: `d67750630f27` — **NHƯNG Supabase DB live đang đứng ở revision `f4dc9972233e`** (`alembic current` hiện lỗi `Can't locate revision identified by 'f4dc9972233e'`).
  - Frontend `npm run lint` (`oxlint`): 0 errors, **11 warnings**; `npm run build`: PASS.

---

## 0. Quy Tắc Bắt Buộc Cho Codex Trước Khi Sửa Code

1. **Tuân thủ `AGENTS.md`:**
   - Ranh giới kiến trúc: `app/api/` chỉ validate input/output và gọi `app/services/`; không viết raw SQL hay xử lý ảnh trong router. Frontend gọi API qua `frontend/src/api/client.js`.
   - **TDD bắt buộc (RED → GREEN):** Mỗi nhóm lỗi sửa ở Backend phải có unit test tái hiện lỗi trước khi fix.
   - **Cổng kiểm định cuối mỗi đợt:**
     - Backend: `ruff check app/ tests/ ocr_service/ gdino_service/`, `ruff format --check app/`, `pytest -q tests/`
     - Frontend: `npm run lint` (mục tiêu sau Đợt 5: `0 errors, 0 warnings`), `npm run build`
     - Docker: `docker compose config -q`
2. **Các bất biến TUYỆT ĐỐI KHÔNG ĐƯỢC LÀM HỎNG (Guardrails):**
   - **Chính sách MSSV (`student_card`):** File `backend/tests/test_card_ocr_parser.py` kiểm thử rõ rằng `mask_card_number("2110456", "student_card") == "2110456"` (MSSV trên thẻ sinh viên **không** bị mask trong JSON để sinh viên tìm đồ). Chỉ che CCCD/CMND, PAN ngân hàng, CVV/CVC, MRZ, hạn thẻ ngân hàng `MM/YY`.
   - **Tương thích ngược bài đăng đồ thường cũ (non-card):** Toàn bộ bài đăng cũ trên Supabase lưu URL công khai (`https://...`) trong `post_images.original_url` và `blurred_url = NULL`. Không được làm trắng ảnh của các bài đồ thường cũ (chỉ chặn ảnh gốc khi bài/ảnh thuộc nhóm thẻ giấy tờ đang `pending`/`processing` hoặc chưa có bản đã che).
   - **Tương thích `MagicMock` unit tests:** Khi dùng `SELECT ... FOR UPDATE` trong `matching_service.py`, chỉ gắn `.with_for_update()` khi `isinstance(db, Session)` (tránh làm hỏng các unit test dùng `MagicMock()` cho `db`).
   - **Tương thích Supabase DB live (revision `f4dc9972233e`):** Migration `f4dc9972233e` phải **idempotent** (`IF NOT EXISTS` / kiểm tra `pg_constraint` & `pg_indexes`), tuyệt đối không `DROP` cột/index đang tồn tại trên Supabase (`users.token_version`, `ix_object_embeddings_image_embedding_hnsw`, `uq_users_email_lower`, `uq_post_reports_pending_post_reporter`, `posts.is_hidden_by_admin`, `match_results.claimed_at`).
   - **Môi trường Windows:** Workspace nằm ở đường dẫn có dấu tiếng Việt (`D:\Đồ án\dino-x`). Không sửa file `.env` / `backend/.env` và tuyệt đối không commit chúng. Trên PowerShell 5.1 dùng `;` thay cho `&&`.

---

## 🔴 P0 — CẤP THIẾT NHẤT (Bảo mật, Rò rỉ PII, Crash ứng dụng)

---

### Lỗi #1 — Rò rỉ ảnh CCCD / thẻ ngân hàng / thẻ SV gốc chưa làm mờ & EXIF / đa thẻ

#### Trạng thái hiện tại
1. `backend/app/services/matching_service.py:1265` (`get_my_matches`):
   - Trả trực tiếp `img_urls = [img.original_url for img in cp_imgs if img.original_url]`, bỏ qua hoàn toàn `resolve_public_image_url(img)`. Người gửi claim 1 chiều nhận thẳng ảnh gốc chưa che.
2. `backend/app/ai/privacy/card_redactor.py:50-80` (`resolve_public_image_url`, `resolve_public_crop_url`):
   - Khi `blurred_url` là `None`, luôn fallback về `original_url` / `crop_image_url`. Trong cửa sổ `run_async=true` (khi ảnh thẻ đang `pending`/`processing`) hoặc khi bước blur thất bại, API công khai lộ thẳng ảnh thẻ gốc.
3. `backend/app/services/detection_service.py:230-240`:
   - Chỉ gọi `ocr_service.redact_image_safely()` khi `(processed + skipped + empty_skipped) > 0`. Nếu OCR microservice lỗi (`failed > 0`), bước blur bị bỏ qua hoàn toàn.
4. `backend/app/ai/privacy/card_redactor.py:778-875` (`redact_card_on_full_image`) & `backend/app/ai/crop/cropper.py:21-54`:
   - `redact_card_on_full_image` copy nguyên khối `orig_exif` vào ảnh blurred JPEG công khai (`save_kwargs["exif"] = preserve_exif`) → nguy cơ lộ GPS & EXIF IFD1 thumbnail chưa che.
   - `crop_image_bbox()` và `redact_card_on_full_image()` không gọi `ImageOps.exif_transpose()`, trong khi Grounding DINO (OpenCV/mmcv) tự transpose theo EXIF → lệch tọa độ cắt và lệch vùng làm mờ trên ảnh dọc chụp bằng điện thoại.
   - Vòng lặp `for item in card_items:` ở `card_redactor.py:794-852` dùng `return None, 0` thay vì `continue` khi 1 card item có 0 vùng nhạy cảm → ảnh có 2 thẻ bị hủy làm mờ toàn bộ.
5. `backend/app/ai/privacy/card_redactor.py` (`classify_sensitive_ocr_boxes`):
   - Chưa gộp các box số PAN ngân hàng 13–19 chữ số bị OCR tách thành nhiều box thẳng hàng; chưa che CVV 4 chữ số (Amex) và MSSV có dấu gạch nối.

#### Cách khắc phục chi tiết
1. **`backend/app/ai/privacy/card_redactor.py`:**
   - Thêm helper `is_card_post_context(title, description, category_name)` (tái sử dụng `is_card_candidate` từ `card_parser.py`).
   - Cập nhật `resolve_public_image_url(img, *, include_raw=False, is_card_post=False)` và `resolve_public_crop_url(obj, parent_image=None, *, is_card_post=False)`:
     - Nếu `include_raw=True`: trả `original_url`.
     - Nếu có `blurred_url`: trả `blurred_url`.
     - Nếu `is_card_post=True` và `img.processing_status in (pending, processing, failed)` (chưa có `blurred_url`): **trả `None`** (giữ kín ảnh thẻ gốc, không fallback `original_url`!).
     - Nếu `is_card_post=False` (bài đồ thường cũ/mới): trả `original_url` bình thường (giữ tương thích ngược 100% bài đồ thường cũ).
   - Trong `redact_card_on_full_image()`:
     - Luôn gọi `ImageOps.exif_transpose(raw_pil).convert("RGB")` ngay từ đầu.
     - **Tuyệt đối không** truyền `exif=` khi `.save()` ảnh blurred JPEG (xóa sạch toàn bộ EXIF/GPS/thumbnail).
     - Đổi 3 chỗ `return None, 0` trong vòng lặp `for item in card_items:` thành `continue`; chỉ trả `None, 0` sau vòng lặp nếu `total_redacted == 0`.
   - Trong `classify_sensitive_ocr_boxes()`:
     - Thêm quy tắc gộp các OCR box toàn số nằm cùng hàng ngang (chênh lệch tâm Y nhỏ) nếu tổng chuỗi ghép là 13–19 chữ số (PAN ngân hàng tách box).
     - Mở rộng nhận diện CVV/CVC 3–4 chữ số và MSSV có gạch nối.
2. **`backend/app/ai/crop/cropper.py`:**
   - Gọi `ImageOps.exif_transpose(img)` trước khi tính kích thước & crop theo `bbox`.
3. **`backend/app/services/matching_service.py`:**
   - Trong `get_my_matches()` (`:1265`) và `get_post_matches()`: truyền `is_card_post=is_card_post_context(...)` vào `resolve_public_image_url(img, is_card_post=...)` và `resolve_public_crop_url(...)`.
4. **`backend/app/services/post_service.py`:**
   - Trong `list_posts()`, `get_post_detail()`, `get_map_posts()`, `get_post_route_matches()`: tính `is_card_post` và truyền vào `resolve_public_image_url` / `resolve_public_crop_url`.
5. **`backend/app/services/detection_service.py` & `backend/app/services/ocr_service.py`:**
   - Ở `detection_service.py:230-240`: gọi `redact_image_safely()` khi `(processed + skipped + empty_skipped + failed) > 0` HOẶC bài là `is_card_post` (đảm bảo kể cả khi OCR fail vẫn chạy được bước che/blur bằng fallback/QR/barcode).
   - Mở rộng `ocr_service.backfill_card_blur()` để quét cả ảnh của bài thẻ chưa có bản ghi `CardOCRResult`.

#### Test bắt buộc (TDD)
- `get_my_matches()` trả `blurred_url` thay vì `original_url`, và trả `[]` khi bài thẻ đang `pending`/`processing`.
- `resolve_public_image_url()` trả `None` cho bài thẻ đang `pending`/`processing`, nhưng vẫn trả `original_url` cho bài đồ thường (`is_card_post=False`).
- `redact_card_on_full_image()` xóa sạch EXIF (`img.info.get("exif") is None`), đúng tọa độ khi ảnh JPEG có EXIF Orientation = 6, và không abort khi ảnh có 2 thẻ mà 1 thẻ không có vùng nhạy cảm.
- `classify_sensitive_ocr_boxes()` bắt được PAN ngân hàng tách thành 4 box `4111` `2222` `3333` `4444`.

---

### Lỗi #2 — Lộ PII nhạy cảm dạng text qua JSON công khai (MRZ, CVV, hạn thẻ, PAN)

#### Trạng thái hiện tại
- `backend/app/ai/ocr/card_parser.py:449-475` (`sanitize_raw_ocr_text`):
  - Không che dòng **MRZ mặt sau CCCD** (`IDVNM...<<<...`, chứa chuỗi 22 chữ số gồm 12 số CCCD liền kề số định danh) vì regex `\d{12}` có lookaround `(?<!\d)...(?!\d)`.
  - Không che **CVV/CVC/CSC** (`CVV: 123`, `CVC 4567`).
  - Không che **hạn thẻ ngân hàng (`MM/YY`, `MM/YYYY`)** dù đã che trên ảnh.
  - Chỉ che PAN đúng 16 chữ số, bỏ sót PAN 13–15 và 17–19 chữ số; bỏ sót số CCCD có dấu cách/chấm (`079 201 001 234`).
- `GET /api/posts/{id}` và `GET /api/ocr/posts/{id}` trả `raw_ocr_text` và `extracted_metadata["lines"]` công khai.

#### Cách khắc phục chi tiết
1. **`backend/app/ai/ocr/card_parser.py`:**
   - Trong `sanitize_raw_ocr_text(raw_text, *, card_type=None)`:
     - Thay toàn bộ dòng khớp pattern MRZ (chứa `<<` hoặc bắt đầu `IDVNM` / `P<VNM` / `I<`) bằng `[MRZ REDACTED]`.
     - Che `CVV`/`CVC`/`CSC`/`CID` + 3–4 chữ số thành `\1 ***`.
     - Che chuỗi PAN 13–19 chữ số (cho phép khoảng trắng/gạch nối xen giữa) bằng `**** **** **** <4 số cuối>`.
     - Che số CCCD/CMND 9 hoặc 12 chữ số kể cả khi có dấu cách/chấm/gạch nối xen giữa (trừ khi `card_type == "student_card"` để giữ MSSV).
     - Nếu `card_type == "bank_card"`: che mọi mẫu `MM/YY` hoặc `MM/YYYY` thành `**/**`.
   - Áp dụng `sanitize_raw_ocr_text` cho từng dòng trong `extracted_metadata["lines"]` trước khi lưu/trả JSON; khi `card_type == "bank_card"`, đặt `birth_or_expiry = None` trong output công khai (hoặc mask `**/**`) và không đưa hạn thẻ plaintext vào `auto_description`.
   - **Giữ nguyên:** `mask_card_number(val, "student_card")` vẫn trả nguyên MSSV (đảm bảo `test_card_ocr_parser.py` pass).

#### Test bắt buộc (TDD)
- Kiểm tra `sanitize_raw_ocr_text()` với chuỗi MRZ CCCD Việt Nam (`IDVNM0792010012349<<<<<<<<<<<<`), `CVV: 842`, PAN 15/16/19 số, `08/28` trên `bank_card`, CCCD có khoảng trắng `079 201 001 234`, và xác nhận MSSV trên `student_card` vẫn giữ nguyên.

---

### Lỗi #3 — Stored XSS trên trang bản đồ `/map`

#### Trạng thái hiện tại
- `frontend/src/pages/MapRoutePage.jsx:132`: `m.bindTooltip(`${p.post_type === 'lost' ? '[Mất]' : '[Nhặt]'} ${p.title}`, ...)`
- `frontend/src/pages/MapRoutePage.jsx:180`: `.bindTooltip(`Mốc ${idx + 1}${pt.note ? `: ${pt.note}` : ''}`)`
- Leaflet gán string truyền vào `bindTooltip` thẳng vào `innerHTML` mà không escape → kẻ tấn công đặt tiêu đề `<img src=x onerror="fetch(...)">` sẽ thực thi JS và đánh cắp `localStorage.timlai_access_token`.

#### Cách khắc phục chi tiết
- Trong `frontend/src/pages/MapRoutePage.jsx`:
  - Tạo helper:
    ```js
    const createSafeTooltipNode = (text) => {
      const el = document.createElement('span');
      el.textContent = text;
      return el;
    };
    ```
  - Thay toàn bộ các lời gọi `.bindTooltip(string)` chứa dữ liệu người dùng (`p.title`, `pt.note`, đối chiếu...) sang `.bindTooltip(createSafeTooltipNode(...))`.

#### Test bắt buộc
- Kiểm tra bằng `npm run lint` + `npm run build` và xác minh không còn truyền raw template string chứa `title`/`note` vào `bindTooltip` ở toàn bộ `frontend/src/`.

---

### Lỗi #4 — API AI / OCR / Backfill / Evaluate thiếu Auth & RBAC

#### Trạng thái hiện tại
- `backend/app/api/routes/detection.py:13-113`: `/process-post/{id}`, `/process-image/{id}`, `/backfill`, `/stats`, `/feed` hoàn toàn không có auth; `/feed` trả cả bài `closed`.
- `backend/app/api/routes/embeddings.py:12-58`: `/stats`, `/generate/{id}`, `/backfill`, `/object/{id}` không có auth.
- `backend/app/api/routes/ocr.py:19-115`: `/extract-card`, `/backfill`, `/backfill-blur` không có auth.
- `backend/app/api/routes/matching.py:29-105`: `/evaluate`, `/backfill`, `/stats` không có auth; `POST /matching/post/{id}` cần kiểm tra chặt quyền chủ bài/Admin.

#### Cách khắc phục chi tiết
1. Gắn `Depends(dependencies.get_current_admin)` cho các endpoint quản trị / chi phí cao:
   - `POST /api/detection/process-image/{image_id}`, `POST /api/detection/backfill`, `GET /api/detection/stats`, `GET /api/detection/feed`
   - Toàn bộ `backend/app/api/routes/embeddings.py` (`/stats`, `/generate/{id}`, `/backfill`, `/object/{id}`)
   - `POST /api/ocr/backfill`, `POST /api/ocr/backfill-blur`
   - `GET /api/matching/evaluate`, `POST /api/matching/backfill`, `GET /api/matching/stats`
2. Gắn `Depends(dependencies.get_current_user)` + kiểm tra chủ bài hoặc Admin (`assert_can_access_post_detection(db, post_id, current_user)`) cho:
   - `POST /api/detection/process-post/{post_id}` (và ép `force_reprocess = force_reprocess and current_user.role == "admin"` để user thường không force xóa `DetectedObject` đang hoạt động của bài đã `completed`).
   - `GET /api/detection/status/{post_id}`
   - `POST /api/matching/post/{post_id}`
3. Gắn `Depends(dependencies.get_current_user)` cho `POST /api/ocr/extract-card` + validate kích thước/định dạng ảnh (xem Lỗi #8).
4. Trong `detection_service.get_detection_feed()`: mặc định chỉ lấy `Post.status == PostStatusEnum.active`, và sửa lỗi phân trang (áp dụng `status_filter` trước hoặc bằng SQL `EXISTS` trước khi `.offset(skip).limit(limit)`).

#### Test bắt buộc (TDD)
- Request không token tới các endpoint admin trả `401`; token role `user` trả `403`; chủ bài gọi `/detection/process-post/{id}` trả `200`, người lạ trả `403`.

---

### Lỗi #5 — SSRF & đọc file local ở `gdino_service` + Redis/RQ

#### Trạng thái hiện tại
- `backend/gdino_service/server.py:71-105, 153-199`:
  - `_prepare_image_file()` mở mọi URL `http://`/`https://` bằng `urllib.request.urlopen()` không giới hạn dung lượng/domain (SSRF) và mở mọi đường dẫn local tồn tại trên đĩa (`local_p.exists()`).
  - `_prepare_image_file()` nằm ngoài `try/finally`, gây rò rỉ file tạm nếu lỗi giữa chừng.
  - Import `torch` top-level làm test nhẹ không chạy được nếu thiếu PyTorch.
- `backend/app/services/detection_service.py`: Đôi khi gửi URL thay vì base64 cho GDINO.

#### Cách khắc phục chi tiết
1. **`backend/gdino_service/server.py`:**
   - Mặc định **chỉ chấp nhận** `data:image/...;base64,...` (hoặc raw base64), giới hạn tối đa `MAX_IMAGE_BYTES = 15 * 1024 * 1024` (15 MB).
   - Khóa mặc định tải remote URL và đọc file local; chỉ mở khi set rõ biến môi trường `GDINO_ALLOW_REMOTE_URLS=true` hoặc `GDINO_ALLOW_LOCAL_PATHS=true`.
   - Đưa `_prepare_image_file()` vào trong `try/except ValueError` (trả HTTP `400`) và dọn file tạm trong `finally` (cả trong hàm ghi temp nếu `write` lỗi).
   - Lazy-import `torch` & `DetInferencer` bên trong `lifespan()`.
   - Thêm `_infer_lock = threading.Lock()` bọc lời gọi `inferencer(...)`.
2. **`backend/app/services/detection_service.py`:**
   - Luôn gửi `original_bytes` dưới dạng `data:image/jpeg;base64,...` tới `gdino_service` khi đã tải được `original_bytes`.
3. **Redis (Docker):** Khuyến nghị không mở cổng `6379` ra ngoài (`expose` nội bộ trong `docker-compose.yml` và bind `127.0.0.1:6379:6379` trong `docker-compose.dev.yml` — giữ nguyên isolation).

#### Test bắt buộc (TDD)
- Gọi `_prepare_image_file("http://169.254.169.254/latest/meta-data/")` và `_prepare_image_file("/etc/passwd")` phải raise `ValueError` khi không bật env flag.
- Base64 data URI hợp lệ tạo temp file và bị xóa sau khi xử lý.

---

### Lỗi #6 — Secret mặc định yếu & CORS wildcard + credentials

#### Trạng thái hiện tại
- `backend/app/core/config.py:41, 53`: `JWT_SECRET_KEY = "dino-x-dev-secret-change-in-production"`, `OCR_HASH_SALT = "dino-x-card-ocr-salt-v1"` không có kiểm tra môi trường production.
- `backend/app/main.py:14-20`: `CORSMiddleware` đặt `allow_origins=["*"]` kèm `allow_credentials=True`.

#### Cách khắc phục chi tiết
1. **`backend/app/core/config.py`:**
   - Thêm `APP_ENV: str = "development"` và `CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"`.
   - Thêm property `resolved_cors_origins -> list[str]` tách chuỗi theo dấu phẩy, loại bỏ rỗng.
   - Thêm `@model_validator(mode="after")` tên `validate_production_security`: khi `APP_ENV.lower() in {"prod", "production"}`:
     - Raise `ValueError` nếu `JWT_SECRET_KEY` bằng giá trị default hoặc `< 32` ký tự.
     - Raise `ValueError` nếu `OCR_HASH_SALT` bằng giá trị default hoặc `< 16` ký tự.
     - Raise `ValueError` nếu `"*"` nằm trong `resolved_cors_origins`.
2. **`backend/app/main.py`:**
   - Cấu hình `CORSMiddleware` dùng `allow_origins=settings.resolved_cors_origins` (và `allow_credentials="*" not in settings.resolved_cors_origins`).
3. Cập nhật `.env.example` và `backend/.env.example` bổ sung `APP_ENV`, `CORS_ORIGINS`.

#### Test bắt buộc (TDD)
- Khởi tạo `Settings(APP_ENV="production", JWT_SECRET_KEY=default, ...)` phải raise `ValidationError`.
- Khởi tạo `Settings(APP_ENV="production", CORS_ORIGINS="*", ...)` phải raise `ValidationError`.

---

### Lỗi #7 — Frontend crash trắng trang khi gặp lỗi 422 FastAPI + thiếu `ErrorBoundary`

#### Trạng thái hiện tại
- FastAPI trả 422 với `response.data.detail` là mảng object `[{type, loc, msg, input}]`.
- 7 trang FE gán thẳng `err?.response?.data?.detail` vào state (`error`, `notice`, `feedback`) và render trực tiếp trong JSX → React ném `Objects are not valid as a React child` làm trắng toàn bộ app vì `App.jsx` không có `ErrorBoundary`.

#### Cách khắc phục chi tiết
1. **`frontend/src/api/client.js`:**
   - Export helper `extractApiErrorMessage(err, fallback = 'Đã có lỗi xảy ra. Vui lòng thử lại.')`:
     - Nếu `typeof detail === 'string' && detail.trim()` → trả `detail`.
     - Nếu `Array.isArray(detail)` → lấy `msg` (hoặc nối tên trường `loc` + `msg`) từ từng phần tử và ghép thành 1 chuỗi duy nhất.
     - Nếu không có response (mất mạng) → trả fallback thân thiện.
2. **`frontend/src/components/ErrorBoundary.jsx` (mới) & `frontend/src/App.jsx`:**
   - Tạo class component `ErrorBoundary` bắt lỗi runtime render, hiển thị giao diện thân thiện với nút *"Tải lại trang"* và *"Về trang chủ"*. Bọc toàn bộ `<App />` bên trong `<ErrorBoundary>`.
3. Thay toàn bộ `err?.response?.data?.detail` trên `LoginPage`, `RegisterPage`, `CreatePostPage`, `PostDetailPage`, `MyPostsPage`, `AdminOverviewPage`, `AdminPostsReportsPage`, `AdminUsersCategoriesPage` bằng `extractApiErrorMessage(err, ...)`.
4. Đồng bộ `minLength`/`maxLength` HTML5 trên các form khớp Pydantic (`full_name`: 2–120, `phone`: max 30, `title`: 3–255, `description`: max 1000, `reportDetails`/`verificationNote`: max 1000).

---

### Lỗi #8 — Thiếu kiểm tra kích thước / số lượng / định dạng thực của ảnh upload

#### Trạng thái hiện tại
- `POST /api/posts` và `POST /api/ocr/extract-card` không chặn dung lượng ảnh (đọc unbounded `await file.read()`), không giới hạn số lượng ảnh, tin `Content-Type` từ client, không verify ảnh thật bằng Pillow.
- `backend/app/infrastructure/storage/s3.py`: crash nếu `upload_file` nhận `filename=None`.
- `post_service.create_post()`: nếu DB commit fail sau khi đã upload lên S3 thì không dọn file đã upload.

#### Cách khắc phục chi tiết
1. **Tạo `backend/app/core/upload_validation.py`:**
   - Hằng số: `MAX_IMAGES_PER_POST = 10` (FE hiện cho chọn 1–5), `MAX_IMAGE_BYTES = 10 * 1024 * 1024` (10 MB), `ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}`, `ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}`.
   - Hàm async `read_and_validate_image(upload_file: UploadFile) -> ValidatedImage`:
     - Đọc theo chunk (`64 KB`) dừng ngay nếu vượt `MAX_IMAGE_BYTES` (chống OOM).
     - Kiểm tra file không rỗng, kiểm tra đuôi file (không phân biệt hoa/thường).
     - Dùng `PIL.Image.open(io.BytesIO(data))` + `img.verify()` và mở lại kiểm tra `img.format in ALLOWED_IMAGE_FORMATS`, bắt cả `(OSError, SyntaxError, ValueError, struct.error, Image.DecompressionBombError)` → raise `ValueError` (HTTP `400`/`422`, không bao giờ 500).
     - Gán MIME chuẩn từ định dạng thực (`image/jpeg`, `image/png`, `image/webp`).
2. **Áp dụng** tại `posts.py` (`create_post`), `post_service.py`, và `ocr.py` (`extract_card`).
3. **Rollback S3 trong `post_service.create_post()`:** Thu thập danh sách `uploaded_keys`; nếu `db.commit()` lỗi → gọi `db.rollback()` và vòng lặp xóa toàn bộ `uploaded_keys` khỏi S3.
4. **`backend/app/infrastructure/storage/s3.py`:** Guard `filename = filename or "upload.jpg"` trước khi tách extension.

#### Test bắt buộc (TDD)
- Reject file > 10MB, reject file > 10 ảnh, reject file giả đuôi `.jpg` chứa nội dung text/HTML, reject file rỗng 0 byte; xác nhận S3 rollback cleanup khi DB lỗi.

---

## 🟠 P1 — MỨC CAO (Nghiệp vụ, Toàn vẹn dữ liệu, AI Pipeline, Migration & Phiên FE)

---

### Lỗi #9 — Bài bị Admin ẩn (`closed`) vẫn xem công khai, chủ bài tự mở lại/sửa/xóa được

#### Trạng thái hiện tại
- `backend/app/services/post_service.py`:
  - `list_posts()` cho người dùng thường query `?status=closed`.
  - `get_post_detail()` trả bài `closed` cho bất kỳ ai có UUID.
  - `update_post_status()` cho chủ bài đổi `closed` → `active`.
  - `update_post()`, `update_post_location()`, `delete_post()` cho chủ bài sửa/xóa bài `closed` (xóa bài xóa luôn `post_reports` theo `ON DELETE CASCADE`).
- `backend/app/services/admin_service.py:281-340`:
  - `review_report(hide_post)` và `bulk_update_post_status(closed)` chỉ set `post.status = closed`, không reject match `pending` và không đóng các report pending trùng bài.
  - `create_post_report()` không chặn tự báo cáo bài của chính mình và không chặn spam nhiều report pending cùng bài.

#### Cách khắc phục chi tiết
1. **`backend/app/api/routes/posts.py` & `post_service.py`:**
   - `GET /api/posts`: nếu `status == PostStatusEnum.closed` và người gọi không phải `admin` → trả HTTP `403`.
   - `GET /api/posts/{id}`: truyền `current_user` (optional). Nếu `post.status == closed` và người gọi không phải chủ bài hay Admin → trả HTTP `404`.
   - `update_post_status()`: nếu `post.status == closed` và `current_user.role != "admin"` → raise `PermissionError` (HTTP `403`, không cho chủ bài tự mở lại bài bị ẩn/đóng). Tương tự chặn chủ bài tự mở lại bài đã `resolved` qua bàn giao thành công nếu không phải Admin (hoặc xác nhận rõ quy tắc).
   - `update_post()`, `update_post_location()`, `delete_post()`: nếu `post.status == closed` và `current_user.role != "admin"` → raise `PermissionError` (HTTP `403`), bảo vệ bằng chứng kiểm duyệt.
2. **`backend/app/services/admin_service.py`:**
   - Trong `review_report(..., action="hide_post")` và `bulk_update_post_status(..., status=closed)`:
     - Chuyển toàn bộ `MatchResult` đang `pending` liên quan tới bài đó sang `rejected` (reset `lost_confirmed=False, found_confirmed=False`).
     - Đóng toàn bộ các `PostReport` đang `pending` khác của cùng bài đăng.
   - Trong `create_post_report()`:
     - Chặn nếu `post.status == closed` (trả `404`), chặn nếu `post.user_id == reporter.id` (trả `400` không được tự báo cáo), chặn nếu đã có report `pending` của cùng `(post_id, reporter_id)` (trả `409`).

#### Test bắt buộc (TDD)
- Non-admin gọi `GET /api/posts?status=closed` → `403`; gọi `GET /api/posts/{closed_id}` → `404`.
- Chủ bài tự mở lại/sửa/xóa bài `closed` → `403`.
- User tự báo cáo bài mình → `400`; báo cáo trùng → `409`; `hide_post` tự reject match `pending`.

---

### Lỗi #10 — Race condition xác nhận, double-resolve bàn giao, `backfill_matches` & thu hồi JWT

#### Trạng thái hiện tại
1. `backend/app/services/matching_service.py:990-1166`:
   - `_load_match_and_posts()` không dùng `SELECT ... FOR UPDATE` → 2 bên confirm đồng thời ghi đè nhau, cặp có cả 2 cờ nhưng kẹt ở `pending`.
   - `confirm_match()` & `resolve_match()` không kiểm tra cả 2 bài phải đang `active`; cho phép bên Nhặt ghi đè `verification_note` của người Mất.
   - `resolve_match()` (`:1106`) chỉ đóng các match `status == pending` khác → nếu bài Nhặt có 2 cặp `confirmed` với An và Bình, trả đồ cho An xong vẫn bấm trả đồ được cho Bình (double-resolve!).
   - `backfill_matches()` (`:496-590`) xóa nhầm match đã có `lost_confirmed`/`found_confirmed` và xóa match của các bài nằm ngoài `limit_posts`.
   - `update_match_status(..., pending)` (`:1151`) kiểm tra `side != "admin"` nhưng `_resolve_actor_side` ưu tiên trả `"lost"`/`"found"` trước `"admin"` → Admin là chủ bài bị 403.
   - `match_post()` không bỏ qua bài không `active` và không xử lý tranh chấp khi 2 worker chạy song song.
2. **Thu hồi JWT:** `users.token_version` chưa được gắn vào model `User`, chưa nhúng claim `tv` vào JWT (`security.py`), chưa kiểm tra trong `dependencies.py`, chưa tăng khi `change_password()` hay Admin khóa user.

#### Cách khắc phục chi tiết
1. **`backend/app/services/matching_service.py`:**
   - `_load_match_and_posts(db, match_id, *, for_update=False)`: khi `for_update and isinstance(db, Session)`, khóa `MatchResult` và 2 `Post` (theo thứ tự ID tăng dần `order_by(Post.id.asc())` chống deadlock) bằng `.with_for_update()`.
   - `confirm_match()`:
     - Dùng `for_update=True`.
     - Bắt buộc `lost_post.status == active and found_post.status == active` (nếu không raise `ValueError`).
     - Không cho bên `found` ghi đè `verification_note` khi `record.verification_note` đã có nội dung từ người Mất.
   - `resolve_match()`:
     - Dùng `for_update=True`.
     - Bắt buộc `record.status == confirmed` và cả 2 bài đang `active` (nếu 1 bài đã `resolved` → raise `ValueError("Bài đăng đã hoàn tất bàn giao trước đó.")`).
     - Đóng **TẤT CẢ** `MatchResult` khác có `status != MatchStatusEnum.rejected` (bao gồm cả `pending` **và** `confirmed` cạnh tranh!) liên quan tới `lost_post.id` hoặc `found_post.id`.
   - `backfill_matches()`:
     - Chỉ cắt tỉa các match thuộc tập bài trong phạm vi `limit_posts`, và **tuyệt đối giữ lại** mọi match có `status != pending` hoặc `lost_confirmed=True` hoặc `found_confirmed=True`.
   - `update_match_status(pending)`: kiểm tra `if current_user.role != "admin": raise PermissionError(...)`.
   - `match_post()`: trả sớm nếu bài không ở trạng thái `active`.
2. **Thu hồi JWT với `token_version`:**
   - Thêm cột `token_version = Column(Integer, nullable=False, default=1, server_default="1")` vào `backend/app/models/user.py`.
   - Trong `backend/app/core/security.py`: nhúng `"tv": int(user.token_version)` vào payload JWT.
   - Trong `backend/app/api/dependencies.py`: khi decode JWT, nếu payload có `"tv"` và `int(payload["tv"]) != int(getattr(user, "token_version", 1))` → từ chối `401`.
   - Tăng `user.token_version = (user.token_version or 1) + 1` trong `auth_service.change_password()` và trong `admin_service.update_user()` khi `is_active` chuyển thành `False`.
   - Bắt `IntegrityError` → `db.rollback()` → HTTP `409` trong `auth_service.register_user()` và `category_service.create_category()`.

#### Test bắt buộc (TDD)
- `resolve_match()` đóng cả match `confirmed` cạnh tranh khác và ngăn double-resolve.
- `confirm_match()` từ chối bài đã `closed`/`resolved` và bảo vệ `verification_note` của người mất.
- `backfill_matches(limit_posts=1)` không xóa match đã claim và không xóa match ngoài phạm vi.
- Đổi mật khẩu làm token cũ bị `401`, token mới hoạt động bình thường.

---

### Lỗi #11 — Ổn định AI Pipeline, Redis RQ Pool, Retry & Thread-Safety

#### Trạng thái hiện tại
- `backend/app/infrastructure/queue/redis_queue.py:56`: `_get_connection()` tạo mới `Redis.from_url()` + `ConnectionPool` trên mọi lời gọi mà không đóng → rò rỉ socket Redis.
- `_enqueue_via_redis()` ghi đè `job_id` đang `queued`/`started`.
- `backend/app/services/detection_service.py`: đặt `image.processing_status = completed` trước CLIP + OCR + Blur; không xóa crop cũ sau commit và không xóa crop mới khi rollback; không skip ảnh đang `processing`.
- `backend/app/infrastructure/queue/tasks.py`: nuốt lỗi khiến `Retry(max=3)` của RQ không bao giờ chạy; thiếu `on_failure` callback; `resolve_post_ai_processing_status()` chưa map trạng thái `stopped`/`canceled` của RQ sang `"failed"`.
- `backend/app/services/ocr_service.py`: xóa `old_blurred_url` trên S3 trước `db.commit()`; tải lại ảnh S3 thừa cho full-frame OCR.
- `backend/app/infrastructure/storage/s3.py`: gọi `head_bucket` ngay lúc import module.
- `backend/ocr_service/server.py` & `CardOCREngine`: thiếu `threading.Lock()` khi suy luận song song; thiếu guard `crop.size == 0` ở `crop_text_polygon`.
- `backend/app/ai/detection/dino_client.py`: bỏ qua `max_retries` ở `_detect_via_grounding_dino` và không gọi `rotate_token()` trong `_detect_via_dinox`.
- `backend/app/ai/matching/scorer.py`: `compute_card_ocr_score` không kiểm tra tương thích `card_type`, và OCR boost có thể ghi đè `SEMANTIC_MISMATCH_PENALTY`.
- `backend/app/infrastructure/queue/worker.py`: dùng fork worker mặc định làm cold-load CLIP mỗi job.

#### Cách khắc phục chi tiết
1. **`redis_queue.py`:** Dùng singleton `ConnectionPool` + `Redis` client được bảo vệ bằng `_conn_lock`. Trước khi enqueue, kiểm tra job hiện tại: nếu đang `queued`/`started` và không `force_reprocess` thì trả `already_queued` (không ghi đè); bổ sung `cancel_post_job(post_id)` và gọi từ `post_service.delete_post()`.
2. **`detection_service.py`:**
   - Skip ảnh đang `processing` nếu không `force_reprocess`.
   - Giữ `image.processing_status = processing` xuyên suốt Detection → CLIP → OCR → Blur; **chỉ set `completed` và `db.commit()` ở bước cuối cùng** trước `match_post_safely`.
   - Xóa `old_crop_urls` trên S3 **sau** `db.commit()`; xóa `uploaded_crop_keys` khi rollback/lỗi.
   - Trong `backfill_unprocessed_images()`: thu hồi cả ảnh bị kẹt `processing` lâu hơn `AI_JOB_TIMEOUT_SECONDS`.
3. **`tasks.py`, `worker.py`, `post_service.py`, `posts.py`, `detection.py`:**
   - Trong `run_post_ai_pipeline_job`: nếu tất cả ảnh của bài đều `failed` → raise `RuntimeError` để RQ tự kích hoạt `Retry(max=3)`; gắn callback `on_failure=mark_post_ai_pipeline_failed`.
   - Map RQ status `stopped`/`canceled` sang `"failed"` trong `resolve_post_ai_processing_status()`.
   - Trong `worker.py`: preload module tasks và mặc định dùng `SimpleWorker` (`AI_WORKER_SIMPLE=true`) giữ CLIP nóng trong RAM.
   - Khi Redis down lúc `POST /api/posts` → fallback lưu trạng thái `deferred_pending` thay vì trả 500; lúc `POST /api/detection/process-post/{id}` → trả HTTP `503`.
4. **`s3.py` & `ocr_service.py`:**
   - Lazy-init client trong `S3Storage` với `Config(connect_timeout=5, read_timeout=15)` (không gọi `head_bucket` lúc import); chuẩn hóa URL/key bằng `urlparse`.
   - Di chuyển lệnh xóa `old_blurred_url` sang **sau** `db.commit()`; tái sử dụng `original_bytes` cho full-frame OCR.
5. **Thread-safety & AI logic:**
   - Thêm `_infer_lock` ở `ocr_service/server.py` + `_load_lock`/`_infer_lock` ở `CardOCREngine`; thêm guard `crop.size == 0` ở `crop_text_polygon`.
   - Bật retry + backoff cho `_detect_via_grounding_dino` và gọi `rotate_token()` + khởi tạo lại `Client` ở `_detect_via_dinox`.
   - Kiểm tra tương thích `card_type` trong `compute_card_ocr_score` và cấm OCR boost vượt Semantic Gate (`semantic_mismatch`) trong `compute_match_scores`.

#### Test bắt buộc (TDD)
- Kiểm tra reuse Redis connection pool, không enqueue đè job active, `run_post_ai_pipeline_job` raise `RuntimeError` khi toàn bộ ảnh fail, `processing_status` chỉ sang `completed` sau khi xong OCR+Blur, Semantic Gate không bị OCR boost ghi đè, và `card_type` xung đột không được cộng điểm.

---

### Lỗi #12 — Đồng bộ Alembic Migration (`f4dc9972233e`) & `alembic/env.py`

#### Trạng thái hiện tại
- Live Supabase DB đang ở revision `f4dc9972233e`, trong khi thư mục `backend/alembic/versions/` trên nhánh `fix/audit-findings` chỉ mới có tới `d67750630f27` → `alembic current` & `alembic upgrade head` đều lỗi `Can't locate revision identified by 'f4dc9972233e'`.
- `backend/alembic/env.py`: `config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)` crash với `ValueError: invalid interpolation syntax` nếu mật khẩu DB chứa ký tự `%`.
- Các ORM model thiếu khai báo index & unique constraint tương ứng.

#### Cách khắc phục chi tiết
1. **`backend/alembic/env.py`:** Escape `%` thành `%%` khi truyền `settings.DATABASE_URL` vào `config.set_main_option`.
2. **Đồng bộ ORM models (`backend/app/models/`):**
   - `User`: thêm `token_version` (`Integer, nullable=False, default=1, server_default="1"`).
   - Khai báo đầy đủ các index/unique constraint tương ứng (`MatchResult`: `uq_match_results_lost_found_post`, index `lost_post_id`/`found_post_id`/`status`; `ObjectEmbedding`: `uq_object_embeddings_object_id`; `Post`: index `status`/`post_type`/`created_at`/`user_id`/`category_id`; `PostImage`: index `post_id`/`processing_status`; `DetectedObject`: index `post_id`/`image_id`; `PostReport`: index `post_id`/`status`).
3. **Tạo migration `backend/alembic/versions/f4dc9972233e_add_token_version_unique_constraints_.py`:**
   - `revision = "f4dc9972233e"`, `down_revision = "d67750630f27"`.
   - Viết **idempotent 100%** (`ADD COLUMN IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`, kiểm tra `pg_constraint` trước khi `ADD CONSTRAINT`) và **không DROP** bất kỳ cột/index production nào trên Supabase.
4. Xác minh `alembic current` trả `f4dc9972233e (head)` và `alembic upgrade head` thoát mã `0`.

---

### Lỗi #13 — Lỗi phiên đăng nhập 401 & lỗi runtime chính trên Frontend

#### Trạng thái hiện tại
1. `frontend/src/api/client.js:10-16` & `AuthContext.jsx`: Không có Axios 401 response interceptor và không lắng nghe sự kiện `storage` giữa các tab → hết phiên/bị khóa gây lỗi dây chuyền khắp UI.
2. `frontend/src/pages/admin/AdminOverviewPage.jsx:30-71`: Khi API lỗi, `data` là `null`, dòng `if (loading || !data)` treo spinner vô hạn không có màn hình lỗi/nút thử lại.
3. `frontend/src/pages/PostDetailPage.jsx`:
   - `MiniRouteMap` phụ thuộc object `[post]` → cứ 2.5s polling lại hủy & dựng mới toàn bộ Leaflet map.
   - Không reset `activeImage`, `feedback`, modal khi `postId` thay đổi; check `images[activeImage]?.is_blurred` thay vì `currentImage?.is_blurred`.
   - Polling bằng `setInterval` dễ chồng request và không có trạng thái timeout UI.
   - Không disable nút *"Quét lại gợi ý khớp"* khi AI đang chạy.
   - Hiện nút Confirm cho Admin không phải chủ bài (bấm bị 403).
   - Chưa hiển thị khối thông tin `post.card_ocr_results` (đã che PII).
   - Link tới hộp thư thiếu `?tab=matches`.
4. `frontend/src/pages/MyPostsPage.jsx`:
   - `handleSaveProfile` gửi `phone: profilePhone.trim() || undefined` → không thể xóa trống SĐT.
   - Thiếu per-item `actionBusyId` (dễ double-click gây 409/lỗi).
   - Không đọc/đồng bộ `?tab=matches` từ URL.
   - Hiện nút *"Mở lại tin"* trên cả bài `closed` (bấm bị 403).
   - Badge thông báo đếm sai (`myMatches.length` thay vì số yêu cầu chờ duyệt); không có phân trang (`limit: 50`) và không hiện `loadError` khi lỗi API.

#### Cách khắc phục chi tiết
1. **`client.js` & `AuthContext.jsx`:**
   - Export `AUTH_UNAUTHORIZED_EVENT = 'timlai:auth-unauthorized'`; thêm Axios response interceptor: khi nhận `status === 401` và đang có token trong `localStorage`, xóa token và dispatch `window.dispatchEvent(new Event(AUTH_UNAUTHORIZED_EVENT))`.
   - Trong `AuthContext.jsx`: lắng nghe `AUTH_UNAUTHORIZED_EVENT` (set `user=null`) và `window.addEventListener('storage', ...)` để đồng bộ đăng nhập/đăng xuất giữa các tab.
   - `LoginPage.jsx` & `RegisterPage.jsx`: kiểm tra `redirectTo` an toàn (chỉ cho path nội bộ bắt đầu bằng `/`, không `//`), truyền `state={{ from }}` qua lại giữa Login/Register, và tự redirect nếu `isAuthenticated`.
2. **`AdminOverviewPage.jsx`:** Tách state `error` riêng khỏi `loading`; nếu `error || !data` hiển thị thông báo lỗi + nút *"Thử lại"*. Sửa biểu đồ cột stacked tính tỷ lệ theo `totalDay` để không tràn >100%; bọc `try/catch` cho CSV & quick-review kèm `reviewBusyId`.
3. **`PostDetailPage.jsx`:**
   - Ổn định deps `MiniRouteMap` theo giá trị nguyên thủy (`postId`, `postType`, `lat`, `lng`, `radius`, `JSON.stringify(routePoints)`) và chỉ vẽ vòng bán kính khi `postType === 'lost'`.
   - Reset `activeImage`, `showAllMatches`, `feedback`, modals, `pollTimedOut` mỗi khi `postId` đổi; dùng `currentImage?.is_blurred`.
   - Đổi polling sang đệ quy `setTimeout` tuần tự (chờ request xong mới hẹn 2.5s tiếp), thêm `pollTimedOut` banner với nút *"Kiểm tra ngay"*.
   - Disable nút *"Quét lại gợi ý khớp"* khi `isAiRunning`.
   - Kiểm tra `canConfirmMatch(item)` (chỉ hiện nút Confirm cho chủ 1 trong 2 bài) để Admin không bấm phải 403.
   - Render khối thông tin `post.card_ocr_results` (loại thẻ, chủ thẻ, mã/số thẻ đã che, đơn vị cấp).
   - Sửa link sang `/my-posts?tab=matches`.
4. **`MyPostsPage.jsx`:**
   - Gửi `phone: profilePhone.trim()` (chuỗi rỗng `""` cho phép xóa SĐT).
   - Thêm `actionBusyId` khóa từng nút bài/match đang xử lý.
   - Dùng `useSearchParams()` đồng bộ `?tab=posts|matches|profile`.
   - Với bài `status === 'closed'`, thay nút *"Mở lại tin"* bằng badge *"Đã bị đóng / ẩn"*.
   - Sửa badge pending dùng `pendingIncomingCount`; thêm phân trang (`POSTS_PAGE_SIZE = 20`), `authLoading` spinner và banner `loadError` + nút *"Thử lại"*.

---

## 🟡 P2 — QUAN TRỌNG (Hợp đồng API, Admin, UX/Accessibility, Docker & Scripts)

---

### Lỗi #14 — Validation, Hợp đồng API & Bảo mật CSV ở Backend

#### Trạng thái hiện tại
- `backend/app/services/admin_service.py:430` (`export_posts_csv`): Ghi thẳng chuỗi người dùng vào CSV → CSV Formula Injection (`=`, `+`, `-`, `@`, `\t`, `\r`).
- `backend/app/schemas/admin.py`: `AdminReportPostSummary` thiếu `raw_image_urls` và `blurred_image_urls` nên Pydantic tự cắt bỏ.
- `backend/app/api/routes/matching.py:124` (`GET /api/matching/post/{id}`): Dùng optional user rồi raise 403 thay vì 401 khi chưa đăng nhập; trả cả match `rejected` và gán `total` sau khi cắt `[:limit]`.
- `backend/app/services/post_service.py` & `posts.py`: Chấp nhận `title` toàn dấu cách, `category_id` không tồn tại, `route_points` JSON sai (trả 500 thay vì 400/422), không xóa trống được `location_name` (`""`), sửa bài/vị trí không re-enqueue matching, `get_map_posts` không giới hạn `limit`.
- `backend/app/services/evaluation_service.py`: Tie-breaker khi cùng điểm đang thiên vị ground-truth.

#### Cách khắc phục chi tiết
1. Thêm `_sanitize_csv_cell(val)` trong `admin_service.py` (thêm dấu `'` đầu chuỗi nếu bắt đầu bằng `=`, `+`, `-`, `@`, `\t`, `\r`).
2. Thêm `raw_image_urls: list[str] = []` và `blurred_image_urls: list[str] = []` vào `AdminReportPostSummary`.
3. `GET /api/matching/post/{id}`: dùng `Depends(dependencies.get_current_user)` (401 khi chưa đăng nhập), lọc `status != rejected`, tính `total` trước khi cắt `[:limit]`.
4. Siết validation `posts.py` / `post_service.py` / schemas (`auth.py`, `post.py`, `matching.py`):
   - Validate `title.strip()` (>= 3 ký tự), kiểm tra `category_id` tồn tại, bắt `JSONDecodeError`/tọa độ/bán kính sai trả HTTP `400`.
   - Khi `location_name` được gửi là `""`, cập nhật thành `None`/rỗng thay vì bỏ qua.
   - Re-enqueue matching nền sau `update_post` / `update_post_location`.
   - Giới hạn `get_map_posts(limit: int = Query(300, ge=1, le=500))`.
   - Dùng tie-breaker trung lập theo UUID trong `evaluation_service.py`.

---

### Lỗi #15 — Hoàn thiện Admin, CreatePost, Map, Accessibility & 0 Warning `oxlint`

#### Trạng thái hiện tại
- `AdminPostsReportsPage.jsx` & `AdminUsersCategoriesPage.jsx`: Không debounce search, tải thừa cả tab ẩn, không phân trang, không có empty-state/Select-All, drawer report thiếu link xem bài & vẫn hiện nút duyệt cho report đã xử lý, Admin tự khóa/hạ quyền chính mình được và thiếu `window.confirm`, thiếu `try/catch` khi xuất CSV.
- `CreatePostPage.jsx`: Gọi thừa `/categories` mỗi khi đổi danh mục, rò rỉ blob URL (`URL.createObjectURL`), không chọn lại được cùng file (`e.target.value = ''`), xóa ảnh 0 không xóa `ocrResult`, chưa hỗ trợ drag-and-drop thật, nút xóa ảnh ẩn trên mobile, thiếu `max` cho `eventTime`, reverse geocode ghi đè địa chỉ gõ tay.
- `MapPicker.jsx`: Race condition tắt spinner geocode sớm; nút GPS xóa mất waypoints ở chế độ `route`; chưa vẽ hành lang `radiusMeters` ở chế độ `route`; màu sắc lệch token `#0f766e`.
- `MapRoutePage.jsx`: Không debounce search, `initialPostId` tự snap-back khi lọc, thiếu stale guard khi đổi pin nhanh, không vẽ đủ `route_points` của bài đối ứng, vẽ vòng bán kính cho bài `found`, chiều cao cố định `640px` trên mobile, thiếu nút đóng drawer & notice GPS, gõ nhầm `"đối chiếu chiếu vuông góc"` và hardcode `"Tất cả 12 danh mục"`.
- `FeedPage.jsx`: Lỗi API hiện giả thành *"Không tìm thấy bài đăng"*, không sync filter/page lên URL.
- **Chung:** Còn file trùng `frontend/src/api.js`, `frontend/tailwind.config.js` chết (Tailwind v4 bỏ qua) + `autoprefixer` thừa trong `package.json`, favicon Vite mặc định, `formatRelativeTime(null)` trả `'Vừa xong'`, modal tự chế thiếu Escape/backdrop/ARIA, ảnh lỗi thiếu fallback, nút copy SĐT thiếu feedback, `AdminLayout` logout không chuyển về `/` và chiếm màn hình mobile, và còn **11 cảnh báo `oxlint`**.

#### Cách khắc phục chi tiết
1. Xóa `frontend/src/api.js` (chuyển `MapPicker.jsx` sang `../api/client`), xóa `frontend/tailwind.config.js` & `autoprefixer` trong `package.json` (đồng bộ `package-lock.json` bằng `npm install --package-lock-only`).
2. Tạo các component/util dùng chung:
   - `frontend/src/components/Modal.jsx` (`role="dialog"`, `aria-modal="true"`, Escape, click nền, khóa body scroll).
   - `frontend/src/components/SafeImage.jsx` (`onError` fallback đẹp).
   - `frontend/src/utils/clipboard.js` (`copyTextToClipboard` có fallback cho HTTP LAN) + hiển thị `"✓ Đã sao chép"`.
   - `frontend/src/context/useAuth.js` (tách `AuthContext` & `useAuth` khỏi `AuthContext.jsx` để hết warning `react/only-export-components`).
3. Sửa toàn bộ bug trên `FeedPage`, `CreatePostPage`, `MapPicker`, `MapRoutePage`, `PostDetailPage` (ẩn *"Báo cáo vi phạm"* với `isOwner`, redirect khách sang `/login` trước khi mở modal), `MyPostsPage`, `AdminLayout` (`logout(); navigate('/')` + menu collapsible trên mobile), `AdminOverviewPage` (format ngày `DD/MM`), `AdminPostsReportsPage` & `AdminUsersCategoriesPage` (debounce 300ms, phân trang 25 dòng, Select-All, empty-state, khóa tự hạ quyền/tự khóa bản thân bằng `useAuth()` + `window.confirm`).
4. Thay `frontend/public/favicon.svg` bằng biểu tượng TìmLại (`#0f766e`), sửa `formatRelativeTime(null)` trả `''`, và sửa toàn bộ `useEffect`/`useMemo` đưa `oxlint` về **`0 errors, 0 warnings`**.

---

### Lỗi #16 — Docker, Nginx, `ClipEmbedder`, `pyproject.toml`, `.gitignore` & Dev Scripts

#### Trạng thái hiện tại
- `docker-compose.yml`:
  - `backend` và `worker` cùng gán `image: timlai-backend:latest` kèm `build:` → Docker Buildx Bake báo lỗi race condition `image "...timlai-backend:latest": already exists` khi build song song.
  - Healthcheck `timlai_worker` chỉ chạy `redis.ping()`, không kiểm tra có RQ worker sống hay không.
- `backend/gdino_service/server.py` & `Dockerfile`, `backend/ocr_service/server.py` & `Dockerfile`:
  - Trên máy clone mới thiếu file `groundingdino_swint_ogc_mmdet-822d7e9d.pth` → `gdino` crash lặp vô hạn.
  - `/health` của `gdino` và `ocr` trả HTTP `200` kể cả khi model chưa nạp (`None`).
  - `start-period` quá ngắn cho lần tải weights đầu tiên.
- `backend/app/ai/embedding/clip_embedder.py`: Không đọc `os.environ.get("FASTEMBED_CACHE_PATH")`.
- `backend/Dockerfile`: Copy `app/` trước khi cài deps (phá layer cache), giữ `build-essential` ở runtime image, chạy quyền `root`.
- `frontend/nginx.conf`: `client_max_body_size 20m` (nhỏ hơn 5 ảnh × 10MB → HTTP 413), `proxy_read_timeout 120s`, thiếu security headers và cache control cho `index.html` vs `/assets/`.
- `backend/pyproject.toml`: Thiếu khai báo trực tiếp `opencv-python`, `pillow`, `numpy`, `requests`.
- Thiếu `.gitignore` ở thư mục gốc; `start_all.{ps1,sh,bat}` chưa bật kèm RQ Worker; `check_all.sh` & `backend/Makefile` chưa hỗ trợ tốt Windows và `make lint` chạy `ruff format` tự sửa file.

#### Cách khắc phục chi tiết
1. **Tạo `.gitignore` ở thư mục gốc** chặn `.env`, `.env.*` (giữ `!.env.example`), `.venv/`, `node_modules/`, `__pycache__/`, `*.pth`, `*.log`, `dist/`.
2. **`docker-compose.yml`:**
   - Đổi `worker` sang `image: timlai-worker:latest` (vẫn build từ `./backend/Dockerfile`, dùng chung 100% BuildKit cache, hết race condition tag).
   - Đổi healthcheck `worker` kiểm tra `len(Worker.all(connection=conn)) > 0`.
3. **`gdino_service` & `ocr_service`:**
   - Trong `gdino_service/server.py`: tự động tải atomic (`.tmp` → `os.replace`) checkpoint Swin-T OGC mặc định nếu thiếu (`GDINO_AUTO_DOWNLOAD=true`).
   - `/health` ở cả `gdino_service` và `ocr_service` trả HTTP `503` nếu model chính là `None`.
   - Tăng `HEALTHCHECK --start-period=180s` ở cả hai Dockerfile.
4. **`clip_embedder.py` & `backend/Dockerfile`:**
   - Thêm `resolve_fastembed_cache_dir()` đọc `FASTEMBED_CACHE_PATH` (fallback `backend/.cache/fastembed`).
   - Viết lại `backend/Dockerfile` 2 stage (`builder` chạy `uv sync --frozen --no-dev --no-install-project` với `pyproject.toml` + `uv.lock` trước khi copy `app/`; `runtime` bỏ `build-essential` và chạy user non-root `appuser`).
5. **`frontend/nginx.conf`:**
   - Nâng `client_max_body_size 50m;`, `proxy_send_timeout 300s;`, `proxy_read_timeout 300s;`.
   - Thêm `X-Content-Type-Options "nosniff"`, `X-Frame-Options "SAMEORIGIN"`, `Referrer-Policy "strict-origin-when-cross-origin"`, `Permissions-Policy "geolocation=(self)"`.
   - Thêm `location /assets/` (`Cache-Control: public, max-age=31536000, immutable`) và `location = /index.html` (`Cache-Control: no-cache, no-store, must-revalidate`).
6. **`backend/pyproject.toml`, `uv.lock`, `Makefile`, `check_all.sh`, `start_all.{ps1,sh,bat}`:**
   - Khai báo tường minh `opencv-python>=4.9.0`, `pillow>=10.0.0`, `numpy>=1.26.0`, `requests>=2.31.0` trong `pyproject.toml` và chạy `uv lock`.
   - Cập nhật `start_all.{ps1,sh,bat}` bật đủ 3 tiến trình: Backend + RQ Worker (`python -m app.infrastructure.queue.worker`) + Frontend (sửa `cd /d "%~dp0backend"` ở `.bat`, dọn tiến trình con ở `.sh`).
   - Cập nhật `backend/Makefile` tự nhận Windows/POSIX + đổi `lint` sang `ruff check ...` & `ruff format --check app/`; cập nhật `check_all.sh` fail exit 1 nếu thiếu `.venv` hoặc `node_modules`.

---

## Lộ Trình Thực Thi Từng Đợt Cho Codex (6 Commit Rõ Ràng)

| Đợt | Bao gồm các lỗi | Commit Message chuẩn | Cổng kiểm định bắt buộc |
| :--- | :--- | :--- | :--- |
| **Đợt 1 — Security & PII** | `#1`, `#2`, `#3`, `#4`, `#5`, `#6`, `#8` | `fix(security): harden privacy blur, EXIF stripping, OCR masking, AI RBAC, upload validation, CORS, XSS, and SSRF` | `ruff check`, `pytest` (+test mới `test_security_and_privacy_phase1.py`), FE `lint` & `build` |
| **Đợt 2 — AI Pipeline & Queue** | `#11` | `fix(pipeline): stabilize Redis RQ pool/retries, defer completed status, add AI locks, and guard OCR scorer` | `ruff check`, `pytest` (+test mới `test_ai_pipeline_phase2.py`) |
| **Đợt 3 — Business Logic & DB** | `#9`, `#10`, `#12`, `#14` | `fix(backend): enforce moderation rules, match lifecycle locks, token revocation, CSV safety, and DB migration` | `alembic current` (`f4dc9972233e`), `alembic upgrade head`, `ruff check`, `pytest` (+test mới `test_business_logic_phase3.py`) |
| **Đợt 4 — FE Crash & API Sync** | `#7`, `#13` | `fix(frontend): harden API error handling, 401 auth sync, PostDetail/MyPosts/Map/Admin flows` | FE `npm run lint` (0 errors), `npm run build` |
| **Đợt 5 — FE UX & 0 Warnings** | `#15` | `feat(frontend): polish UI/UX, accessibility, modals, responsive maps, and clear all oxlint warnings` | FE `npm run lint` (**0 errors, 0 warnings**), `npm run build` |
| **Đợt 6 — Docker, Nginx & Scripts** | `#16` | `chore(infra): harden Docker, AI healthchecks, Nginx headers, pyproject deps, and dev scripts` | `ruff format --check app/`, `ruff check`, `pytest` (all pass), `docker compose config -q`, FE `lint` & `build` |
