import math
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from app.ai.detection.prompt_builder import ITEM_RULES, extract_object_from_title

# Trọng số chuẩn cho 4 chỉ số (tổng = 1.00)
WEIGHT_IMAGE = 0.55
WEIGHT_CATEGORY = 0.25
WEIGHT_LOCATION = 0.12
WEIGHT_TIME = 0.08

# Hệ số phạt cổng ngữ nghĩa (Semantic Gate) khi 2 bài đã xác định rõ nhóm vật thể chuẩn nhưng khác loại
SEMANTIC_MISMATCH_PENALTY = 0.35

# Hệ số phạt Cổng Định Danh (Identity Conflict Gate) khi OCR đọc rõ 2 thẻ cùng loại nhưng khác chủ thẻ
IDENTITY_CONFLICT_PENALTY = 0.40

# Bộ mốc min_score 2 tầng chuẩn:
# - Tầng Lưu DB (0.45): cắt sạch vùng Semantic Gate (< 0.32) và OCR xung đột (< 0.40)
# - Tầng Hiển thị UI (0.55): chỉ hiển thị gợi ý thực sự có khả năng khớp (trừ ca đã claim/confirmed)
DEFAULT_DB_MIN_SCORE = 0.45
DEFAULT_UI_MIN_SCORE = 0.55

# Ngưỡng và hệ số thưởng đồng thuận đa góc chụp (Multi-Image Bonus)
MULTI_VIEW_THRESHOLD = 0.70
MULTI_VIEW_BONUS_WEIGHT = 0.15
TOPK_AVERAGE_K = 3

# Danh sách 5 thuật toán Nhóm A (Ghép đa ảnh từ vector L2 CLIP)
MULTI_IMAGE_ALGORITHMS: list[tuple[str, str]] = [
    ("max_cosine", "1. Max Cosine (Cặp ảnh lớn nhất 1-1)"),
    ("mean_embedding", "2. Mean Embedding (Vector trung bình L2)"),
    ("topk_average", "3. Top-K Average (Trung bình Top-3 cặp cao nhất)"),
    ("greedy_bipartite", "4. Greedy Bipartite (Gạch Hàng/Cột - Trung bình cặp độc lập)"),
    ("greedy_bipartite_bonus", "5. Greedy Bipartite + Consensus Bonus (Đề xuất)"),
]
VALID_MULTI_IMAGE_ALGORITHMS = {k for k, _ in MULTI_IMAGE_ALGORITHMS}

