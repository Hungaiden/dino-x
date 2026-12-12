from app.ai.ocr.card_parser import (
    OCRLine,
    extract_card_info_from_post_text,
    hash_card_number,
    is_card_candidate,
    mask_card_number,
    normalize_vn_text,
    parse_card_ocr_lines,
)


def test_normalize_vn_text_handles_vietnamese_diacritics_and_d():
    assert normalize_vn_text("NGUYỄN ĐỨC HOÀNG") == "nguyen duc hoang"
    assert normalize_vn_text("  ĐH   Bách   Khoa TP.HCM ") == "dh bach khoa tp.hcm"
    assert normalize_vn_text(None) == ""


def test_mask_card_number_rules_per_card_type():
    # CCCD 12 số -> che 4 số giữa
    assert mask_card_number("079203012345", "cccd") == "0792****2345"
    # CMND 9 số -> che 3 số giữa
    assert mask_card_number("025123789", "cccd") == "025***789"
    # Thẻ ngân hàng 16 số -> chuẩn PCI-DSS giữ 4 đầu + 4 cuối
    assert mask_card_number("9704 3668 1234 5678", "bank_card") == "9704 **** **** 5678"
    # Thẻ sinh viên (MSSV) -> giữ nguyên hiển thị đầy đủ theo xác nhận nghiệp vụ
    assert mask_card_number("2110456", "student_card") == "2110456"
    assert mask_card_number("B21DCCN123", "student_card") == "B21DCCN123"


def test_parse_cccd_extracts_fields_and_sanitizes_raw_text():
    lines = [
        OCRLine("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", 0.96),
        OCRLine("CĂN CƯỚC CÔNG DÂN", 0.98),
        OCRLine("Citizen Identity Card", 0.95),
        OCRLine("Số / No.: 079203012345", 0.97),
        OCRLine("Họ và tên / Full name:", 0.94),
        OCRLine("NGUYỄN VĂN AN", 0.96),
        OCRLine("Ngày sinh / Date of birth: 15/08/2003", 0.95),
        OCRLine("Giới tính / Sex: Nam", 0.93),
    ]

    info = parse_card_ocr_lines(lines)

    assert info.card_type == "cccd"
    assert info.holder_name == "NGUYỄN VĂN AN"
    assert info.holder_name_norm == "nguyen van an"
    assert info.card_number_masked == "0792****2345"
    assert info.card_number_last4 == "2345"
    assert info.card_number_hash == hash_card_number("079203012345", "cccd")
    assert info.birth_or_expiry == "15/08/2003"
    assert info.ocr_confidence > 0.90
    # Bảo mật PII: 12 số gốc tuyệt đối không xuất hiện trong raw_ocr_text hoặc auto_description
    assert "079203012345" not in info.raw_ocr_text
    assert "0792****2345" in info.raw_ocr_text
    assert "079203012345" not in info.auto_description
    assert "NGUYỄN VĂN AN" in info.auto_description


def test_parse_student_card_keeps_full_mssv_and_extracts_university():
    lines = [
        OCRLine("ĐẠI HỌC QUỐC GIA TP. HỒ CHÍ MINH", 0.94),
        OCRLine("TRƯỜNG ĐẠI HỌC BÁCH KHOA", 0.97),
        OCRLine("THẺ SINH VIÊN", 0.98),
        OCRLine("TRẦN THỊ MINH THƯ", 0.95),
        OCRLine("MSSV: 2110456", 0.96),
        OCRLine("Khóa: 2021 - 2025", 0.92),
    ]

    info = parse_card_ocr_lines(lines)

    assert info.card_type == "student_card"
    assert info.holder_name == "TRẦN THỊ MINH THƯ"
    assert info.holder_name_norm == "tran thi minh thu"
    # MSSV giữ nguyên đầy đủ
    assert info.card_number_masked == "2110456"
    assert info.card_number_last4 == "0456"
    assert info.card_number_hash == hash_card_number("2110456", "student_card")
    assert info.issuer_org is not None
    assert "bach khoa" in (info.issuer_org_norm or "")
    assert "2110456" in info.raw_ocr_text


