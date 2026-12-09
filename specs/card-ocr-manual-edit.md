# Spec: Chỉnh sửa thủ công Thông tin giấy tờ / thẻ đã trích xuất (AI OCR)

## 1. Mục tiêu
Cho phép **chủ bài đăng** hoặc **Admin** chỉnh sửa trực tiếp các trường thông tin định danh đã được AI OCR trích xuất trong trang chi tiết bài đăng (`PostDetailPage`), nhằm khắc phục nhanh các trường hợp ảnh thẻ mờ/lóa khiến OCR đọc sai vài ký tự hoặc thiếu đơn vị cấp, đồng thời vẫn bảo toàn chính sách bảo mật PII và tự động đồng bộ lại AI Matching.

## 2. Quy tắc nghiệp vụ & Bảo mật (RBAC + PII)
1. **Phân quyền:**
   - Chỉ chủ sở hữu bài đăng (`post.user_id == current_user.id`) hoặc tài khoản `admin` mới được phép chỉnh sửa (`403 Forbidden` cho người dùng khác; `401` nếu chưa đăng nhập).
   - Nếu bài đăng đã ở trạng thái `resolved` hoặc `closed`, người dùng thường bị chặn chỉnh sửa (`409 Conflict` / `400 Bad Request`); riêng `admin` vẫn được phép sửa để hỗ trợ kiểm duyệt/xử lý sự cố.
2. **Các trường được phép chỉnh sửa (`PATCH /api/ocr/posts/{post_id}/records/{ocr_id}`):**
   - `card_type`: một trong `{"cccd", "student_card", "bank_card", "driver_license", "other_card"}`.
   - `holder_name`: họ tên chủ thẻ (chuỗi rỗng → xóa về `None`; tự chuẩn hóa `holder_name_norm`).
   - `issuer_org`: đơn vị cấp / tên trường / ngân hàng (chuỗi rỗng → xóa về `None`; tự chuẩn hóa chính tả theo `card_type` và tính `issuer_org_norm`).
   - `birth_or_expiry`: ngày sinh / niên khóa (riêng `card_type == "bank_card"` luôn ép `None` theo chính sách chống lộ hạn thẻ).
   - `card_number` *(tùy chọn)*:
     - Nếu không truyền hoặc để trống (`None` / `""`): **giữ nguyên** `card_number_masked`, `card_number_last4`, `card_number_hash` hiện tại (tránh vô tình mất mã băm khi chỉ sửa tên/trường).
     - Nếu có giá trị mới: làm sạch ký tự, tự tính lại `card_number_masked = mask_card_number(...)`, `card_number_last4`, và `card_number_hash = hash_card_number(...)` (SHA-256 + salt). **Không lưu bản rõ** số CCCD / số thẻ ngân hàng vào DB hoặc trả ra API.
3. **Đồng bộ dữ liệu & AI Matching:**
   - Gắn `extracted_metadata["manually_edited"] = True` (bảo toàn các metadata cũ như `lines`, `rotation_deg`), nâng `ocr_confidence = max(ocr_confidence, 0.98)` để tầng đối sánh tin cậy thông tin đã xác nhận thủ công.
   - Cập nhật lại `detected_objects.auto_description` tương ứng (`build_auto_description`).
   - Nếu bài đăng đang ở trạng thái `active`, gọi an toàn `matching_service.match_post_safely(db, post.id)` để làm mới điểm & thứ hạng gợi ý khớp AI theo thông tin vừa sửa.

## 3. Giao diện người dùng (Frontend)
- Trong khối **"Thông tin giấy tờ / thẻ đã trích xuất (AI OCR)"** tại `frontend/src/pages/PostDetailPage.jsx`:
  - Hiển thị nút **"Chỉnh sửa"** nhỏ trên từng thẻ OCR khi `(isOwner && post.status === 'active') || isAdmin`.
  - Bấm "Chỉnh sửa" mở form inline ngay trong card (gồm `Loại thẻ`, `Chủ thẻ`, `Đơn vị cấp`, `Ngày sinh` (ẩn khi chọn `bank_card`), và ô tùy chọn `Mã / Số thẻ mới (để trống nếu giữ nguyên)`).
  - Bấm **"Lưu thay đổi"** gọi `updatePostCardOCR(postId, ocrId, payload)` từ `frontend/src/api/client.js`, cập nhật state `post.card_ocr_results` ngay lập tức, hiển thị thông báo thành công và tải lại danh sách gợi ý AI nếu đang hiển thị.

## 4. Checklist triển khai & Kiểm định
- [x] Thêm `CardOCRUpdateRequest` vào `backend/app/schemas/ocr.py`
- [x] Viết test thất bại (TDD RED) cho RBAC, che PII / băm lại số thẻ, giữ nguyên hash khi để trống, chặn bài đã đóng
- [x] Cài đặt `update_card_ocr_record` trong `backend/app/services/ocr_service.py` và `PATCH /api/ocr/posts/{post_id}/records/{ocr_id}` trong `backend/app/api/routes/ocr.py` (TDD GREEN)
- [x] Thêm `updatePostCardOCR` vào `frontend/src/api/client.js` và form chỉnh sửa inline trong `frontend/src/pages/PostDetailPage.jsx`
- [x] Chạy cổng kiểm định bắt buộc: Backend (`ruff check`, `pytest`) và Frontend (`npm run lint`, `npm run build`)
