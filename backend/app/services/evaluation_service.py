import logging
import math
import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy.orm import Session

from app.ai.matching.scorer import (
    DEFAULT_MULTI_IMAGE_ALGORITHM,
    MULTI_IMAGE_ALGORITHMS,
    SIGNAL_COMBINATIONS,
    VALID_MULTI_IMAGE_ALGORITHMS,
    VALID_SIGNAL_COMBINATIONS,
    compute_category_score,
    compute_image_score,
    compute_location_score,
    compute_multi_image_algorithms,
    compute_signal_combinations,
    compute_time_score,
    resolve_canonical_group,
)
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.enums import PostTypeEnum
from app.models.ground_truth import GroundTruth
from app.models.object_embedding import ObjectEmbedding
from app.models.post import Post

logger = logging.getLogger(__name__)

# Các chế độ tách Tập Validation / Hold-out Test chống rò rỉ tham số (Zero Test-Set Leakage)
EVALUATION_SPLITS: list[tuple[str, str]] = [
    ("all", "Toàn bộ tập dữ liệu (Full-68: 68 cặp = 136 truy vấn / Bể 245 bài)"),
    ("val_disjoint", "Tập Validation Cô Lập Tuyệt Đối (Val-34: 34 cặp = 68 truy vấn / Bể Val 123 bài)"),
    ("test_disjoint", "Tập Hold-out Test Cô Lập Tuyệt Đối (Test-34: 34 cặp = 68 truy vấn / Bể Test 122 bài, 0% trùng Val)"),
    ("val_open", "Tập Validation Bể Mở (Val-34: 34 cặp = 68 truy vấn / Bể 245 bài)"),
    ("test_open", "Tập Hold-out Test Bể Mở (Test-34: 34 cặp = 68 truy vấn / Bể 245 bài)"),
]
VALID_EVALUATION_SPLITS = {k for k, _ in EVALUATION_SPLITS}
EVALUATION_SPLIT_NAMES = dict(EVALUATION_SPLITS)


def partition_validation_test_sets(
    gt_items: list[dict[str, Any]],
    distractor_items: list[dict[str, Any]],
) -> dict[str, set[Any]]:
    """
    Phân chia xác định (Deterministic Stratified 50/50 Split) theo đơn vị cặp Ground Truth
    và phân chia độc lập 109 bài nhiễu lẻ để tạo ra 2 bể ứng viên cô lập tuyệt đối:
    - Quy tắc 1: Chia theo đơn vị Cặp chuẩn P_i = (L_i, F_i) phân tầng theo canonical_group
      (chỉ số chẵn -> Val-34, chỉ số lẻ -> Test-34).
    - Quy tắc 2: Chia 109 bài nhiễu độc lập phân tầng theo (post_type, canonical_group)
      (chỉ số chẵn -> Val-Pool, chỉ số lẻ -> Test-Pool).
    - Đảm bảo: Val-Pool ∩ Test-Pool = ∅ (0 bài đăng giao nhau).
    """
    gts_by_group: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in gt_items:
        grp = item.get("canonical_group") or "other"
        gts_by_group[grp].append(item)

    val_gt_ids: set[Any] = set()
    test_gt_ids: set[Any] = set()
    val_gt_post_ids: set[Any] = set()
    test_gt_post_ids: set[Any] = set()

    toggle = 0
    for grp in sorted(gts_by_group.keys()):
        for item in gts_by_group[grp]:
            if toggle % 2 == 0:
                val_gt_ids.add(item["gt_id"])
                val_gt_post_ids.add(item["lost_id"])
                val_gt_post_ids.add(item["found_id"])
            else:
                test_gt_ids.add(item["gt_id"])
                test_gt_post_ids.add(item["lost_id"])
                test_gt_post_ids.add(item["found_id"])
            toggle += 1

    distractors_by_key: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for d_item in distractor_items:
        key = (str(d_item.get("post_type") or ""), d_item.get("canonical_group") or "other")
        distractors_by_key[key].append(d_item)

    val_distractor_ids: set[Any] = set()
    test_distractor_ids: set[Any] = set()
    dtoggle = 0
    for key in sorted(distractors_by_key.keys()):
        for d_item in distractors_by_key[key]:
            if dtoggle % 2 == 0:
                val_distractor_ids.add(d_item["post_id"])
            else:
                test_distractor_ids.add(d_item["post_id"])
            dtoggle += 1

    return {
        "val_gt_ids": val_gt_ids,
        "test_gt_ids": test_gt_ids,
        "val_gt_post_ids": val_gt_post_ids,
        "test_gt_post_ids": test_gt_post_ids,
        "val_distractor_ids": val_distractor_ids,
        "test_distractor_ids": test_distractor_ids,
        "val_pool_post_ids": val_gt_post_ids | val_distractor_ids,
        "test_pool_post_ids": test_gt_post_ids | test_distractor_ids,
    }


