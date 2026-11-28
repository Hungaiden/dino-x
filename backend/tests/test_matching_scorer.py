import math
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.ai.matching.scorer import (
    MULTI_IMAGE_ALGORITHMS,
    SEMANTIC_MISMATCH_PENALTY,
    SIGNAL_COMBINATIONS,
    WEIGHT_CATEGORY,
    WEIGHT_IMAGE,
    WEIGHT_LOCATION,
    WEIGHT_TIME,
    aggregate_multi_image_scores,
    compute_category_score,
    compute_image_score,
    compute_location_score,
    compute_match_scores,
    compute_mean_embedding_score,
    compute_min_route_distance_meters,
    compute_multi_image_algorithms,
    compute_signal_combinations,
    compute_time_score,
    evaluate_route_match,
    is_semantic_mismatch,
    point_to_segment_distance_meters,
    resolve_canonical_group,
)
from app.services.evaluation_service import compute_ranking_metrics


def test_compute_image_score_from_cosine_distance():
    assert compute_image_score(cosine_distance=0.0) == pytest.approx(1.0)
    assert compute_image_score(cosine_distance=0.25) == pytest.approx(0.75)
    assert compute_image_score(cosine_distance=1.2) == pytest.approx(0.0)
    assert compute_image_score(cosine_distance=-0.05) == pytest.approx(1.0)


def test_resolve_canonical_group_and_category_score_cases():
    cat_a = uuid.uuid4()
    cat_b = uuid.uuid4()

    # Kiểm tra quy về nhóm đồ vật chuẩn từ ITEM_RULES
    assert resolve_canonical_group("earbuds") == "tai nghe"
    assert resolve_canonical_group("earphones") == "tai nghe"
    assert resolve_canonical_group("headphones") == "tai nghe"
    assert resolve_canonical_group("hard drive") == "usb/ổ cứng"
    assert resolve_canonical_group("usb flash drive") == "usb/ổ cứng"
    assert resolve_canonical_group("electronic accessory") is None
    assert resolve_canonical_group("object") is None

    # Kiểm tra trọng số chuẩn và hệ số phạt Semantic Gate
    assert WEIGHT_IMAGE == pytest.approx(0.55)
    assert WEIGHT_CATEGORY == pytest.approx(0.25)
    assert WEIGHT_LOCATION == pytest.approx(0.12)
    assert WEIGHT_TIME == pytest.approx(0.08)
    assert SEMANTIC_MISMATCH_PENALTY == pytest.approx(0.35)

    # TH 1: Cùng nhóm đồ vật ("tai nghe": earbuds vs earphones) và cùng category_id -> 1.0
    assert compute_category_score(cat_a, cat_a, "earbuds", "earphones") == pytest.approx(1.0)

    # TH 2: Cùng nhóm đồ vật nhưng khác category_id -> 0.75
    assert compute_category_score(cat_a, cat_b, "earbuds", "headphones") == pytest.approx(0.75)

    # TH 3: 1 bên chưa rõ nhóm con ("electronic accessory" -> group=None) nhưng cùng category_id -> 0.50
    assert compute_category_score(cat_a, cat_a, "earbuds", "electronic accessory") == pytest.approx(
        0.50
    )

    # TH 4: Cùng category_id (danh mục lớn) nhưng khác nhóm đồ vật cụ thể -> 0.15
    # (và is_semantic_mismatch = True để Semantic Gate nhân phạt x0.35 trên tổng điểm)
    assert compute_category_score(cat_a, cat_a, "earbuds", "hard drive") == pytest.approx(0.15)
    assert compute_category_score(cat_a, cat_a, "computer mouse", "keyboard") == pytest.approx(0.15)
    assert is_semantic_mismatch("tai nghe", "usb/ổ cứng") is True
    assert is_semantic_mismatch("tai nghe", "tai nghe") is False
    assert is_semantic_mismatch("tai nghe", None) is False

    # TH 5: Khác cả category_id lẫn nhóm đồ vật cụ thể -> 0.00
    assert compute_category_score(cat_a, cat_b, "earbuds", "hard drive") == pytest.approx(0.0)

    # Kiểm tra tách chi tiết canonical_group từ post_title phục vụ Semantic Gate:
    assert (
        resolve_canonical_group("wallet", "Nhặt được bóp đựng bút màu đen có dây kéo")
        == "bút/hộp bút"
    )
    assert (
        resolve_canonical_group("hard drive", "Làm rơi ổ cứng ngoài ORICO có dây USB") == "ổ cứng"
    )
    assert resolve_canonical_group("hard drive", "Nhặt được USB màu bạc") == "usb"
    assert resolve_canonical_group("student card", "Làm rơi thẻ căn cước công dân") == "cccd/cmnd"
    assert resolve_canonical_group("card", "Nhặt được thẻ sinh viên") == "thẻ sinh viên"
    assert resolve_canonical_group("card", "Làm rơi sổ hộ chiếu bìa màu xanh") == "hộ chiếu"
    assert resolve_canonical_group("charger", "Mất cục sạc dự phòng màu đen") == "sạc dự phòng"
    assert resolve_canonical_group("power bank", "Sạc laptop Asus") == "sạc laptop"
    assert resolve_canonical_group("power bank", "Tôi bị mất bộ sạc nhanh điện thoại") == "sạc/cáp"


