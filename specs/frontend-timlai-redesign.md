# Triển Khai Giao Diện TìmLại (10 Màn Hình Figma) & Dọn Giao Diện Cũ

- **Ngày tạo:** 2026-11-28
- **Phạm vi (Scope):** `frontend`
- **Trạng thái:** `verified`

---

## 1. Mục Tiêu & Ranh Giới (Proposal)

- Thay thế hoàn toàn bộ giao diện prototype cũ (`CreatePostForm.jsx`, `DetectionGallery.jsx`, `MapExplorer.jsx`) bằng thiết kế chuẩn **TìmLại** từ file Figma `kQ8WtvrZBAOBZg3e9tHXvX` (font `Be Vietnam Pro`, bảng màu Teal `#0f766e` + Navy `#0d1c2e` + Lost Red `#dc2626`).
- Xây dựng đầy đủ **10 màn hình** (7 màn Người dùng + 3 màn Admin) kết nối 100% API thật từ Backend qua tầng client tập trung `frontend/src/api/client.js`.
- Tái sử dụng `MapPicker.jsx` và `leafletVietnamMap.js` (Leaflet + Nominatim + lớp phủ chủ quyền Hoàng Sa & Trường Sa).

---

## 2. Danh Sách Màn Hình & Tuyến Đường

### Nhóm Người dùng (7 màn hình):
1. `/` — `FeedPage.jsx` (`1:2` Bảng tin tìm & nhặt đồ thất lạc)
2. `/posts/new` — `CreatePostPage.jsx` (`1:474` Đăng tin đồ thất lạc + Quét AI OCR thẻ + `MapPicker`)
3. `/posts/:postId` — `PostDetailPage.jsx` (`1:823` Chi tiết bài đăng, ảnh, OCR đã che PII, bản đồ lộ trình, Báo cáo vi phạm, Gợi ý khớp AI & Xác nhận 2 chiều)
4. `/map` — `MapRoutePage.jsx` (`1:1243` Bản đồ & Khớp lộ trình Point-to-Segment tương tác)
5. `/my-posts` — `MyPostsPage.jsx` (`1:1656` Tin đã đăng của tôi, Yêu cầu nhận/trả 2 chiều & mở khóa SĐT/Email, Hồ sơ & Đổi mật khẩu)
6. `/login` — `LoginPage.jsx` (`1:1984` Đăng nhập tài khoản)
7. `/register` — `RegisterPage.jsx` (`1:2122` Đăng ký tài khoản mới)

### Nhóm Quản trị Admin (3 màn hình — bảo vệ bằng vai trò `admin`):
8. `/admin` — `AdminOverviewPage.jsx` (`1:2315` Tổng quan hệ thống, KPI, biểu đồ 30 ngày, Top danh mục, báo cáo duyệt nhanh, Xuất CSV)
9. `/admin/posts` — `AdminPostsReportsPage.jsx` (`1:2756` Quản lý bài đăng & báo cáo vi phạm kèm OCR CCCD đã che PII, ẩn bài hàng loạt)
10. `/admin/users` — `AdminUsersCategoriesPage.jsx` (`1:3170` Quản lý người dùng khóa/phân quyền & CRUD danh mục đồ vật)

---

## 3. Bằng Chứng Kiểm Định (Verification Evidence)

```text
# Frontend lint:
oxlint -> Found 11 warnings and 0 errors. (24 files)

# Frontend production build:
vite v8.2.2 -> 1917 modules transformed -> built in 17.28s
dist/index.html                   0.84 kB │ gzip:   0.50 kB
dist/assets/index-C0v-B_yx.css   55.24 kB │ gzip:  10.75 kB
dist/assets/index-DKioMbRB.js   602.67 kB │ gzip: 173.51 kB
```
