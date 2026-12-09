import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.core.config import settings


@dataclass
class OCRLine:
    text: str
    confidence: float = 1.0
    bbox: list[list[float]] | None = None


@dataclass
class ParsedCardInfo:
    card_type: str = "other_card"
    holder_name: str | None = None
    holder_name_norm: str | None = None
    card_number_masked: str | None = None
    card_number_last4: str | None = None
    card_number_hash: str | None = None
    issuer_org: str | None = None
    issuer_org_norm: str | None = None
    birth_or_expiry: str | None = None
    raw_ocr_text: str = ""
    ocr_confidence: float = 0.0
    auto_description: str = ""
    extracted_metadata: dict[str, Any] = field(default_factory=dict)


CARD_LABELS = {
    "id card",
    "student card",
    "card",
    "driver license",
    "citizen identity card",
    "credit card",
    "bank card",
    "debit card",
    "document",
    "passport",
}

CARD_TEXT_KEYWORDS = (
    "can cuoc",
    "cccd",
    "cmnd",
    "chung minh nhan dan",
    "the sinh vien",
    "the hoc sinh",
    "the sv",
    "student card",
    "student id",
    "the ngan hang",
    "the atm",
    "the visa",
    "the mastercard",
    "the tin dung",
    "the ghi no",
    "giay phep lai xe",
    "bang lai xe",
    "gplx",
    "ho chieu",
    "passport",
    "id card",
    "bank card",
)

# Đồ vật chứa đựng (ví, túi, balo...): ảnh chụp cái ví KHÔNG phải ảnh chụp thẻ, dù mô tả nói
# "bên trong có CCCD". Không được chạy OCR thẻ trên vùng ảnh các đồ vật này.
CONTAINER_LABEL_TOKENS = (
    "wallet",
    "purse",
    "handbag",
    "tote bag",
    "backpack",
    "bag",
    "briefcase",
    "pouch",
    "card holder",
    "cardholder",
)
CONTAINER_CATEGORY_NAMES = {"wallet", "bags", "vi / bop", "balo & tui xach"}
# Cụm từ cụ thể (sau khi bỏ dấu) để KHÔNG nhầm 'vi' với 'vì' / 'vị trí' hay 'cap' với 'cấp'
CONTAINER_TITLE_KEYWORDS = (
    "vi da",
    "vi tien",
    "vi nam",
    "vi nu",
    "vi mau",
    "cai vi",
    "chiec vi",
    "mat vi",
    "roi vi",
    "nhat duoc vi",
    "bop",
    "tui xach",
    "tui vai",
    "tui deo",
    "tui da",
    "cai tui",
    "chiec tui",
    "balo",
    "ba lo",
    "cap da",
    "cap sach",
    "wallet",
    "backpack",
    "handbag",
)

# Từ khóa đồ vật phi thẻ/giấy tờ rõ ràng: nếu tiêu đề khẳng định là đồ vật này (và không nhắc tới thẻ/CCCD)
# thì chặn ngay dù DINO-X có gán nhầm nhãn 'card' cho hộp chữ nhật (VD: ổ SSD Kingston, USB dạng thẻ mỏng)
NON_CARD_TITLE_KEYWORDS = (
    "o cung",
    "ssd",
    "hdd",
    "usb",
    "flash drive",
    "the nho",
    "chuot may tinh",
    "chuot khong day",
    "con chuot",
    "ban phim",
    "tai nghe",
    "airpod",
    "sac du phong",
    "pin du phong",
    "cu sac",
    "day sac",
    "cap sac",
    "chia khoa",
    "chum chia khoa",
    "smartkey",
    "mu bao hiem",
    "non bao hiem",
    "binh nuoc",
    "binh giu nhiet",
    "mat kinh",
    "kinh can",
    "dien thoai",
    "iphone",
    "laptop",
    "macbook",
    "ipad",
    "dong ho",
    "giay the thao",
    "ao khoac",
    "gau bong",
    "may tinh casio",
    "hop but",
)

# Danh sách ngân hàng phổ biến tại Việt Nam (chỉ dùng tên thương hiệu / viết tắt đặc trưng,
# KHÔNG dùng từ địa danh chung như 'sai gon', 'quoc te', 'phuong dong' tránh bắt nhầm Đại học Sài Gòn!)
VIETNAM_BANKS: list[tuple[tuple[str, ...], str]] = [
    (("vietcombank", "vcb"), "Vietcombank"),
    (("techcombank", "tcb"), "Techcombank"),
    (("vietinbank", "ctg"), "VietinBank"),
    (("bidv",), "BIDV"),
    (("agribank",), "Agribank"),
    (("mbbank", "mb bank"), "MBBank"),
    (("acb",), "ACB"),
    (("tpbank", "tp bank"), "TPBank"),
    (("vpbank", "vp bank"), "VPBank"),
    (("sacombank",), "Sacombank"),
    (("hdbank", "hd bank"), "HDBank"),
    (("vib",), "VIB"),
    (("ocb",), "OCB"),
    (("shb",), "SHB"),
    (("seabank", "sea bank"), "SeABank"),
    (("msb",), "MSB"),
    (("eximbank",), "Eximbank"),
    (("lpbank", "lienvietpostbank"), "LPBank"),
    (("scb",), "SCB"),
    (("nam a bank", "namabank"), "Nam A Bank"),
    (("abbank", "ab bank"), "ABBANK"),
    (("pvcombank",), "PVcomBank"),
    (("bac a bank", "bacabank"), "Bac A Bank"),
    (("kienlongbank",), "KienlongBank"),
    (("bvbank", "vietcapital"), "BVBank"),
    (("timo",), "Timo"),
    (("shinhan",), "Shinhan Bank"),
    (("hsbc",), "HSBC"),
    (("uob",), "UOB"),
    (("standard chartered",), "Standard Chartered"),
    (("woori",), "Woori Bank"),
]