def test_aggregate_multi_image_scores_bipartite_row_col_elimination():
    # Kịch bản 1: Bảng 3x3 với 3 cặp độc lập (a1,b1)=0.89, (a2,b2)=0.85, (a3,b3)=0.82
    entries_3x3 = [
        {"row_id": "a1", "col_id": "b1", "similarity": 0.89},
        {"row_id": "a1", "col_id": "b2", "similarity": 0.65},
        {"row_id": "a1", "col_id": "b3", "similarity": 0.58},
        {"row_id": "a2", "col_id": "b1", "similarity": 0.67},
        {"row_id": "a2", "col_id": "b2", "similarity": 0.85},
        {"row_id": "a2", "col_id": "b3", "similarity": 0.61},
        {"row_id": "a3", "col_id": "b1", "similarity": 0.55},
        {"row_id": "a3", "col_id": "b2", "similarity": 0.60},
        {"row_id": "a3", "col_id": "b3", "similarity": 0.82},
    ]
    res_3x3 = aggregate_multi_image_scores(entries_3x3)
    expected_3x3 = 0.89 + 0.15 * (0.85 - 0.70) + 0.075 * (0.82 - 0.70)
    assert res_3x3["best_pair_score"] == pytest.approx(0.89)
    assert res_3x3["independent_scores"] == pytest.approx([0.89, 0.85, 0.82])
    assert res_3x3["matched_views_count"] == 3
    assert res_3x3["image_score"] == pytest.approx(expected_3x3)

    # Kịch bản 2: Khi 0.88 và 0.86 cùng nằm ở hàng a3, và 0.81 cũng nằm ở cột b1
    # Chọn (a3, b1)=0.88 -> gạch hàng a3 (loại 0.86) và gạch cột b1 (loại 0.81) -> còn lại (a2, b2)=0.64 (<0.70)
    entries_overlap = [
        {"row_id": "a1", "col_id": "b1", "similarity": 0.81},
        {"row_id": "a1", "col_id": "b2", "similarity": 0.62},
        {"row_id": "a2", "col_id": "b1", "similarity": 0.61},
        {"row_id": "a2", "col_id": "b2", "similarity": 0.64},
        {"row_id": "a3", "col_id": "b1", "similarity": 0.88},
        {"row_id": "a3", "col_id": "b2", "similarity": 0.86},
    ]
    res_overlap = aggregate_multi_image_scores(entries_overlap)
    assert res_overlap["best_pair_score"] == pytest.approx(0.88)
    assert res_overlap["independent_scores"] == pytest.approx([0.88, 0.64])
    assert res_overlap["image_score"] == pytest.approx(0.88)


