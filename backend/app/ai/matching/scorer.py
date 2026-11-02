import math
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from app.ai.detection.prompt_builder import ITEM_RULES, extract_object_from_title

# Trọng số chuẩn cho 4 chỉ số (tổng = 1.00)
WEIGHT_IMAGE = 0.60
WEIGHT_CATEGORY = 0.25
WEIGHT_LOCATION = 0.08
WEIGHT_TIME = 0.07

# Ngưỡng và hệ số thưởng đồng thuận đa góc chụp (Multi-Image Bonus)
MULTI_VIEW_THRESHOLD = 0.70
MULTI_VIEW_BONUS_WEIGHT = 0.15

# Các nhãn DINO-X chung chung (chưa xác định rõ loại đồ vật cụ thể -> group = None)
GENERIC_DINO_LABELS = {
    "item",
    "object",
    "lost item",
    "electronic accessory",
    "stationery",
    "accessory",
    "unknown",
}

# Từ dừng địa điểm tiếng Việt để chuẩn hóa token khi tính location_score
LOCATION_STOPWORDS = {
    "ở",
    "tại",
    "khu",
    "vực",
    "tòa",
    "nhà",
    "phòng",
    "tầng",
    "lầu",
    "dãy",
    "cổng",
    "gần",
    "trước",
    "sau",
    "cạnh",
    "bên",
    "trong",
    "ngoài",
    "sân",
    "đường",
}


def _normalize_label(label: str | None) -> str:
    if not label:
        return ""
    return re.sub(r"\s+", " ", label.strip().lower())


def _build_dino_label_to_group_map() -> dict[str, str]:
    """
    Xây dựng bảng ánh xạ từ các nhãn tiếng Anh của DINO-X và từ khóa trong ITEM_RULES
    về tên nhóm đồ vật chuẩn (canonical_group).
    """
    mapping: dict[str, str] = {}
    for keywords, prompt_str, canonical_group in ITEM_RULES:
        for part in prompt_str.split("."):
            norm_part = _normalize_label(part)
            if norm_part and norm_part not in GENERIC_DINO_LABELS:
                mapping[norm_part] = canonical_group
        for kw in keywords:
            norm_kw = _normalize_label(kw)
            if norm_kw and norm_kw not in GENERIC_DINO_LABELS:
                mapping.setdefault(norm_kw, canonical_group)

    # Bổ sung một số biến thể số ít/số nhiều mà DINO-X có thể trả về
    extra_aliases = {
        "earpod": "tai nghe",
        "earpods": "tai nghe",
        "airpod": "tai nghe",
        "airpods": "tai nghe",
        "headset": "tai nghe",
        "cable": "sạc/cáp",
        "powerbank": "sạc/cáp",
        "ssd": "usb/ổ cứng",
        "hdd": "usb/ổ cứng",
        "citizen identity card": "thẻ/giấy tờ",
        "key": "chìa khóa",
        "phone": "điện thoại",
        "cellphone": "điện thoại",
    }
    for alias, group in extra_aliases.items():
        mapping.setdefault(alias, group)

    return mapping


DINO_LABEL_TO_GROUP = _build_dino_label_to_group_map()


def resolve_canonical_group(
    dino_label: str | None,
    post_title: str | None = None,
) -> str | None:
    """
    Quy nhãn DINO-X (label) và tiêu đề bài đăng về Nhóm đồ vật chuẩn (canonical_group)
    trong 24 nhóm ITEM_RULES.
    Ưu tiên từ khóa đồ vật cụ thể trong tiêu đề bài đăng (tránh trường hợp DINO-X gán nhầm nhãn
    do thương hiệu trùng tên như 'ổ SSD Samsung'), sau đó đối chiếu nhãn DINO-X.
    """
    if post_title:
        norm_title = _normalize_label(post_title)
        if re.search(r"(?<!\w)(ssd|hdd|ổ cứng|usb|thẻ nhớ)(?!\w)", norm_title):
            return "usb/ổ cứng"
        _, title_group = extract_object_from_title(post_title)
        if title_group:
            return title_group

    norm_label = _normalize_label(dino_label)
    if norm_label and norm_label not in GENERIC_DINO_LABELS:
        if norm_label in DINO_LABEL_TO_GROUP:
            return DINO_LABEL_TO_GROUP[norm_label]

        # Kiểm tra khớp từ con trong DINO_LABEL_TO_GROUP
        for key, group in DINO_LABEL_TO_GROUP.items():
            if len(key) >= 3 and (key == norm_label or f" {key} " in f" {norm_label} "):
                return group

        return norm_label

    return None