# Danh sách 8 tổ hợp tín hiệu ghép cặp Nhóm B (từ Image Only đến Full Model)
SIGNAL_COMBINATIONS: list[tuple[str, str]] = [
    ("img_only", "1. Image Only (Thuần hình ảnh)"),
    ("img_cat", "2. Image + Category (Ảnh + Danh mục)"),
    ("img_loc", "3. Image + Location (Ảnh + Địa điểm)"),
    ("img_time", "4. Image + Time (Ảnh + Thời gian)"),
    ("img_cat_loc", "5. Image + Category + Location (Ảnh + Danh mục + Địa điểm)"),
    ("img_cat_time", "6. Image + Category + Time (Ảnh + Danh mục + Thời gian)"),
    ("img_loc_time", "7. Image + Location + Time (Ảnh + Địa điểm + Thời gian)"),
    ("full_model", "8. Full Model (Image + Category + Location + Time)"),
]
VALID_SIGNAL_COMBINATIONS = {k for k, _ in SIGNAL_COMBINATIONS}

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
    "vỉa",
    "hè",
    "trạm",
    "xe",
    "buýt",
    "chờ",
    "đoạn",
    "tp",
    "hcm",
    "thành",
    "phố",
    "quận",
    "lối",
    "đi",
    "bộ",
    "sảnh",
    "khuôn",
    "viên",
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
    phục vụ Semantic Gate.
    Ưu tiên từ khóa đồ vật cụ thể trong tiêu đề bài đăng (tách chi tiết hộp bút, ổ cứng vs USB,
    CCCD vs thẻ sinh viên vs hộ chiếu, sạc dự phòng vs sạc laptop), sau đó đối chiếu ITEM_RULES
    và nhãn DINO-X.
    """
    if post_title:
        norm_title = _normalize_label(post_title)
        # 1. Hộp bút / bóp đựng bút (tránh bắt nhầm chữ 'bóp' vào nhóm 'ví/bóp')
        if re.search(r"(?<!\w)(bóp đựng bút|bóp viết|hộp bút|hộp đựng bút)(?!\w)", norm_title):
            return "bút/hộp bút"
        # 2. Tách riêng Ổ cứng (SSD/HDD) và USB nhỏ
        if re.search(r"(?<!\w)(ssd|hdd|ổ cứng)(?!\w)", norm_title):
            return "ổ cứng"
        if re.search(r"(?<!\w)(usb|flash drive|thẻ nhớ)(?!\w)", norm_title):
            return "usb"
        # 3. Tách riêng các loại giấy tờ tùy thân phổ biến: CCCD/CMND vs Thẻ sinh viên vs Hộ chiếu
        if re.search(r"(?<!\w)(căn cước|cccd|cmnd|chứng minh nhân dân)(?!\w)", norm_title):
            return "cccd/cmnd"
        if re.search(r"(?<!\w)(thẻ sinh viên|thẻ học sinh|thẻ sv)(?!\w)", norm_title):
            return "thẻ sinh viên"
        if re.search(r"(?<!\w)(hộ chiếu|passport)(?!\w)", norm_title):
            return "hộ chiếu"
        # 4. Tách riêng Sạc dự phòng và Sạc laptop khỏi Sạc/cáp điện thoại
        if re.search(r"(?<!\w)(sạc dự phòng|pin dự phòng)(?!\w)", norm_title):
            return "sạc dự phòng"
        if re.search(r"(?<!\w)(sạc laptop|bộ sạc laptop|cục sạc laptop)(?!\w)", norm_title):
            return "sạc laptop"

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


def compute_mean_embedding_score(
    vecs_a: list[list[float]] | None,
    vecs_b: list[list[float]] | None,
) -> float:
    """
    Thuật toán A2 (Mean Embedding):
    Tính vector trung bình (Centroid) của các vector L2 thuộc Bài A và Bài B,
    chuẩn hóa lại L2 cho từng vector trung bình rồi tính Cosine Similarity.
    """
    if not vecs_a or not vecs_b:
        return 0.0

    dim = len(vecs_a[0])
    if dim == 0 or any(len(v) != dim for v in vecs_a) or any(len(v) != dim for v in vecs_b):
        return 0.0

    mean_a = [0.0] * dim
    for v in vecs_a:
        for i, val in enumerate(v):
            mean_a[i] += float(val)

    mean_b = [0.0] * dim
    for v in vecs_b:
        for i, val in enumerate(v):
            mean_b[i] += float(val)

    return compute_image_score(vec_a=mean_a, vec_b=mean_b)


def compute_multi_image_algorithms(
    pair_entries: list[dict[str, Any]],
    *,
    vecs_a: list[list[float]] | None = None,
    vecs_b: list[list[float]] | None = None,
    top_k: int = TOPK_AVERAGE_K,
    bonus_threshold: float = MULTI_VIEW_THRESHOLD,
    base_bonus_weight: float = MULTI_VIEW_BONUS_WEIGHT,
    algorithm: str = "greedy_bipartite_bonus",
) -> dict[str, Any]:
    """
    Tính điểm ghép đa ảnh theo cả 5 thuật toán Nhóm A ngay sau bước CLIP Embedding + L2:
    1. max_cosine: Max Cosine 1-1 trên toàn ma trận N x M (s_1)
    2. mean_embedding: Cosine giữa 2 vector trung bình đã chuẩn hóa L2 của 2 bài đăng
    3. topk_average: Trung bình cộng của min(top_k, N*M) cặp điểm lớn nhất trong ma trận N x M
    4. greedy_bipartite: Gạch Hàng/Cột lấy K = min(N, M) cặp độc lập rồi tính trung bình cộng
    5. greedy_bipartite_bonus: Gạch Hàng/Cột lấy s_1 cộng thưởng đồng thuận đa góc chụp (s_k > 0.70)
    """
    empty_scores = {k: 0.0 for k, _ in MULTI_IMAGE_ALGORITHMS}
    if not pair_entries:
        return {
            "image_score": 0.0,
            "best_pair_score": 0.0,
            "independent_scores": [],
            "matched_views_count": 0,
            "best_entry": None,
            "selected_algorithm": algorithm,
            "algo_scores": empty_scores,
        }

    sorted_entries = sorted(
        pair_entries,
        key=lambda item: float(item.get("similarity", 0.0)),
        reverse=True,
    )
    all_sims = [max(0.0, min(1.0, float(e.get("similarity", 0.0)))) for e in sorted_entries]

    # Rút trích các cặp độc lập bằng Greedy Bipartite (Chọn Max & Gạch Hàng/Cột)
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

    # 1. Max Cosine
    score_max_cosine = float(s1)

    # 2. Mean Embedding (Nếu truyền vecs_a, vecs_b thì tính chuẩn L2 Centroid; nếu không có thì trích từ pair_entries)
    resolved_vecs_a = vecs_a
    resolved_vecs_b = vecs_b
    if resolved_vecs_a is None or resolved_vecs_b is None:
        row_vec_map: dict[Any, list[float]] = {}
        col_vec_map: dict[Any, list[float]] = {}
        for entry in pair_entries:
            if entry.get("row_vec") is not None and entry.get("row_id") not in row_vec_map:
                row_vec_map[entry["row_id"]] = entry["row_vec"]
            if entry.get("col_vec") is not None and entry.get("col_id") not in col_vec_map:
                col_vec_map[entry["col_id"]] = entry["col_vec"]
        if row_vec_map and col_vec_map:
            resolved_vecs_a = list(row_vec_map.values())
            resolved_vecs_b = list(col_vec_map.values())

    if resolved_vecs_a and resolved_vecs_b:
        score_mean_embedding = float(compute_mean_embedding_score(resolved_vecs_a, resolved_vecs_b))
    else:
        score_mean_embedding = float(sum(all_sims) / len(all_sims))

    # 3. Top-K Average
    k_limit = max(1, min(int(top_k), len(all_sims)))
    score_topk_average = float(sum(all_sims[:k_limit]) / k_limit)

    # 4. Greedy Bipartite (Mean of independent pairs)
    score_greedy_bipartite = float(sum(independent_scores) / len(independent_scores))

    # 5. Greedy Bipartite + Consensus Bonus
    bonus = 0.0
    for idx, sk in enumerate(independent_scores[1:], start=2):
        if sk > bonus_threshold:
            weight_k = base_bonus_weight / (2.0 ** (idx - 2))
            bonus += weight_k * (sk - bonus_threshold)

    score_greedy_bipartite_bonus = float(min(1.0, max(0.0, s1 + bonus)))

    algo_scores = {
        "max_cosine": score_max_cosine,
        "mean_embedding": score_mean_embedding,
        "topk_average": score_topk_average,
        "greedy_bipartite": score_greedy_bipartite,
        "greedy_bipartite_bonus": score_greedy_bipartite_bonus,
    }

    selected_algo = (
        algorithm if algorithm in VALID_MULTI_IMAGE_ALGORITHMS else "greedy_bipartite_bonus"
    )
    selected_score = algo_scores[selected_algo]

    matched_views_count = sum(1 for s in independent_scores if s >= bonus_threshold)
    if matched_views_count == 0 and independent_scores:
        matched_views_count = 1

    return {
        "image_score": float(selected_score),
        "best_pair_score": float(s1),
        "independent_scores": independent_scores,
        "matched_views_count": matched_views_count,
        "best_entry": independent_entries[0],
        "selected_algorithm": selected_algo,
        "algo_scores": algo_scores,
    }


def aggregate_multi_image_scores(
    pair_entries: list[dict[str, Any]],
    *,
    vecs_a: list[list[float]] | None = None,
    vecs_b: list[list[float]] | None = None,
    top_k: int = TOPK_AVERAGE_K,
    bonus_threshold: float = MULTI_VIEW_THRESHOLD,
    base_bonus_weight: float = MULTI_VIEW_BONUS_WEIGHT,
    algorithm: str = "greedy_bipartite_bonus",
) -> dict[str, Any]:
    """
    Hàm tổng hợp điểm đa ảnh cho cặp bài đăng (mặc định dùng greedy_bipartite_bonus,
    hoặc chọn bất kỳ thuật toán nào trong 5 thuật toán Nhóm A).
    """
    return compute_multi_image_algorithms(
        pair_entries,
        vecs_a=vecs_a,
        vecs_b=vecs_b,
        top_k=top_k,
        bonus_threshold=bonus_threshold,
        base_bonus_weight=base_bonus_weight,
        algorithm=algorithm,
    )


def is_semantic_mismatch(
    canonical_lost_group: str | None,
    canonical_found_group: str | None,
) -> bool:
    """
    Kiểm tra Cổng Ngữ Nghĩa (Semantic Gate):
    Trả về True khi cả 2 bài đăng đều đã xác định rõ nhóm vật thể chuẩn (canonical_group != None)
    nhưng khác bản chất vật thể (ví dụ: "tai nghe" != "chuột", "ổ cứng" != "usb").
    """
    return (
        canonical_lost_group is not None
        and canonical_found_group is not None
        and canonical_lost_group != canonical_found_group
    )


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
    Tính điểm tương đồng danh mục & nhóm đồ vật chuẩn hóa (ITEM_RULES) theo 5 mức:
    - TH 1 (1.00): Cùng nhóm đồ vật cụ thể (group_A == group_B != None) và cùng category_id
    - TH 2 (0.75): Cùng nhóm đồ vật cụ thể (group_A == group_B != None) nhưng khác category_id
    - TH 3 (0.50): Chưa rõ nhóm con ở 1 hoặc cả 2 bên (group is None) và cùng category_id
    - TH 4 (0.15): Cùng category_id (danh mục lớn) nhưng khác nhóm đồ vật cụ thể (group_A != group_B)
    - TH 5 (0.00): Khác cả danh mục lớn lẫn nhóm đồ vật cụ thể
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
            return 1.0 if same_category else 0.75
        # Đã rõ nhóm đồ vật nhưng khác loại nhau (VD: "tai nghe" != "chuột"):
        # Nếu cùng danh mục lớn trả về 0.15, khác danh mục lớn trả về 0.0
        # (Sau đó Semantic Gate sẽ nhân phạt x0.35 vào tổng điểm)
        return 0.15 if same_category else 0.0

    # Khi 1 trong 2 (hoặc cả 2) chỉ có nhãn chung chung (group is None)
    if same_category:
        return 0.50
    return 0.0


METERS_PER_DEGREE_LAT = 111320.0
DEFAULT_ROUTE_RADIUS_METERS = 300.0
MAX_ROUTE_POINTS = 5


def point_to_segment_distance_meters(
    lat_f: float,
    lng_f: float,
    lat_a: float,
    lng_a: float,
    lat_b: float,
    lng_b: float,
) -> float:
    """
    Tính khoảng cách ngắn nhất (đơn vị: mét) từ điểm nhặt F(lat_f, lng_f) đến đoạn thẳng AB
    theo công thức chiếu vuông góc trên hệ tọa độ phẳng cục bộ gốc A(0, 0):
    - 1 độ vĩ độ ~ 111320m
    - 1 độ kinh độ ~ 111320 * cos(lat_A)m
    - Hệ số hình chiếu t = max(0, min(1, (Fx*Bx + Fy*By) / (Bx^2 + By^2)))
    - Điểm hình chiếu H(t*Bx, t*By) -> d(F, AB) = sqrt((Fx - Hx)^2 + (Fy - Hy)^2)
    """
    k_lat = METERS_PER_DEGREE_LAT
    k_lng = METERS_PER_DEGREE_LAT * math.cos(math.radians(float(lat_a)))

    bx = (float(lng_b) - float(lng_a)) * k_lng
    by = (float(lat_b) - float(lat_a)) * k_lat

    fx = (float(lng_f) - float(lng_a)) * k_lng
    fy = (float(lat_f) - float(lat_a)) * k_lat

    seg_len_sq = bx * bx + by * by
    if seg_len_sq < 1e-9:
        t = 0.0
    else:
        t = max(0.0, min(1.0, (fx * bx + fy * by) / seg_len_sq))

    hx = t * bx
    hy = t * by
    return float(math.sqrt((fx - hx) ** 2 + (fy - hy) ** 2))


def extract_post_route_points(
    route_points: list[dict[str, Any]] | list[tuple[float, float]] | None = None,
    *,
    latitude: float | None = None,
    longitude: float | None = None,
) -> list[tuple[float, float]]:
    """
    Chuẩn hóa dữ liệu lộ trình (tối đa 5 điểm) thành danh sách [(lat, lng), ...] theo thứ tự order.
    Nếu không có route_points, sử dụng tọa độ đại diện (latitude, longitude).
    """
    coords: list[tuple[int, float, float]] = []
    if route_points:
        for idx, pt in enumerate(route_points):
            if isinstance(pt, dict):
                lat_val = pt.get("latitude")
                lng_val = pt.get("longitude")
                order_val = int(pt.get("order", idx + 1))
                if lat_val is not None and lng_val is not None:
                    coords.append((order_val, float(lat_val), float(lng_val)))
            elif isinstance(pt, (list, tuple)) and len(pt) >= 2:
                coords.append((idx + 1, float(pt[0]), float(pt[1])))

    if coords:
        coords.sort(key=lambda item: item[0])
        return [(lat, lng) for _, lat, lng in coords[:MAX_ROUTE_POINTS]]

    if latitude is not None and longitude is not None:
        return [(float(latitude), float(longitude))]

    return []


def compute_min_route_distance_meters(
    found_lat: float,
    found_lng: float,
    lost_route_points: list[dict[str, Any]] | list[tuple[float, float]] | None = None,
    *,
    lost_lat: float | None = None,
    lost_lng: float | None = None,
) -> float | None:
    """
    Tính khoảng cách ngắn nhất d_min (mét) từ điểm nhặt F(found_lat, found_lng)
    đến lộ trình mất đồ P_1 -> P_2 -> ... -> P_n (1 <= n <= 5):
    - Nếu n = 1: Khoảng cách thực tế từ F đến P_1.
    - Nếu n >= 2: d_min = min_{i=1..n-1} d(F, P_i P_{i+1}).
    """
    pts = extract_post_route_points(
        lost_route_points,
        latitude=lost_lat,
        longitude=lost_lng,
    )
    if not pts:
        return None

    f_lat = float(found_lat)
    f_lng = float(found_lng)

    if len(pts) == 1:
        p1_lat, p1_lng = pts[0]
        return point_to_segment_distance_meters(f_lat, f_lng, p1_lat, p1_lng, p1_lat, p1_lng)

    distances = [
        point_to_segment_distance_meters(
            f_lat,
            f_lng,
            pts[i][0],
            pts[i][1],
            pts[i + 1][0],
            pts[i + 1][1],
        )
        for i in range(len(pts) - 1)
    ]
    return float(min(distances))


def evaluate_route_match(
    found_lat: float | None,
    found_lng: float | None,
    lost_route_points: list[dict[str, Any]] | list[tuple[float, float]] | None = None,
    *,
    lost_lat: float | None = None,
    lost_lng: float | None = None,
    radius_meters: float = DEFAULT_ROUTE_RADIUS_METERS,
) -> dict[str, Any]:
    """
    Đánh giá khớp vị trí/lộ trình giữa điểm nhặt F và lộ trình mất đồ:
    - Khớp vị trí khi d_min <= radius_meters (mặc định 300m).
    - Quy đổi d_min sang location_score thuộc đoạn [0.0, 1.0]:
      + Trong hành lang (d_min <= R): 1.0 giảm tuyến tính nhẹ về 0.70 tại biên R.
      + Ngoài hành lang (d_min > R): suy giảm hàm mũ exp(-(d_min - R) / max(300, R)).
    """
    radius = (
        float(radius_meters) if radius_meters and radius_meters > 0 else DEFAULT_ROUTE_RADIUS_METERS
    )
    if found_lat is None or found_lng is None:
        return {
            "distance_meters": None,
            "radius_meters": radius,
            "is_matched": False,
            "location_score": None,
        }

    d_min = compute_min_route_distance_meters(
        found_lat,
        found_lng,
        lost_route_points,
        lost_lat=lost_lat,
        lost_lng=lost_lng,
    )
    if d_min is None:
        return {
            "distance_meters": None,
            "radius_meters": radius,
            "is_matched": False,
            "location_score": None,
        }

    is_matched = d_min <= radius
    if is_matched:
        score = 1.0 - 0.30 * (d_min / max(1.0, radius))
    else:
        decay_scale = max(DEFAULT_ROUTE_RADIUS_METERS, radius)
        score = 0.70 * math.exp(-(d_min - radius) / decay_scale)

    return {
        "distance_meters": round(float(d_min), 2),
        "radius_meters": radius,
        "is_matched": bool(is_matched),
        "location_score": float(max(0.0, min(1.0, score))),
    }


def _extract_location_tokens(location_name: str | None) -> set[str]:
    if not location_name or not location_name.strip():
        return set()
    tokens = re.findall(r"\w+", location_name.strip().lower())
    filtered = {t for t in tokens if t not in LOCATION_STOPWORDS}
    return filtered or set(tokens)


def compute_location_score(
    lost_location: str | None = None,
    found_location: str | None = None,
    *,
    found_lat: float | None = None,
    found_lng: float | None = None,
    lost_route_points: list[dict[str, Any]] | list[tuple[float, float]] | None = None,
    lost_lat: float | None = None,
    lost_lng: float | None = None,
    radius_meters: float = DEFAULT_ROUTE_RADIUS_METERS,
) -> float | None:
    """
    Tính độ tương đồng địa điểm:
    1. Ưu tiên tính bằng khoảng cách hình học Point-to-Segment nếu cả 2 bài đăng đều có tọa độ GPS.
    2. Fallback về hệ số Sorensen-Dice trên tập từ khóa địa điểm văn bản nếu thiếu tọa độ.
    """
    geo_res = evaluate_route_match(
        found_lat,
        found_lng,
        lost_route_points,
        lost_lat=lost_lat,
        lost_lng=lost_lng,
        radius_meters=radius_meters,
    )
    if geo_res["location_score"] is not None:
        return float(geo_res["location_score"])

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
    - Nếu found_event_time >= lost_event_time - 4.5 ngày (dung sai khi người mất nhớ lệch ngày): exp(-0.05 * |delta_days|)
    - Nếu found_event_time xảy ra trước lost_event_time quá 4.5 ngày: 0.1
    """
    if lost_event_time is None or found_event_time is None:
        return None

    t_lost = _to_utc(lost_event_time)
    t_found = _to_utc(found_event_time)
    delta_days = (t_found - t_lost).total_seconds() / 86400.0

    if delta_days < -4.5:
        return 0.1
    return float(math.exp(-decay_rate * abs(delta_days)))


