import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

# Comprehensive mapping of Vietnamese keywords and phrases to specific DINO-X prompts.
# Ordered with more specific/longer phrases first to prevent sub-string conflicts.
ITEM_RULES: list[tuple[list[str], str, str]] = [
    # 1. Computer Mouse
    (
        [
            "chuột máy tính",
            "chuột không dây",
            "chuột bluetooth",
            "chuột logitech",
            "chuột razer",
            "con chuột",
            "chuột",
            "computer mouse",
            "wireless mouse",
            "mouse",
        ],
        "computer mouse",
        "chuột",
    ),
    # 2. Computer Keyboard
    (
        [
            "bàn phím cơ",
            "bàn phím máy tính",
            "bàn phím không dây",
            "bàn phím bluetooth",
            "bàn phím",
            "computer keyboard",
            "mechanical keyboard",
            "keyboard",
        ],
        "computer keyboard.keyboard",
        "bàn phím",
    ),
    # 3. Calculator (Casio fx, etc.)
    (
        [
            "máy tính cầm tay",
            "máy tính bỏ túi",
            "máy tính casio",
            "máy tính vinacal",
            "casio fx 580",
            "casio fx 570",
            "casio fx",
            "calculator",
            "scientific calculator",
        ],
        "calculator.scientific calculator",
        "máy tính casio",
    ),
    # 4. Headphones / Earbuds
    (
        [
            "tai nghe bluetooth",
            "tai nghe không dây",
            "tai nghe chụp tai",
            "hộp sạc tai nghe",
            "hộp tai nghe",
            "dock sạc tai nghe",
            "case tai nghe",
            "case airpod",
            "tai nghe có dây",
            "tai nghe",
            "airpod pro",
            "airpod",
            "airpods",
            "earphone",
            "earphones",
            "headphone",
            "headphones",
            "earbuds",
        ],
        "headphones.earphones.earbuds",
        "tai nghe",
    ),
    # 5. Charger / Cable / Power bank
    (
        [
            "sạc dự phòng",
            "pin dự phòng",
            "củ sạc nhanh",
            "củ sạc iphone",
            "củ sạc",
            "cục sạc",
            "dây sạc",
            "cáp sạc",
            "dây cáp",
            "cáp type c",
            "cáp lightning",
            "sạc laptop",
            "sạc",
            "cáp",
            "charger",
            "charging cable",
            "power bank",
            "adapter",
        ],
        "charger.charging cable.power bank",
        "sạc/cáp",
    ),
    # 6. USB / External Drive / Memory card
    (
        [
            "ổ cứng di động",
            "ổ cứng gắn ngoài",
            "ổ cứng",
            "thẻ nhớ micro sd",
            "thẻ nhớ",
            "usb",
            "flash drive",
            "hard drive",
            "memory card",
        ],
        "usb flash drive.hard drive",
        "usb/ổ cứng",
    ),
    # 7. Wallet / Purse
    (
        [
            "cái bóp",
            "chiếc bóp",
            "bóp tiền",
            "bóp da",
            "bóp nam",
            "bóp nữ",
            "bóp",
            "cái ví",
            "chiếc ví",
            "ví tiền",
            "ví da",
            "ví cầm tay",
            "ví nam",
            "ví nữ",
            "ví",
            "wallet",
            "purse",
        ],
        "wallet.purse",
        "ví/bóp",
    ),
    # 8. ID Card / Citizen Card / Student Card / License / Vehicle registration
    (
        [
            "căn cước công dân gắn chip",
            "căn cước công dân",
            "thẻ căn cước",
            "chứng minh nhân dân",
            "thẻ sinh viên",
            "thẻ học sinh",
            "giấy phép lái xe máy",
            "giấy phép lái xe ô tô",
            "giấy phép lái xe",
            "bằng lái xe máy",
            "bằng lái xe ô tô",
            "bằng lái xe",
            "giấy tờ xe",
            "giấy đăng ký xe",
            "cà vẹt xe máy",
            "cà vẹt xe",
            "cavet xe máy",
            "cavet xe",
            "cà vẹt",
            "cavet",
            "thẻ ngân hàng",
            "thẻ gửi xe",
            "thẻ giữ xe",
            "thẻ xe",
            "vé xe",
            "căn cước",
            "cccd",
            "cmnd",
            "thẻ sv",
            "bằng lái",
            "gplx",
            "thẻ atm",
            "hộ chiếu",
            "passport",
            "bảo hiểm y tế",
            "bhyt",
            "thẻ từ",
            "thẻ",
            "giấy tờ tùy thân",
            "giấy tờ",
            "id card",
            "driver license",
        ],
        "id card.student card.card.driver license.document",
        "thẻ/giấy tờ",
    ),
    # 9. Keys / Keychain
    (
        [
            "chùm chìa khóa",
            "chùm chìa khoá",
            "chìa khóa xe máy",
            "chìa khoá xe máy",
            "chìa khóa xe",
            "chìa khoá xe",
            "chìa khóa thông minh",
            "chìa khóa smartkey",
            "smartkey honda",
            "smartkey yamaha",
            "smartkey",
            "chìa khóa cửa",
            "chìa khóa nhà",
            "chìa khóa",
            "chìa khoá",
            "chìa xe máy",
            "chìa xe",
            "chìa nhà",
            "móc chìa khóa",
            "móc chìa khoá",
            "móc khóa",
            "móc khoá",
            "remote cửa cuốn",
            "remote xe",
            "chìa",
            "keys",
            "keychain",
            "car key",
        ],
        "keys.keychain.car key",
        "chìa khóa",
    ),
    # 10. Mobile Phone
    (
        [
            "điện thoại di động",
            "điện thoại thông minh",
            "điện thoại",
            "đt",
            "smartphone",
            "iphone",
            "samsung galaxy",
            "samsung",
            "oppo",
            "xiaomi",
            "redmi",
            "vivo",
            "realme",
            "mobile phone",
            "cell phone",
        ],
        "mobile phone.smartphone",
        "điện thoại",
    ),
    # 11. Laptop
    (
        [
            "máy tính xách tay",
            "laptop dell",
            "laptop asus",
            "laptop hp",
            "laptop lenovo",
            "laptop acer",
            "laptop",
            "macbook pro",
            "macbook air",
            "macbook",
            "thinkpad",
            "notebook computer",
        ],
        "laptop.notebook computer",
        "laptop",
    ),
    # 12. Tablet / iPad
    (
        [
            "máy tính bảng",
            "ipad pro",
            "ipad air",
            "ipad",
            "tablet samsung",
            "tablet",
        ],
        "tablet computer.ipad",
        "máy tính bảng",
    ),
    # 13. Watch / Smartwatch
    (
        [
            "đồng hồ đeo tay",
            "đồng hồ thông minh",
            "đồng hồ cơ",
            "đồng hồ nam",
            "đồng hồ nữ",
            "đồng hồ casio",
            "đồng hồ",
            "smartwatch",
            "apple watch",
            "galaxy watch",
            "watch",
            "wristwatch",
        ],
        "watch.smartwatch.wristwatch",
        "đồng hồ",
    ),
    # 14. Jewelry (Ring, Necklace, Bracelet, Earrings)
    (
        [
            "dây chuyền vàng",
            "dây chuyền bạc",
            "dây chuyền",
            "vòng cổ",
            "nhẫn kim cương",
            "nhẫn vàng",
            "nhẫn bạc",
            "nhẫn cưới",
            "chiếc nhẫn",
            "nhẫn",
            "vòng tay phong thủy",
            "vòng tay",
            "vòng ximen",
            "lắc tay vàng",
            "lắc tay bạc",
            "lắc tay",
            "lắc chân",
            "bông tai",
            "hoa tai",
            "khuyên tai",
            "ring",
            "necklace",
            "bracelet",
            "earrings",
            "jewelry",
        ],
        "ring.necklace.bracelet.earrings",
        "trang sức",
    ),
    # 15. Bag / Backpack
    (
        [
            "ba lô chống gù",
            "ba lô laptop",
            "ba lô",
            "balo laptop",
            "balo",
            "túi xách nữ",
            "túi xách",
            "túi đeo chéo",
            "túi bao tử",
            "túi tote",
            "cặp sách",
            "cặp táp",
            "cặp",
            "túi",
            "backpack",
            "handbag",
            "tote bag",
            "shoulder bag",
            "bag",
        ],
        "backpack.handbag.tote bag.bag",
        "balo/túi xách",
    ),
    # 16. Eyeglasses / Sunglasses
    (
        [
            "mắt kính cận",
            "mắt kính râm",
            "mắt kính",
            "kính cận",
            "kính râm",
            "kính mát",
            "gọng kính cận",
            "gọng kính",
            "kính",
            "glasses",
            "sunglasses",
            "eyeglasses",
        ],
        "glasses.sunglasses.eyeglasses",
        "mắt kính",
    ),
    # 17. Water bottle / Thermos
    (
        [
            "bình giữ nhiệt lock&lock",
            "bình giữ nhiệt",
            "ly giữ nhiệt lock&lock",
            "ly giữ nhiệt stanley",
            "ly giữ nhiệt",
            "bình nước lock&lock",
            "bình nước",
            "chai nước",
            "water bottle",
            "thermos",
            "tumbler",
        ],
        "water bottle.thermos",
        "bình nước",
    ),
    # 18. Books / Notebooks
    (
        [
            "sách giáo trình",
            "giáo trình",
            "sách bài tập",
            "sách",
            "vở ghi chép",
            "vở bài tập",
            "vở",
            "sổ tay",
            "sổ ghi chép",
            "sổ",
            "tập vở",
            "tập",
            "notebook",
            "book",
        ],
        "book.notebook",
        "sách/vở",
    ),
    # 19. Pens / Pencil case
    (
        [
            "bút bi thiên long",
            "bút bi",
            "bút mực",
            "bút máy",
            "bút chì",
            "hộp bút",
            "bóp viết",
            "hộp đựng bút",
            "bút",
            "viết",
            "pen",
            "pencil case",
        ],
        "pen.pencil case",
        "bút/hộp bút",
    ),
    # 20. Helmet / Cap / Hat
    (
        [
            "mũ bảo hiểm royal",
            "mũ bảo hiểm 3/4",
            "mũ bảo hiểm nửa đầu",
            "mũ bảo hiểm",
            "nón bảo hiểm royal",
            "nón bảo hiểm 3/4",
            "nón bảo hiểm nửa đầu",
            "nón bảo hiểm",
            "mũ lưỡi trai",
            "nón lưỡi trai",
            "mũ kết",
            "nón kết",
            "mũ len",
            "nón len",
            "mũ",
            "nón",
            "helmet",
            "cap",
            "hat",
        ],
        "helmet.hat.cap",
        "mũ/nón bảo hiểm",
    ),
    # 21. Shoes / Sandals
    (
        [
            "giày thể thao",
            "giày sneaker",
            "giày cao gót",
            "giày da",
            "giày tây",
            "giày",
            "dép quai hậu",
            "dép lào",
            "dép sandal",
            "dép",
            "sandals",
            "shoes",
            "sneakers",
        ],
        "shoes.sneakers.sandals",
        "giày/dép",
    ),
    # 22. Clothing / Jackets
    (
        [
            "áo khoác dù",
            "áo khoác gió",
            "áo khoác jean",
            "áo khoác nỉ",
            "áo khoác len",
            "áo khoác",
            "áo gió",
            "áo hoodie",
            "áo chống nắng",
            "áo bomber",
            "áo thun",
            "áo sơ mi",
            "áo len",
            "áo phông",
            "áo",
            "quần jean",
            "quần tây",
            "quần kaki",
            "quần đùi",
            "quần short",
            "quần",
            "jacket",
            "coat",
            "shirt",
            "hoodie",
            "clothes",
        ],
        "jacket.coat.shirt.clothes.hoodie",
        "quần áo/áo khoác",
    ),
    # 23. Umbrella
    (
        [
            "cây dù gấp gọn",
            "cây dù",
            "cây ô",
            "dù che mưa",
            "dù che nắng",
            "dù",
            "ô",
            "umbrella",
        ],
        "umbrella",
        "ô/dù",
    ),
    # 24. Stuffed Animal / Plushie
    (
        [
            "gấu bông",
            "thú bông",
            "thỏ bông",
            "mèo bông",
            "chó bông",
            "búp bê",
            "plush toy",
            "stuffed toy",
            "teddy bear",
        ],
        "stuffed toy.plush toy.teddy bear",
        "gấu bông",
    ),
]