# Từ điển chuẩn hóa tên các Trường Đại học / Học viện phổ biến tại Việt Nam (khắc phục lỗi mất dấu của OCR).
# QUY TẮC THỨ TỰ: Đặt tên cụ thể có địa danh (TP.HCM / Hà Nội / Đà Nẵng...) LÊN TRƯỚC tên chung!
VIETNAM_UNIVERSITIES: list[tuple[tuple[str, ...], str]] = [
    (
        (
            "hoc vien cong nghe buu chinh vien thong",
            "cong nghe buu chinh vien thong",
            "buu chinh vien thong",
            "ptit",
        ),
        "Học viện Công nghệ Bưu chính Viễn thông",
    ),
    (
        (
            "dai hoc su pham ky thuat tp",
            "dai hoc su pham ky thuat thanh pho",
            "dai hoc su pham ky thuat",
            "su pham ky thuat",
            "hcmute",
        ),
        "Trường Đại học Sư phạm Kỹ thuật TP. Hồ Chí Minh",
    ),
    (
        (
            "dai hoc su pham tp.hcm",
            "dai hoc su pham tphcm",
            "dai hoc su pham tp ho chi minh",
            "dai hoc su pham thanh pho ho chi minh",
            "hcmue",
        ),
        "Trường Đại học Sư phạm TP. Hồ Chí Minh",
    ),
    (("dai hoc su pham ha noi", "hnue"), "Trường Đại học Sư phạm Hà Nội"),
    (("dai hoc su pham da nang",), "Trường Đại học Sư phạm - Đại học Đà Nẵng"),
    (("dai hoc su pham hue",), "Trường Đại học Sư phạm - Đại học Huế"),
    (("dai hoc su pham",), "Trường Đại học Sư phạm"),
    (
        (
            "quoc gia tp. ho chi minh truong dai hoc bach khoa",
            "quoc gia tp ho chi minh truong dai hoc bach khoa",
            "dhqg tp.hcm truong dai hoc bach khoa",
            "dai hoc bach khoa tp.hcm",
            "dai hoc bach khoa tphcm",
            "dai hoc bach khoa tp ho chi minh",
            "hcmut",
        ),
        "Trường Đại học Bách khoa TP. Hồ Chí Minh",
    ),
    (("dai hoc bach khoa ha noi", "bach khoa ha noi", "hust"), "Đại học Bách khoa Hà Nội"),
    (("dai hoc bach khoa da nang",), "Trường Đại học Bách khoa - Đại học Đà Nẵng"),
    (("dai hoc bach khoa",), "Trường Đại học Bách khoa"),
    (
        (
            "quoc gia tp. ho chi minh truong dai hoc khoa hoc tu nhien",
            "quoc gia tp ho chi minh truong dai hoc khoa hoc tu nhien",
            "khoa hoc tu nhien tp.hcm",
            "khoa hoc tu nhien tphcm",
            "khoa hoc tu nhien tp ho chi minh",
            "hcmus",
        ),
        "Trường Đại học Khoa học Tự nhiên TP. Hồ Chí Minh",
    ),
    (("khoa hoc tu nhien ha noi", "hus"), "Trường Đại học Khoa học Tự nhiên - ĐHQGHN"),
    (("dai hoc khoa hoc tu nhien",), "Trường Đại học Khoa học Tự nhiên"),
    (("dai hoc khoa hoc xa hoi va nhan van", "ussh"), "Trường Đại học Khoa học Xã hội và Nhân văn"),
    (("dai hoc cong nghe thong tin", "uit"), "Trường Đại học Công nghệ Thông tin"),
    (("dai hoc kinh te luat", "kinh te - luat", "uel"), "Trường Đại học Kinh tế - Luật"),
    (("dai hoc ngoai thuong", "ftu"), "Trường Đại học Ngoại thương"),
    (("dai hoc kinh te quoc dan", "neu"), "Đại học Kinh tế Quốc dân"),
    (("dai hoc kinh te tp", "dai hoc kinh te thanh pho", "ueh"), "Đại học Kinh tế TP. Hồ Chí Minh"),
    (
        ("dai hoc tai chinh marketing", "tai chinh - marketing", "ufm"),
        "Trường Đại học Tài chính - Marketing",
    ),
    (
        ("dai hoc ngan hang tp", "ngan hang tp.hcm", "hub"),
        "Trường Đại học Ngân hàng TP. Hồ Chí Minh",
    ),
    (("dai hoc sai gon", "sgu"), "Trường Đại học Sài Gòn"),
    (("dai hoc cong nghiep tp", "iuh"), "Trường Đại học Công nghiệp TP. Hồ Chí Minh"),
    (("dai hoc cong nghiep ha noi", "haui"), "Trường Đại học Công nghiệp Hà Nội"),
    (("dai hoc cong nghiep",), "Trường Đại học Công nghiệp"),
    (("dai hoc cong thuong", "huit"), "Trường Đại học Công Thương TP. Hồ Chí Minh"),
    (("dai hoc fpt", "fpt university"), "Trường Đại học FPT"),
    (("dai hoc ton duc thang", "tdtu"), "Trường Đại học Tôn Đức Thắng"),
    (("dai hoc giao thong van tai tp", "uth"), "Trường Đại học Giao thông Vận tải TP. Hồ Chí Minh"),
    (("dai hoc giao thong van tai", "utc"), "Trường Đại học Giao thông Vận tải"),
    (("dai hoc thuong mai", "tmu"), "Trường Đại học Thương mại"),
    (("dai hoc xay dung", "huce"), "Trường Đại học Xây dựng Hà Nội"),
    (("dai hoc kien truc", "uah", "hau"), "Trường Đại học Kiến trúc"),
    (("dai hoc y duoc tp", "ump"), "Đại học Y Dược TP. Hồ Chí Minh"),
    (("dai hoc y ha noi", "hmu"), "Trường Đại học Y Hà Nội"),
    (("dai hoc y duoc",), "Trường Đại học Y Dược"),
    (("dai hoc luat tp", "hcmulaw"), "Trường Đại học Luật TP. Hồ Chí Minh"),
    (("dai hoc luat ha noi", "hlu"), "Trường Đại học Luật Hà Nội"),
    (("dai hoc luat",), "Trường Đại học Luật"),
    (("dai hoc mo tp", "ou"), "Trường Đại học Mở TP. Hồ Chí Minh"),
    (("dai hoc mo ha noi",), "Trường Đại học Mở Hà Nội"),
    (("dai hoc quoc te", "hcmiu"), "Trường Đại học Quốc tế"),
    (("dai hoc van lang", "vlu"), "Trường Đại học Văn Lang"),
    (("dai hoc van hien", "vhu"), "Trường Đại học Văn Hiến"),
    (("dai hoc cong nghe tp", "hutech"), "Trường Đại học Công nghệ TP.HCM (HUTECH)"),
    (("dai hoc hoa sen", "hsu"), "Trường Đại học Hoa Sen"),
    (("dai hoc nguyen tat thanh", "nttu"), "Trường Đại học Nguyễn Tất Thành"),
    (("dai hoc nong lam", "nlu"), "Trường Đại học Nông Lâm TP. Hồ Chí Minh"),
    (("dai hoc thuy loi", "tlu"), "Trường Đại học Thủy lợi"),
    (("dai hoc dien luc", "epu"), "Trường Đại học Điện lực"),
    (("hoc vien tai chinh", "aof"), "Học viện Tài chính"),
    (("hoc vien ngan hang", "hvnh"), "Học viện Ngân hàng"),
    (("hoc vien ky thuat quan su", "mta"), "Học viện Kỹ thuật Quân sự"),
    (("hoc vien ky thuat mat ma", "kma"), "Học viện Kỹ thuật Mật mã"),
    (("hoc vien ngoai giao", "dav"), "Học viện Ngoại giao"),
    (("hoc vien bao chi", "ajc"), "Học viện Báo chí và Tuyên truyền"),
    (("hoc vien hang khong",), "Học viện Hàng không Việt Nam"),
    (("dai hoc can tho", "ctu"), "Đại học Cần Thơ"),
    (("dai hoc da nang",), "Đại học Đà Nẵng"),
    (("dai hoc hue",), "Đại học Huế"),
]

BANK_NON_NAME_TOKENS = {
    "vietcombank",
    "techcombank",
    "vietinbank",
    "bidv",
    "agribank",
    "mbbank",
    "mb",
    "bank",
    "acb",
    "tpbank",
    "vpbank",
    "sacombank",
    "hdbank",
    "vib",
    "ocb",
    "shb",
    "seabank",
    "msb",
    "eximbank",
    "lpbank",
    "napas",
    "visa",
    "mastercard",
    "jcb",
    "amex",
    "debit",
    "credit",
    "platinum",
    "classic",
    "gold",
    "signature",
    "priority",
    "connect",
    "valid",
    "thru",
    "good",
    "from",
    "month",
    "year",
    "member",
    "since",
    "international",
    "domestic",
    "chip",
    "contactless",
    "card",
    "global",
    "electronic",
    "use",
    "only",
    "authorized",
}

HEADER_STOP_PHRASES = (
    "cong hoa",
    "xa hoi chu nghia",
    "doc lap",
    "tu do",
    "hanh phuc",
    "can cuoc",
    "citizen identity",
    "chung minh nhan dan",
    "the sinh vien",
    "thie sinh vien",
    "the hoc sinh",
    "student card",
    "student id",
    "dai hoc",
    "hoc vien",
    "cao dang",
    "university",
    "college",
    "institute",
    "ho va ten",
    "full name",
    "ngay sinh",
    "sinh ngay",
    "san ngay",
    "date of birth",
    "gioi tinh",
    "quoc tich",
    "que quan",
    "noi thuong tru",
    "co gia tri den",
    "giay phep lai xe",
    "driver license",
    "ho chieu",
    "passport",
    "cong an",
    "cuc canh sat",
    "khoa",
    "nganh",
    "lop",
    "mssv",
    "ma sv",
    "ma sy",
    "ma by",
    "masv",
    "mlsv",
    "valid thru",
    "good thru",
    "ho khau",
    "noi sinh",
    "cong nghe",
    "buu chinh",
    "vien thong",
    "loai hinh",
    "dao tao",
    "chinh quy",
    "chuong trinh",
    "chat luong",
    "ngan hang",
    "thiet ke",
    "do hoa",
    "quan tri",
    "kinh doanh",
    "ke toan",
    "ky thuat",
    "kien truc",
    "xay dung",
    "ngon ngu",
    "truyen thong",
    "dao duc",
    "sang tao",
)

# Từ khóa nhãn dòng không thể chứa MSSV (tránh lấy nhầm mã lớp hoặc ngày sinh bị lỗi thành MSSV)
_NON_MSSV_LINE_KEYWORDS = (
    "lop",
    "class",
    "khoa",
    "sinh ngay",
    "san ngay",
    "ngay sinh",
    "ho khau",
    "nganh",
    "chuyen nganh",
    "he:",
    "he ",
)