def compute_signal_combinations(
    *,
    image_score: float,
    category_score: float | None = None,
    location_score: float | None = None,
    time_score: float | None = None,
    canonical_lost_group: str | None = None,
    canonical_found_group: str | None = None,
) -> dict[str, float]:
    """
    Tính điểm cho cả 8 tổ hợp tín hiệu ghép cặp Nhóm B (từ Image Only đến Full Model)
    dựa trên Trọng số thích nghi (Adaptive Weighted Sum) và Cổng Ngữ Nghĩa (Semantic Gate x0.35):
    1. img_only     : Image
    2. img_cat      : Image + Category (+ Semantic Gate)
    3. img_loc      : Image + Location
    4. img_time     : Image + Time
    5. img_cat_loc  : Image + Category + Location (+ Semantic Gate)
    6. img_cat_time : Image + Category + Time (+ Semantic Gate)
    7. img_loc_time : Image + Location + Time
    8. full_model   : Image + Category + Location + Time (+ Semantic Gate)
    """
    img_val = max(0.0, min(1.0, float(image_score)))
    mismatch = is_semantic_mismatch(canonical_lost_group, canonical_found_group)
    gate_factor = SEMANTIC_MISMATCH_PENALTY if mismatch else 1.0

    def _adaptive_sum(
        items: list[tuple[float | None, float]], *, apply_gate: bool = False
    ) -> float:
        active = [(float(s), w) for s, w in items if s is not None]
        w_sum = sum(w for _, w in active)
        if w_sum <= 0.0:
            return 0.0
        raw_score = float(sum(s * w for s, w in active) / w_sum)
        return float(raw_score * gate_factor) if apply_gate else raw_score

    return {
        "img_only": img_val,
        "img_cat": _adaptive_sum(
            [(img_val, WEIGHT_IMAGE), (category_score, WEIGHT_CATEGORY)],
            apply_gate=True,
        ),
        "img_loc": _adaptive_sum([(img_val, WEIGHT_IMAGE), (location_score, WEIGHT_LOCATION)]),
        "img_time": _adaptive_sum([(img_val, WEIGHT_IMAGE), (time_score, WEIGHT_TIME)]),
        "img_cat_loc": _adaptive_sum(
            [
                (img_val, WEIGHT_IMAGE),
                (category_score, WEIGHT_CATEGORY),
                (location_score, WEIGHT_LOCATION),
            ],
            apply_gate=True,
        ),
        "img_cat_time": _adaptive_sum(
            [
                (img_val, WEIGHT_IMAGE),
                (category_score, WEIGHT_CATEGORY),
                (time_score, WEIGHT_TIME),
            ],
            apply_gate=True,
        ),
        "img_loc_time": _adaptive_sum(
            [
                (img_val, WEIGHT_IMAGE),
                (location_score, WEIGHT_LOCATION),
                (time_score, WEIGHT_TIME),
            ]
        ),
        "full_model": _adaptive_sum(
            [
                (img_val, WEIGHT_IMAGE),
                (category_score, WEIGHT_CATEGORY),
                (location_score, WEIGHT_LOCATION),
                (time_score, WEIGHT_TIME),
            ],
            apply_gate=True,
        ),
    }