def test_parse_student_card_alphanumeric_mssv_format():
    lines = [
        OCRLine("HỌC VIỆN CÔNG NGHỆ BƯU CHÍNH VIỄN THÔNG", 0.93),
        OCRLine("STUDENT CARD", 0.95),
        OCRLine("Họ tên: LÊ HOÀNG NAM", 0.94),
        OCRLine("Mã SV: B21DCCN123", 0.96),
        OCRLine("Ngày sinh: 20/11/2003", 0.91),
    ]

    info = parse_card_ocr_lines(lines)

    assert info.card_type == "student_card"
    assert info.holder_name == "LÊ HOÀNG NAM"
    assert info.holder_name_norm == "le hoang nam"
    assert info.card_number_masked == "B21DCCN123"
    assert info.card_number_last4 == "N123"
    assert info.birth_or_expiry == "20/11/2003"
    assert "buu chinh vien thong" in (info.issuer_org_norm or "")


def test_parse_student_card_11_digit_mssv_separate_line():
    # Tái hiện bài đăng c86ae46b-de49-4bac-9047-dcaa5afad4e9 (ĐH Kiến trúc TP.HCM - UAH: MSSV 11 chữ số '17510201355')
    lines = [
        OCRLine("TRƯƠNG ĐAI HOC KIẾN TRUC", 0.86),
        OCRLine("THANHPHOHOCHIMINH", 0.82),
        OCRLine("UAH", 0.81),
        OCRLine("THẻ SINH VIÊN", 0.88),
        OCRLine("Họ và tên: TRẦN NGHIÊM PHƯƠNG VI", 0.89),
        OCRLine("Ngày sinh:", 0.91),
        OCRLine("MSSV:", 0.75),
        OCRLine("17510201355", 0.9987),
        OCRLine("Lớp: KT17/A3 Khoa: 2017 - 2022", 0.87),
    ]

    info = parse_card_ocr_lines(lines, post_title="Tôi nhặt được thẻ sinh viên")

    assert info.card_type == "student_card"
    assert info.holder_name == "TRẦN NGHIÊM PHƯƠNG VI"
    assert info.card_number_masked == "17510201355"
    assert info.card_number_last4 == "1355"


def test_parse_bank_card_enforces_pci_masking_and_extracts_bank_and_holder():
    lines = [
        OCRLine("Vietcombank", 0.97),
        OCRLine("napas", 0.91),
        OCRLine("9704 3668 1234 5678", 0.96),
        OCRLine("VALID THRU 08/28", 0.94),
        OCRLine("NGUYEN VAN AN", 0.95),
    ]

    info = parse_card_ocr_lines(lines)

    assert info.card_type == "bank_card"
    assert info.issuer_org == "Vietcombank"
    assert info.issuer_org_norm == "vietcombank"
    assert info.holder_name == "NGUYEN VAN AN"
    assert info.holder_name_norm == "nguyen van an"
    assert info.card_number_masked == "9704 **** **** 5678"
    assert info.card_number_last4 == "5678"
    assert info.card_number_hash == hash_card_number("9704366812345678", "bank_card")
    # Bảo mật PII: không trả hạn thẻ ngân hàng công khai & chỉ giữ 4 số cuối trong raw_ocr_text
    assert info.birth_or_expiry is None
    assert "08/28" not in info.raw_ocr_text
    assert "08/28" not in info.auto_description
    assert "3668 1234" not in info.raw_ocr_text
    assert "9704366812345678" not in info.raw_ocr_text
    assert "**** **** **** 5678" in info.raw_ocr_text


def test_parse_student_card_bank_academy_alphanumeric_code_is_extracted():
    # Mẫu mã SV Học viện Ngân hàng dạng [2 số][chữ][7 số] đứng độc lập như '27A4011836'
    lines = [
        OCRLine("HỌC VIỆN NGÂN HÀNG", 0.92),
        OCRLine("THẺ SINH VIÊN", 0.94),
        OCRLine("9704187324019109138", 0.91),
        OCRLine("Nguyễn Minh Hiếu", 0.95),
        OCRLine("ngày sinh:07/02/2006", 0.90),
        OCRLine("27A4011836", 0.93),
    ]
    info = parse_card_ocr_lines(lines, post_title="Mất thẻ sinh viên")
    assert info.card_type == "student_card"
    assert info.card_number_masked == "27A4011836"
    assert info.card_number_last4 == "1836"