def normalize_vn_text(text: str | None) -> str:
    """Chuyển chữ tiếng Việt về dạng thường, không dấu, gọn khoảng trắng."""
    if not text:
        return ""
    s = text.replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def _clean_alnum(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", value).upper()


def _clean_digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def mask_card_number(raw_number: str, card_type: str) -> str:
    """
    Che số thẻ theo chính sách PII đã xác nhận:
    - CCCD (12 số) -> 0792****5678 ; CMND (9 số) -> 025***789
    - Thẻ ngân hàng (16 số) -> 9704 **** **** 5678 (chuẩn PCI-DSS)
    - Thẻ sinh viên (MSSV) -> giữ nguyên hiển thị đầy đủ
    """
    if not raw_number:
        return ""
    if card_type == "student_card":
        return raw_number.strip()

    digits = _clean_digits(raw_number)
    if card_type == "bank_card":
        if len(digits) == 16:
            return f"{digits[:4]} **** **** {digits[-4:]}"
        if len(digits) >= 12:
            return f"{digits[:4]} {'*' * (len(digits) - 8)} {digits[-4:]}"

    if len(digits) == 12:
        return f"{digits[:4]}****{digits[-4:]}"
    if len(digits) == 9:
        return f"{digits[:3]}***{digits[-3:]}"
    if len(digits) > 6:
        return f"{digits[:2]}{'*' * (len(digits) - 6)}{digits[-4:]}"
    return raw_number.strip()


def hash_card_number(raw_number: str, card_type: str, salt: str | None = None) -> str:
    """Tạo mã băm SHA-256 ổn định của số thẻ/MSSV để so khớp chính xác mà không lộ plain-text."""
    cleaned = _clean_alnum(raw_number)
    use_salt = salt if salt is not None else settings.OCR_HASH_SALT
    payload = f"{use_salt}:{card_type}:{cleaned}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


_MRZ_LINE_PREFIXES = ("IDVNM", "P<VNM", "I<VNM", "ID<", "P<", "I<")
_MRZ_ONLY_CHARS_RE = re.compile(r"^[A-Z0-9<]{20,}$")
_CVV_TEXT_RE = re.compile(
    r"\b(cvv2?|cvc2?|csc|cid|4dbc)(\s*[:\-]?\s*)\d{3,4}\b",
    flags=re.IGNORECASE,
)
_PAN_13_TO_19_RE = re.compile(r"(?<!\d)\d(?:[\s\-]?\d){12,18}(?!\d)")
_ID_12_SEP_RE = re.compile(r"(?<!\d)\d(?:[\s.\-]?\d){11}(?!\d)")
_ID_12_ZERO_SEP_RE = re.compile(r"(?<!\d)0(?:[\s.\-]?\d){11}(?!\d)")
_ID_9_SEP_RE = re.compile(r"(?<!\d)\d(?:[\s.\-]?\d){8}(?!\d)")
_BANK_EXPIRY_TEXT_RE = re.compile(
    r"(?<![/\-\d])(?:0[1-9]|1[0-2])\s*[/\-]\s*(?:20\d{2}|\d{2})(?![/\-\d])"
)
_EXPIRY_LINE_HINTS = (
    "valid thru",
    "good thru",
    "valid from",
    "expires",
    "exp ",
    "exp:",
    "hieu luc",
    "thru",
)


def _is_mrz_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if "<<" in stripped:
        return True
    upper = stripped.upper().replace(" ", "")
    if len(upper) >= 10 and upper.startswith(_MRZ_LINE_PREFIXES):
        return True
    if "<" in upper and _MRZ_ONLY_CHARS_RE.fullmatch(upper):
        return True
    return False


def _sanitize_single_ocr_line(line: str, card_type: str | None) -> str:
    if not line:
        return ""
    if _is_mrz_line(line):
        return "[MRZ REDACTED]"

    sanitized = line

    # 1. Che mã bảo mật thẻ ngân hàng (CVV / CVC / CSC / CID / 4DBC) 3–4 chữ số
    sanitized = _CVV_TEXT_RE.sub(r"\1\2***", sanitized)
    if card_type == "bank_card" and re.fullmatch(r"\d{3,4}", sanitized.strip()):
        return "***"

    # 2. Che mọi số thẻ ngân hàng (PAN) dài 13–19 chữ số (chỉ giữ 4 số cuối khi công khai)
    def _mask_pan_last4(match: re.Match[str]) -> str:
        digits = _clean_digits(match.group(0))
        if 13 <= len(digits) <= 19:
            return f"**** **** **** {digits[-4:]}"
        return match.group(0)

    sanitized = _PAN_13_TO_19_RE.sub(_mask_pan_last4, sanitized)

    # 3. Che số CCCD/CMND 12 hoặc 9 chữ số kể cả khi có dấu cách / chấm / gạch nối
    #    (giữ nguyên MSSV dạng số trên `student_card` theo chính sách nghiệp vụ)
    def _mask_cccd_match(match: re.Match[str]) -> str:
        digits = _clean_digits(match.group(0))
        return mask_card_number(digits, "cccd")

    if card_type in {"cccd", "driver_license"}:
        sanitized = _ID_12_SEP_RE.sub(_mask_cccd_match, sanitized)
        sanitized = _ID_9_SEP_RE.sub(_mask_cccd_match, sanitized)
    elif card_type != "student_card":
        sanitized = _ID_12_ZERO_SEP_RE.sub(_mask_cccd_match, sanitized)

    # 4. Che hạn thẻ MM/YY hoặc MM/YYYY trên thẻ ngân hàng hoặc dòng có nhãn hạn thẻ
    norm_line = normalize_vn_text(sanitized)
    has_expiry_hint = any(h in norm_line for h in _EXPIRY_LINE_HINTS)
    if card_type == "bank_card" or has_expiry_hint:
        sanitized = _BANK_EXPIRY_TEXT_RE.sub("**/**", sanitized)

    return sanitized


_MULTIBOX_DATE_RE = re.compile(r"\b\d{1,2}\s*[/\-.]\s*\d{1,2}\s*[/\-.]\s*\d{4}\b")


def _find_multibox_pan_line_indices(ocr_lines: list[OCRLine]) -> set[int]:
    """
    Nhận diện các OCR box toàn chữ số (3–8 chữ số/box) nằm cùng hàng ngang ghép lại thành
    số thẻ ngân hàng PAN (13–19 chữ số), kể cả khi bị tách hỗn hợp (VD: `4111`, `2222 3333`, `4444`
    hoặc Amex `3782`, `822463`, `10005`), để che kín trước khi sanitize từng dòng.
    """
    chunks: list[tuple[int, float, float, float, float, float, str]] = []
    for idx_ln, ln in enumerate(ocr_lines):
        raw_t = (ln.text or "").strip()
        if not raw_t or not ln.bbox or len(ln.bbox) < 4:
            continue
        if _MULTIBOX_DATE_RE.search(raw_t):
            continue
        compact = re.sub(r"[\s\-]", "", raw_t)
        if re.fullmatch(r"\d{3,8}", compact):
            xs = [float(pt[0]) for pt in ln.bbox]
            ys = [float(pt[1]) for pt in ln.bbox]
            x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
            h = max(1.0, y2 - y1)
            chunks.append((idx_ln, x1, x2, (y1 + y2) * 0.5, h, y1, compact))

    if len(chunks) < 2:
        return set()

    chunks.sort(key=lambda c: c[3])
    rows: list[list[tuple[int, float, float, float, float, float, str]]] = []
    for ch in chunks:
        placed = False
        for row in rows:
            avg_y = sum(c[3] for c in row) / len(row)
            avg_h = sum(c[4] for c in row) / len(row)
            if abs(ch[3] - avg_y) <= max(ch[4], avg_h) * 0.65:
                row.append(ch)
                placed = True
                break
        if not placed:
            rows.append([ch])

    pan_indices: set[int] = set()
    for row in rows:
        if len(row) < 2:
            continue
        row.sort(key=lambda c: c[1])
        n_row = len(row)
        start_i = 0
        while start_i < n_row:
            best_end: int | None = None
            total_len = len(row[start_i][6])
            for end_j in range(start_i + 1, min(n_row, start_i + 6)):
                prev_c = row[end_j - 1]
                curr_c = row[end_j]
                gap = curr_c[1] - prev_c[2]
                max_gap = max(prev_c[4], curr_c[4]) * 3.5
                if gap < -max(prev_c[4], curr_c[4]) * 0.5 or gap > max_gap:
                    break
                total_len += len(curr_c[6])
                if 13 <= total_len <= 19:
                    best_end = end_j
                elif total_len > 19:
                    break
            if best_end is not None:
                for c in row[start_i : best_end + 1]:
                    pan_indices.add(c[0])
                start_i = best_end + 1
            else:
                start_i += 1

    return pan_indices


def _mask_pan_chunk_text(raw_text: str) -> str:
    return re.sub(r"\d", "*", raw_text.strip())


def sanitize_raw_ocr_text(raw_text: str, card_type: str | None = None) -> str:
    """
    Che toàn bộ PII nhạy cảm khỏi văn bản OCR công khai:
    - Dòng MRZ mặt sau CCCD/Hộ chiếu -> `[MRZ REDACTED]`
    - Mã CVV/CVC/CSC/CID 3–4 chữ số -> `***`
    - Số thẻ ngân hàng (PAN) 13–19 chữ số -> `**** **** **** <4 số cuối>`
    - Số CCCD/CMND 12/9 chữ số (kể cả tách nhóm bằng khoảng trắng/chấm/gạch nối)
    - Hạn thẻ ngân hàng `MM/YY` / `MM/YYYY` -> `**/**`
    - Giữ nguyên MSSV trên `student_card`.
    """
    if not raw_text:
        return ""
    return "\n".join(_sanitize_single_ocr_line(line, card_type) for line in raw_text.splitlines())


def sanitize_extracted_metadata(
    metadata: dict[str, Any] | None,
    card_type: str | None = None,
) -> dict[str, Any] | None:
    """Làm sạch phòng thủ toàn bộ `extracted_metadata` (kể cả dữ liệu OCR cũ đọc từ DB)."""
    if metadata is None or not isinstance(metadata, dict):
        return metadata
    cleaned: dict[str, Any] = dict(metadata)
    if card_type == "bank_card":
        cleaned.pop("expiry_date", None)
    raw_lines = cleaned.get("lines")
    if isinstance(raw_lines, list):
        safe_lines: list[Any] = []
        for item in raw_lines:
            if isinstance(item, dict):
                item_copy = dict(item)
                if isinstance(item_copy.get("text"), str):
                    item_copy["text"] = sanitize_raw_ocr_text(item_copy["text"], card_type)
                safe_lines.append(item_copy)
            elif isinstance(item, str):
                safe_lines.append(sanitize_raw_ocr_text(item, card_type))
            else:
                safe_lines.append(item)
        cleaned["lines"] = safe_lines
    return cleaned


def sanitize_auto_description(
    auto_description: str | None,
    card_type: str | None = None,
) -> str | None:
    """Làm sạch `auto_description` công khai (loại bỏ hạn thẻ ngân hàng & PII còn sót ở dữ liệu cũ)."""
    if not auto_description or not isinstance(auto_description, str):
        return auto_description
    inferred_type = card_type
    if inferred_type is None:
        if "[Thẻ ngân hàng]" in auto_description:
            inferred_type = "bank_card"
        elif "[Thẻ sinh viên]" in auto_description:
            inferred_type = "student_card"
        elif "[CCCD/CMND]" in auto_description:
            inferred_type = "cccd"
        elif "[GPLX]" in auto_description:
            inferred_type = "driver_license"
    # Loại bỏ đoạn '| Hạn thẻ: ...' trên thẻ ngân hàng cũ
    cleaned = re.sub(r"\s*\|\s*Hạn thẻ\s*:\s*[^|]+", "", auto_description, flags=re.IGNORECASE)
    return sanitize_raw_ocr_text(cleaned.strip(), inferred_type)


def _has_any_keyword(norm_text: str, keywords: tuple[str, ...]) -> bool:
    if not norm_text:
        return False
    return any(re.search(r"(?<!\w)" + re.escape(kw) + r"(?!\w)", norm_text) for kw in keywords)


def is_card_candidate(
    *,
    label: str | None = None,
    title: str | None = None,
    description: str | None = None,
    category_name: str | None = None,
) -> bool:
    """
    Kiểm tra vật thể/bài đăng có thuộc nhóm thẻ/giấy tờ cần chạy OCR hay không.
    Ưu tiên tiêu đề bài đăng: nếu tiêu đề khẳng định rõ là đồ điện tử/vật dụng phi thẻ (SSD, USB, chìa khóa...)
    và bản thân tiêu đề KHÔNG nhắc tới thẻ/giấy tờ thì loại ngay (tránh bị đánh lừa bởi mô tả so sánh
    kiểu 'mỏng như thẻ ATM' hoặc nhãn DINO-X nhầm hộp chữ nhật thành 'card').
    """
    norm_title = normalize_vn_text(title)
    combined_text = normalize_vn_text(f"{title or ''} {description or ''}")
    norm_label = normalize_vn_text(label)
    norm_cat = normalize_vn_text(category_name)

    title_mentions_card = _has_any_keyword(norm_title, CARD_TEXT_KEYWORDS)
    title_mentions_container = _has_any_keyword(norm_title, CONTAINER_TITLE_KEYWORDS)
    label_is_container = bool(norm_label) and _has_any_keyword(norm_label, CONTAINER_LABEL_TOKENS)
    category_is_container = norm_cat in CONTAINER_CATEGORY_NAMES

    # 0a. Vùng ảnh là đồ chứa (ví/túi/balo): KHÔNG OCR, trừ khi tiêu đề khẳng định đây là thẻ
    #     và không hề nhắc tới đồ chứa (trường hợp detector gán nhầm nhãn 'wallet' cho tấm thẻ).
    if label_is_container and not (title_mentions_card and not title_mentions_container):
        return False

    # 0b. Bài đăng về đồ chứa mà thẻ chỉ được nhắc trong mô tả ("bên trong có CCCD")
    #     -> không phải ngữ cảnh ảnh thẻ (ảnh chụp cái ví, thẻ nằm bên trong).
    if (category_is_container or title_mentions_container) and not title_mentions_card:
        label_is_card = bool(norm_label) and (
            norm_label in CARD_LABELS
            or any(
                tok in norm_label
                for tok in ("id card", "student card", "bank card", "credit card", "driver license")
            )
        )
        if not label_is_card:
            return False

    # 1. Nếu tiêu đề nhắc trực tiếp tới thẻ/giấy tờ -> chắc chắn là thẻ
    if title_mentions_card:
        return True
    if _detect_bank_name(norm_title) is not None and any(
        re.search(r"(?<!\w)" + w + r"(?!\w)", norm_title)
        for w in ("the", "atm", "visa", "master", "card")
    ):
        return True

    # 2. Tiêu đề khẳng định rõ là đồ vật phi thẻ (SSD, USB dạng thẻ mỏng, chìa khóa, chuột...) -> loại ngay
    if _has_any_keyword(norm_title, NON_CARD_TITLE_KEYWORDS):
        return False

    # 3. Nếu tiêu đề chung chung (VD: 'Nhặt được đồ ở thư viện'), kiểm tra tiếp mô tả bài đăng
    if _has_any_keyword(combined_text, CARD_TEXT_KEYWORDS):
        return True
    if _detect_bank_name(combined_text) is not None and any(
        re.search(r"(?<!\w)" + w + r"(?!\w)", combined_text)
        for w in ("the", "atm", "visa", "master", "card")
    ):
        return True

    # 4. Kiểm tra danh mục và nhãn DINO-X
    if norm_cat in {
        "documents",
        "id_card",
        "id card",
        "giay to",
        "giay to / the",
        "giay to/the",
        "the / giay to",
        "the/giay to",
    }:
        return True

    if norm_label in CARD_LABELS or any(
        tok in norm_label
        for tok in ("id card", "student card", "bank card", "credit card", "driver license")
    ):
        return True

    return False


def _detect_bank_name(norm_text: str) -> str | None:
    for aliases, canonical in VIETNAM_BANKS:
        for alias in aliases:
            if re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", norm_text):
                return canonical
    return None


def _detect_card_type(norm_lines: list[str], full_norm: str, hint_norm: str) -> str:
    combined = f"{full_norm} {hint_norm}".strip()

    # 1. CCCD / CMND
    if any(
        kw in combined
        for kw in (
            "can cuoc cong dan",
            "can cuoc cong",
            "citizen identity",
            "chung minh nhan dan",
            "cccd",
            "cmnd",
        )
    ):
        return "cccd"

    # 2. Thẻ sinh viên
    if any(
        kw in combined
        for kw in (
            "the sinh vien",
            "thie sinh vien",
            "the hoc sinh",
            "student card",
            "student id",
            "mssv",
            "ma sv",
            "ma so sinh vien",
            "the sv",
        )
    ):
        return "student_card"

    # 3. Giấy phép lái xe
    if any(
        kw in combined
        for kw in (
            "giay phep lai xe",
            "driver license",
            "driver's license",
            "bang lai xe",
            "gplx",
        )
    ):
        return "driver_license"

    # 4. Thẻ ngân hàng
    has_bank_name = _detect_bank_name(full_norm) is not None or (
        _detect_bank_name(hint_norm) is not None
        and any(w in hint_norm for w in ("the", "atm", "visa", "master", "ngan hang"))
    )
    has_network = any(
        re.search(r"(?<!\w)" + kw + r"(?!\w)", combined)
        for kw in (
            "napas",
            "visa",
            "mastercard",
            "jcb",
            "valid thru",
            "good thru",
            "the ngan hang",
            "the atm",
        )
    )
    has_16_pan = re.search(r"(?<!\d)(?:\d{4}[\s\-]?){3}\d{4}(?!\d)", full_norm) is not None
    if has_bank_name or has_network or has_16_pan:
        return "bank_card"

    # Fallback bằng cấu trúc dòng OCR (chỉ quét full_norm từ ảnh, không dùng tên địa điểm trong hint_norm)
    if any(kw in full_norm for kw in ("dai hoc", "hoc vien", "cao dang", "university")):
        return "student_card"
    if re.search(r"(?<!\d)0\d{11}(?!\d)", full_norm):
        return "cccd"

    return "other_card"


def _looks_like_header_or_label(norm_line: str) -> bool:
    if not norm_line or len(norm_line) < 4:
        return True
    if any(phrase in norm_line for phrase in HEADER_STOP_PHRASES):
        return True
    return False


def _is_valid_vn_person_name(line: str, *, allow_ascii_only: bool = True) -> bool:
    cleaned = re.sub(r"[^\w\s]", " ", line).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned or any(ch.isdigit() for ch in cleaned):
        return False

    norm = normalize_vn_text(cleaned)
    if _looks_like_header_or_label(norm):
        return False

    tokens = norm.split()
    if not (2 <= len(tokens) <= 6):
        return False
    if any(len(t) < 2 or len(t) > 10 for t in tokens):
        return False
    if all(t in BANK_NON_NAME_TOKENS for t in tokens):
        return False
    if not allow_ascii_only and cleaned.isascii():
        return False

    alpha_chars = [c for c in cleaned if c.isalpha()]
    if not alpha_chars:
        return False
    upper_ratio = sum(1 for c in alpha_chars if c.isupper()) / len(alpha_chars)
    return upper_ratio >= 0.65 or cleaned.istitle()


def _extract_holder_name_from_lines(ocr_lines: list[OCRLine], card_type: str) -> str | None:
    lines = [ln.text.strip() for ln in ocr_lines]
    # Ưu tiên 1: Lấy ngay sau nhãn "Họ và tên" / "Họ tên" / "Full name" (chịu lỗi dấu ':', ',', '.', '-')
    label_inline_re = re.compile(
        r"(?:họ\s+và\s+tên|họ\s+tên|ho\s+va\s+ten|ho\s+ten|full\s+na[mi]e|sinh\s+viên)\s*(?:/\s*[^:,\n]+)?\s*[:,\-.;]?\s*(.+)$",
        flags=re.IGNORECASE,
    )
    for idx, line in enumerate(lines):
        norm = normalize_vn_text(line)
        is_card_title_banner = any(
            b in norm for b in ("the sinh vien", "thie sinh vien", "student card")
        )
        if any(lbl in norm for lbl in ("ho va ten", "ho ten", "full name", "full naine")) or (
            "sinh vien" in norm and not is_card_title_banner
        ):
            m_inline = label_inline_re.search(line)
            if m_inline:
                after_lbl = m_inline.group(1).strip(" :,-.;/")
                if _is_valid_vn_person_name(after_lbl):
                    return re.sub(r"\s+", " ", after_lbl).strip()
            if idx + 1 < len(lines):
                next_line = lines[idx + 1].strip()
                if _is_valid_vn_person_name(next_line):
                    return re.sub(r"\s+", " ", next_line).strip()

    # Ưu tiên 2: Với thẻ ngân hàng, tìm dòng chữ Latin IN HOA không dấu ở nửa dưới thẻ
    if card_type == "bank_card":
        for ln in reversed(ocr_lines):
            if ln.confidence < 0.72:
                continue
            cleaned = re.sub(r"[^A-Za-z\s]", " ", ln.text).strip()
            cleaned = re.sub(r"\s+", " ", cleaned)
            tokens = cleaned.lower().split()
            if (
                2 <= len(tokens) <= 5
                and cleaned == cleaned.upper()
                and not any(t in BANK_NON_NAME_TOKENS for t in tokens)
            ):
                return cleaned

    # Ưu tiên 3: Quét dòng chữ IN HOA hợp lệ (bắt buộc confidence >= 0.72 để tránh sinh tên rác trên ảnh mờ)
    # Ưu tiên dòng bắt đầu bằng họ phổ biến Việt Nam và nằm sau tiêu đề thẻ (tránh nhiễu logo như 'ĐHOG HOM').
    vn_common_surnames = {
        "nguyen",
        "tran",
        "le",
        "pham",
        "hoang",
        "huynh",
        "phan",
        "vu",
        "vo",
        "dang",
        "bui",
        "do",
        "ho",
        "ngo",
        "duong",
        "ly",
        "truong",
        "dinh",
        "doan",
        "lam",
        "mai",
        "luong",
        "to",
        "cao",
        "ta",
        "chu",
        "la",
        "luu",
        "thai",
        "ha",
        "quach",
        "kieu",
        "phung",
        "trinh",
        "vuong",
        "dao",
        "ninh",
        "bach",
        "ton",
    }
    banner_idx = -1
    for idx, line in enumerate(lines):
        norm = normalize_vn_text(line)
        if any(
            b in norm
            for b in (
                "the sinh vien",
                "thie sinh vien",
                "student card",
                "can cuoc",
                "giay phep lai xe",
            )
        ):
            banner_idx = idx
            break

    ranked_candidates: list[tuple[int, int, int, int, str]] = []
    for idx, ln in enumerate(ocr_lines):
        if ln.confidence < 0.72:
            continue
        if not _is_valid_vn_person_name(ln.text):
            continue
        cleaned_name = re.sub(r"\s+", " ", ln.text).strip()
        toks = normalize_vn_text(cleaned_name).split()
        has_vn_surname = 1 if toks and toks[0] in vn_common_surnames else 0
        after_banner = 1 if (banner_idx < 0 or idx > banner_idx) else 0
        has_3plus_words = 1 if len(toks) >= 3 else 0
        ranked_candidates.append(
            (has_vn_surname, after_banner, has_3plus_words, -idx, cleaned_name)
        )

    if ranked_candidates:
        ranked_candidates.sort(reverse=True)
        return ranked_candidates[0][4]

    return None


_UNI_FRAMEWORK_PHRASE_RE = re.compile(
    r"\b(?:truong|dai\s+hoc|hoc\s+vien|cao\s+dang|quoc\s+gia|thanh\s+pho|tp|tphcm|hcm|va)\b"
)
_UNI_LOCATION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("tphcm", re.compile(r"\b(?:tp\s+ho\s+chi\s+minh|ho\s+chi\s+minh|tphcm|hcm|tp)\b")),
    ("hanoi", re.compile(r"\bha\s+noi\b")),
    ("danang", re.compile(r"\bda\s+nang\b")),
    ("hue", re.compile(r"\bhue\b")),
    ("cantho", re.compile(r"\bcan\s+tho\b")),
]
_UNI_LOCATION_TOKENS = {"ho", "chi", "minh", "ha", "noi", "da", "nang", "hue", "can", "tho"}


