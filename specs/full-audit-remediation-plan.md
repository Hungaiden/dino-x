# Kế Hoạch Rà Soát & Khắc Phục Toàn Diện Codebase (Dino-X / TìmLại)

- **Ngày tạo:** 2026-12-04
- **Phạm vi (Scope):** `fullstack` (`backend`, `frontend`, `ai-services`, `docker`, `infra`)
- **Trạng thái:** `implementing` (Đợt 0–3: `verified`, Đợt 4: `implementing`, Đợt 5–6: `pending`)

---

## 1. Mục Tiêu & Nguyên Tắc Thực Hiện

Tài liệu này là hồ sơ duy nhất theo dõi toàn bộ lỗi đã phát hiện từ đợt rà soát codebase tại commit `1748987` và ghi nhận chi tiết cách sửa, file thay đổi cùng bằng chứng kiểm thử qua từng đợt (Đợt 0 → Đợt 6).

- Tuân thủ nghiêm kỷ luật **Spec First → TDD (RED → GREEN) → Verify (`ruff`, `pytest`, `oxlint`, `vite build`)**.
- Mỗi đợt được kiểm định độc lập và commit theo đúng chuẩn Conventional Commits.

---

## 2. Tổng Hợp Lỗi & Tiến Độ Khắc Phục Theo Từng Đợt

### Đợt 0 — Dọn Môi Trường, Bảo Vệ `.env` & Khôi Phục Baseline (`verified` — Commit `666bca3`)

| # | Mức độ | Lỗi phát hiện | Cách đã sửa | Trạng thái |
| :- | :--- | :--- | :--- | :--- |
| 0.1 | Nghiêm trọng | File `.env` ở thư mục gốc chứa mật khẩu Supabase DB bị commit vào Git do thiếu `.gitignore` ở gốc. | Đổi mật khẩu DB trên Supabase + cập nhật `backend/.env`; tạo `.gitignore` ở gốc chặn `.env`, `.env.*` (giữ `!.env.example`); chạy `git rm -f .env` xóa hẳn file thừa. | ✅ Đã sửa |
| 0.2 | Trung bình | `.env.example` ở gốc bị lỗi thời (dùng `MINIO_*`, thiếu `STORAGE_*`, `OCR_*`, `REDIS_URL`, `QUEUE_BACKEND`, `JWT_*`) và lệch với `backend/.env.example`. | Đồng bộ cả `.env.example` gốc và `backend/.env.example` khớp hoàn toàn với `backend/app/core/config.py` (thêm `OCR_HASH_SALT`, `OCR_VIETOCR_WEIGHTS`, `OCR_DEVICE`). | ✅ Đã sửa |
| 0.3 | Cao | `backend/.venv` và `backend/uv.lock` chưa đồng bộ với `pyproject.toml` (thiếu `redis`, `rq`), gây lỗi import khi chạy `pytest`; lỗi `.pth` UTF-8 trên đường dẫn tiếng Việt Windows (`D:\Đồ án\...`). | Chạy `uv sync` cập nhật `backend/uv.lock` và `.venv`; chuẩn hóa `_editable_impl_lost_and_found_backend.pth` dùng đường dẫn ngắn ASCII (`D:\NE4D2~1\dino-x\backend`). | ✅ Đã sửa |

**Bằng chứng kiểm định Đợt 0:**
- DB Ping (`SELECT 1`): `1` (PASS)
- `ruff check app/ tests/ ocr_service/ gdino_service/`: `All checks passed!`
- `pytest -q tests/`: `123 passed` (`10.14s`)
- `frontend`: `npm run lint` (0 errors, 11 warnings), `npm run build` (PASS)

---

### Đợt 1 — Vá Bảo Mật & Rò Rỉ PII (`verified`)

