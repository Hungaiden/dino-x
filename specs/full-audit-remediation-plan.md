# Kế Hoạch Rà Soát & Khắc Phục Toàn Diện Codebase (Dino-X / TìmLại)

- **Ngày tạo:** 2026-12-04
- **Phạm vi (Scope):** `fullstack` (`backend`, `frontend`, `ai-services`, `docker`, `infra`)
- **Trạng thái:** `verified` (Hoàn tất toàn bộ Đợt 0 → Đợt 6 trên nhánh `fix/full-audit-remediation`)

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

### Đợt 1 — Vá Bảo Mật & Rò Rỉ PII (`verified` — Commit `5fe9b13`)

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

### Đợt 2 — Ổn Định AI Pipeline & Redis RQ Worker (`verified` — Commit `ec086ed`)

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

### Đợt 3 — Logic Nghiệp Vụ Backend, Hợp Đồng API & DB Migration (`verified` — Commit `030b506`)

| # | Mức độ | Lỗi phát hiện | Cách đã sửa | Trạng thái |
| :- | :--- | :--- | :--- | :--- |
| 3.1 | Cao | Bài bị Admin ẩn (`closed`) vẫn xem công khai qua `GET /api/posts?status=closed`, `GET /api/posts/{id}`; chính chủ tự mở lại bài `closed` được; ẩn bài không reject match đang chờ hay đóng report trùng bài. | Chặn non-admin query `status=closed` (403) và xem chi tiết bài `closed` (404); chặn user tự mở lại bài `closed` (`PermissionError` -> 403); `admin_service.review_report(hide_post)` và `bulk_update_post_status(closed)` tự reject match `pending` và đóng các report trùng bài; ngăn user tự báo cáo bài mình hoặc spam trùng report pending. | ✅ Đã sửa |
| 3.2 | Cao | Vòng đời Match thiếu kiểm tra 2 bài `active`, thiếu row-lock `FOR UPDATE`, `resolve_match` bỏ sót match `confirmed` khác (double-resolve), `backfill_matches` xóa match đã có `lost_confirmed`/`found_confirmed` và ngoài `limit_posts`, Admin là chủ bài không reset được match. | Áp dụng `SELECT ... FOR UPDATE` trong `_load_match_and_posts(for_update=True)` trên session DB thật; bắt buộc 2 bài `active` khi confirm/resolve; `resolve_match` đóng mọi match `!= rejected`; bảo vệ `verification_note` của người mất; `backfill_matches` giữ nguyên match đã claim và giới hạn phạm vi cắt theo `limit_posts`; `match_post` bỏ qua bài không `active`; `update_match_status(pending)` kiểm tra `role == "admin"` trực tiếp. | ✅ Đã sửa |
| 3.3 | Cao | Validation lỏng cho tạo/sửa bài (`title` trắng, `category_id` không tồn tại, tọa độ/bán kính/JSON sai trả 500, không xóa trống được `location_name`); sửa bài/vị trí không tính lại match; `/map` không giới hạn số dòng. | Validate chặt `title`, `category_id`, tọa độ/bán kính/JSON `route_points` trả HTTP 400; sửa `resolved_loc` giữ được `""` khi xóa địa chỉ; enqueue re-matching nền khi sửa bài/vị trí; giới hạn `get_map_posts(limit=300, max=500)`; siết schema `auth.py` (strip non-blank `full_name`), `post.py` (`route_points` max 5), `matching.py` (`verification_note` max 1000). | ✅ Đã sửa |
| 3.4 | Cao | Đổi mật khẩu / khóa tài khoản không vô hiệu hóa JWT cũ; đăng ký / tạo danh mục trùng đồng thời trả 500 thay vì 409. | Thêm cột `users.token_version`, gắn claim `tv` vào JWT (`security.py`) và kiểm tra trong `dependencies.py`; tăng `token_version` khi `change_password` hoặc Admin khóa user; bắt `IntegrityError` -> rollback -> raise 409 conflict ở `auth_service` & `category_service`; sắp xếp và nâng trần `get_all_categories` lên 500. | ✅ Đã sửa |
| 3.5 | Trung bình | `AdminReportPostSummary` cắt mất `raw_image_urls`/`blurred_image_urls`; CSV Formula Injection; `GET /api/matching/post/{id}` trả 403 thay 401, trả cả `rejected`, sai `total`; `evaluation_service` tie-breaker thiên vị ground-truth. | Thêm `raw_image_urls`/`blurred_image_urls` vào `AdminReportPostSummary`; thêm `_sanitize_csv_cell` chặn tiền tố `=+-@\t\r`; chuyển `GET /api/matching/post/{id}` dùng `get_current_user` (401), lọc `!= rejected`, tính `total` trước khi cắt `[:limit]`; dùng tie-breaker trung lập trong `evaluation_service.py`. | ✅ Đã sửa |
| 3.6 | Cao | Thiếu ràng buộc unique & chỉ mục DB; `alembic/env.py` lỗi nếu password có `%`. | Escape `%` -> `%%` trong `alembic/env.py`; thêm constraint & index vào models (`MatchResult`, `ObjectEmbedding`, `Post`, `PostImage`, `DetectedObject`, `PostReport`, `User`) và chạy thành công migration idempotent `f4dc9972233e` (`alembic upgrade head`). | ✅ Đã sửa |