def _normalize_university_text(norm_text: str) -> str:
    """Chuẩn hóa dấu câu và biến thể địa danh ('thanh pho ho chi minh' / 'tp.hcm' -> 'tp ho chi minh')."""
    s = re.sub(r"[.\-/,]+", " ", norm_text)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(
        r"\b(?:thanh\s+pho\s+ho\s+chi\s+minh|tp\s*hcm|tp\s+ho\s+chi\s+minh)\b", "tp ho chi minh", s
    )
    s = re.sub(r"\b(?:thanh\s+pho\s+ha\s+noi|tp\s+ha\s+noi)\b", "ha noi", s)
    s = re.sub(r"\b(?:thanh\s+pho\s+da\s+nang|tp\s+da\s+nang)\b", "da nang", s)
    s = re.sub(r"\b(?:thanh\s+pho\s+can\s+tho|tp\s+can\s+tho)\b", "can tho", s)
    s = re.sub(r"\b(?:thanh\s+pho\s+hue|tp\s+hue)\b", "hue", s)
    return re.sub(r"\s+", " ", s).strip()


def _extract_university_locations(norm_uni_text: str) -> set[str]:
    return {
        loc_key for loc_key, pat in _UNI_LOCATION_PATTERNS if pat.search(norm_uni_text) is not None
    }