def compute_ranking_metrics(
    ranks: list[int | None],
    *,
    positive_scores: list[float] | None = None,
    hard_negative_scores: list[float] | None = None,
) -> dict[str, Any]:
    """
    Tính toán bộ chỉ số chuẩn Information Retrieval từ danh sách thứ hạng (1-indexed, None nếu Miss):
    - Top-1, Top-3, Top-5, Top-10 Accuracy (HitRate@K / Recall@K)
    - MRR (Mean Reciprocal Rank)
    - NDCG@5, NDCG@10 (Normalized Discounted Cumulative Gain)
    - Mean Positive Score, Mean Hard-Negative Score, Score Separation Gap
    """
    total = len(ranks)
    if total == 0:
        return {
            "total_queries": 0,
            "hit_at_1": 0.0,
            "hit_at_3": 0.0,
            "hit_at_5": 0.0,
            "hit_at_10": 0.0,
            "count_at_1": 0,
            "count_at_3": 0,
            "count_at_5": 0,
            "count_at_10": 0,
            "mrr": 0.0,
            "ndcg_at_5": 0.0,
            "ndcg_at_10": 0.0,
            "mean_positive_score": 0.0,
            "mean_hard_negative_score": 0.0,
            "score_gap": 0.0,
        }

    c1 = sum(1 for r in ranks if r is not None and r <= 1)
    c3 = sum(1 for r in ranks if r is not None and r <= 3)
    c5 = sum(1 for r in ranks if r is not None and r <= 5)
    c10 = sum(1 for r in ranks if r is not None and r <= 10)

    rr_sum = sum((1.0 / r) for r in ranks if r is not None and r > 0)

    # Với chỉ 1 đáp án chuẩn duy nhất (IDCG = 1.0): DCG@K = 1 / log2(rank + 1) nếu rank <= K
    ndcg5_sum = sum((1.0 / math.log2(r + 1)) for r in ranks if r is not None and 1 <= r <= 5)
    ndcg10_sum = sum((1.0 / math.log2(r + 1)) for r in ranks if r is not None and 1 <= r <= 10)

    mean_pos = (
        sum(positive_scores) / len(positive_scores)
        if positive_scores and len(positive_scores) > 0
        else 0.0
    )
    mean_neg = (
        sum(hard_negative_scores) / len(hard_negative_scores)
        if hard_negative_scores and len(hard_negative_scores) > 0
        else 0.0
    )

    return {
        "total_queries": total,
        "hit_at_1": round(c1 / total, 4),
        "hit_at_3": round(c3 / total, 4),
        "hit_at_5": round(c5 / total, 4),
        "hit_at_10": round(c10 / total, 4),
        "count_at_1": c1,
        "count_at_3": c3,
        "count_at_5": c5,
        "count_at_10": c10,
        "mrr": round(rr_sum / total, 4),
        "ndcg_at_5": round(ndcg5_sum / total, 4),
        "ndcg_at_10": round(ndcg10_sum / total, 4),
        "mean_positive_score": round(mean_pos, 4),
        "mean_hard_negative_score": round(mean_neg, 4),
        "score_gap": round(mean_pos - mean_neg, 4),
    }