---

### Đợt 4 — Sửa Lỗi Crash & Tích Hợp API Frontend (`verified` — Commit `9a85fd4`)

| # | Mức độ | Lỗi phát hiện | Cách đã sửa | Trạng thái |
| :- | :--- | :--- | :--- | :--- |
| 4.1 | Nghiêm trọng | React crash trắng trang khi hiển thị lỗi 422 FastAPI (`detail` là mảng object `{loc, msg, type}`) và không có ErrorBoundary toàn ứng dụng. | Thêm helper `extractApiErrorMessage(err, fallback)` trong `frontend/src/api/client.js`, áp dụng trên toàn bộ trang FE; tạo `frontend/src/components/ErrorBoundary.jsx` bọc `App.jsx`. | ✅ Đã sửa |
| 4.2 | Cao | Thiếu interceptor xử lý 401 khi token hết hạn/bị thu hồi, không đồng bộ đăng xuất giữa các tab, còn file trùng `src/api.js`. | Thêm `AUTH_UNAUTHORIZED_EVENT` + Axios 401 response interceptor trong `src/api/client.js`; lắng nghe `AUTH_UNAUTHORIZED_EVENT` & `storage` event trong `AuthContext.jsx`; xóa `src/api.js` và đổi import `MapPicker.jsx` sang `../api/client`; xử lý `redirectTo` an toàn & redirect user đã đăng nhập tại `LoginPage`/`RegisterPage`. | ✅ Đã sửa |
| 4.3 | Cao | `MyPostsPage` gửi `phone: undefined` nên không xóa được SĐT; double-click gây lỗi 409; không đọc `?tab=matches`; sai badge pending; hiện nút mở lại cho bài `closed`; thiếu phân trang & báo lỗi tải. | Sửa gửi `phone: profilePhone.trim()`; thêm `actionBusyId` theo từng bài/match; đồng bộ `?tab=` với `useSearchParams`; tính `pendingIncomingCount` chuẩn; đổi bài `closed` sang badge `"Đã bị đóng / ẩn"`; thêm phân trang (`POSTS_PAGE_SIZE=20`), `authLoading` spinner và banner `loadError`. | ✅ Đã sửa |
| 4.4 | Cao | `PostDetailPage`: `MiniRouteMap` re-init mỗi 2.5s do phụ thuộc object `post`; không reset state khi đổi `postId`; polling bằng `setInterval` chồng request; không disable nút quét lại; Admin không phải chủ bài thấy nút Confirm gây 403; chưa hiển thị dữ liệu `card_ocr_results`. | Ổn định deps của `MiniRouteMap` & chỉ vẽ vòng bán kính cho bài `lost`; reset `activeImage`/modal theo `postId`; đổi polling sang `setTimeout` tuần tự + `pollTimedOut` banner; disable nút quét lại khi AI đang chạy; kiểm tra `canConfirmMatch` ẩn nút 403 với non-owner Admin; hiển thị khối thông tin `card_ocr_results` đã che; dẫn link `/my-posts?tab=matches`. | ✅ Đã sửa |
| 4.5 | Cao | Các trang Admin treo spinner vô hạn khi lỗi API (`AdminOverviewPage`), cột stacked chart tràn >100%, thiếu debounce/phân trang/empty-state/chọn tất cả, drawer report không có link bài & vẫn hiện nút duyệt cho report đã xử lý, Admin tự khóa/hạ quyền chính mình được. | Thêm `error` state + nút thử lại; chuẩn hóa chiều cao stacked chart; thêm debounce 300ms, chỉ fetch tab đang mở, phân trang 25 dòng, Select-All, empty-state; thêm link tới bài & ẩn nút duyệt khi `status !== 'pending'`; dùng `useAuth()` khóa nút tự hạ quyền/tự khóa + `window.confirm`, `actionBusy`/`actionBusyId`, `try/catch` xuất CSV. | ✅ Đã sửa |
| 4.6 | Cao | `CreatePostPage` gọi thừa `/categories` khi đổi danh mục, rò rỉ blob URL preview, không chọn lại được cùng file, còn `ocrResult` cũ; `MapPicker` race condition geocode & nút GPS xóa mất lộ trình; `MapRoutePage` không debounce, `initialPostId` tự snap-back, thiếu stale-response guard & thiếu vẽ full tuyến đối lập. | Fetch `/categories` 1 lần, `URL.revokeObjectURL` trong cleanup, reset `e.target.value = ''`, xóa `ocrResult` khi đổi ảnh/danh mục; hủy geocode cũ theo request id & giữ waypoints khi bấm GPS ở chế độ `route`; thêm debounce 300ms, `initialAppliedRef`, stale guard `cancelled`, banner `mapError` + Retry và vẽ đầy đủ `route_points` đối lập ở `MapRoutePage`. | ✅ Đã sửa |