def test_parse_student_card_van_hien_3_digit_alphanumeric_mssv():
    # Tái hiện bài 9827e23c (ĐH Văn Hiến - thẻ dọc): MSSV dạng [3 số][chữ][6 số] '151A140823'
    lines = [
        OCRLine("TRƯỜNG ĐẠI HỌC VĂN HIẾN", 0.90),
        OCRLine("THẺ SINH VIÊN", 0.91),
        OCRLine("LÊ THỊ THANH HIỀN", 0.89),
        OCRLine("NGÀY SINH: 02/09/1997", 0.88),
        OCRLine("MSSV: 151A140823", 0.92),
    ]
    info = parse_card_ocr_lines(lines, post_title="Tôi nhặt được thẻ sinh viên")
    assert info.card_type == "student_card"
    assert info.card_number_masked == "151A140823"
    assert info.card_number_last4 == "0823"


def test_extract_card_info_from_lost_post_text_without_card_image():
    # Kịch bản thực tế: Người báo mất thuộc danh mục thẻ, không có ảnh thẻ nhưng mô tả rõ trong tiêu đề & nội dung
    info_sv = extract_card_info_from_post_text(
        title="Rơi thẻ sinh viên ĐH Bách Khoa tên Trần Thị Minh Thư",
        description="Em đánh rơi thẻ sinh viên MSSV 2110456 ở nhà xe H6.",
        category_name="documents",
    )
    assert info_sv is not None
    assert info_sv.card_type == "student_card"
    assert info_sv.holder_name_norm == "tran thi minh thu"
    assert info_sv.card_number_masked == "2110456"
    assert info_sv.card_number_last4 == "0456"
    assert "bach khoa" in (info_sv.issuer_org_norm or "")

    info_bank = extract_card_info_from_post_text(
        title="Mất thẻ ngân hàng Techcombank tên PHAM MINH DUC",
        description="Thẻ ATM Techcombank 4 số cuối 9012, rơi ở thư viện.",
        category_name="documents",
    )
    assert info_bank is not None
    assert info_bank.card_type == "bank_card"
    assert info_bank.issuer_org_norm == "techcombank"
    assert info_bank.holder_name_norm == "pham minh duc"
    assert info_bank.card_number_last4 == "9012"

    # Bài đăng không thuộc danh mục thẻ (kể cả khi tiêu đề/mô tả nhắc chữ thẻ) phải trả về None
    assert (
        extract_card_info_from_post_text(
            title="Rơi ví da có thẻ sinh viên tên Trần Thị Minh Thư",
            description="Trong ví có thẻ SV MSSV 2110456.",
            category_name="wallet",
        )
        is None
    )
    assert (
        extract_card_info_from_post_text(
            title="Rơi mũ bảo hiểm Royal màu đen",
            description="Để quên trên yên xe ở cổng B.",
            category_name="clothing",
        )
        is None
    )


def test_is_card_candidate_filters_only_card_and_document_objects():
    assert (
        is_card_candidate(label="id card", title="Nhặt được CCCD", category_name="documents")
        is True
    )
    assert (
        is_card_candidate(
            label="student card", title="Thẻ sinh viên", category_name="Giấy tờ / Thẻ"
        )
        is True
    )
    assert (
        is_card_candidate(label="card", title="Mất thẻ ngân hàng MB", category_name="id_card")
        is True
    )
    assert (
        is_card_candidate(
            label="object", title="Nhặt được đồ ở thư viện", category_name="documents"
        )
        is True
    )
    assert (
        is_card_candidate(
            label="id card", title="Nhặt được thẻ ATM Vietcombank", category_name="other"
        )
        is False
    )
    assert is_card_candidate(label="card", title="Thẻ nhớ SD", category_name="accessories") is False
    assert (
        is_card_candidate(label="helmet", title="Mũ bảo hiểm Royal", category_name="clothing")
        is False
    )
    assert (
        is_card_candidate(
            label="computer mouse", title="Chuột Logitech màu đen", category_name="accessories"
        )
        is False
    )