def test_compute_multi_image_algorithms_group_a():
    # Kiểm tra đủ 5 thuật toán Nhóm A:
    # max_cosine, mean_embedding, topk_average, greedy_bipartite, greedy_bipartite_bonus
    assert len(MULTI_IMAGE_ALGORITHMS) == 5

    # Hai bài đăng với các vector 2D đã chuẩn hóa L2:
    # Bài A có 2 ảnh: u1 = [1.0, 0.0], u2 = [0.0, 1.0]
    # Bài B có 2 ảnh: v1 = [1.0, 0.0], v2 = [0.8, 0.6]
    vecs_a = [[1.0, 0.0], [0.0, 1.0]]
    vecs_b = [[1.0, 0.0], [0.8, 0.6]]

    # Ma trận S_ij:
    # (a1, b1) = 1.0, (a1, b2) = 0.8
    # (a2, b1) = 0.0, (a2, b2) = 0.6
    entries = [
        {"row_id": "a1", "col_id": "b1", "similarity": 1.0},
        {"row_id": "a1", "col_id": "b2", "similarity": 0.8},
        {"row_id": "a2", "col_id": "b1", "similarity": 0.0},
        {"row_id": "a2", "col_id": "b2", "similarity": 0.6},
    ]

    res = compute_multi_image_algorithms(entries, vecs_a=vecs_a, vecs_b=vecs_b, top_k=3)
    scores = res["algo_scores"]

    # 1. Max Cosine = max(1.0, 0.8, 0.6, 0.0) = 1.0
    assert scores["max_cosine"] == pytest.approx(1.0)

    # 2. Mean Embedding:
    # u_sum = [1.0, 1.0] -> u_bar = [1/sqrt(2), 1/sqrt(2)]
    # v_sum = [1.8, 0.6] -> norm = sqrt(3.24 + 0.36) = sqrt(3.6)
    # dot(u_bar, v_bar) = (1.8 + 0.6) / sqrt(2 * 3.6) = 2.4 / sqrt(7.2)
    expected_mean_emb = 2.4 / math.sqrt(7.2)
    assert compute_mean_embedding_score(vecs_a, vecs_b) == pytest.approx(expected_mean_emb)
    assert scores["mean_embedding"] == pytest.approx(expected_mean_emb)

    # 3. Top-K Average (K=3): trung bình 3 ô lớn nhất (1.0, 0.8, 0.6) = 0.8
    assert scores["topk_average"] == pytest.approx((1.0 + 0.8 + 0.6) / 3.0)

    # 4. Greedy Bipartite (không bonus):
    # Vòng 1 chọn (a1, b1)=1.0, gạch a1 và b1 -> Vòng 2 chọn (a2, b2)=0.6
    # Trung bình 2 cặp độc lập = (1.0 + 0.6) / 2 = 0.8
    assert scores["greedy_bipartite"] == pytest.approx(0.8)

    # 5. Greedy Bipartite có Consensus Bonus:
    # s1 = 1.0, s2 = 0.6 (< 0.70 nên bonus = 0) -> 1.0
    assert scores["greedy_bipartite_bonus"] == pytest.approx(1.0)


def test_compute_location_score():
    assert compute_location_score(None, "Tòa B1 Phòng 302") is None
    assert compute_location_score("", "Thư viện Tạ Quang Bửu") is None
    assert compute_location_score("Tòa B1 - Phòng 302", "phòng 302 tòa B1") == pytest.approx(1.0)
    assert compute_location_score("Tòa B1 phòng 302", "Khu B1 tầng 201") == pytest.approx(0.5)
    assert compute_location_score("Thư viện Tạ Quang Bửu", "Nhà để xe C9") == pytest.approx(0.0)


def test_compute_time_score():
    base_time = datetime(2026, 10, 20, 10, 0, tzinfo=timezone.utc)
    assert compute_time_score(None, base_time) is None
    assert compute_time_score(base_time, None) is None
    assert compute_time_score(base_time, base_time) == pytest.approx(1.0)

    found_later = base_time + timedelta(days=4)
    assert compute_time_score(base_time, found_later) == pytest.approx(math.exp(-0.05 * 4))

    found_slightly_earlier = base_time - timedelta(hours=12)
    assert compute_time_score(base_time, found_slightly_earlier) == pytest.approx(
        math.exp(-0.05 * 0.5)
    )

    found_much_earlier = base_time - timedelta(days=5)
    assert compute_time_score(base_time, found_much_earlier) == pytest.approx(0.1)