| # | Mức độ | Lỗi phát hiện | Cách đã sửa | Trạng thái |
| :- | :--- | :--- | :--- | :--- |
| 1.1 | Nghiêm trọng | `GET /api/matching/my-matches` trả thẳng `img.original_url` thay vì `resolve_public_image_url(img)`, làm lộ ảnh thẻ gốc chưa che cho người gửi claim một chiều. | Dùng `resolve_public_image_url(img, is_card_post=...)` trong `matching_service.get_my_matches` và `get_post_matches`. | ✅ Đã sửa |
| 1.2 | Nghiêm trọng | Ảnh thẻ gốc lộ công khai trong cửa sổ `run_async=true` (khi `blurred_url` còn `None`) và khi OCR microservice fail (`detection_service.py:230-234` bỏ qua bước blur). | Thêm `is_card_post` vào `resolve_public_image_url` & `resolve_public_crop_url` (`card_redactor.py`, `post_service.py`, `matching_service.py`): trả `None` khi ảnh thẻ đang `pending/processing` chưa có `blurred_url`; sửa `detection_service.py` luôn chạy `redact_image_safely` kể cả khi `ocr_summary["failed"] > 0`; mở rộng `ocr_service.backfill_card_blur` bao phủ cả ảnh thẻ chưa có `CardOCRResult`. | ✅ Đã sửa |
| 1.3 | Nghiêm trọng | Ảnh blurred JPEG copy nguyên khối `exif` gốc (`card_redactor.py:794-875`), có nguy cơ lộ EXIF thumbnail chưa che và tọa độ GPS; lệch tọa độ EXIF giữa `gdino_service` (OpenCV auto-transpose) và `cropper.py` / `card_redactor.py` (PIL không transpose). | Luôn gọi `ImageOps.exif_transpose()` trong cả `crop_image_bbox()` (`cropper.py`) và `redact_card_on_full_image()` (`card_redactor.py`), và **xóa hoàn toàn EXIF** khi lưu ảnh blurred public. | ✅ Đã sửa |
| 1.4 | Cao | Lọt PII dạng text & số thẻ tách dòng: `_BANK_PAN_RE` bỏ sót số thẻ 16 chữ số tách thành 2–4 box; `sanitize_raw_ocr_text` bỏ sót PAN 13–15/17–19 chữ số, CVV/CVC, MRZ mặt sau CCCD, số thẻ có dấu cách/chấm, expiry thẻ ngân hàng. | Thêm quy tắc 5 trong `classify_sensitive_ocr_boxes` gộp các box số thẳng hàng cùng hàng thành PAN 13–19 số + hỗ trợ CVV 4 số & MSSV có gạch nối; mở rộng `sanitize_raw_ocr_text` (`card_parser.py`) che MRZ (`[MRZ REDACTED]`), CVV/CVC, PAN 13–19 số, expiry `MM/YY` trên `bank_card`, CCCD có dấu cách/chấm *(giữ nguyên MSSV trên `student_card` theo chính sách nghiệp vụ)*. | ✅ Đã sửa |
| 1.5 | Nghiêm trọng | Stored XSS trên `/map` (`MapRoutePage.jsx:132,180`) do truyền string `p.title`, `pt.note` trực tiếp vào Leaflet `bindTooltip()` (gán `innerHTML`). | Tạo helper DOM `createSafeTooltipNode(text)` dùng `document.createElement('span')` + `textContent` cho toàn bộ `bindTooltip` trong `frontend/src/pages/MapRoutePage.jsx`. | ✅ Đã sửa |
| 1.6 | Nghiêm trọng | Các API AI, backfill, stats, evaluate (`detection.py`, `embeddings.py`, `ocr.py`, `matching.py`) không có Auth/RBAC; `GET /api/detection/feed` lộ bài `closed`. | Gắn `get_current_admin` cho `/detection/{process-image,backfill,stats,feed}`, `/embeddings/*`, `/ocr/{backfill,backfill-blur}`, `/matching/{evaluate,backfill}`; gắn `get_current_user` + kiểm tra chủ bài/Admin (`assert_can_access_post_detection`) cho `/detection/process-post/{id}` & `/detection/status/{id}`; gắn `get_current_user` cho `POST /ocr/extract-card`; mặc định lọc `Post.status == active` trong `detection/feed`. | ✅ Đã sửa |
| 1.7 | Nghiêm trọng | CORS mở `allow_origins=["*"]` kèm `allow_credentials=True` (`main.py`); `JWT_SECRET_KEY` và `OCR_HASH_SALT` dùng default cứng không có guard môi trường production (`config.py`). | Thêm `APP_ENV`, `CORS_ORIGINS`, `resolved_cors_origins` và `@model_validator` trong `config.py` (chặn `APP_ENV=production` nếu dùng secret/salt mặc định hoặc wildcard `*`); cấu hình `CORSMiddleware` trong `main.py` theo allowlist tường minh; cập nhật `.env.example` và `backend/.env.example`. | ✅ Đã sửa |
| 1.8 | Cao | Thiếu kiểm tra dung lượng, số lượng, MIME/nội dung ảnh khi upload (`POST /api/posts`, `POST /api/ocr/extract-card`); `s3.py` crash nếu `filename` là `None`. | Tạo `backend/app/core/upload_validation.py` kiểm tra giới hạn 10 ảnh/bài, tối đa 10MB/ảnh (đọc theo chunk chống OOM), allowlist JPG/PNG/WEBP + verify bằng Pillow, không tin `Content-Type` client; áp dụng tại `post_service.create_post`, `posts.py`, `ocr.py`; dọn file S3 khi rollback ở `create_post`; guard `filename=None` ở `s3.py`. | ✅ Đã sửa |
| 1.9 | Cao | `gdino_service/server.py` cho phép đọc file local tùy ý và tải URL tùy ý (SSRF), leak temp file khi `urlopen` lỗi, và gọi `_prepare_image_file` ngoài `try/except`. | `detection_service.py` luôn gửi `original_bytes` dạng data-URI base64; `gdino_service/server.py` tắt mặc định đọc đường dẫn local & URL (chỉ bật qua env flag `GDINO_ALLOW_LOCAL_PATHS`/`GDINO_ALLOW_REMOTE_URLS`), giới hạn 15MB, dọn temp file an toàn trong `try/finally`, lazy-import `torch` trong `lifespan`, và trả HTTP 400 cho ảnh không hợp lệ. | ✅ Đã sửa |