def _extract_university_non_loc_tokens(norm_uni_text: str) -> set[str]:
    stripped = _UNI_FRAMEWORK_PHRASE_RE.sub(" ", norm_uni_text)
    return {
        tok
        for tok in re.findall(r"[a-z0-9]+", stripped)
        if tok not in _UNI_LOCATION_TOKENS and (len(tok) >= 2 or tok == "y")
    }


def _canonicalize_university_name(raw_org: str) -> str:
    """
    Chuẩn hóa tên trường ĐH/Học viện về chính tả chuẩn theo thiết kế 2 trục (địa danh + tên chuyên ngành):
    1. Khớp trực tiếp theo ranh giới từ (`(?<!\\w)...(?!\\w)`) sau khi chuẩn hóa biến thể địa danh.
    2. Khớp mờ có Khóa địa danh (Location Guard) và chấm riêng trên phần tên chuyên ngành (`non_loc`),
       tuyệt đối không ép trường ngoài từ điển sang một trường khác trong `VIETNAM_UNIVERSITIES`.
    """
    norm_raw = _normalize_university_text(normalize_vn_text(raw_org))
    if not norm_raw:
        return raw_org

    raw_locs = _extract_university_locations(norm_raw)
    raw_non_loc = _extract_university_non_loc_tokens(norm_raw)

    # 1. Khớp trực tiếp theo ranh giới từ (tránh viết tắt ngắn 'ou', 'hub' khớp bên trong từ khác)
    for aliases, canonical in VIETNAM_UNIVERSITIES:
        for alias in aliases:
            norm_alias = _normalize_university_text(alias)
            if not norm_alias:
                continue
            alias_locs = _extract_university_locations(norm_alias)
            if raw_locs and alias_locs and raw_locs.isdisjoint(alias_locs):
                continue
            alias_non_loc = _extract_university_non_loc_tokens(norm_alias)
            # Trường tên thuần địa danh (VD: 'Đại học Đà Nẵng') không được nuốt trường chuyên ngành ở cùng địa danh
            if not alias_non_loc and raw_non_loc:
                continue
            if re.search(rf"(?<!\w){re.escape(norm_alias)}(?!\w)", norm_raw):
                return canonical

    # 2. Khớp mờ 2 trục (chỉ cứu ảnh OCR mờ/lỗi chính tả sát nghĩa)
    best_canonical: str | None = None
    best_score = 0.0
    for aliases, canonical in VIETNAM_UNIVERSITIES:
        for alias in aliases:
            norm_alias = _normalize_university_text(alias)
            alias_tokens = re.findall(r"[a-z0-9]+", norm_alias)
            if len(alias_tokens) < 3:
                continue

            alias_locs = _extract_university_locations(norm_alias)
            # Khóa địa danh: không khớp sang trường gắn địa danh mà chuỗi OCR không có (hoặc khác địa danh)
            if alias_locs and not alias_locs.issubset(raw_locs):
                continue
            if raw_locs and alias_locs and raw_locs != alias_locs:
                continue

            alias_non_loc = _extract_university_non_loc_tokens(norm_alias)
            if not alias_non_loc:
                # Nhánh A: trường lấy chính địa danh làm tên (ĐH Huế, ĐH Đà Nẵng, ĐH Cần Thơ)
                if raw_non_loc or not alias_locs or raw_locs != alias_locs:
                    continue
                score = 0.90
            else:
                # Nhánh B: trường có tên riêng/chuyên ngành -> chấm điểm riêng trên non_loc
                if not raw_non_loc:
                    continue
                ov_non_loc = len(raw_non_loc & alias_non_loc)
                non_loc_dice = (2.0 * ov_non_loc) / (len(raw_non_loc) + len(alias_non_loc))
                if len(alias_non_loc) <= 3:
                    # Tên ngắn: phải khớp cực sát (tránh 'Khoa học và Công nghệ' -> 'Công nghệ', 'Văn Hiến' -> 'Văn Lang')
                    if non_loc_dice < 0.85 or ov_non_loc < len(alias_non_loc):
                        continue
                else:
                    # Tên dài (>= 4 từ, VD: 'Công nghệ Bưu chính Viễn thông'): chịu được 1-2 từ OCR mờ
                    if ov_non_loc < 3 or non_loc_dice < 0.60:
                        continue
                score = non_loc_dice

            if score > best_score:
                best_score = score
                best_canonical = canonical

    if best_canonical:
        return best_canonical

    return raw_org