def test_compute_match_scores_adaptive_weights():
    cat_id = uuid.uuid4()
    t_lost = datetime(2026, 10, 20, 8, 0, tzinfo=timezone.utc)
    t_found = datetime(2026, 10, 20, 8, 0, tzinfo=timezone.utc)

    breakdown_partial = compute_match_scores(
        cosine_distance=0.2,
        lost_category_id=cat_id,
        found_category_id=cat_id,
        lost_label="wallet",
        found_label="wallet",
        lost_location=None,
        found_location=None,
        lost_event_time=None,
        found_event_time=None,
    )
    assert breakdown_partial["image_score"] == pytest.approx(0.8)
    assert breakdown_partial["category_score"] == pytest.approx(1.0)
    assert breakdown_partial["location_score"] is None
    assert breakdown_partial["time_score"] is None
    assert breakdown_partial["total_score"] == pytest.approx((0.55 * 0.8 + 0.25 * 1.0) / 0.80)

    breakdown_full = compute_match_scores(
        cosine_distance=0.2,
        lost_category_id=cat_id,
        found_category_id=cat_id,
        lost_label="wallet",
        found_label="wallet",
        lost_location="Tòa B1 Phòng 302",
        found_location="Phòng 302 Tòa B1",
        lost_event_time=t_lost,
        found_event_time=t_found,
    )
    assert breakdown_full["location_score"] == pytest.approx(1.0)
    assert breakdown_full["time_score"] == pytest.approx(1.0)
    assert breakdown_full["total_score"] == pytest.approx(
        0.55 * 0.8 + 0.25 * 1.0 + 0.12 * 1.0 + 0.08 * 1.0
    )

    # Kiểm tra Semantic Gate (x0.35) khi khác nhóm vật thể cụ thể (wallet vs keys)
    breakdown_mismatch = compute_match_scores(
        cosine_distance=0.2,
        lost_category_id=cat_id,
        found_category_id=cat_id,
        lost_label="wallet",
        found_label="keys",
        lost_location="Tòa B1 Phòng 302",
        found_location="Phòng 302 Tòa B1",
        lost_event_time=t_lost,
        found_event_time=t_found,
    )
    raw_mismatch = 0.55 * 0.8 + 0.25 * 0.15 + 0.12 * 1.0 + 0.08 * 1.0
    assert breakdown_mismatch["category_score"] == pytest.approx(0.15)
    assert breakdown_mismatch["semantic_mismatch"] is True
    assert breakdown_mismatch["total_score"] == pytest.approx(0.35 * raw_mismatch)


def test_compute_ranking_metrics():
    # 4 truy vấn: đứng #1, đứng #2, đứng #4, và Miss (None)
    ranks = [1, 2, 4, None]
    metrics = compute_ranking_metrics(
        ranks,
        positive_scores=[0.85, 0.80, 0.75, 0.60],
        hard_negative_scores=[0.65, 0.70, 0.78, 0.62],
    )
    assert metrics["total_queries"] == 4
    assert metrics["hit_at_1"] == pytest.approx(0.25)
    assert metrics["hit_at_3"] == pytest.approx(0.50)
    assert metrics["hit_at_5"] == pytest.approx(0.75)
    assert metrics["mrr"] == pytest.approx((1.0 + 0.5 + 0.25 + 0.0) / 4.0)
    assert metrics["mean_positive_score"] == pytest.approx(0.75)
    assert metrics["mean_hard_negative_score"] == pytest.approx(0.6875)
    assert metrics["score_gap"] == pytest.approx(0.0625)


def test_compute_signal_combinations_group_b():
    assert len(SIGNAL_COMBINATIONS) == 8
    combo_keys = [k for k, _ in SIGNAL_COMBINATIONS]
    assert combo_keys == [
        "img_only",
        "img_cat",
        "img_loc",
        "img_time",
        "img_cat_loc",
        "img_cat_time",
        "img_loc_time",
        "full_model",
    ]

    combos = compute_signal_combinations(
        image_score=0.80,
        category_score=1.00,
        location_score=0.50,
        time_score=0.60,
        canonical_lost_group="tai nghe",
        canonical_found_group="tai nghe",
    )
    assert combos["img_only"] == pytest.approx(0.80)
    assert combos["img_cat"] == pytest.approx((0.55 * 0.80 + 0.25 * 1.00) / (0.55 + 0.25))
    assert combos["img_loc"] == pytest.approx((0.55 * 0.80 + 0.12 * 0.50) / (0.55 + 0.12))
    assert combos["img_time"] == pytest.approx((0.55 * 0.80 + 0.08 * 0.60) / (0.55 + 0.08))
    assert combos["img_cat_loc"] == pytest.approx(
        (0.55 * 0.80 + 0.25 * 1.00 + 0.12 * 0.50) / (0.55 + 0.25 + 0.12)
    )
    assert combos["img_cat_time"] == pytest.approx(
        (0.55 * 0.80 + 0.25 * 1.00 + 0.08 * 0.60) / (0.55 + 0.25 + 0.08)
    )
    assert combos["img_loc_time"] == pytest.approx(
        (0.55 * 0.80 + 0.12 * 0.50 + 0.08 * 0.60) / (0.55 + 0.12 + 0.08)
    )
    assert combos["full_model"] == pytest.approx(
        (0.55 * 0.80 + 0.25 * 1.00 + 0.12 * 0.50 + 0.08 * 0.60) / 1.00
    )

    # Kiểm tra Semantic Gate (x0.35) khi lệch nhóm vật thể chuẩn ("tai nghe" vs "chuột")
    combos_mismatch = compute_signal_combinations(
        image_score=0.80,
        category_score=0.15,
        location_score=0.50,
        time_score=0.60,
        canonical_lost_group="tai nghe",
        canonical_found_group="chuột",
    )
    assert combos_mismatch["img_only"] == pytest.approx(0.80)
    assert combos_mismatch["img_loc"] == pytest.approx((0.55 * 0.80 + 0.12 * 0.50) / (0.55 + 0.12))
    assert combos_mismatch["img_cat"] == pytest.approx(
        0.35 * ((0.55 * 0.80 + 0.25 * 0.15) / (0.55 + 0.25))
    )
    assert combos_mismatch["full_model"] == pytest.approx(
        0.35 * ((0.55 * 0.80 + 0.25 * 0.15 + 0.12 * 0.50 + 0.08 * 0.60) / 1.00)
    )