def _read_ocr_attr(card_ocr: Any, key: str) -> Any:
    if card_ocr is None:
        return None
    if isinstance(card_ocr, dict):
        return card_ocr.get(key)
    return getattr(card_ocr, key, None)


def _name_token_similarity(name_a: str | None, name_b: str | None) -> float:
    tokens_a = {t for t in re.findall(r"[a-z0-9]+", (name_a or "").lower()) if len(t) >= 2}
    tokens_b = {t for t in re.findall(r"[a-z0-9]+", (name_b or "").lower()) if len(t) >= 2}
    if not tokens_a or not tokens_b:
        return 0.0
    overlap = len(tokens_a & tokens_b)
    return (2.0 * overlap) / (len(tokens_a) + len(tokens_b))


def compute_card_ocr_score(
    lost_card_ocr: Any | None,
    found_card_ocr: Any | None,
) -> dict[str, Any]:
    """
    So khớp định danh thẻ (CCCD, Thẻ sinh viên, Thẻ ngân hàng, GPLX) giữa 2 bản ghi OCR
    (hoặc giữa dữ liệu bóc tách từ text bài Lost với OCR ảnh bài Found).
    Trả về:
    - identity_status: "exact_match" | "name_match" | "org_match" | "identity_conflict" | "neutral"
    - ocr_score: float | None
    - identity_conflict: bool
    """
    neutral = {
        "identity_status": "neutral",
        "ocr_score": None,
        "identity_conflict": False,
        "name_similarity": 0.0,
    }
    if lost_card_ocr is None or found_card_ocr is None:
        return neutral

    # Kiểm tra tương thích loại thẻ: không cộng điểm OCR giữa 2 loại thẻ chuyên biệt khác nhau
    # (VD: CCCD vs thẻ ngân hàng). Loại chung `other_card` hoặc trống vẫn cho phép so khớp.
    type_a = (_read_ocr_attr(lost_card_ocr, "card_type") or "").strip().lower()
    type_b = (_read_ocr_attr(found_card_ocr, "card_type") or "").strip().lower()
    specific_card_types = {"cccd", "student_card", "bank_card", "driver_license"}
    if type_a in specific_card_types and type_b in specific_card_types and type_a != type_b:
        return neutral

    hash_a = _read_ocr_attr(lost_card_ocr, "card_number_hash")
    hash_b = _read_ocr_attr(found_card_ocr, "card_number_hash")
    last4_a = (_read_ocr_attr(lost_card_ocr, "card_number_last4") or "").strip().upper()
    last4_b = (_read_ocr_attr(found_card_ocr, "card_number_last4") or "").strip().upper()
    name_a = (_read_ocr_attr(lost_card_ocr, "holder_name_norm") or "").strip().lower()
    name_b = (_read_ocr_attr(found_card_ocr, "holder_name_norm") or "").strip().lower()
    org_a = (_read_ocr_attr(lost_card_ocr, "issuer_org_norm") or "").strip().lower()
    org_b = (_read_ocr_attr(found_card_ocr, "issuer_org_norm") or "").strip().lower()
    dob_a = (_read_ocr_attr(lost_card_ocr, "birth_or_expiry") or "").strip()
    dob_b = (_read_ocr_attr(found_card_ocr, "birth_or_expiry") or "").strip()
    conf_a = float(_read_ocr_attr(lost_card_ocr, "ocr_confidence") or 0.0)
    conf_b = float(_read_ocr_attr(found_card_ocr, "ocr_confidence") or 0.0)

    name_sim = _name_token_similarity(name_a, name_b)
    has_valid_name_a = len([t for t in name_a.split() if len(t) >= 2]) >= 2
    has_valid_name_b = len([t for t in name_b.split() if len(t) >= 2]) >= 2

    # 1. Khớp tuyệt đối qua mã băm SHA-256 số thẻ/MSSV
    if hash_a and hash_b and hash_a == hash_b:
        return {
            "identity_status": "exact_match",
            "ocr_score": 1.0,
            "identity_conflict": False,
            "name_similarity": round(name_sim, 4),
        }

    # 2. Khớp 4 số cuối + trùng họ tên (hoặc trùng ngày sinh/tổ chức phát hành)
    if (
        last4_a
        and last4_b
        and last4_a == last4_b
        and (name_sim >= 0.75 or (dob_a and dob_a == dob_b))
    ):
        return {
            "identity_status": "exact_match",
            "ocr_score": 1.0,
            "identity_conflict": False,
            "name_similarity": round(name_sim, 4),
        }

    # 3. Khớp mạnh họ tên chủ thẻ (ngay cả khi số thẻ bị che/mờ)
    if has_valid_name_a and has_valid_name_b and name_sim >= 0.85:
        bonus = (
            0.05
            if (
                (dob_a and dob_a == dob_b)
                or (org_a and org_b and _name_token_similarity(org_a, org_b) >= 0.6)
            )
            else 0.0
        )
        return {
            "identity_status": "name_match",
            "ocr_score": min(0.95, round(0.90 + bonus, 4)),
            "identity_conflict": False,
            "name_similarity": round(name_sim, 4),
        }

    # 4. Cổng xung đột định danh: Cả hai đọc rõ tên (conf >= 0.70) nhưng là 2 người khác nhau
    if (
        has_valid_name_a
        and has_valid_name_b
        and conf_a >= 0.70
        and conf_b >= 0.70
        and name_sim < 0.50
    ):
        return {
            "identity_status": "identity_conflict",
            "ocr_score": 0.0,
            "identity_conflict": True,
            "name_similarity": round(name_sim, 4),
        }

    # 5. Xung đột khi cả 2 cùng có 4 số cuối khác nhau và không trùng tên
    if (
        last4_a
        and last4_b
        and last4_a != last4_b
        and conf_a >= 0.75
        and conf_b >= 0.75
        and name_sim < 0.75
    ):
        return {
            "identity_status": "identity_conflict",
            "ocr_score": 0.0,
            "identity_conflict": True,
            "name_similarity": round(name_sim, 4),
        }

    # 6. Chỉ khớp 4 số cuối (chưa có tên để kiểm chứng chéo)
    if last4_a and last4_b and last4_a == last4_b:
        return {
            "identity_status": "org_match",
            "ocr_score": 0.85,
            "identity_conflict": False,
            "name_similarity": round(name_sim, 4),
        }

    return neutral