def test_parse_real_world_ocr_noise_comma_separator_and_driver_license_masking():
    # Thực tế từ thẻ sinh viên ĐH Ngoại Thương: OCR đọc dấu ':' thành ',' ("Họ và tên , PHẠM HÀ LINH")
    sv_lines = [
        OCRLine("TRƯỜNG ĐAI HOC NGOAI THƯƠNG", 0.90),
        OCRLine("THỂ SINH VIÊN", 0.88),
        OCRLine("Họ và tên , PHẠM HÀ LINH", 0.91),
        OCRLine("Ngày sinh: 11/05/2006", 0.95),
        OCRLine("2412920025", 0.94),
    ]
    sv_info = parse_card_ocr_lines(sv_lines)
    assert sv_info.card_type == "student_card"
    assert sv_info.holder_name == "PHẠM HÀ LINH"
    assert sv_info.holder_name_norm == "pham ha linh"
    assert sv_info.card_number_masked == "2412920025"

    # Thực tế từ GPLX thật: Số GPLX 12 chữ số bắt đầu bằng '79' phải được che trong cả raw_ocr_text
    gplx_lines = [
        OCRLine("GIÁY PHẾP LÀI XE/DRIVER'S LICENSE", 0.86),
        OCRLine("Số/No: 791149379530", 0.95),
        OCRLine("Họ tên/Full naine:", 0.85),
        OCRLine("ĐẶNG NGỌC TRÂM", 0.94),
        OCRLine("19/02/1993", 0.93),
    ]
    gplx_info = parse_card_ocr_lines(gplx_lines)
    assert gplx_info.card_type == "driver_license"
    assert gplx_info.holder_name == "ĐẶNG NGỌC TRÂM"
    assert gplx_info.card_number_masked == "7911****9530"
    assert "791149379530" not in gplx_info.raw_ocr_text
    assert "7911****9530" in gplx_info.raw_ocr_text


def test_parse_multiline_ptit_student_card_issuer_and_next_line_mssv():
    # Lỗi thực tế bài PHAN QUANG MINH & TRẦN THU HƯỜNG: tên trường tách 2 dòng và MSSV ở dòng sau 'Mã SV'
    lines = [
        OCRLine("HỌC VIỆN", 0.91),
        OCRLine("CÔNG NGHỆ BƯU CHÍNH VIÊN THÔNG", 0.90),
        OCRLine("THỂ SINH VIÊN", 0.89),
        OCRLine("Họ và tên:", 0.89),
        OCRLine("TRẦN THU HƯỜNG", 0.92),
        OCRLine("Sinh ngày: 01/08/2005", 0.92),
        OCRLine("Lớp: D23CQMRO4-B", 0.90),
        OCRLine("Khóa: 2023 - 2027", 0.90),
        OCRLine("Mã SV", 0.86),
        OCRLine("B23DCMR149", 0.89),
    ]
    info = parse_card_ocr_lines(lines)
    assert info.card_type == "student_card"
    assert info.issuer_org == "Học viện Công nghệ Bưu chính Viễn thông"
    assert info.holder_name == "TRẦN THU HƯỜNG"
    assert info.card_number_masked == "B23DCMR149"
    assert info.card_number_last4 == "R149"
    assert info.birth_or_expiry == "01/08/2005"


def test_parse_ptit_mssv_repairs_ocr_i_to_1_and_skips_class_code():
    lines = [
        OCRLine("HỌC VIỆN", 0.91),
        OCRLine("CÔNG NGHỆ", 0.88),
        OCRLine("THIÊ SINH VIÊN", 0.83),
        OCRLine("Họ và tên: TRẦN MINH HIẾU", 0.88),
        OCRLine("Ngày sinh: 26/05/1997", 0.93),
        OCRLine("Lớp: D15CQAT04-B", 0.89),
        OCRLine("Mã SY", 0.77),
        OCRLine("BI5DCAT072", 0.97),
    ]
    info = parse_card_ocr_lines(lines)
    assert info.card_type == "student_card"
    assert info.holder_name == "TRẦN MINH HIẾU"
    assert info.card_number_masked == "B15DCAT072"
    assert info.card_number_last4 == "T072"


def test_cccd_does_not_confuse_expiry_date_for_birth_date():
    # Lỗi thực tế bài TRẦN VĂN MINH: ngày sinh bị mờ thành 15/05/1895, không được lấy nhầm 15/05/2035 (ngày hết hạn)
    lines = [
        OCRLine("CĂN CƯỚC CÔNG DÂN", 0.88),
        OCRLine("Họ và tên / Full name", 0.85),
        OCRLine("TRẦN VĂN MINH", 0.91),
        OCRLine("15/05/1895", 0.97),
        OCRLine("Có giá trị đến / Date of expiry", 0.80),
        OCRLine("15/05/2035", 0.99),
    ]
    info = parse_card_ocr_lines(lines)
    assert info.card_type == "cccd"
    assert info.birth_or_expiry is None
    assert info.extracted_metadata.get("expiry_date") == "15/05/2035"