def compute_image_score(
    *,
    cosine_distance: float | None = None,
    vec_a: list[float] | None = None,
    vec_b: list[float] | None = None,
) -> float:
    """
    Tính điểm tương đồng hình ảnh của 1 cặp ảnh đơn lẻ S_ij trong đoạn [0.0, 1.0]
    từ cosine_distance của pgvector hoặc từ 2 vector đã chuẩn hóa L2.
    """
    if cosine_distance is not None:
        raw_sim = 1.0 - float(cosine_distance)
    elif vec_a is not None and vec_b is not None:
        norm_a = math.sqrt(sum(float(x) * float(x) for x in vec_a))
        norm_b = math.sqrt(sum(float(y) * float(y) for y in vec_b))
        if norm_a < 1e-12 or norm_b < 1e-12:
            return 0.0
        dot = sum(float(x) * float(y) for x, y in zip(vec_a, vec_b, strict=False))
        raw_sim = dot / (norm_a * norm_b)
    else:
        return 0.0

    return max(0.0, min(1.0, raw_sim))


def aggregate_multi_image_scores(
    pair_entries: list[dict[str, Any]],
    *,
    bonus_threshold: float = MULTI_VIEW_THRESHOLD,
    base_bonus_weight: float = MULTI_VIEW_BONUS_WEIGHT,
) -> dict[str, Any]:
    """
    Thuật toán gộp ma trận N x M ảnh giữa 2 bài đăng (Chọn Max & Gạch Hàng/Cột):
    - pair_entries: danh sách các dict chứa:
        {
            "row_id": ID vật thể bài A (hoặc chỉ số hàng),
            "col_id": ID vật thể bài B (hoặc chỉ số cột),
            "similarity": Điểm S_ij của cặp ảnh (float trong [0, 1]),
            ... (các trường metadata tùy chọn)
        }
    - Thực hiện tối đa K = min(N, M) vòng:
      + Vòng 1: Chọn ô có similarity cao nhất toàn bảng làm s_1 (cặp đại diện).
        Gạch bỏ hàng row_id và cột col_id của ô đó.
      + Vòng k (k >= 2): Trên các hàng và cột chưa bị gạch, chọn ô lớn nhất làm s_k,
        rồi gạch bỏ hàng và cột của ô đó.
    - Công thức tổng quát:
      image_score(A, B) = min(1.0, s_1 + sum_{k=2..K} (0.15 / 2^(k-2)) * max(0, s_k - 0.70))
    """
    if not pair_entries:
        return {
            "image_score": 0.0,
            "best_pair_score": 0.0,
            "independent_scores": [],
            "matched_views_count": 0,
            "best_entry": None,
        }

    sorted_entries = sorted(
        pair_entries,
        key=lambda item: float(item.get("similarity", 0.0)),
        reverse=True,
    )

    used_rows: set[Any] = set()
    used_cols: set[Any] = set()
    independent_entries: list[dict[str, Any]] = []

    for entry in sorted_entries:
        r_id = entry.get("row_id")
        c_id = entry.get("col_id")
        if r_id in used_rows or c_id in used_cols:
            continue
        used_rows.add(r_id)
        used_cols.add(c_id)
        independent_entries.append(entry)

    independent_scores = [
        max(0.0, min(1.0, float(e.get("similarity", 0.0)))) for e in independent_entries
    ]
    s1 = independent_scores[0]

    bonus = 0.0
    for idx, sk in enumerate(independent_scores[1:], start=2):
        if sk > bonus_threshold:
            weight_k = base_bonus_weight / (2.0 ** (idx - 2))
            bonus += weight_k * (sk - bonus_threshold)

    final_image_score = min(1.0, max(0.0, s1 + bonus))
    matched_views_count = sum(1 for s in independent_scores if s >= bonus_threshold)
    if matched_views_count == 0 and independent_scores:
        matched_views_count = 1

    return {
        "image_score": float(final_image_score),
        "best_pair_score": float(s1),
        "independent_scores": independent_scores,
        "matched_views_count": matched_views_count,
        "best_entry": independent_entries[0],
    }


def compute_category_score(
    lost_category_id: uuid.UUID | None,
    found_category_id: uuid.UUID | None,
    lost_label: str | None,
    found_label: str | None,
    *,
    lost_title: str | None = None,
    found_title: str | None = None,
) -> float:
    """
    Tính điểm tương đồng danh mục & nhóm đồ vật chuẩn hóa (ITEM_RULES) theo 4 trường hợp:
    - TH 1 (1.0): Cùng nhóm đồ vật cụ thể (group_A == group_B != None) và cùng category_id
    - TH 2 (0.8): Cùng nhóm đồ vật cụ thể (group_A == group_B != None) nhưng khác category_id
    - TH 3 (0.5): Chưa rõ nhóm con ở 1 hoặc cả 2 bên (group is None) và cùng category_id
    - TH 4 (0.0): Khác nhóm đồ vật cụ thể (group_A != group_B khi cả 2 != None) hoặc khác cả hai
    """
    same_category = (
        lost_category_id is not None
        and found_category_id is not None
        and lost_category_id == found_category_id
    )
    group_lost = resolve_canonical_group(lost_label, lost_title)
    group_found = resolve_canonical_group(found_label, found_title)

    # Khi cả 2 bài đều xác định rõ nhóm đồ vật cụ thể
    if group_lost is not None and group_found is not None:
        if group_lost == group_found:
            return 1.0 if same_category else 0.8
        # Đã rõ nhóm đồ vật nhưng khác loại nhau (VD: "tai nghe" != "usb/ổ cứng") -> 0.0
        return 0.0

    # Khi 1 trong 2 (hoặc cả 2) chỉ có nhãn chung chung (group is None)
    if same_category:
        return 0.5
    return 0.0