---

### Đợt 2 — Ổn Định AI Pipeline & Redis RQ Worker (`verified`)

| # | Mức độ | Lỗi phát hiện | Cách đã sửa | Trạng thái |
| :- | :--- | :--- | :--- | :--- |
| 2.1 | Nghiêm trọng | Rò rỉ kết nối Redis `ConnectionPool` trên mỗi lần gọi `get_post_job_status()`, `check_health()`, `_enqueue_via_redis()`. | Dùng chung 1 `ConnectionPool` + 1 `Redis` client được bảo vệ bằng `_conn_lock` trong `backend/app/infrastructure/queue/redis_queue.py`. | ✅ Đã sửa |
| 2.2 | Nghiêm trọng | `image.processing_status = completed` được commit trước khi chạy CLIP Embedding, Card OCR và Privacy Blur (gây dừng polling sớm và bỏ sót khi retry). | Giữ `processing_status = processing` trong suốt Detection → CLIP → OCR → Blur, chỉ commit `completed` tại bước 8D cuối `detection_service.process_single_image()`. | ✅ Đã sửa |
| 2.3 | Cao | Nuốt exception khiến `Retry(max=3)` của RQ không bao giờ kích hoạt; ảnh bị kẹt `processing` mãi nếu worker crash; `stopped`/`canceled` của RQ không được ánh xạ. | `run_post_ai_pipeline_job()` (`tasks.py`) raise `RuntimeError` nếu toàn bộ ảnh fail để RQ retry; bổ sung callback `on_failure=mark_post_ai_pipeline_failed`; `backfill_unprocessed_images()` thu hồi cả ảnh `processing` quá hạn `AI_JOB_TIMEOUT_SECONDS`; `resolve_post_ai_processing_status()` map `stopped`/`canceled` sang `"failed"`. | ✅ Đã sửa |
| 2.4 | Cao | Enqueue đè job đang `queued`/`started`; 2 worker xử lý song song 1 ảnh. | `_enqueue_via_redis()` bỏ qua enqueue trùng nếu job đang active (hoặc tạo `job_id` riêng khi `force_reprocess=True`); `process_single_image()` skip ảnh đang `processing` nếu không `force_reprocess`. | ✅ Đã sửa |
| 2.5 | Cao | Thiếu thread-safety lock khi suy luận AI đồng thời (`gdino_service`, `ocr_service`, `CardOCREngine`); lỗi polygon rỗng ở `crop_text_polygon`. | Thêm `_infer_lock` trong `gdino_service/server.py`, `ocr_service/server.py` và `_load_lock` + `_infer_lock` trong `CardOCREngine`; thêm guard `crop.size == 0` ở `crop_text_polygon`. | ✅ Đã sửa |
| 2.6 | Cao | S3 object mồ côi khi reprocess/crash/delete; xóa `old_blurred_url` trước `db.commit()`; `S3Storage` gọi `head_bucket` lúc import; Redis sập trả 500 sau khi đã lưu bài. | Thu gom & xóa `old_crop_urls` sau commit, xóa `uploaded_crop_keys` khi rollback; xóa `old_blurred_url` sau `db.commit()` ở `ocr_service.redact_image_safely`; hủy job RQ (`cancel_post_job`) trong `delete_post()`; lazy-init `S3Storage` với `connect_timeout=5`/`read_timeout=15` và chuẩn hóa URL/key bằng `urlparse`; xử lý graceful `deferred_pending` ở `POST /api/posts` và HTTP 503 ở `POST /api/detection/process-post/{id}`. | ✅ Đã sửa |
| 2.7 | Trung bình | `DinoClient` bỏ qua `max_retries` cho Grounding DINO và không gọi `rotate_token()`; `compute_card_ocr_score` match chéo `card_type` và ghi đè `SEMANTIC_MISMATCH_PENALTY`; RQ worker fork cold-load CLIP mỗi job; tải lại ảnh S3 thừa ở full-frame OCR. | Bật retry + backoff cho `_detect_via_grounding_dino` và gọi `rotate_token()` + dựng lại `Client` trong vòng lặp `_detect_via_dinox`; kiểm tra tương thích `card_type` trong `compute_card_ocr_score` và cấm OCR boost vượt Semantic Gate trong `compute_match_scores`; preload tasks + mặc định `SimpleWorker` (`AI_WORKER_SIMPLE=true`) giữ CLIP ấm trong RAM; tái sử dụng `original_bytes` cho full-frame OCR. | ✅ Đã sửa |