def test_blurry_card_rejects_ma_by_and_fake_date_mssv():
    # Lỗi thực tế bài ảnh quá mờ: 'MA BY' không phải tên người, 'San ngay 11002200' không phải MSSV
    lines = [
        OCRLine("HỌC VIÊN", 0.84),
        OCRLine("PUT", 0.70),
        OCRLine("CÔNG NGHỆ NƯU CHI VỚI VIÊN THONG", 0.76),
        OCRLine("THỂ SINH VIÊN", 0.88),
        OCRLine("San ngay 11002200", 0.56),
        OCRLine("MA BY", 0.66),
    ]
    info = parse_card_ocr_lines(lines)
    assert info.card_type == "student_card"
    assert info.holder_name is None
    assert info.card_number_masked is None


def test_non_card_electronics_ssd_and_usb_are_rejected_and_saigon_not_scb():
    # Lỗi thực tế: SSD Kingston và USB dạng thẻ mỏng ở Đại học Sài Gòn bị DINO-X gắn nhãn 'card'
    assert (
        is_card_candidate(
            label="card",
            title="Nhặt được ổ SSD Kingston 2.5 inch màu đen",
            category_name="accessories",
        )
        is False
    )
    assert (
        is_card_candidate(
            label="id card",
            title="Tìm thấy ổ USB dạng thẻ mỏng ở gần Đại học Sài Gòn đường Nguyễn Trãi",
            description="USB mỏng hình chữ nhật như thẻ ATM màu trắng.",
            category_name="accessories",
        )
        is False
    )
    # Tên địa danh 'Đại học Sài Gòn' tuyệt đối không được nhận nhầm thành ngân hàng SCB
    parsed = parse_card_ocr_lines(
        [OCRLine("U Tech", 0.89), OCRLine("Printable full color logo", 0.92)],
        post_title="Tìm thấy ổ USB dạng thẻ mỏng ở gần Đại học Sài Gòn đường Nguyễn Trãi",
    )
    assert parsed.issuer_org != "SCB"
    assert parsed.card_type == "other_card"


def test_student_card_org_below_title_and_dot_birth_date_not_cohort():
    # Thực tế thẻ SV ĐH Sư phạm TP.HCM (Nguyễn Thị Nhật Tuyền):
    # - Tên trường nằm BÊN DƯỚI dòng 'THẺ SINH VIÊN'
    # - Ngày sinh in bằng dấu chấm '18.3.1989' -> chuẩn hóa thành '18/03/1989'
    # - Tuyệt đối không lấy niên khóa '2015 - 2019' vào cột ngày sinh!
    lines = [
        OCRLine("caroo", 0.52),
        OCRLine("CÔNG HÒA XÃ HỒI CHỦ NGHĨA VIỆT NĂM", 0.86),
        OCRLine("BSP", 0.65),
        OCRLine("Độc Hp. Tư Có Thành phúc", 0.61),
        OCRLine("Andicition", 0.58),
        OCRLine("THỂ SINH VIÊN", 0.91),
        OCRLine("TRƯỜNG ĐẠI HỌC SƯ PHẠM TP.HCM", 0.93),
        OCRLine("HỌ TÊN - NGUYỄN THỊ NHẬT TUYẾN", 0.89),
        OCRLine("Ngày sinh: 18.3.1989", 0.92),
        OCRLine("Khóa học 2015 - 2019", 0.90),
        OCRLine("Ngành học: Giáo Dục Tiểu Học", 0.88),
        OCRLine("419011485", 0.99),
    ]
    info = parse_card_ocr_lines(lines)
    assert info.card_type == "student_card"
    assert info.issuer_org == "Trường Đại học Sư phạm TP. Hồ Chí Minh"
    assert info.holder_name == "NGUYỄN THỊ NHẬT TUYẾN"
    assert info.birth_or_expiry == "18/03/1989"
    assert info.card_number_masked == "419011485"
    assert info.extracted_metadata.get("academic_cohort") == "2015-2019"