def _extract_location_tokens(location_name: str | None) -> set[str]:
    if not location_name or not location_name.strip():
        return set()
    tokens = re.findall(r"\w+", location_name.strip().lower())
    filtered = {t for t in tokens if t not in LOCATION_STOPWORDS}
    return filtered or set(tokens)


def compute_location_score(
    lost_location: str | None,
    found_location: str | None,
) -> float | None:
    """
    Tính độ tương đồng địa điểm theo hệ số Sorensen-Dice trên tập từ khóa địa điểm.
    Trả về None nếu 1 trong 2 bài đăng không nhập địa điểm.
    """
    lost_tokens = _extract_location_tokens(lost_location)
    found_tokens = _extract_location_tokens(found_location)
    if not lost_tokens or not found_tokens:
        return None

    overlap = len(lost_tokens & found_tokens)
    return (2.0 * overlap) / (len(lost_tokens) + len(found_tokens))


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_time_score(
    lost_event_time: datetime | None,
    found_event_time: datetime | None,
    decay_rate: float = 0.05,
) -> float | None:
    """
    Tính độ hợp lý về thời gian (Exponential Time Decay):
    - Trả về None nếu 1 trong 2 bài đăng không có event_time.
    - Nếu found_event_time >= lost_event_time - 1 ngày: exp(-0.05 * |delta_days|)
    - Nếu found_event_time xảy ra trước lost_event_time quá 1 ngày: 0.1
    """
    if lost_event_time is None or found_event_time is None:
        return None

    t_lost = _to_utc(lost_event_time)
    t_found = _to_utc(found_event_time)
    delta_days = (t_found - t_lost).total_seconds() / 86400.0

    if delta_days < -1.0:
        return 0.1
    return float(math.exp(-decay_rate * abs(delta_days)))


def compute_match_scores(
    *,
    cosine_distance: float | None = None,
    vec_a: list[float] | None = None,
    vec_b: list[float] | None = None,
    aggregated_image_score: float | None = None,
    best_pair_image_score: float | None = None,
    matched_views_count: int = 1,
    lost_category_id: uuid.UUID | None = None,
    found_category_id: uuid.UUID | None = None,
    lost_label: str | None = None,
    found_label: str | None = None,
    lost_title: str | None = None,
    found_title: str | None = None,
    lost_location: str | None = None,
    found_location: str | None = None,
    lost_event_time: datetime | None = None,
    found_event_time: datetime | None = None,
) -> dict[str, Any]:
    """
    Tính toàn bộ 4 chỉ số (image_score, category_score, location_score, time_score)
    và tổng hợp total_score theo Trọng số thích nghi (Adaptive Weighted Sum).
    """
    if aggregated_image_score is not None:
        image_score = max(0.0, min(1.0, float(aggregated_image_score)))
        s1_score = (
            float(best_pair_image_score)
            if best_pair_image_score is not None
            else float(image_score)
        )
    else:
        image_score = compute_image_score(cosine_distance=cosine_distance, vec_a=vec_a, vec_b=vec_b)
        s1_score = float(image_score)

    category_score = compute_category_score(
        lost_category_id,
        found_category_id,
        lost_label,
        found_label,
        lost_title=lost_title,
        found_title=found_title,
    )
    location_score = compute_location_score(lost_location, found_location)
    time_score = compute_time_score(lost_event_time, found_event_time)

    signals: list[tuple[float | None, float]] = [
        (image_score, WEIGHT_IMAGE),
        (category_score, WEIGHT_CATEGORY),
        (location_score, WEIGHT_LOCATION),
        (time_score, WEIGHT_TIME),
    ]

    active_signals = [(score, weight) for score, weight in signals if score is not None]
    weight_sum = sum(weight for _, weight in active_signals)
    total_score = (
        sum(score * weight for score, weight in active_signals) / weight_sum
        if weight_sum > 0
        else 0.0
    )

    return {
        "image_score": float(image_score),
        "best_pair_image_score": float(s1_score),
        "matched_views_count": int(matched_views_count),
        "category_score": float(category_score),
        "location_score": float(location_score) if location_score is not None else None,
        "time_score": float(time_score) if time_score is not None else None,
        "total_score": float(total_score),
        "active_weights_sum": round(float(weight_sum), 4),
        "canonical_lost_group": resolve_canonical_group(lost_label, lost_title),
        "canonical_found_group": resolve_canonical_group(found_label, found_title),
    }