def _extract_student_issuer(
    ocr_lines: list[OCRLine],
    *,
    full_norm: str = "",
    hint_norm: str = "",
) -> str | None:
    """
    Ghép tiêu đề trường ĐH/Học viện in trên 1 hoặc nhiều dòng (kể cả nằm phía TRÊN hoặc ngay BÊN DƯỚI
    dòng 'THẺ SINH VIÊN' như thẻ ĐH Sư phạm TP.HCM), kết hợp đơn vị chủ quản ĐHQG (nếu có) và chuẩn hóa chính tả.
    """
    lines = [ln.text.strip() for ln in ocr_lines]
    # Quét tới trước vùng thông tin cá nhân ('Họ và tên', 'Ngày sinh', 'MSSV', 'Lớp', 'Khóa'), tối đa 10 dòng đầu
    body_start = min(len(lines), 10)
    body_stop_phrases = (
        "ho va ten",
        "ho ten",
        "full name",
        "full naine",
        "ngay sinh",
        "sinh ngay",
        "san ngay",
        "date of birth",
        "mssv",
        "ma sv",
        "ma sy",
        "lop:",
        "lop ",
        "khoa:",
        "khoa hoc",
        "nganh:",
        "nganh hoc",
    )
    org_start_keywords = (
        "truong dai hoc",
        "truong dh",
        "dai hoc",
        "hoc vien",
        "cao dang",
        "university",
        "college",
        "institute",
    )
    for idx, line in enumerate(lines):
        norm = normalize_vn_text(line)
        # Không bao giờ cắt ngang dòng tên trường (VD: 'TRƯỜNG ĐẠI HỌC KHOA HỌC TỰ NHIÊN' chứa 'khoa hoc' trùng không dấu với 'khóa học')
        if any(kw in norm for kw in org_start_keywords):
            continue
        if any(stop in norm for stop in body_stop_phrases):
            body_start = idx
            break

    candidate_Zone = lines[: max(body_start, 1)]
    non_org_banner_phrases = (
        "cong hoa xa hoi",
        "doc lap",
        "tu do",
        "hanh phuc",
        "thanh phuc",
        "socialist republic",
        "independence",
        "the sinh vien",
        "thie sinh vien",
        "student card",
        "student id",
        "bo giao duc",
        "bo thong tin",
        "dao duc",
        "tri thuc",
        "sang tao",
        "y chi",
        "trach nhiem",
        "hoi nhap",
        "phat trien",
    )

    umbrella_prefix = ""
    org_idx: int | None = None
    active_zone = candidate_Zone

    def _find_org_in_zone(zone: list[str]) -> tuple[str, int | None]:
        found_umbrella = ""
        for idx, line in enumerate(zone):
            norm = normalize_vn_text(line)
            if any(b in norm for b in non_org_banner_phrases):
                continue
            if any(kw in norm for kw in org_start_keywords):
                # Lưu lại dòng ĐHQG (TP.HCM / Hà Nội) nếu bên dưới có trường thành viên cụ thể (VD: ĐH Bách Khoa)
                if "dai hoc quoc gia" in norm and any(
                    any(k in normalize_vn_text(nxt) for k in ("truong dai hoc", "dai hoc"))
                    and not any(b in normalize_vn_text(nxt) for b in non_org_banner_phrases)
                    for nxt in zone[idx + 1 :]
                ):
                    found_umbrella = line
                    continue
                return found_umbrella, idx
        return found_umbrella, None

    umbrella_prefix, org_idx = _find_org_in_zone(candidate_Zone)
    if org_idx is None and len(lines) > len(candidate_Zone):
        # Fallback cho thẻ dọc/đọc ngược hoặc mẫu thẻ in tên trường ở phần dưới (sau MSSV/Họ tên)
        fallback_zone = lines[len(candidate_Zone) :]
        umbrella_prefix, org_idx = _find_org_in_zone(fallback_zone)
        if org_idx is not None:
            active_zone = fallback_zone

    if org_idx is None:
        return None

    joined_parts: list[str] = []
    if umbrella_prefix:
        joined_parts.append(umbrella_prefix)
    joined_parts.append(active_zone[org_idx])

    for cont in active_zone[org_idx + 1 :]:
        norm_cont = normalize_vn_text(cont)
        if any(b in norm_cont for b in non_org_banner_phrases):
            break
        if any(stop in norm_cont for stop in body_stop_phrases):
            break
        if len(norm_cont) <= 4:
            continue
        if any(
            skip in norm_cont
            for skip in ("foreign", "national", "university", "academy", "posts", "andicition")
        ):
            continue
        if any(len(tok) >= 14 for tok in norm_cont.split()):
            continue
        joined_parts.append(cont)

    combined_org = re.sub(r"\s+", " ", " ".join(joined_parts)).strip()
    norm_org = normalize_vn_text(combined_org)

    # Xử lý trường hợp phần sau tên Học viện bị lóa trên thẻ PTIT (chỉ đọc được 'HỌC VIỆN CÔNG NGHỆ')
    # nhưng trên thẻ có mã lớp/MSSV chuẩn PTIT (DxxCQ..., BxxDC...) hoặc mô tả bài có 'ptit'
    if norm_org in {"hoc vien cong nghe", "hoc vien"}:
        if (
            re.search(r"\b[bd]\d{2}(?:cq|dc)[a-z]{2}", full_norm)
            or "ptit" in hint_norm
            or "buu chinh" in hint_norm
        ):
            return "Học viện Công nghệ Bưu chính Viễn thông"

    return _canonicalize_university_name(combined_org)


def _repair_alnum_student_code(code: str) -> str:
    """
    Sửa lỗi nhầm ký tự OCR kinh điển trong mã sinh viên chuẩn PTIT/FPT (VD: 'BI5DCAT072' -> 'B15DCAT072',
    'BISDCATO72' -> 'B15DCAT072') dựa trên cấu trúc vị trí chữ/số cố định.
    """
    raw = code.strip().upper()
    # Cấu trúc PTIT: [B/N/D/E][2 chữ số năm][2-4 chữ cái ngành][3 chữ số cuối] (VD: B23DCAT201, B15DCAT072)
    if len(raw) == 10 and raw[0] in {"B", "N", "D", "E"} and raw[3:7].isalpha():
        yr_map = str.maketrans({"I": "1", "L": "1", "O": "0", "S": "5", "Z": "2", "B": "8"})
        yr_part = raw[1:3].translate(yr_map)
        seq_part = raw[7:10].translate(yr_map)
        if yr_part.isdigit() and seq_part.isdigit():
            return f"{raw[0]}{yr_part}{raw[3:7]}{seq_part}"
    return raw


def _is_valid_student_code_token(token: str) -> bool:
    cand = _repair_alnum_student_code(token)
    if re.fullmatch(r"0\d{11}", cand):
        return False
    # Mã số thuần số 7-12 chữ số (VD: 2110456, 2412920025, 17510201355 - ĐH Kiến trúc/UTH/Y Dược...)
    if re.fullmatch(r"\d{7,12}", cand):
        return True
    # Mã PTIT / ĐH chữ-số 8-12 ký tự (VD: B23DCAT201, B23DCMR149, B15DCAT072, B21DCCN123)
    if re.fullmatch(r"[A-Z]\d{2}[A-Z]{2,5}\d{3,4}", cand):
        return True
    # Mã FPT / các trường khác dạng [2 chữ cái][5-8 chữ số] (VD: SE171234, HE160123)
    if re.fullmatch(r"[A-Z]{2,3}\d{5,8}", cand):
        return True
    # Mã HV Ngân hàng / ĐH Văn Hiến dạng [2-3 chữ số khóa][1-3 chữ cái][5-8 chữ số] (VD: 27A4011836, 151A140823)
    if re.fullmatch(r"\d{2,3}[A-Z]{1,3}\d{5,8}", cand):
        return True
    return False


