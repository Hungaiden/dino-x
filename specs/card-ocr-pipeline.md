# Spec: Card OCR Pipeline (CCCD, Thẻ Sinh Viên, Thẻ Ngân Hàng)

## 1. Mục tiêu
Triển khai luồng nhận dạng ký tự quang học (OCR) cho nhóm vật thể thẻ/giấy tờ (`CCCD/CMND`, `Thẻ sinh viên`, `Thẻ ngân hàng`) trong hệ thống Dino-X nhằm:
1. Trích xuất thông tin định danh trên ảnh thẻ đã cắt bởi DINO-X (`holder_name`, `card_number`, `issuer_org`, `birth_or_expiry`) sử dụng tổ hợp local **RapidOCR (PP-OCRv4 ONNX) + VietOCR (`vgg_seq2seq`)**.
2. Bảo mật thông tin nhạy cảm (PII): che số thẻ trong DB (`0792****5678`, `9704 **** **** 1234`), chỉ lưu `last4` + mã băm `SHA-256` để so khớp chính xác, giữ nguyên ảnh crop cho CLIP.
3. Lưu kết quả vào bảng riêng `card_ocr_results` (quan hệ 1-1 với `detected_objects`, có FK tới `posts`) và ghi chuỗi tóm tắt đã che PII vào `detected_objects.auto_description`.
4. Hỗ trợ cả **chạy ngầm tự động** sau bước Detection trong `DetectionService` và **API riêng** `POST /api/v1/ocr/extract-card` phục vụ test/auto-fill.
5. Tích hợp tín hiệu định danh `ocr_identity_score` và cổng phạt xung đột định danh vào `MatchingService` / `scorer.py`.

## 2. Phân chia triển khai (5 Phần)
- [x] **Phần 1:** Tạo spec, model `CardOCRResult`, repository `CardOCRRepository`, và Alembic migration `create_card_ocr_results_table`.
- [x] **Phần 2:** Xây dựng `CardParser` (phân loại 3 loại thẻ, bóc tách trường, PII masking/hashing, trích xuất từ text bài Lost) theo TDD (`tests/test_card_ocr_parser.py`).
- [x] **Phần 3:** Cài đặt và triển khai `CardOCREngine` (`RapidOCR PP-OCRv4 ONNX` + `VietOCR vgg_seq2seq`) kèm tiền xử lý ảnh thẻ & script benchmark trên ảnh mẫu.
- [x] **Phần 4:** Xây dựng `OCRService`, tích hợp vào `DetectionService`, tạo Pydantic schemas & router `POST /api/ocr/extract-card`, `GET /api/ocr/posts/{post_id}`, `POST /api/ocr/backfill` và viết integration tests.
- [x] **Phần 5:** Tích hợp `compute_card_ocr_score` vào `scorer.py` & `MatchingService`, chạy toàn bộ `make lint` & `make test`.
- [ ] **Phần 6 (`feat/ocr-blur`):** Tự động làm mờ phía Server (`Mosaic + Gaussian Blur`) cho 3 nhóm mã nhạy cảm trên ảnh thẻ hiển thị công khai: (1) Số CCCD/GPLX/16 số thẻ NH/MSSV, (2) Mã CVV / Hạn thẻ MM/YY / MRZ, (3) Mã QR / Mã vạch Barcode; giữ nguyên Họ tên, Ảnh chân dung, Ngày sinh, Tên Trường/Ngân hàng; lưu `post_images.blurred_url` và ẩn `original_url` khỏi API công khai (chỉ Admin kiểm duyệt mới xem được ảnh gốc).