---

### Đợt 3 — Logic Nghiệp Vụ Backend, Hợp Đồng API & DB Migration (`verified`)

| # | Mức độ | Lỗi phát hiện | Cách đã sửa | Trạng thái |
| :- | :--- | :--- | :--- | :--- |
| 3.1 | Cao | Bài bị Admin ẩn (`closed`) vẫn xem công khai qua `GET /api/posts?status=closed`, `GET /api/posts/{id}`; chính chủ tự mở lại bài `closed` được; ẩn bài không reject match đang chờ hay đóng report trùng bài. | Chặn non-admin query `status=closed` (403) và xem chi tiết bài `closed` (404); chặn user tự mở lại bài `closed` (`PermissionError` -> 403); `admin_service.review_report(hide_post)` và `bulk_update_post_status(closed)` tự reject match `pending` và đóng các report trùng bài; ngăn user tự báo cáo bài mình hoặc spam trùng report pending. | ✅ Đã sửa |
| 3.2 | Cao | Vòng đời Match thiếu kiểm tra 2 bài `active`, thiếu row-lock `FOR UPDATE`, `resolve_match` bỏ sót match `confirmed` khác (double-resolve), `backfill_matches` xóa match đã có `lost_confirmed`/`found_confirmed` và ngoài `limit_posts`, Admin là chủ bài không reset được match. | Áp dụng `SELECT ... FOR UPDATE` trong `_load_match_and_posts(for_update=True)` trên session DB thật; bắt buộc 2 bài `active` khi confirm/resolve; `resolve_match` đóng mọi match `!= rejected`; bảo vệ `verification_note` của người mất; `backfill_matches` giữ nguyên match đã claim và giới hạn phạm vi cắt theo `limit_posts`; `match_post` bỏ qua bài không `active`; `update_match_status(pending)` kiểm tra `role == "admin"` trực tiếp. | ✅ Đã sửa |
| 3.3 | Cao | Validation lỏng cho tạo/sửa bài (`title` trắng, `category_id` không tồn tại, tọa độ/bán kính/JSON sai trả 500, không xóa trống được `location_name`); sửa bài/vị trí không tính lại match; `/map` không giới hạn số dòng. | Validate chặt `title`, `category_id`, tọa độ/bán kính/JSON `route_points` trả HTTP 400; sửa `resolved_loc` giữ được `""` khi xóa địa chỉ; enqueue re-matching nền khi sửa bài/vị trí; giới hạn `get_map_posts(limit=300, max=500)`; siết schema `auth.py` (strip non-blank `full_name`), `post.py` (`route_points` max 5), `matching.py` (`verification_note` max 1000). | ✅ Đã sửa |
| 3.4 | Cao | Đổi mật khẩu / khóa tài khoản không vô hiệu hóa JWT cũ; đăng ký / tạo danh mục trùng đồng thời trả 500 thay vì 409. | Thêm cột `users.token_version`, gắn claim `tv` vào JWT (`security.py`) và kiểm tra trong `dependencies.py`; tăng `token_version` khi `change_password` hoặc Admin khóa user; bắt `IntegrityError` -> rollback -> raise 409 conflict ở `auth_service` & `category_service`; sắp xếp và nâng trần `get_all_categories` lên 500. | ✅ Đã sửa |
| 3.5 | Trung bình | `AdminReportPostSummary` cắt mất `raw_image_urls`/`blurred_image_urls`; CSV Formula Injection; `GET /api/matching/post/{id}` trả 403 thay 401, trả cả `rejected`, sai `total`; `evaluation_service` tie-breaker thiên vị ground-truth. | Thêm `raw_image_urls`/`blurred_image_urls` vào `AdminReportPostSummary`; thêm `_sanitize_csv_cell` chặn tiền tố `=+-@\t\r`; chuyển `GET /api/matching/post/{id}` dùng `get_current_user` (401), lọc `!= rejected`, tính `total` trước khi cắt `[:limit]`; dùng tie-breaker trung lập trong `evaluation_service.py`. | ✅ Đã sửa |
| 3.6 | Cao | Thiếu ràng buộc unique & chỉ mục DB; `alembic/env.py` lỗi nếu password có `%`. | Escape `%` -> `%%` trong `alembic/env.py`; thêm constraint & index vào models (`MatchResult`, `ObjectEmbedding`, `Post`, `PostImage`, `DetectedObject`, `PostReport`, `User`) và chạy thành công migration idempotent `f4dc9972233e` (`alembic upgrade head`). | ✅ Đã sửa |