---

### Đợt 5 — Đánh Bóng UI/UX, Accessibility & Dọn Sạch Warning `oxlint` (`verified` — Commit `648585b`)

| # | Mức độ | Lỗi phát hiện | Cách đã sửa | Trạng thái |
| :- | :--- | :--- | :--- | :--- |
| 5.1 | Trung bình | `FeedPage` giả lập trạng thái rỗng khi lỗi API, không lưu filter/trang lên URL, không cuộn lên đầu khi đổi trang. | Thêm banner `loadError` + nút `"Thử lại"`, đồng bộ bộ lọc (`type`, `category`, `status`, `q`, `page`) với `useSearchParams`, cuộn đầu trang khi đổi trang, và bảo vệ stale response bằng `cancelled`. | ✅ Đã sửa |
| 5.2 | Trung bình | `CreatePostPage` không hỗ trợ kéo-thả thật, nút xóa ảnh bị ẩn trên mobile, thiếu `max` cho `eventTime`, reverse geocode ghi đè địa chỉ gõ tay, lộ thuật ngữ nội bộ; `MapPicker` chưa vẽ hành lang ở chế độ `route` & lệch màu design system; `MapRoutePage` cao cố định 640px trên mobile, thiếu nút đóng drawer/thông báo GPS, hiện hành lang cho bài `found`, gõ nhầm tiếng Việt. | Bổ sung drag-and-drop (`onDragOver`/`onDrop`), hiện nút xóa ảnh trên mobile, thêm `max` cho `eventTime`, giữ địa chỉ người dùng tự gõ (`locationManualRef`), thay copy thân thiện; vẽ vòng hành lang theo `radiusMeters` + chuẩn hóa màu `#0f766e`/slate + null ref khi unmount ở `MapPicker`; chiều cao responsive `h-[380px] sm:h-[500px] lg:h-[640px]`, nút `X` đóng drawer, notice GPS fallback, sửa copy/typo ở `MapRoutePage`. | ✅ Đã sửa |
| 5.3 | Trung bình | Các modal viết tay thiếu Escape/backdrop/ARIA; ảnh lỗi không có fallback; copy SĐT không có phản hồi & lỗi trên HTTP LAN; chủ bài thấy nút tự báo cáo, khách mở modal trước khi redirect; `AdminLayout` đăng xuất không chuyển trang và chiếm màn hình mobile. | Tạo component dùng chung `Modal.jsx` (`role="dialog"`, `aria-modal`, Escape, click nền), `SafeImage.jsx` (`onError` fallback) và `utils/clipboard.js`; tích hợp vào `PostCard`, `PostDetailPage`, `MyPostsPage`, `AdminUsersCategoriesPage`; thêm `"✓ Đã sao chép"`, ẩn nút báo cáo với `isOwner` & redirect khách tới `/login` trước khi mở modal; sửa `AdminLayout` chuyển `/` khi logout + menu thu gọn trên mobile; format ngày `DD/MM` trên biểu đồ `AdminOverviewPage`. | ✅ Đã sửa |
| 5.4 | Thấp | `tailwind.config.js` & `autoprefixer` thừa với Tailwind v4; favicon mặc định của Vite; `formatRelativeTime(null)` trả `'Vừa xong'`; thiếu `htmlFor`/`aria-label`/`maxLength`; còn 11–13 warning `oxlint`. | Xóa `tailwind.config.js` & `autoprefixer`; thay `public/favicon.svg` bằng biểu tượng TìmLại (`#0f766e`); sửa `formatRelativeTime(null)` trả `''`; đồng bộ `minLength`/`maxLength`/`htmlFor`/`aria-label`; tách `src/context/useAuth.js` khỏi `AuthContext.jsx` và tối ưu `useEffect`/`useMemo` đưa `oxlint` về **0 errors, 0 warnings**. | ✅ Đã sửa |

---

### Đợt 6 — Docker, Nginx, Env Templates & Scripts Vận Hành (`verified`)