# Category fallback mapping based on database categories.name
CATEGORY_PROMPT_MAP: dict[str, str] = {
    "phone": "mobile phone.smartphone.cell phone",
    "laptop": "laptop.notebook computer",
    "headphones": "headphones.earphones.earbuds.airpods",
    "smartwatch": "smartwatch.watch.wristwatch",
    "accessories": "computer mouse.computer keyboard.charger.cable.usb flash drive.power bank.electronic accessory",
    "wallet": "wallet.purse",
    "keys": "keys.keychain.car key",
    "bags": "backpack.handbag.tote bag.shoulder bag.bag",
    "clothing": "jacket.coat.shirt.clothes.hoodie.helmet.shoes",
    "documents": "id card.citizen identity card.card.student card.driver license.passport.document",
    "stationery": "book.notebook.pen.pencil case.calculator.stationery",
    "other": "lost item.object",
}

DEFAULT_PROMPT = "item.object"


def extract_object_from_title(title: str | None) -> tuple[str | None, str | None]:
    """
    Scans the post title or text to extract a specific lost/found object name.
    Returns (dino_prompt, object_label) if a specific object is found.
    Returns (None, None) if the text is generic and cannot be mapped.
    """
    if not title:
        return None, None

    normalized_text = title.lower().strip()

    for keywords, prompt, label in ITEM_RULES:
        for kw in keywords:
            # Match whole words to avoid sub-string false positives
            pattern = r"(?<!\w)" + re.escape(kw) + r"(?!\w)"
            if re.search(pattern, normalized_text):
                logger.info(
                    "Extracted specific object from text '%s' -> Keyword: '%s' -> Prompt: '%s'",
                    title,
                    kw,
                    prompt,
                )
                return prompt, label

    return None, None