---

### Đợt 4 — Sửa Lỗi Crash & Tích Hợp API Frontend (`pending`)

- [ ] **4.1 `[Nghiêm trọng]`** Helper `extractApiErrorMessage(err, fallback)` xử lý mảng 422 FastAPI trên mọi trang + thêm `ErrorBoundary` ở `App.jsx`.
- [ ] **4.2 `[Cao]`** Thêm Axios 401 response interceptor + đồng bộ đăng xuất giữa các tab (`storage` event); xóa file trùng `src/api.js`.
- [ ] **4.3 `[Cao]`** Sửa `MyPostsPage`: gửi `phone: profilePhone.trim()` để xóa được SĐT; chống double-click bằng per-item busy; đọc `?tab=matches`; sửa badge pending; ẩn nút mở lại với bài `closed`; thêm phân trang.
- [ ] **4.4 `[Cao]`** Sửa `PostDetailPage`: `MiniRouteMap` không re-init mỗi 2.5s; reset `activeImage`/modal khi đổi `postId`; polling bằng `setTimeout` tuần tự + timeout UI; disable nút quét lại khi AI đang chạy; ẩn Confirm với Admin không phải chủ bài; **hiển thị khối thông tin Card OCR**.
- [ ] **4.5 `[Cao]`** Sửa trang Admin (`AdminOverviewPage`, `AdminPostsReportsPage`, `AdminUsersCategoriesPage`): hết treo spinner khi lỗi API, sửa biểu đồ tràn 100%, thêm phân trang, empty-state, link xem bài trong drawer, ẩn nút duyệt ở report đã xử lý, chặn Admin tự khóa/hạ quyền mình + modal xác nhận.
- [ ] **4.6 `[Cao]`** Sửa `CreatePostPage`, `MapPicker`, `MapRoutePage`: bỏ fetch thừa `/categories`, `revokeObjectURL`, reset input file, race condition geocode, GPS không xóa lộ trình, debounce search 300ms, sửa `initialPostId` snap-back & vẽ đủ tuyến đối lập.