class EvaluationService:
    """
    Hệ thống Đánh giá Định lượng (Quantitative Evaluation & Ablation Study) trên bảng ground_truths:
    - Nhóm A (5 thuật toán ghép đa ảnh từ vector L2 CLIP):
      1. max_cosine
      2. mean_embedding
      3. topk_average
      4. greedy_bipartite
      5. greedy_bipartite_bonus
    - Nhóm B (8 tổ hợp tín hiệu ghép cặp từ Image Only đến Full Model cho từng thuật toán Nhóm A):
      1. img_only     : Image Only
      2. img_cat      : Image + Category
      3. img_loc      : Image + Location
      4. img_time     : Image + Time
      5. img_cat_loc  : Image + Category + Location
      6. img_cat_time : Image + Category + Time
      7. img_loc_time : Image + Location + Time
      8. full_model   : Full Model (Image + Category + Location + Time)
    """

    def evaluate_ground_truths(
        self,
        db: Session,
        *,
        active_algorithm: str = DEFAULT_MULTI_IMAGE_ALGORITHM,
        active_combo: str = "full_model",
        split_mode: str = "all",
    ) -> dict[str, Any]:
        selected_algo = (
            active_algorithm
            if active_algorithm in VALID_MULTI_IMAGE_ALGORITHMS
            else DEFAULT_MULTI_IMAGE_ALGORITHM
        )
        selected_combo = active_combo if active_combo in VALID_SIGNAL_COMBINATIONS else "full_model"
        selected_split = split_mode if split_mode in VALID_EVALUATION_SPLITS else "all"
        gt_rows = db.query(GroundTruth).order_by(GroundTruth.created_at.asc()).all()

        all_posts = db.query(Post).order_by(Post.created_at.asc()).all()
        posts_map: dict[uuid.UUID, Post] = {p.id: p for p in all_posts}

        categories_map: dict[uuid.UUID, str] = {
            c.id: (c.name_vi or c.name) for c in db.query(Category).all()
        }

        objs_with_emb = (
            db.query(DetectedObject, ObjectEmbedding)
            .outerjoin(ObjectEmbedding, ObjectEmbedding.object_id == DetectedObject.id)
            .all()
        )

        objs_by_post: dict[uuid.UUID, list[tuple[DetectedObject, list[float] | None]]] = {}
        for obj, emb in objs_with_emb:
            vec = (
                [float(x) for x in emb.image_embedding]
                if emb is not None and emb.image_embedding is not None
                else None
            )
            objs_by_post.setdefault(obj.post_id, []).append((obj, vec))

        def _post_canonical_group(p: Post) -> str | None:
            p_objs = objs_by_post.get(p.id, [])
            first_label = next((o.label for o, v in p_objs if v is not None and o.label), None)
            if first_label is None:
                first_label = next((o.label for o, _ in p_objs if o.label), None)
            return resolve_canonical_group(first_label, p.title)

        embedded_lost_posts: list[Post] = []
        embedded_found_posts: list[Post] = []
        for p in all_posts:
            has_vec = any(v is not None for _, v in objs_by_post.get(p.id, []))
            if not has_vec:
                continue
            if p.post_type == PostTypeEnum.lost:
                embedded_lost_posts.append(p)
            elif p.post_type == PostTypeEnum.found:
                embedded_found_posts.append(p)

        # Phân chia xác định (Deterministic Stratified 50/50 Split) cho 68 cặp GT và 109 bài nhiễu
        gt_number_map: dict[uuid.UUID, int] = {}
        gt_partition_inputs: list[dict[str, Any]] = []
        all_gt_post_ids: set[uuid.UUID] = set()
        for idx, gt in enumerate(gt_rows, start=1):
            gt_number_map[gt.id] = idx
            lp = posts_map.get(gt.lost_post_id)
            fp = posts_map.get(gt.found_post_id)
            if lp is not None and fp is not None:
                all_gt_post_ids.add(lp.id)
                all_gt_post_ids.add(fp.id)
                gt_partition_inputs.append(
                    {
                        "gt_id": gt.id,
                        "lost_id": lp.id,
                        "found_id": fp.id,
                        "canonical_group": _post_canonical_group(lp),
                    }
                )

        distractor_partition_inputs: list[dict[str, Any]] = []
        for p in all_posts:
            if p.id not in all_gt_post_ids:
                distractor_partition_inputs.append(
                    {
                        "post_id": p.id,
                        "post_type": str(p.post_type),
                        "canonical_group": _post_canonical_group(p),
                    }
                )

        split_sets = partition_validation_test_sets(
            gt_partition_inputs, distractor_partition_inputs
        )
        val_gt_ids = split_sets["val_gt_ids"]
        test_gt_ids = split_sets["test_gt_ids"]
        val_pool_post_ids = split_sets["val_pool_post_ids"]
        test_pool_post_ids = split_sets["test_pool_post_ids"]

        if selected_split in ("val_disjoint", "val_open"):
            active_gt_rows = [gt for gt in gt_rows if gt.id in val_gt_ids]
        elif selected_split in ("test_disjoint", "test_open"):
            active_gt_rows = [gt for gt in gt_rows if gt.id in test_gt_ids]
        else:
            active_gt_rows = list(gt_rows)

        if selected_split == "val_disjoint":
            active_lost_pool = [p for p in embedded_lost_posts if p.id in val_pool_post_ids]
            active_found_pool = [p for p in embedded_found_posts if p.id in val_pool_post_ids]
        elif selected_split == "test_disjoint":
            active_lost_pool = [p for p in embedded_lost_posts if p.id in test_pool_post_ids]
            active_found_pool = [p for p in embedded_found_posts if p.id in test_pool_post_ids]
        else:
            active_lost_pool = embedded_lost_posts
            active_found_pool = embedded_found_posts

        # Bộ nhớ đệm tính điểm 5 thuật toán Nhóm A x 8 tổ hợp Nhóm B (40 cấu hình) giữa mọi cặp (lost_p, found_p)
        pair_cache: dict[tuple[uuid.UUID, uuid.UUID], dict[str, Any]] = {}

        def evaluate_pair(lost_p: Post, found_p: Post) -> dict[str, Any]:
            key = (lost_p.id, found_p.id)
            if key in pair_cache:
                return pair_cache[key]

            l_all = objs_by_post.get(lost_p.id, [])
            f_all = objs_by_post.get(found_p.id, [])
            l_primary = [(o, v) for o, v in l_all if o.is_primary and v is not None]
            f_primary = [(o, v) for o, v in f_all if o.is_primary and v is not None]
            l_vecs = l_primary if l_primary else [(o, v) for o, v in l_all if v is not None]
            f_vecs = f_primary if f_primary else [(o, v) for o, v in f_all if v is not None]

            if not l_vecs or not f_vecs:
                empty_algos = {k: 0.0 for k, _ in MULTI_IMAGE_ALGORITHMS}
                empty_combos = {ck: 0.0 for ck, _ in SIGNAL_COMBINATIONS}
                empty_matrix = {ak: dict(empty_combos) for ak, _ in MULTI_IMAGE_ALGORITHMS}
                empty_res = {
                    **empty_algos,
                    "algo_scores": empty_algos,
                    "combos_by_algo": empty_matrix,
                    "category_score": 0.0,
                    "location_score": None,
                    "time_score": None,
                    "canonical_lost_group": None,
                    "canonical_found_group": None,
                    "best_pair_score": 0.0,
                    "matched_views_count": 0,
                }
                pair_cache[key] = empty_res
                return empty_res

            pair_entries = []
            for lo, lv in l_vecs:
                for fo, fv in f_vecs:
                    if lv is not None and fv is not None:
                        sim = compute_image_score(vec_a=lv, vec_b=fv)
                        pair_entries.append(
                            {
                                "row_id": lo.id,
                                "col_id": fo.id,
                                "similarity": sim,
                                "lost_obj": lo,
                                "found_obj": fo,
                            }
                        )

            vecs_a_only = [v for _, v in l_vecs if v is not None]
            vecs_b_only = [v for _, v in f_vecs if v is not None]

            agg = compute_multi_image_algorithms(
                pair_entries,
                vecs_a=vecs_a_only,
                vecs_b=vecs_b_only,
                algorithm=selected_algo,
            )
            algo_scores = agg["algo_scores"]
            best_entry = agg["best_entry"]
            lo_best: DetectedObject = best_entry["lost_obj"]
            fo_best: DetectedObject = best_entry["found_obj"]

            cat_score = compute_category_score(
                lost_p.category_id,
                found_p.category_id,
                lo_best.label,
                fo_best.label,
                lost_title=lost_p.title,
                found_title=found_p.title,
            )
            loc_score = compute_location_score(lost_p.location_name, found_p.location_name)
            time_score = compute_time_score(
                lost_p.event_time or lost_p.created_at,
                found_p.event_time or found_p.created_at,
            )
            c_lost_grp = resolve_canonical_group(lo_best.label, lost_p.title)
            c_found_grp = resolve_canonical_group(fo_best.label, found_p.title)

            combos_by_algo: dict[str, dict[str, float]] = {}
            for ak, _ in MULTI_IMAGE_ALGORITHMS:
                combos_by_algo[ak] = compute_signal_combinations(
                    image_score=algo_scores[ak],
                    category_score=cat_score,
                    location_score=loc_score,
                    time_score=time_score,
                    canonical_lost_group=c_lost_grp,
                    canonical_found_group=c_found_grp,
                )

            res = {
                **algo_scores,
                "algo_scores": algo_scores,
                "combos_by_algo": combos_by_algo,
                "category_score": float(cat_score),
                "location_score": float(loc_score) if loc_score is not None else None,
                "time_score": float(time_score) if time_score is not None else None,
                "canonical_lost_group": c_lost_grp,
                "canonical_found_group": c_found_grp,
                "best_pair_score": float(agg["best_pair_score"]),
                "matched_views_count": int(agg["matched_views_count"]),
            }
            pair_cache[key] = res
            return res

        # Dữ liệu tích lũy cho 5 thuật toán Nhóm A x 8 tổ hợp Nhóm B (40 cấu hình)
        ranks_l2f_matrix: dict[str, dict[str, list[int | None]]] = {
            ak: {ck: [] for ck, _ in SIGNAL_COMBINATIONS} for ak, _ in MULTI_IMAGE_ALGORITHMS
        }
        ranks_f2l_matrix: dict[str, dict[str, list[int | None]]] = {
            ak: {ck: [] for ck, _ in SIGNAL_COMBINATIONS} for ak, _ in MULTI_IMAGE_ALGORITHMS
        }
        pos_scores_matrix: dict[str, dict[str, list[float]]] = {
            ak: {ck: [] for ck, _ in SIGNAL_COMBINATIONS} for ak, _ in MULTI_IMAGE_ALGORITHMS
        }
        neg_l2f_matrix: dict[str, dict[str, list[float]]] = {
            ak: {ck: [] for ck, _ in SIGNAL_COMBINATIONS} for ak, _ in MULTI_IMAGE_ALGORITHMS
        }
        neg_f2l_matrix: dict[str, dict[str, list[float]]] = {
            ak: {ck: [] for ck, _ in SIGNAL_COMBINATIONS} for ak, _ in MULTI_IMAGE_ALGORITHMS
        }

        pair_details: list[dict[str, Any]] = []
        ready_gt_count = 0
        missing_data_gt_count = 0

        for gt in active_gt_rows:
            pair_num = gt_number_map.get(gt.id, 0)
            pair_split_set = "val" if gt.id in val_gt_ids else "test"
            lost_p = posts_map.get(gt.lost_post_id)
            found_p = posts_map.get(gt.found_post_id)

            if lost_p is None or found_p is None:
                missing_data_gt_count += 1
                continue

            l_objs = objs_by_post.get(lost_p.id, [])
            f_objs = objs_by_post.get(found_p.id, [])
            l_emb_count = sum(1 for _, v in l_objs if v is not None)
            f_emb_count = sum(1 for _, v in f_objs if v is not None)

            is_ready = l_emb_count > 0 and f_emb_count > 0
            if not is_ready:
                missing_data_gt_count += 1
                pair_details.append(
                    {
                        "ground_truth_id": str(gt.id),
                        "pair_number": pair_num,
                        "split_set": pair_split_set,
                        "data_status": "missing_embedding",
                        "notes": gt.notes,
                        "lost_post": {
                            "id": str(lost_p.id),
                            "title": lost_p.title,
                            "category_name": categories_map.get(lost_p.category_id),
                            "location_name": lost_p.location_name,
                            "detected_count": len(l_objs),
                            "embedded_count": l_emb_count,
                        },
                        "found_post": {
                            "id": str(found_p.id),
                            "title": found_p.title,
                            "category_name": categories_map.get(found_p.category_id),
                            "location_name": found_p.location_name,
                            "detected_count": len(f_objs),
                            "embedded_count": f_emb_count,
                        },
                        "rank_lost_to_found": None,
                        "rank_found_to_lost": None,
                        "ranks_by_algo": {},
                        "ranks_by_combo": {},
                        "ranks_matrix": {},
                        "scores": None,
                        "top1_competitor": None,
                        "top1_competitor_f2l": None,
                    }
                )
                continue

            ready_gt_count += 1
            gt_eval = evaluate_pair(lost_p, found_p)

            l2f_candidates_eval = [
                (cand_f, evaluate_pair(lost_p, cand_f)) for cand_f in active_found_pool
            ]
            f2l_candidates_eval = [
                (cand_l, evaluate_pair(cand_l, found_p)) for cand_l in active_lost_pool
            ]

            ranks_matrix_pair: dict[str, dict[str, dict[str, int | None]]] = {}
            top1_comp_l2f_by_combo: dict[str, dict[str, Any] | None] = {}
            top1_comp_f2l_by_combo: dict[str, dict[str, Any] | None] = {}

            for ak, _ in MULTI_IMAGE_ALGORITHMS:
                ranks_matrix_pair[ak] = {}
                for ck, _ in SIGNAL_COMBINATIONS:
                    true_sc = float(gt_eval["combos_by_algo"][ak][ck])
                    pos_scores_matrix[ak][ck].append(true_sc)

                    # Chiều Lost -> Found (Fair Tie-Breaking: không ưu tiên ID đáp án đúng)
                    sorted_l2f = sorted(
                        [
                            (
                                cand_f,
                                ev["combos_by_algo"][ak][ck],
                                ev["algo_scores"][ak],
                            )
                            for cand_f, ev in l2f_candidates_eval
                            if ev["combos_by_algo"][ak][ck] > 0.0
                        ],
                        key=lambda x: (x[1], x[2]),
                        reverse=True,
                    )
                    rk_l2f = next(
                        (
                            idx + 1
                            for idx, (cf, _, _) in enumerate(sorted_l2f)
                            if cf.id == found_p.id
                        ),
                        None,
                    )
                    ranks_l2f_matrix[ak][ck].append(rk_l2f)

                    neg_l2f = [sc for cf, sc, _ in sorted_l2f if cf.id != found_p.id]
                    if neg_l2f:
                        neg_l2f_matrix[ak][ck].append(neg_l2f[0])

                    # Chiều Found -> Lost (Fair Tie-Breaking: không ưu tiên ID đáp án đúng)
                    sorted_f2l = sorted(
                        [
                            (
                                cand_l,
                                ev["combos_by_algo"][ak][ck],
                                ev["algo_scores"][ak],
                            )
                            for cand_l, ev in f2l_candidates_eval
                            if ev["combos_by_algo"][ak][ck] > 0.0
                        ],
                        key=lambda x: (x[1], x[2]),
                        reverse=True,
                    )
                    rk_f2l = next(
                        (
                            idx + 1
                            for idx, (cl, _, _) in enumerate(sorted_f2l)
                            if cl.id == lost_p.id
                        ),
                        None,
                    )
                    ranks_f2l_matrix[ak][ck].append(rk_f2l)

                    neg_f2l = [sc for cl, sc, _ in sorted_f2l if cl.id != lost_p.id]
                    if neg_f2l:
                        neg_f2l_matrix[ak][ck].append(neg_f2l[0])

                    ranks_matrix_pair[ak][ck] = {
                        "lost_to_found": rk_l2f,
                        "found_to_lost": rk_f2l,
                    }

                    if ak == selected_algo:
                        if sorted_l2f and sorted_l2f[0][0].id != found_p.id:
                            comp_p, comp_sc, _ = sorted_l2f[0]
                            top1_comp_l2f_by_combo[ck] = {
                                "id": str(comp_p.id),
                                "title": comp_p.title,
                                "score": round(float(comp_sc), 4),
                            }
                        else:
                            top1_comp_l2f_by_combo[ck] = None

                        if sorted_f2l and sorted_f2l[0][0].id != lost_p.id:
                            comp_lp, comp_lsc, _ = sorted_f2l[0]
                            top1_comp_f2l_by_combo[ck] = {
                                "id": str(comp_lp.id),
                                "title": comp_lp.title,
                                "score": round(float(comp_lsc), 4),
                            }
                        else:
                            top1_comp_f2l_by_combo[ck] = None

            ranks_by_algo_pure = {
                ak: ranks_matrix_pair[ak]["img_only"] for ak, _ in MULTI_IMAGE_ALGORITHMS
            }
            ranks_by_combo_selected = ranks_matrix_pair[selected_algo]

            active_rank_l2f = ranks_matrix_pair[selected_algo][selected_combo]["lost_to_found"]
            active_rank_f2l = ranks_matrix_pair[selected_algo][selected_combo]["found_to_lost"]
            active_total_score = float(gt_eval["combos_by_algo"][selected_algo][selected_combo])
            active_image_score = float(gt_eval["algo_scores"][selected_algo])

            algo_scores_rounded = {k: round(float(v), 4) for k, v in gt_eval["algo_scores"].items()}
            combo_scores_rounded = {
                ck: round(float(v), 4) for ck, v in gt_eval["combos_by_algo"][selected_algo].items()
            }
            matrix_scores_rounded = {
                ak: {ck: round(float(v), 4) for ck, v in gt_eval["combos_by_algo"][ak].items()}
                for ak, _ in MULTI_IMAGE_ALGORITHMS
            }

            pair_details.append(
                {
                    "ground_truth_id": str(gt.id),
                    "pair_number": pair_num,
                    "split_set": pair_split_set,
                    "data_status": "ready",
                    "notes": gt.notes,
                    "lost_post": {
                        "id": str(lost_p.id),
                        "title": lost_p.title,
                        "category_name": categories_map.get(lost_p.category_id),
                        "canonical_group": gt_eval["canonical_lost_group"],
                        "location_name": lost_p.location_name,
                        "detected_count": len(l_objs),
                        "embedded_count": l_emb_count,
                    },
                    "found_post": {
                        "id": str(found_p.id),
                        "title": found_p.title,
                        "category_name": categories_map.get(found_p.category_id),
                        "canonical_group": gt_eval["canonical_found_group"],
                        "location_name": found_p.location_name,
                        "detected_count": len(f_objs),
                        "embedded_count": f_emb_count,
                    },
                    "rank_lost_to_found": active_rank_l2f,
                    "rank_found_to_lost": active_rank_f2l,
                    "ranks_by_algo": ranks_by_algo_pure,
                    "ranks_by_combo": ranks_by_combo_selected,
                    "ranks_matrix": ranks_matrix_pair,
                    "scores": {
                        "total_score": round(active_total_score, 4),
                        "image_score": round(active_image_score, 4),
                        "category_score": round(float(gt_eval["category_score"]), 4),
                        "location_score": (
                            round(float(gt_eval["location_score"]), 4)
                            if gt_eval["location_score"] is not None
                            else None
                        ),
                        "time_score": (
                            round(float(gt_eval["time_score"]), 4)
                            if gt_eval["time_score"] is not None
                            else None
                        ),
                        "selected_algorithm": selected_algo,
                        "selected_combo": selected_combo,
                        "algo_scores": algo_scores_rounded,
                        "combo_scores": combo_scores_rounded,
                        "matrix_scores": matrix_scores_rounded,
                        "best_pair_image_score": round(float(gt_eval["best_pair_score"]), 4),
                        "matched_views_count": int(gt_eval["matched_views_count"]),
                    },
                    "top1_competitor": top1_comp_l2f_by_combo.get(selected_combo),
                    "top1_competitor_f2l": top1_comp_f2l_by_combo.get(selected_combo),
                    "top1_competitor_by_combo": top1_comp_l2f_by_combo,
                    "top1_competitor_f2l_by_combo": top1_comp_f2l_by_combo,
                }
            )

        # 1. Tổng hợp Bảng Nhóm A (5 thuật toán ghép đa ảnh thuần thị giác: img_only)
        ablation_table = []
        for ak, alabel in MULTI_IMAGE_ALGORITHMS:
            m_l2f = compute_ranking_metrics(
                ranks_l2f_matrix[ak]["img_only"],
                positive_scores=pos_scores_matrix[ak]["img_only"],
                hard_negative_scores=neg_l2f_matrix[ak]["img_only"],
            )
            m_f2l = compute_ranking_metrics(
                ranks_f2l_matrix[ak]["img_only"],
                positive_scores=pos_scores_matrix[ak]["img_only"],
                hard_negative_scores=neg_f2l_matrix[ak]["img_only"],
            )
            m_combined = compute_ranking_metrics(
                ranks_l2f_matrix[ak]["img_only"] + ranks_f2l_matrix[ak]["img_only"],
                positive_scores=pos_scores_matrix[ak]["img_only"] * 2,
                hard_negative_scores=neg_l2f_matrix[ak]["img_only"]
                + neg_f2l_matrix[ak]["img_only"],
            )
            ablation_table.append(
                {
                    "config_key": ak,
                    "config_name": alabel,
                    "lost_to_found": m_l2f,
                    "found_to_lost": m_f2l,
                    "bidirectional": m_combined,
                }
            )

        best_algo_row = max(
            ablation_table,
            key=lambda row: (
                row["bidirectional"]["mrr"],
                row["bidirectional"]["hit_at_1"],
                row["bidirectional"]["hit_at_3"],
                row["bidirectional"]["ndcg_at_5"],
                row["bidirectional"]["score_gap"],
            ),
        )
        for row in ablation_table:
            row["is_best"] = row["config_key"] == best_algo_row["config_key"]

        # 2. Tổng hợp Bảng Nhóm B (8 tổ hợp tín hiệu cho TỪNG thuật toán trong 5 thuật toán Nhóm A)
        group_b_by_algorithm: dict[str, list[dict[str, Any]]] = {}
        for ak, _ in MULTI_IMAGE_ALGORITHMS:
            combo_rows = []
            for ck, clabel in SIGNAL_COMBINATIONS:
                m_l2f = compute_ranking_metrics(
                    ranks_l2f_matrix[ak][ck],
                    positive_scores=pos_scores_matrix[ak][ck],
                    hard_negative_scores=neg_l2f_matrix[ak][ck],
                )
                m_f2l = compute_ranking_metrics(
                    ranks_f2l_matrix[ak][ck],
                    positive_scores=pos_scores_matrix[ak][ck],
                    hard_negative_scores=neg_f2l_matrix[ak][ck],
                )
                m_combined = compute_ranking_metrics(
                    ranks_l2f_matrix[ak][ck] + ranks_f2l_matrix[ak][ck],
                    positive_scores=pos_scores_matrix[ak][ck] * 2,
                    hard_negative_scores=neg_l2f_matrix[ak][ck] + neg_f2l_matrix[ak][ck],
                )
                combo_rows.append(
                    {
                        "combo_key": ck,
                        "combo_name": clabel,
                        "lost_to_found": m_l2f,
                        "found_to_lost": m_f2l,
                        "bidirectional": m_combined,
                    }
                )

            best_combo_row = max(
                combo_rows,
                key=lambda r: (
                    r["bidirectional"]["mrr"],
                    r["bidirectional"]["hit_at_1"],
                    r["bidirectional"]["hit_at_3"],
                    r["bidirectional"]["ndcg_at_5"],
                    r["bidirectional"]["score_gap"],
                ),
            )
            for r in combo_rows:
                r["is_best"] = r["combo_key"] == best_combo_row["combo_key"]

            group_b_by_algorithm[ak] = combo_rows

        active_group_b_table = group_b_by_algorithm[selected_algo]
        active_combo_entry = next(
            (r for r in active_group_b_table if r["combo_key"] == selected_combo),
            active_group_b_table[-1],
        )

        return {
            "summary": {
                "total_ground_truths": len(active_gt_rows),
                "total_ground_truths_in_db": len(gt_rows),
                "ready_pairs": ready_gt_count,
                "missing_data_pairs": missing_data_gt_count,
                "candidate_lost_posts_pool": len(active_lost_pool),
                "candidate_found_posts_pool": len(active_found_pool),
                "active_algorithm": selected_algo,
                "active_combo": selected_combo,
                "split_mode": selected_split,
                "split_name": EVALUATION_SPLIT_NAMES.get(selected_split, selected_split),
                "val_pairs_total": len(val_gt_ids),
                "test_pairs_total": len(test_gt_ids),
                "val_pool_size": len(val_pool_post_ids),
                "test_pool_size": len(test_pool_post_ids),
                "disjoint_pool_overlap": len(val_pool_post_ids & test_pool_post_ids),
                "best_algorithm_key": best_algo_row["config_key"],
                "best_algorithm_name": best_algo_row["config_name"],
            },
            "metrics_lost_to_found": active_combo_entry["lost_to_found"],
            "metrics_found_to_lost": active_combo_entry["found_to_lost"],
            "metrics_bidirectional": active_combo_entry["bidirectional"],
            "ablation_study": ablation_table,
            "group_b_study": active_group_b_table,
            "group_b_by_algorithm": group_b_by_algorithm,
            "pair_details": pair_details,
        }


evaluation_service = EvaluationService()