| # | Mức độ | Lỗi phát hiện | Cách đã sửa | Trạng thái |
| :- | :--- | :--- | :--- | :--- |
| 6.1 | Cao | Deadlock tải weights Grounding DINO trên máy clone mới (thiếu checkpoint mặc định), `/health` của `gdino`/`ocr` vẫn trả 200 dù model chưa nạp, `start_period` quá ngắn cho lần tải đầu, và healthcheck `timlai_worker` chỉ ping Redis mà không kiểm tra RQ worker sống. | Tự động tải atomic checkpoint Swin-T OGC mặc định nếu thiếu (`GDINO_AUTO_DOWNLOAD=true`) trong `backend/gdino_service/server.py`; `/health` của `gdino_service` & `ocr_service` trả HTTP 503 khi model chưa nạp; tăng `HEALTHCHECK --start-period=180s` ở cả hai Dockerfile; sửa healthcheck `timlai_worker` trong `docker-compose.yml` kiểm tra `Worker.all(connection=conn)` có worker đăng ký thực sự. | ✅ Đã sửa |
| 6.2 | Trung bình | `ClipEmbedder` bỏ qua biến môi trường `FASTEMBED_CACHE_PATH`; `backend/Dockerfile` không multi-stage, copy `app/` trước khi cài dependencies (hỏng layer cache), giữ lại `build-essential` và chạy quyền `root`. | Thêm `resolve_fastembed_cache_dir()` đọc `FASTEMBED_CACHE_PATH` trong `backend/app/ai/embedding/clip_embedder.py`; viết lại `backend/Dockerfile` 2 stage (`builder` cài deps bằng `uv sync --frozen --no-dev --no-install-project` trước khi copy code, `runtime` không có compiler và chạy bằng user non-root `appuser`). | ✅ Đã sửa |
| 6.3 | Trung bình | `frontend/nginx.conf` giới hạn `client_max_body_size 20m` và `proxy_read_timeout 120s`, thiếu security headers và chưa tách chính sách cache cho `index.html` vs `/assets/`. | Nâng `client_max_body_size 50m`, `proxy_send_timeout`/`proxy_read_timeout 300s`, bổ sung `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, cấu hình `no-cache` cho `/index.html` và `public, max-age=31536000, immutable` cho `/assets/`. | ✅ Đã sửa |
| 6.4 | Trung bình | Thiếu khai báo tường minh `opencv-python`, `pillow`, `numpy`, `requests` trong `pyproject.toml`; `start_all.{ps1,sh,bat}` chưa chạy RQ worker & lỗi đường dẫn/dọn tiến trình; `check_all.sh` bỏ qua khi thiếu `.venv`/`node_modules`; `Makefile` chỉ chạy POSIX và `make lint` tự ghi đè file. | Khai báo tường minh `opencv-python`, `pillow`, `numpy`, `requests` trong `backend/pyproject.toml` (tránh xung đột với `rapidocr-onnxruntime`) và đồng bộ `uv.lock`; nâng cấp `start_all.{ps1,sh,bat}` khởi chạy đủ Backend + RQ Worker + Frontend (sửa `cd /d "%~dp0backend"` ở `.bat`, dọn tiến trình con ở `.sh`); nâng cấp `check_all.sh` tự nhận diện Windows/Linux và fail rõ khi thiếu môi trường; chuẩn hóa `backend/Makefile` đa nền tảng với `ruff format --check app/` trong `make lint`. | ✅ Đã sửa |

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

### Đợt 3 (2026-12-04 — Commit `030b506`)
```text
alembic upgrade head -> Running upgrade d67750630f27 -> f4dc9972233e (exit 0)
ruff check app/ tests/ ocr_service/ gdino_service/ -> All checks passed!
pytest -q tests/ -> 151 passed, 2 warnings in 8.59s (gồm 9 test mới trong tests/test_business_logic_phase3.py)
```

### Đợt 4 (2026-12-04 — Commit `9a85fd4`)
```text
frontend npm run lint -> 0 errors, 13 warnings (sẽ dọn sạch về 0 ở Đợt 5)
frontend npm run build -> built cleanly (452ms)
```

### Đợt 5 (2026-12-04 — Commit `648585b`)
```text
frontend npm run lint -> Found 0 warnings and 0 errors (27 files, 104 rules)
frontend npm run build -> built cleanly (449ms)
```

### Đợt 6 (2026-12-04 — Kiểm định toàn hệ thống cuối cùng)
```text
uv lock -> Resolved 105 packages in 1.54s
ruff format --check app/ -> 82 files already formatted
ruff check app/ tests/ ocr_service/ gdino_service/ -> All checks passed!
pytest -q tests/ -> 155 passed, 2 warnings in 8.64s (tăng +32 test mới so với baseline 123)
docker compose config -q -> exit 0
frontend npm run lint -> Found 0 warnings and 0 errors (27 files, 104 rules)
frontend npm run build -> built cleanly (459ms)
```
