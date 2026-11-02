import math
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.ai.matching.scorer import (
    aggregate_multi_image_scores,
    compute_category_score,
    compute_image_score,
    compute_location_score,
    compute_match_scores,
    compute_time_score,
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

    # TH 1: Cùng nhóm đồ vật ("tai nghe": earbuds vs earphones) và cùng category_id -> 1.0
    assert compute_category_score(cat_a, cat_a, "earbuds", "earphones") == pytest.approx(1.0)

    # TH 2: Cùng nhóm đồ vật nhưng khác category_id -> 0.8
    assert compute_category_score(cat_a, cat_b, "earbuds", "headphones") == pytest.approx(0.8)

    # TH 3: 1 bên chưa rõ nhóm con ("electronic accessory" -> group=None) nhưng cùng category_id -> 0.5
    assert compute_category_score(cat_a, cat_a, "earbuds", "electronic accessory") == pytest.approx(
        0.5
    )

    # TH 4: Khác nhóm đồ vật cụ thể ("tai nghe" vs "usb/ổ cứng" hoặc "chuột" vs "bàn phím")
    # dù cùng category_id cũng phải trả về 0.0 để chặn ghép chéo!
    assert compute_category_score(cat_a, cat_a, "earbuds", "hard drive") == pytest.approx(0.0)
    assert compute_category_score(cat_a, cat_a, "computer mouse", "keyboard") == pytest.approx(0.0)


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
    assert breakdown_partial["total_score"] == pytest.approx((0.60 * 0.8 + 0.25 * 1.0) / 0.85)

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
    assert breakdown_full["total_score"] == pytest.approx(0.88)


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