def test_student_card_without_birth_date_never_falls_back_to_academic_cohort():
    # Nếu thẻ sinh viên chỉ in niên khóa (2021 - 2025) mà không có ngày sinh,
    # birth_or_expiry bắt buộc là None (không lẫn sang niên khóa!)
    lines = [
        OCRLine("ĐẠI HỌC QUỐC GIA TP. HỒ CHÍ MINH", 0.94),
        OCRLine("TRƯỜNG ĐẠI HỌC BÁCH KHOA", 0.97),
        OCRLine("THẺ SINH VIÊN", 0.98),
        OCRLine("TRẦN THỊ MINH THƯ", 0.95),
        OCRLine("MSSV: 2110456", 0.96),
        OCRLine("Khóa: 2021 - 2025", 0.92),
    ]
    info = parse_card_ocr_lines(lines)
    assert info.issuer_org == "Trường Đại học Bách khoa TP. Hồ Chí Minh"
    assert info.birth_or_expiry is None
    assert info.extracted_metadata.get("academic_cohort") == "2021-2025"


def test_student_card_extracts_issuer_when_lines_reversed_bottom_to_top():
    # Bug thực tế: thẻ dọc ĐH Văn Lang / ĐH Văn Hiến khi bị đọc ngược từ dưới lên
    # (MSSV ở dòng 0, tên trường ở dòng cuối) vẫn phải trích xuất được issuer_org
    vlu_lines = [
        OCRLine("MSSV: 187DH10695", 0.92),
        OCRLine("KHÓA HỌC: 2018-2022", 0.90),
        OCRLine("NGUYỄN TRỊNH QUỲNH NHI", 0.91),
        OCRLine("THIẾT KẾ ĐỒ HỌA", 0.89),
        OCRLine("THỂ SINH VIÊN", 0.88),
        OCRLine("Đạo đức - Ý chí - Sáng tạo", 0.85),
        OCRLine("TRƯỜNG ĐẠI HỌC VĂN LANG", 0.93),
    ]
    vlu_info = parse_card_ocr_lines(vlu_lines, post_title="Nhặt được thẻ sinh viên")
    assert vlu_info.card_type == "student_card"
    assert vlu_info.issuer_org == "Trường Đại học Văn Lang"
    assert vlu_info.holder_name == "NGUYỄN TRỊNH QUỲNH NHI"
    assert vlu_info.card_number_masked == "187DH10695"

    vhu_lines = [
        OCRLine("MSSV: 151A140823", 0.92),
        OCRLine("LOẠI HÌNH ĐÀO TẠO: CHÍNH QUY", 0.90),
        OCRLine("KHÓA HỌC: 2015-2019", 0.90),
        OCRLine("KHOA: NN & VHNN", 0.88),
        OCRLine("NGÀY SINH: 02/09/1997", 0.92),
        OCRLine("LÊ THỊ THANH HIỀN", 0.91),
        OCRLine("THỂ SINH VIÊN", 0.89),
        OCRLine("TRƯỜNG ĐẠI HỌC VĂN HIẾN", 0.93),
    ]
    vhu_info = parse_card_ocr_lines(vhu_lines, post_title="Nhặt được thẻ sinh viên")
    assert vhu_info.card_type == "student_card"
    assert vhu_info.issuer_org == "Trường Đại học Văn Hiến"
    assert vhu_info.holder_name == "LÊ THỊ THANH HIỀN"
    assert vhu_info.card_number_masked == "151A140823"


def test_upright_van_lang_card_does_not_confuse_major_with_holder_name():
    # Thẻ dọc ĐH Văn Lang đọc đúng thứ tự từ trên xuống:
    # 'THIẾT KẾ ĐỒ HỌA' nằm ngay dưới 'THẺ SINH VIÊN', KHÔNG được nhận nhầm thành tên sinh viên!
    lines = [
        OCRLine("TRƯỜNG ĐẠI HỌC VĂN LANG", 0.94),
        OCRLine("Đạo đức - Ý chí - Sáng tạo", 0.87),
        OCRLine("THẺ SINH VIÊN", 0.91),
        OCRLine("THIẾT KẾ ĐỒ HỌA", 0.92),
        OCRLine("NGUYỄN TRỊNH QUỲNH NHI", 0.93),
        OCRLine("KHÓA HỌC: 2018-2022", 0.91),
        OCRLine("MSSV: 187DH10695", 0.95),
    ]
    info = parse_card_ocr_lines(lines, post_title="Nhặt được thẻ sinh viên")
    assert info.card_type == "student_card"
    assert info.issuer_org == "Trường Đại học Văn Lang"
    assert info.holder_name == "NGUYỄN TRỊNH QUỲNH NHI"
    assert info.card_number_masked == "187DH10695"