def apply_card_ocr_adjustment(base_score: float, ocr_eval: dict[str, Any] | None) -> float:
    """Điều chỉnh điểm ghép cặp tổng hợp dựa trên kết quả đối sánh định danh OCR."""
    score = max(0.0, min(1.0, float(base_score)))
    if not ocr_eval:
        return score

    status = ocr_eval.get("identity_status", "neutral")
    ocr_score = ocr_eval.get("ocr_score")

    if status == "exact_match":
        return float(min(1.0, max(score, 0.92) + 0.08 * score))
    if status == "name_match" and ocr_score is not None:
        blended = score * 0.45 + float(ocr_score) * 0.55
        return float(min(0.98, max(score, blended)))
    if status == "org_match" and ocr_score is not None:
        blended = score * 0.75 + float(ocr_score) * 0.25
        return float(min(0.95, max(score, blended)))
    if status == "identity_conflict" or ocr_eval.get("identity_conflict"):
        return float(score * IDENTITY_CONFLICT_PENALTY)

    return score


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
    found_lat: float | None = None,
    found_lng: float | None = None,
    lost_route_points: list[dict[str, Any]] | list[tuple[float, float]] | None = None,
    lost_lat: float | None = None,
    lost_lng: float | None = None,
    radius_meters: float = DEFAULT_ROUTE_RADIUS_METERS,
    lost_event_time: datetime | None = None,
    found_event_time: datetime | None = None,
    lost_card_ocr: Any | None = None,
    found_card_ocr: Any | None = None,
) -> dict[str, Any]:
    """
    Tính toàn bộ 4 chỉ số (image_score, category_score, location_score, time_score),
    tổng hợp total_score theo Trọng số thích nghi (Adaptive Weighted Sum), áp dụng Semantic Gate (x0.35)
    và điều chỉnh định danh OCR thẻ (nếu cả 2 bài có tín hiệu OCR thẻ).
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
    location_score = compute_location_score(
        lost_location,
        found_location,
        found_lat=found_lat,
        found_lng=found_lng,
        lost_route_points=lost_route_points,
        lost_lat=lost_lat,
        lost_lng=lost_lng,
        radius_meters=radius_meters,
    )
    time_score = compute_time_score(lost_event_time, found_event_time)

    c_lost_grp = resolve_canonical_group(lost_label, lost_title)
    c_found_grp = resolve_canonical_group(found_label, found_title)
    mismatch = is_semantic_mismatch(c_lost_grp, c_found_grp)

    signals: list[tuple[float | None, float]] = [
        (image_score, WEIGHT_IMAGE),
        (category_score, WEIGHT_CATEGORY),
        (location_score, WEIGHT_LOCATION),
        (time_score, WEIGHT_TIME),
    ]

    active_signals: list[tuple[float, float]] = [
        (float(score), float(weight)) for score, weight in signals if score is not None
    ]
    weight_sum = sum(weight for _, weight in active_signals)
    raw_total = (
        sum(score * weight for score, weight in active_signals) / weight_sum
        if weight_sum > 0
        else 0.0
    )
    gated_total = raw_total * SEMANTIC_MISMATCH_PENALTY if mismatch else raw_total
    ocr_eval = compute_card_ocr_score(lost_card_ocr, found_card_ocr)
    if mismatch:
        # Bảo vệ Semantic Gate: khi 2 món đồ khác loại, không cho OCR boost đẩy điểm lên cao
        total_score = (
            apply_card_ocr_adjustment(gated_total, ocr_eval)
            if ocr_eval.get("identity_conflict")
            else float(gated_total)
        )
    else:
        total_score = apply_card_ocr_adjustment(gated_total, ocr_eval)

    return {
        "image_score": float(image_score),
        "best_pair_image_score": float(s1_score),
        "matched_views_count": int(matched_views_count),
        "category_score": float(category_score),
        "location_score": float(location_score) if location_score is not None else None,
        "time_score": float(time_score) if time_score is not None else None,
        "ocr_score": ocr_eval["ocr_score"],
        "ocr_identity_status": ocr_eval["identity_status"],
        "raw_total_score": float(raw_total),
        "semantic_mismatch": mismatch,
        "total_score": float(total_score),
        "active_weights_sum": round(float(weight_sum), 4),
        "canonical_lost_group": c_lost_grp,
        "canonical_found_group": c_found_grp,
    }