def build_detection_prompt(
    category: Any = None,
    title: str | None = None,
    description: str | None = None,
) -> tuple[str, bool]:
    """
    Builds the DINO-X detection prompt using a 2-tier intelligent strategy:
    1. Tier 1: Check `title` for a specific object keyword.
       If not found, also inspect `description` as a fallback.
       If matched -> returns (specific_prompt, True). System keeps ONLY the single best detected object.
    2. Tier 2: Generic fallback to category-based broad prompt.
       -> returns (category_prompt, False). System retains all detected category objects.
    """
    # Tier 1a: Try title-guided specific object extraction
    if title:
        specific_prompt, _ = extract_object_from_title(title)
        if specific_prompt:
            return specific_prompt, True

    # Tier 1b: Try description-guided specific object extraction if title was generic
    if description:
        specific_prompt, _ = extract_object_from_title(description)
        if specific_prompt:
            return specific_prompt, True

    # Tier 2: Fallback to category-based broad prompt
    if not category:
        return DEFAULT_PROMPT, False

    name = getattr(category, "name", None)
    name_vi = getattr(category, "name_vi", None)

    if isinstance(category, str):
        name = category

    if name:
        normalized_name = name.strip().lower()
        if normalized_name in CATEGORY_PROMPT_MAP:
            return CATEGORY_PROMPT_MAP[normalized_name], False

    if name_vi:
        normalized_vi = name_vi.strip().lower()
        for kw, prompt in CATEGORY_PROMPT_MAP.items():
            if kw in normalized_vi:
                return prompt, False

    logger.warning("No specific prompt mapped for category: %s / %s. Using default.", name, name_vi)
    return DEFAULT_PROMPT, False