def test_unknown_university_khoa_hoc_va_cong_nghe_not_mapped_to_hutech_or_slogan():
    # Bug thực tế bài 10bf6667: 'TRƯỜNG ĐẠI HỌC KHOA HỌC VÀ CÔNG NGHỆ' không có trong từ điển
    # tuyệt đối KHÔNG được ép nhầm sang HUTECH TP.HCM và KHÔNG dính dòng khẩu hiệu!
    lines = [
        OCRLine("TRƯỜNG ĐẠI HỌC KHOA HỌC VÀ CÔNG NGHỆ", 0.94),
        OCRLine("ĐẠO ĐỨC - TRI THỨC - SÁNG TẠO", 0.89),
        OCRLine("THỂ SINH VIÊN", 0.90),
        OCRLine("Họ và tên", 0.90),
        OCRLine("NGUYỄN VĂN MINH", 0.93),
        OCRLine("Mã sinh viên : 22123456", 0.92),
        OCRLine("Lớp", 0.88),
        OCRLine("CNTT K15A", 0.90),
        OCRLine("Ngành", 0.88),
        OCRLine("CÔNG NGHỆ THÔNG TIN", 0.91),
        OCRLine("Ngày sinh", 0.89),
        OCRLine("15/08/2004", 0.95),
    ]
    info = parse_card_ocr_lines(lines, post_title="Nhặt được thẻ sinh viên")
    assert info.card_type == "student_card"
    assert info.issuer_org == "TRƯỜNG ĐẠI HỌC KHOA HỌC VÀ CÔNG NGHỆ"
    assert info.holder_name == "NGUYỄN VĂN MINH"
    assert info.card_number_masked == "22123456"


def test_dhqg_tphcm_khoa_hoc_tu_nhien_not_truncated_by_khoa_hoc_and_not_mapped_to_su_pham():
    # Bug thực tế bài d99ddd52: 'TRƯỜNG ĐẠI HỌC KHOA HỌC TỰ NHIÊN' bị từ khóa 'khoa hoc' (khóa học)
    # cắt mất dòng, rồi 'ĐẠI HỌC QUỐC GIA THÀNH PHỐ HỒ CHÍ MINH' bị fuzzy nhầm thành ĐH Sư phạm TP.HCM!
    lines = [
        OCRLine("ĐẠI HỌC QUỐC GIA THÀNH PHỐ HỒ CHÍ MINH", 0.89),
        OCRLine("TRƯỜNG ĐẠI HỌC KHOA HỌC TỰ NHIÊN", 0.91),
        OCRLine("ĐHOG HOM", 0.76),
        OCRLine("THỂ SINH VIÊN", 0.88),
        OCRLine("PHẠM VŨ NGỌC DUY", 0.90),
        OCRLine("Ngày sinh: 15/08/2005", 0.89),
        OCRLine("MSSV: 23127183", 0.90),
    ]
    info = parse_card_ocr_lines(lines, post_title="Tôi nhặt được thẻ sinh viên")
    assert info.card_type == "student_card"
    assert info.issuer_org == "Trường Đại học Khoa học Tự nhiên TP. Hồ Chí Minh"
    assert info.holder_name == "PHẠM VŨ NGỌC DUY"
    assert info.card_number_masked == "23127183"