def test_point_to_segment_and_route_matching():
    # 1. Bài mất đồ chỉ có 1 điểm P1(10.7700, 106.6500), điểm nhặt F lệch 0.001 độ vĩ độ (~111.32m)
    p1 = {"order": 1, "latitude": 10.7700, "longitude": 106.6500}
    d_single = compute_min_route_distance_meters(10.7710, 106.6500, [p1])
    assert d_single == pytest.approx(111.32, rel=1e-3)

    res_single = evaluate_route_match(10.7710, 106.6500, [p1], radius_meters=300.0)
    assert res_single["is_matched"] is True
    assert res_single["distance_meters"] == pytest.approx(111.32, rel=1e-2)
    assert res_single["location_score"] > 0.85

    # 2. Lộ trình 2 điểm P1 -> P2 cách nhau ~2.226km theo trục Bắc-Nam:
    # P1(10.7700, 106.6500) -> P2(10.7900, 106.6500)
    # Điểm nhặt F(10.7800, 106.6505) nằm chính giữa đoạn P1-P2 (t = 0.5),
    # cách cả P1 lẫn P2 hơn 1.1km nhưng chỉ cách đoạn thẳng P1-P2 đúng 0.0005 độ kinh độ (~54.68m)
    p2 = {"order": 2, "latitude": 10.7900, "longitude": 106.6500}
    expected_perp = 0.0005 * 111320.0 * math.cos(math.radians(10.7700))
    d_seg = compute_min_route_distance_meters(10.7800, 106.6505, [p1, p2])
    assert d_seg == pytest.approx(expected_perp, rel=1e-3)

    res_seg = evaluate_route_match(10.7800, 106.6505, [p1, p2], radius_meters=300.0)
    assert res_seg["is_matched"] is True
    assert res_seg["distance_meters"] < 60.0

    # 3. Hình chiếu rơi ra ngoài đầu mút đoạn thẳng (t < 0 hoặc t > 1):
    # Điểm F_before(10.7690, 106.6500) nằm phía trước P1 đúng 0.001 độ vĩ độ (~111.32m) -> t bị kẹp về 0
    d_before = point_to_segment_distance_meters(
        10.7690, 106.6500, 10.7700, 106.6500, 10.7900, 106.6500
    )
    assert d_before == pytest.approx(111.32, rel=1e-3)

    # Điểm F_after(10.7920, 106.6500) nằm vượt quá P2 đúng 0.002 độ vĩ độ (~222.64m) -> t bị kẹp về 1
    d_after = point_to_segment_distance_meters(
        10.7920, 106.6500, 10.7700, 106.6500, 10.7900, 106.6500
    )
    assert d_after == pytest.approx(222.64, rel=1e-3)

    # 4. Trường hợp suy biến 2 điểm mốc trùng nhau (A == B -> Bx^2 + By^2 == 0): không lỗi chia cho 0
    d_degenerate = point_to_segment_distance_meters(
        10.7710, 106.6500, 10.7700, 106.6500, 10.7700, 106.6500
    )
    assert d_degenerate == pytest.approx(111.32, rel=1e-3)

    # 5. Lộ trình nhiều đoạn gấp khúc (3 điểm P1 -> P2 -> P3) và trường hợp nằm ngoài bán kính (d_min > radius)
    p3 = {"order": 3, "latitude": 10.7900, "longitude": 106.6700}
    res_far = evaluate_route_match(10.7800, 106.6600, [p1, p2, p3], radius_meters=300.0)
    assert res_far["is_matched"] is False
    assert res_far["distance_meters"] > 1000.0