---

### Đợt 5 — Đánh Bóng UI/UX, Accessibility & Dọn 11 Warning `oxlint` (`pending`)

- [ ] **5.1 `[Trung bình]`** Hiển thị banner lỗi + nút `"Thử lại"` thay vì giả làm trạng thái rỗng ở các trang danh sách.
- [ ] **5.2 `[Trung bình]`** Kéo-thả ảnh thật ở `CreatePostPage`, hiện nút xóa ảnh trên mobile, bỏ vòng bán kính 300m cho bài `found`, vẽ hành lang cho `route` mode trên `MapPicker`.
- [ ] **5.3 `[Trung bình]`** Component `<Modal>` (Escape, click nền, `role="dialog"`) và `<SafeImage>` (`onError` fallback); feedback `"Đã sao chép"` cho nút copy SĐT; responsive mobile `MapRoutePage` & `AdminLayout`; sửa luồng báo cáo cho khách/chủ bài và redirect khi đã đăng nhập.
- [ ] **5.4 `[Thấp]`** Sửa copy/typo tiếng Việt, xóa `tailwind.config.js` thừa, thay favicon TìmLại, đồng bộ `minLength`/`maxLength`, dọn sạch 11 warning `oxlint`.

---

### Đợt 6 — Docker, Nginx, Env Templates & Scripts Vận Hành (`pending`)

- [ ] **6.1 `[Cao]`** Sửa deadlock tải weights của `gdino_service` / `ocr_service` trên máy clone mới; sửa healthcheck `timlai_worker` kiểm tra RQ worker thật.
- [ ] **6.2 `[Trung bình]`** Cho `ClipEmbedder` đọc `FASTEMBED_CACHE_PATH`; tối ưu multi-stage `backend/Dockerfile` + non-root user.
- [ ] **6.3 `[Trung bình]`** Cập nhật `frontend/nginx.conf` (security headers, cache control `index.html` vs `/assets/`, nâng `client_max_body_size` & timeout).
- [ ] **6.4 `[Trung bình]`** Khai báo tường minh `opencv-python-headless`, `pillow`, `numpy`, `requests` trong `pyproject.toml`; cập nhật `start_all.{ps1,sh,bat}` (bật kèm RQ worker), `check_all.sh` và `Makefile` (Windows-friendly + `ruff format --check`).

---

## 3. Nhật Ký Bằng Chứng Kiểm Định (Verification Log)

### Đợt 0 (2026-12-04 — Commit `666bca3`)
```text
DB_PING=1 (exit 0)
ruff check app/ tests/ ocr_service/ gdino_service/ -> All checks passed!
pytest -q tests/ -> 123 passed, 2 warnings in 10.14s
frontend npm run lint -> 0 errors, 11 warnings
frontend npm run build -> built cleanly
```

### Đợt 1 (2026-12-04 — Commit `5fe9b13`)
```text
ruff check app/ tests/ ocr_service/ gdino_service/ -> All checks passed!
pytest -q tests/ -> 134 passed, 2 warnings in 7.45s (gồm 11 test mới trong tests/test_security_and_privacy_phase1.py)
frontend npm run lint -> 0 errors, 11 warnings
frontend npm run build -> built cleanly (470ms)
```

### Đợt 2 (2026-12-04 — Commit `ec086ed`)
```text
ruff check app/ tests/ ocr_service/ gdino_service/ -> All checks passed!
pytest -q tests/ -> 142 passed, 2 warnings in 8.71s (gồm 8 test mới trong tests/test_ai_pipeline_phase2.py)
```

### Đợt 3 (2026-12-04)
```text
alembic upgrade head -> Running upgrade d67750630f27 -> f4dc9972233e (exit 0)
ruff check app/ tests/ ocr_service/ gdino_service/ -> All checks passed!
pytest -q tests/ -> 151 passed, 2 warnings in 8.59s (gồm 9 test mới trong tests/test_business_logic_phase3.py)
```