def test_city_named_universities_and_short_aliases_word_boundary():
    # Trường lấy tên địa danh vẫn khớp chuẩn ở Bước 1, không bị rỗng hoặc nhầm lẫn
    assert (
        parse_card_ocr_lines(
            [OCRLine("ĐẠI HỌC HUẾ", 0.94), OCRLine("THẺ SINH VIÊN", 0.92)]
        ).issuer_org
        == "Đại học Huế"
    )
    assert (
        parse_card_ocr_lines(
            [OCRLine("ĐẠI HỌC ĐÀ NẴNG", 0.94), OCRLine("THẺ SINH VIÊN", 0.92)]
        ).issuer_org
        == "Đại học Đà Nẵng"
    )
    assert (
        parse_card_ocr_lines(
            [OCRLine("ĐẠI HỌC CẦN THƠ", 0.94), OCRLine("THẺ SINH VIÊN", 0.92)]
        ).issuer_org
        == "Đại học Cần Thơ"
    )
    assert (
        parse_card_ocr_lines(
            [OCRLine("TRƯỜNG ĐẠI HỌC Y HÀ NỘI", 0.94), OCRLine("THẺ SINH VIÊN", 0.92)]
        ).issuer_org
        == "Trường Đại học Y Hà Nội"
    )
    assert (
        parse_card_ocr_lines(
            [OCRLine("TRƯỜNG ĐẠI HỌC SÀI GÒN", 0.94), OCRLine("THẺ SINH VIÊN", 0.92)]
        ).issuer_org
        == "Trường Đại học Sài Gòn"
    )

    # Trường chuyên ngành ở Đà Nẵng (không có trong từ điển) KHÔNG được bị gộp nhầm thành 'Đại học Đà Nẵng'
    da_nang_unknown = parse_card_ocr_lines(
        [OCRLine("TRƯỜNG ĐẠI HỌC DUY TÂN ĐÀ NẴNG", 0.94), OCRLine("THẺ SINH VIÊN", 0.92)]
    )
    assert da_nang_unknown.issuer_org == "TRƯỜNG ĐẠI HỌC DUY TÂN ĐÀ NẴNG"

    # Viết tắt ngắn như 'ou' / 'hub' nằm bên trong từ tiếng Anh ('South', 'Chub') KHÔNG được khớp nhầm
    south_uni = parse_card_ocr_lines(
        [OCRLine("SOUTH PACIFIC UNIVERSITY", 0.94), OCRLine("STUDENT CARD", 0.92)]
    )
    assert south_uni.issuer_org == "SOUTH PACIFIC UNIVERSITY"


def test_labeled_birth_date_repairs_18xx_ocr_blur_and_ignores_expiry_date():
    # Thực tế bài CCCD Trần Văn Minh: ngay sau dòng 'Ngày, tháng, năm sinh' bị mờ số 9 -> 8 ('15/05/1895')
    # Phải khôi phục đúng '15/05/1995' và tách riêng hạn thẻ '15/05/2035'
    lines = [
        OCRLine("CĂN CƯỚC CÔNG DÂN", 0.88),
        OCRLine("Họ và tên / Full name", 0.85),
        OCRLine("TRẦN VĂN MINH", 0.91),
        OCRLine("Ngày, tháng, năm sinh / Dat c binh", 0.75),
        OCRLine("15/05/1895", 0.97),
        OCRLine("Có giá trị đến / Date of expiry", 0.85),
        OCRLine("15/05/2035", 0.99),
    ]
    info = parse_card_ocr_lines(lines)
    assert info.birth_or_expiry == "15/05/1995"
    assert info.extracted_metadata.get("expiry_date") == "15/05/2035"


def test_parse_gplx_ignores_bo_gtvt_agency_header_as_holder_name():
    # Sub-crop chỉ thấy tiêu đề cơ quan cấp "BỘ GTVT / MOT" tuyệt đối không được coi là tên chủ thẻ
    sub_crop_lines = [
        OCRLine("BỘ GTVT", 0.95),
        OCRLine("MOT", 0.90),
    ]
    sub_info = parse_card_ocr_lines(sub_crop_lines)
    assert sub_info.holder_name is None

    # Toàn bộ GPLX đầy đủ vẫn nhận diện đúng loại driver_license và tên chủ thẻ ĐẶNG NGỌC TRÂM
    full_lines = [
        OCRLine("BỘ GTVT", 0.94),
        OCRLine("MOT", 0.89),
        OCRLine("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", 0.96),
        OCRLine("Độc lập - Tự do - Hạnh phúc", 0.95),
        OCRLine("GIẤY PHÉP LÁI XE/DRIVER'S LICENSE", 0.97),
        OCRLine("Số/No: 790123456789", 0.94),
        OCRLine("Họ tên/Full name:", 0.92),
        OCRLine("ĐẶNG NGỌC TRÂM", 0.95),
        OCRLine("TUQ. GIÁM ĐỐC SỞ GTVT TP.HCM", 0.90),
    ]
    full_info = parse_card_ocr_lines(full_lines)
    assert full_info.card_type == "driver_license"
    assert full_info.holder_name == "ĐẶNG NGỌC TRÂM"