def _extract_card_number(ocr_lines: list[OCRLine], card_type: str) -> str | None:
    lines = [ln.text.strip() for ln in ocr_lines]
    joined = "\n".join(lines)

    if card_type == "bank_card":
        m = re.search(r"(?<!\d)((?:\d{4}[\s\-]?){3}\d{4})(?!\d)", joined)
        if m:
            return _clean_digits(m.group(1))
        m_alt = re.search(r"(?<!\d)(\d{13,19})(?!\d)", joined)
        if m_alt:
            return m_alt.group(1)
        return None

    if card_type == "cccd":
        m12 = re.search(r"(?<!\d)(0\d{11})(?!\d)", joined)
        if m12:
            return m12.group(1)
        m9 = re.search(r"(?<!\d)(\d{9})(?!\d)", joined)
        if m9:
            return m9.group(1)
        return None

    if card_type == "student_card":
        mssv_labels = (
            "mssv",
            "ma sv",
            "ma sy",
            "masv",
            "mlsv",
            "ma so sinh vien",
            "student id",
            "ma hoc vien",
        )
        # Ưu tiên 1: Tìm trên cùng dòng hoặc 1-2 dòng ngay sau nhãn 'Mã SV' / 'MSSV'
        for idx, line in enumerate(lines):
            norm = normalize_vn_text(line)
            if any(lbl in norm for lbl in mssv_labels):
                after = (
                    re.split(r"[:\-]", line, maxsplit=1)[-1] if (":" in line or "-" in line) else ""
                )
                for tok in re.findall(r"\b([A-Za-z0-9]{6,14})\b", after):
                    if _is_valid_student_code_token(tok):
                        return _repair_alnum_student_code(tok)
                for offset in (1, 2):
                    if idx + offset < len(lines):
                        nxt_line = lines[idx + offset]
                        nxt_norm = normalize_vn_text(nxt_line)
                        if any(skip in nxt_norm for skip in _NON_MSSV_LINE_KEYWORDS):
                            continue
                        for tok in re.findall(r"\b([A-Za-z0-9]{6,14})\b", nxt_line):
                            if _is_valid_student_code_token(tok):
                                return _repair_alnum_student_code(tok)

        # Ưu tiên 2: Quét các dòng độc lập hợp lệ (bỏ qua dòng Lớp, Khóa, Ngày sinh và dòng độ tin cậy thấp)
        for ln in ocr_lines:
            if ln.confidence < 0.65:
                continue
            norm = normalize_vn_text(ln.text)
            if any(skip in norm for skip in _NON_MSSV_LINE_KEYWORDS):
                continue
            if re.search(r"\b20\d{2}\s*[-–]\s*20\d{2}\b", ln.text):
                continue
            for tok in re.findall(r"\b([A-Za-z0-9]{7,12})\b", ln.text):
                if _is_valid_student_code_token(tok):
                    return _repair_alnum_student_code(tok)
        return None

    # Fallback cho GPLX / loại thẻ khác
    m_any = re.search(r"(?<!\d)(\d{8,16})(?!\d)", joined)
    return m_any.group(1) if m_any else None


_DATE_TOKEN_RE = re.compile(r"\b(\d{1,2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{4})\b")
_DOB_LABEL_PHRASES = (
    "ngay sinh",
    "sinh ngay",
    "nam sinh",
    "date of birth",
    "dat c binh",
    "dob",
)
_EXPIRY_LABEL_PHRASES = (
    "co gia tri den",
    "gia tri den",
    "co chi tri",
    "co cham cho",
    "date of expiry",
    "date ofexpiry",
    "expires",
    "het han",
)


def _parse_valid_date_match(
    m: re.Match[str],
    *,
    current_year: int,
    allow_18xx_ocr_repair: bool = False,
) -> tuple[str | None, str]:
    """
    Phân loại 1 chuỗi ngày DD/MM/YYYY thành ('DD/MM/YYYY', kind) với kind thuộc {'birth', 'expiry', 'invalid'}.
    Nếu dòng ngay sau nhãn 'Ngày sinh' bị mờ số '9' thành '8' (VD: 1895 -> 1995), khôi phục có kiểm soát.
    """
    day_i, month_i, year_i = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= day_i <= 31 and 1 <= month_i <= 12):
        return None, "invalid"

    if allow_18xx_ocr_repair and 1850 <= year_i <= 1899:
        year_i += 100

    formatted = f"{day_i:02d}/{month_i:02d}/{year_i:04d}"
    if 1930 <= year_i <= current_year - 12:
        return formatted, "birth"
    if current_year - 2 <= year_i <= current_year + 45:
        return formatted, "expiry"
    return None, "invalid"


def _extract_birth_and_expiry(
    lines: list[str], card_type: str
) -> tuple[str | None, str | None, str | None]:
    """
    Tách bạch tuyệt đối 3 trường thời gian: (birth_date, expiry_date, academic_cohort):
    - Thẻ ngân hàng: chỉ trích xuất hạn thẻ MM/YY vào cột birth_or_expiry.
    - CCCD / Thẻ SV / GPLX:
      1. Ưu tiên số 1: tìm ngày sinh ngay trên dòng (hoặc dòng kế tiếp) có nhãn 'Ngày sinh' / 'Sinh ngày' / 'Date of birth'.
      2. Ưu tiên số 2: quét các dòng ngoài vùng 'Có giá trị đến / Expiry' với năm hợp lệ [1930, năm_hiện_tại - 12].
      3. TUYỆT ĐỐI KHÔNG lấy Niên khóa (2015-2019) hay Ngày hết hạn (2035, 2038) gắn vào cột ngày sinh!
         Niên khóa và Ngày hết hạn được tách riêng vào metadata ('academic_cohort', 'expiry_date').
    """
    joined = "\n".join(lines)
    if card_type == "bank_card":
        m_exp = re.search(r"\b((?:0[1-9]|1[0-2])[/\-]\d{2})\b", joined)
        return (m_exp.group(1).replace("-", "/"), None, None) if m_exp else (None, None, None)

    current_year = max(2025, datetime.now().year)
    birth_date: str | None = None
    expiry_date: str | None = None
    academic_cohort: str | None = None

    m_cohort = re.search(r"\b(20\d{2}\s*[-–]\s*20\d{2})\b", joined)
    if m_cohort:
        academic_cohort = re.sub(r"\s+", "", m_cohort.group(1)).replace("–", "-")

    # Đánh dấu các dòng thuộc vùng Ngày hết hạn ('Có giá trị đến' + dòng ngay sau nó)
    expiry_line_indices: set[int] = set()
    for idx, line in enumerate(lines):
        norm = normalize_vn_text(line)
        if any(exp_lbl in norm for exp_lbl in _EXPIRY_LABEL_PHRASES):
            expiry_line_indices.add(idx)
            if idx + 1 < len(lines):
                expiry_line_indices.add(idx + 1)

    # Tầng 1: Ưu tiên tuyệt đối dòng có nhãn 'Ngày sinh' / 'Sinh ngày' (và 1 dòng liền kề dưới nó)
    for idx, line in enumerate(lines):
        norm = normalize_vn_text(line)
        if any(dob_lbl in norm for dob_lbl in _DOB_LABEL_PHRASES):
            for m in _DATE_TOKEN_RE.finditer(line):
                val, kind = _parse_valid_date_match(
                    m, current_year=current_year, allow_18xx_ocr_repair=True
                )
                if kind == "birth" and val:
                    birth_date = val
                    break
            if birth_date:
                break
            if idx + 1 < len(lines) and (idx + 1) not in expiry_line_indices:
                for m in _DATE_TOKEN_RE.finditer(lines[idx + 1]):
                    val, kind = _parse_valid_date_match(
                        m, current_year=current_year, allow_18xx_ocr_repair=True
                    )
                    if kind == "birth" and val:
                        birth_date = val
                        break
            if birth_date:
                break

    # Tầng 2: Quét toàn bộ thẻ để lấy expiry_date (và lấy birth_date nếu nhãn Ngày sinh bị mờ mất chữ)
    for idx, line in enumerate(lines):
        in_expiry_zone = idx in expiry_line_indices
        # Tránh nhầm dòng 'ngày ... tháng ... năm 2014' (ngày cấp GPLX) làm ngày sinh
        norm = normalize_vn_text(line)
        is_issue_date_line = "ngay cap" in norm or ("thang" in norm and "nam 20" in norm)
        for m in _DATE_TOKEN_RE.finditer(line):
            val, kind = _parse_valid_date_match(
                m, current_year=current_year, allow_18xx_ocr_repair=False
            )
            if not val:
                continue
            if in_expiry_zone or kind == "expiry":
                if expiry_date is None:
                    expiry_date = val
            elif kind == "birth" and not is_issue_date_line and birth_date is None:
                birth_date = val

    return birth_date, expiry_date, academic_cohort


def build_auto_description(info: ParsedCardInfo) -> str:
    """Tạo chuỗi tóm tắt ngắn gọn, đã che PII để ghi vào detected_objects.auto_description."""
    type_labels = {
        "cccd": "CCCD/CMND",
        "student_card": "Thẻ sinh viên",
        "bank_card": "Thẻ ngân hàng",
        "driver_license": "GPLX",
        "other_card": "Thẻ/Giấy tờ",
    }
    parts = [f"[{type_labels.get(info.card_type, 'Thẻ')}]"]
    if info.issuer_org:
        parts.append(f"Đơn vị: {info.issuer_org}")
    if info.holder_name:
        parts.append(f"Chủ thẻ: {info.holder_name}")
    if info.card_number_masked:
        parts.append(f"Số: {info.card_number_masked}")
    elif info.card_number_last4:
        parts.append(f"4 số cuối: {info.card_number_last4}")
    if info.birth_or_expiry and info.card_type != "bank_card":
        parts.append(f"Ngày sinh: {info.birth_or_expiry}")
    return " | ".join(parts)


