# Thiết Kế Lại Giao Diện & Chuyển Động Trang Đăng Nhập / Đăng Ký (TìmLại)

## Cập nhật theo ảnh tham chiếu

- [x] Đặt form đăng nhập bên trái và form đăng ký bên phải trên desktop. Ưu tiên form trên màn hình nhỏ.
- [x] Tạo minh họa với các đồ vật chuyển động độc lập và hỗ trợ chế độ giảm chuyển động.
- [x] Kiểm tra xác nhận mật khẩu trước khi gọi API đăng ký.
- [x] Kiểm tra lint và build.

- **Ngày tạo:** 2026-12-12
- **Phạm vi (Scope):** `frontend`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

### Vấn đề cần giải quyết:
- Trang `LoginPage.jsx` và `RegisterPage.jsx` hiện dùng nền phẳng `#f8fafc`, cột minh họa bên trái tĩnh và chưa truyền tải được bản sắc AI Lost & Found (Grounding DINO, CLIP 512D, Card OCR che mờ PII, đối chiếu lộ trình GPS, bảo mật 2 chiều).
- Thiếu chuyển động vào trang, chuyển đổi trực quan giữa Đăng nhập ↔ Đăng ký và phản hồi tương tác trên form.

### Mục tiêu cần đạt (Goals):
- [x] Thêm bộ animation keyframes tối ưu hiệu năng trong `frontend/src/index.css`, có `@media (prefers-reduced-motion: reduce)` và `motion-reduce:animate-none`.
- [x] Tách shell dùng chung `frontend/src/components/AuthShell.jsx` (header gọn, nền lưới tọa độ + vầng sáng ambient, layout 2 cột, card form glassmorphic kèm pill chuyển nhanh Đăng nhập ↔ Đăng ký).
- [x] Tạo sân khấu hình động SVG + tương tác `frontend/src/components/AuthShowcaseVisual.jsx` bám sát đề tài Lost & Found AI:
  - **Login:** Sân khấu radar bản đồ lộ trình SVG có tuyến đường nét đứt chuyển động, khung bbox Grounding DINO bám vật thể luân chuyển 3 tình huống + Carousel câu chuyện trả đồ thành công.
  - **Register:** Sân khấu 3 bước tương tác tự chạy & chọn được (*Quét OCR che mờ PII thẻ*, *Đối chiếu lộ trình GPS 2 phía*, *Mở khóa liên hệ 2 chiều*), đồng bộ highlight với 3 thẻ tính năng.
- [x] Nâng cấp `LoginPage.jsx` và `RegisterPage.jsx`: micro-interactions cho input, checklist mật khẩu realtime, shimmer CTA button, shake khi báo lỗi, giữ nguyên toàn bộ logic xác thực/chuyển hướng hiện tại.

### Những gì KHÔNG làm trong đợt này (Non-goals):
- Không thay đổi backend API (`/api/auth/login`, `/api/auth/register`) hay `AuthContext`.
- Không cài thêm thư viện ngoài nặng bundle (dùng thuần React + SVG + Lucide + CSS keyframes).

---

## 2. Danh Sách Công Việc (Tasks Breakdown)

- [x] **Task 1 (`frontend/src/index.css`):** Bổ sung `@keyframes` (`auth-float`, `auth-blob-drift`, `auth-scan-sweep`, `auth-dash-flow`, `auth-fade-up`, `auth-shake`, `auth-shimmer`) và reduced-motion media query.
- [x] **Task 2 (`frontend/src/components/AuthShell.jsx`):** Xây dựng layout shell dùng chung cho cả Login & Register.
- [x] **Task 3 (`frontend/src/components/AuthShowcaseVisual.jsx`):** Xây dựng sân khấu hình động SVG chủ đề Lost & Found AI cho 2 mode `login` và `register`.
- [x] **Task 4 (`LoginPage.jsx` & `RegisterPage.jsx`):** Tích hợp shell + visual + form micro-interactions đầy đủ accessibility.
- [x] **Task 5 (Verify):** Chạy `npm run lint` (`oxlint`) và `npm run build` (`vite build`).

---

## 3. Bằng Chứng Kiểm Định (Verification Evidence)

```text
(Chờ kiểm định sau khi hoàn tất) -> Đã chạy:
Frontend:
- npm run lint (oxlint): Found 0 warnings and 0 errors (31 files, 75ms)
- npm run build (vite build): ✓ 1925 modules transformed, built in 508ms
```
