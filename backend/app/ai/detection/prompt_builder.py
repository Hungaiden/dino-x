import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

# Category mapping based on database categories.name (English identifier)
CATEGORY_PROMPT_MAP: dict[str, str] = {
    "phone": "mobile phone.smartphone.cell phone",
    "laptop": "laptop.notebook computer",
    "headphones": "headphones.earphones.earbuds.airpods",
    "smartwatch": "smartwatch.watch.wristwatch",
    "accessories": "computer mouse.charger.cable.usb flash drive.power bank.electronic accessory",
    "wallet": "wallet.purse",
    "keys": "keys.keychain.car key",
    "bags": "backpack.handbag.tote bag.shoulder bag.bag",
    "clothing": "jacket.coat.shirt.clothes.hoodie",
    "documents": "id card.citizen identity card.card.student card.driver license.passport.document",
    "stationery": "book.notebook.pen.pencil case.stationery",
    "other": "lost item.object",
}

# Vietnamese fallback keyword mapping
VIETNAMESE_KEYWORD_MAP: dict[str, str] = {
    "điện thoại": "mobile phone.smartphone.cell phone",
    "laptop": "laptop.notebook computer",
    "máy tính": "laptop.notebook computer",
    "tai nghe": "headphones.earphones.earbuds.airpods",
    "đồng hồ": "smartwatch.watch.wristwatch",
    "phụ kiện": "computer mouse.charger.cable.usb flash drive.power bank.electronic accessory",
    "ví": "wallet.purse",
    "bóp": "wallet.purse",
    "chìa khóa": "keys.keychain.car key",
    "balo": "backpack.handbag.tote bag.shoulder bag.bag",
    "túi": "backpack.handbag.tote bag.shoulder bag.bag",
    "quần áo": "jacket.coat.shirt.clothes.hoodie",
    "áo": "jacket.coat.shirt.clothes.hoodie",
    "giấy tờ": "id card.citizen identity card.card.student card.driver license.passport.document",
    "thẻ": "id card.citizen identity card.card.student card.driver license.passport.document",
    "căn cước": "id card.citizen identity card.card",
    "sách": "book.notebook.pen.pencil case.stationery",
    "vở": "book.notebook.pen.pencil case.stationery",
    "bút": "book.notebook.pen.pencil case.stationery",
}

DEFAULT_PROMPT = "item.object"


def build_detection_prompt(category: Any = None) -> str:
    """
    Build an English text prompt for DINO-X detection based on category.
    Accepts a Category model instance, dict, or string.
    Does NOT hardcode any UUIDs.
    """
    if not category:
        return DEFAULT_PROMPT

    # Extract name and name_vi safely
    name = getattr(category, "name", None)
    name_vi = getattr(category, "name_vi", None)

    if isinstance(category, str):
        name = category

    # Check exact match on category name
    if name:
        normalized_name = name.strip().lower()
        if normalized_name in CATEGORY_PROMPT_MAP:
            return CATEGORY_PROMPT_MAP[normalized_name]

    # Check match on Vietnamese name_vi
    if name_vi:
        normalized_vi = name_vi.strip().lower()
        for kw, prompt in VIETNAMESE_KEYWORD_MAP.items():
            if kw in normalized_vi:
                return prompt

    # Check if normalized_name contains any known keyword
    if name:
        normalized_name = name.strip().lower()
        for key, prompt in CATEGORY_PROMPT_MAP.items():
            if key in normalized_name:
                return prompt

    logger.warning("No specific prompt mapped for category: %s / %s. Using default.", name, name_vi)
    return DEFAULT_PROMPT