def parse_card_ocr_lines(
    lines: list[OCRLine] | list[str],
    *,
    post_title: str | None = None,
    post_description: str | None = None,
    rotation_deg: int | None = None,
) -> ParsedCardInfo:
    """
    Phân loại thẻ và bóc tách các trường có cấu trúc từ danh sách dòng văn bản OCR.
    Tự động áp dụng che số nhạy cảm (PII) trên CCCD và Thẻ ngân hàng, giữ nguyên MSSV.
    """
    ocr_lines: list[OCRLine] = [
        line if isinstance(line, OCRLine) else OCRLine(text=str(line), confidence=1.0)
        for line in lines
        if (line.text if isinstance(line, OCRLine) else str(line)).strip()
    ]

    if not ocr_lines:
        empty_meta: dict[str, Any] = {"lines_count": 0}
        if rotation_deg is not None:
            empty_meta["rotation_deg"] = int(rotation_deg)
        return ParsedCardInfo(
            card_type="other_card",
            raw_ocr_text="",
            ocr_confidence=0.0,
            auto_description="",
            extracted_metadata=empty_meta,
        )

    text_lines = [line.text.strip() for line in ocr_lines]
    norm_lines = [normalize_vn_text(t) for t in text_lines]
    full_raw = "\n".join(text_lines)
    full_norm = normalize_vn_text(full_raw)
    hint_norm = normalize_vn_text(f"{post_title or ''} {post_description or ''}")

    card_type = _detect_card_type(norm_lines, full_norm, hint_norm)

    issuer_org: str | None = None
    if card_type == "bank_card":
        issuer_org = _detect_bank_name(full_norm) or _detect_bank_name(hint_norm)
    elif card_type == "student_card":
        issuer_org = _extract_student_issuer(ocr_lines, full_norm=full_norm, hint_norm=hint_norm)

    raw_number = _extract_card_number(ocr_lines, card_type)
    holder_name = _extract_holder_name_from_lines(ocr_lines, card_type)
    birth_or_expiry, expiry_date, academic_cohort = _extract_birth_and_expiry(text_lines, card_type)
    if card_type == "bank_card":
        birth_or_expiry = None
        expiry_date = None

    card_number_masked = mask_card_number(raw_number, card_type) if raw_number else None
    clean_alnum = _clean_alnum(raw_number) if raw_number else ""
    card_number_last4 = clean_alnum[-4:] if len(clean_alnum) >= 4 else (clean_alnum or None)
    card_number_hash = hash_card_number(raw_number, card_type) if raw_number else None

    avg_conf = sum(float(line.confidence) for line in ocr_lines) / len(ocr_lines)
    pan_line_indices = _find_multibox_pan_line_indices(ocr_lines)
    sanitized_line_texts = [
        _mask_pan_chunk_text(line.text)
        if idx in pan_line_indices
        else sanitize_raw_ocr_text(line.text.strip(), card_type)
        for idx, line in enumerate(ocr_lines)
    ]
    sanitized_raw = "\n".join(sanitized_line_texts)

    metadata: dict[str, Any] = {
        "lines_count": len(ocr_lines),
        "lines": [
            {
                "text": sanitized_line_texts[idx],
                "confidence": round(float(line.confidence), 4),
                "bbox": line.bbox,
            }
            for idx, line in enumerate(ocr_lines)
        ],
    }
    if expiry_date and card_type != "bank_card":
        metadata["expiry_date"] = expiry_date
    if academic_cohort:
        metadata["academic_cohort"] = academic_cohort
    if rotation_deg is not None:
        metadata["rotation_deg"] = int(rotation_deg)

    info = ParsedCardInfo(
        card_type=card_type,
        holder_name=holder_name,
        holder_name_norm=normalize_vn_text(holder_name) or None,
        card_number_masked=card_number_masked,
        card_number_last4=card_number_last4,
        card_number_hash=card_number_hash,
        issuer_org=issuer_org,
        issuer_org_norm=normalize_vn_text(issuer_org) or None,
        birth_or_expiry=birth_or_expiry,
        raw_ocr_text=sanitized_raw,
        ocr_confidence=round(avg_conf, 4),
        extracted_metadata=metadata,
    )
    info.auto_description = build_auto_description(info)
    return info


def extract_card_info_from_post_text(
    title: str | None,
    description: str | None = None,
) -> ParsedCardInfo | None:
    """
    Trích xuất thông tin thẻ từ tiêu đề & mô tả của bài đăng (phục vụ đối sánh
    bất đối xứng khi người báo mất không có ảnh chụp thẻ mà chỉ ghi tên/MSSV/4 số cuối).
    """
    if not is_card_candidate(title=title, description=description):
        return None

    raw_text = f"{title or ''}\n{description or ''}".strip()
    norm_text = normalize_vn_text(raw_text)
    card_type = _detect_card_type([norm_text], norm_text, norm_text)

    # 1. Trích xuất đơn vị phát hành (Ngân hàng hoặc Trường ĐH)
    issuer_org: str | None = None
    if card_type == "bank_card":
        issuer_org = _detect_bank_name(norm_text)
    elif card_type == "student_card":
        m_uni = re.search(
            r"((?:trường\s+)?(?:đại học|đh|học viện|cao đẳng)\s+[^\n,.;]+?)(?=\s+(?:tên|mang tên|chủ thẻ|mssv|mã sv|ở|tại|rơi|mất)\b|[\n,.;]|$)",
            raw_text,
            flags=re.IGNORECASE,
        )
        if m_uni:
            raw_uni = re.sub(r"\s+", " ", m_uni.group(1)).strip()
            issuer_org = _canonicalize_university_name(raw_uni)

    # 2. Trích xuất họ tên chủ thẻ sau các từ khóa "tên", "mang tên", "chủ thẻ", "họ tên"
    holder_name: str | None = None
    m_name = re.search(
        r"(?:mang tên|chủ thẻ|họ và tên|họ tên|tên)\s*[:\-]?\s*([^\n,.;]+?)(?=\s+(?:mssv|mã sv|số|đuôi|4 số cuối|ở|tại|rơi|mất|khu|nhà|phòng|cổng|ngày|khóa)\b|[\n,.;]|$)",
        raw_text,
        flags=re.IGNORECASE,
    )
    if m_name:
        cand_name = re.sub(r"\s+", " ", m_name.group(1)).strip()
        if 2 <= len(cand_name.split()) <= 6 and not any(ch.isdigit() for ch in cand_name):
            holder_name = cand_name

    # 3. Trích xuất mã số thẻ / MSSV hoặc 4 số cuối
    raw_number: str | None = None
    last4: str | None = None

    if card_type == "student_card":
        m_mssv = re.search(
            r"(?:mssv|mã sv|mã số sinh viên)\s*[:\-]?\s*([A-Za-z0-9]{5,14})",
            raw_text,
            flags=re.IGNORECASE,
        )
        if m_mssv:
            raw_number = _repair_alnum_student_code(m_mssv.group(1))
    elif card_type == "cccd":
        m_cccd = re.search(r"(?<!\d)(0\d{11})(?!\d)", raw_text)
        if m_cccd:
            raw_number = m_cccd.group(1)
    elif card_type == "bank_card":
        m_pan = re.search(r"(?<!\d)((?:\d{4}[\s\-]?){3}\d{4})(?!\d)", raw_text)
        if m_pan:
            raw_number = _clean_digits(m_pan.group(1))

    if raw_number:
        clean_alnum = _clean_alnum(raw_number)
        last4 = clean_alnum[-4:] if len(clean_alnum) >= 4 else clean_alnum
    else:
        m_last4 = re.search(
            r"(?:4 số cuối|bốn số cuối|đuôi|số cuối)\s*[:\-]?\s*([A-Za-z0-9]{4})\b",
            raw_text,
            flags=re.IGNORECASE,
        )
        if m_last4:
            last4 = m_last4.group(1).upper()

    card_number_masked = mask_card_number(raw_number, card_type) if raw_number else None
    card_number_hash = hash_card_number(raw_number, card_type) if raw_number else None
    birth_or_expiry, _, _ = _extract_birth_and_expiry([raw_text], card_type)
    if card_type == "bank_card":
        birth_or_expiry = None

    info = ParsedCardInfo(
        card_type=card_type,
        holder_name=holder_name,
        holder_name_norm=normalize_vn_text(holder_name) or None,
        card_number_masked=card_number_masked,
        card_number_last4=last4,
        card_number_hash=card_number_hash,
        issuer_org=issuer_org,
        issuer_org_norm=normalize_vn_text(issuer_org) or None,
        birth_or_expiry=birth_or_expiry,
        raw_ocr_text=sanitize_raw_ocr_text(raw_text, card_type),
        ocr_confidence=1.0,
        extracted_metadata={"source": "post_text"},
    )
    info.auto_description = build_auto_description(info)
    return info
