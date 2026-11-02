import logging
import math
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.ai.matching.scorer import (
    aggregate_multi_image_scores,
    compute_category_score,
    compute_image_score,
    compute_match_scores,
    resolve_canonical_group,
)
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.enums import PostTypeEnum
from app.models.ground_truth import GroundTruth
from app.models.object_embedding import ObjectEmbedding
from app.models.post import Post

logger = logging.getLogger(__name__)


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

    mrr_sum = sum((1.0 / r) for r in ranks if r is not None and r >= 1)
    ndcg5_sum = sum((1.0 / math.log2(r + 1.0)) for r in ranks if r is not None and 1 <= r <= 5)
    ndcg10_sum = sum((1.0 / math.log2(r + 1.0)) for r in ranks if r is not None and 1 <= r <= 10)

    mean_pos = sum(positive_scores) / len(positive_scores) if positive_scores else 0.0
    mean_neg = (
        sum(hard_negative_scores) / len(hard_negative_scores) if hard_negative_scores else 0.0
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
        "mrr": round(mrr_sum / total, 4),
        "ndcg_at_5": round(ndcg5_sum / total, 4),
        "ndcg_at_10": round(ndcg10_sum / total, 4),
        "mean_positive_score": round(mean_pos, 4),
        "mean_hard_negative_score": round(mean_neg, 4),
        "score_gap": round(mean_pos - mean_neg, 4),
    }


class EvaluationService:
    """
    Đánh giá định lượng toàn diện hệ thống Matching dựa trên bảng ground_truths:
    1. Kiểm tra độ sẵn sàng dữ liệu (Data Readiness Audit).
    2. Đánh giá chiều Lost -> Found, chiều Found -> Lost và Trung bình 2 chiều.
    3. Thực nghiệm Ablation Study so sánh 4 cấu hình công thức.
    4. Phân tích chi tiết từng cặp trong ground_truths (Rank, Điểm 4 chỉ số, Đối thủ cạnh tranh).
    """

    def evaluate_ground_truths(self, db: Session) -> dict[str, Any]:
        gt_rows = db.query(GroundTruth).order_by(GroundTruth.created_at.asc()).all()

        # Tải toàn bộ bài đăng, danh mục, detected_objects và embeddings trong 1 lần truy vấn
        all_posts = db.query(Post).all()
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

        # Tập bài đăng ứng viên theo từng loại (chỉ lấy các bài đã có ít nhất 1 vector CLIP)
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

        # Bộ nhớ đệm tính điểm giữa mọi cặp (lost_post_id, found_post_id) theo 4 cấu hình Ablation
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
                empty_res = {
                    "c1_baseline": 0.0,
                    "c2_multi_image": 0.0,
                    "c3_image_category": 0.0,
                    "c4_full": 0.0,
                    "breakdown": {
                        "total_score": 0.0,
                        "image_score": 0.0,
                        "best_pair_image_score": 0.0,
                        "matched_views_count": 0,
                        "category_score": 0.0,
                        "location_score": None,
                        "time_score": None,
                        "active_weights_sum": 0.85,
                        "canonical_lost_group": resolve_canonical_group(None, lost_p.title),
                        "canonical_found_group": resolve_canonical_group(None, found_p.title),
                    },
                }
                pair_cache[key] = empty_res
                return empty_res

            pair_entries = []
            for lo, lv in l_vecs:
                for fo, fv in f_vecs:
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

            agg = aggregate_multi_image_scores(pair_entries)
            best_entry = agg["best_entry"]
            best_lo: DetectedObject = best_entry["lost_obj"]
            best_fo: DetectedObject = best_entry["found_obj"]

            s1_raw = float(agg["best_pair_score"])
            img_multi = float(agg["image_score"])

            cat_score = compute_category_score(
                lost_p.category_id,
                found_p.category_id,
                best_lo.label,
                best_fo.label,
                lost_title=lost_p.title,
                found_title=found_p.title,
            )

            full_breakdown = compute_match_scores(
                aggregated_image_score=img_multi,
                best_pair_image_score=s1_raw,
                matched_views_count=agg["matched_views_count"],
                lost_category_id=lost_p.category_id,
                found_category_id=found_p.category_id,
                lost_label=best_lo.label,
                found_label=best_fo.label,
                lost_title=lost_p.title,
                found_title=found_p.title,
                lost_location=lost_p.location_name,
                found_location=found_p.location_name,
                lost_event_time=lost_p.event_time,
                found_event_time=found_p.event_time,
            )

            # Cấu hình 1: Baseline (Chỉ lấy max Cosine 1-1, không gộp, không lọc nhóm)
            c1_score = s1_raw
            # Cấu hình 2: Multi-Image (Gộp ma trận ảnh N x M)
            c2_score = img_multi
            # Cấu hình 3: Image + Category (Áp dụng Semantic Gate: nếu cat_score == 0 thì = 0)
            c3_score = (0.60 * img_multi + 0.25 * cat_score) / 0.85 if cat_score > 0.0 else 0.0
            # Cấu hình 4: Full 4 chỉ số (Áp dụng Semantic Gate)
            c4_score = float(full_breakdown["total_score"]) if cat_score > 0.0 else 0.0

            res = {
                "c1_baseline": c1_score,
                "c2_multi_image": c2_score,
                "c3_image_category": c3_score,
                "c4_full": c4_score,
                "breakdown": full_breakdown,
            }
            pair_cache[key] = res
            return res

        # Danh sách lưu thứ hạng cho 4 cấu hình Ablation
        ablation_keys = [
            ("c1_baseline", "1. Baseline (Chỉ Cosine Ảnh 1-1)"),
            ("c2_multi_image", "2. + Gộp Bài Nhiều Ảnh (Multi-Image Bipartite)"),
            ("c3_image_category", "3. + Nhóm Đồ Vật ITEM_RULES (Image + Category)"),
            ("c4_full", "4. Full Model Đề Xuất (Đủ 4 Chỉ Số)"),
        ]

        ranks_l2f_by_cfg: dict[str, list[int | None]] = {k: [] for k, _ in ablation_keys}
        ranks_f2l_by_cfg: dict[str, list[int | None]] = {k: [] for k, _ in ablation_keys}
        pos_scores_by_cfg: dict[str, list[float]] = {k: [] for k, _ in ablation_keys}
        neg_scores_by_cfg: dict[str, list[float]] = {k: [] for k, _ in ablation_keys}

        pair_details: list[dict[str, Any]] = []
        ready_gt_count = 0
        missing_data_gt_count = 0

        for gt in gt_rows:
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
                        "data_status": "missing_embedding",
                        "notes": gt.notes,
                        "lost_post": {
                            "id": str(lost_p.id),
                            "title": lost_p.title,
                            "category_name": categories_map.get(lost_p.category_id),
                            "canonical_group": resolve_canonical_group(None, lost_p.title),
                            "location_name": lost_p.location_name,
                            "detected_count": len(l_objs),
                            "embedded_count": l_emb_count,
                        },
                        "found_post": {
                            "id": str(found_p.id),
                            "title": found_p.title,
                            "category_name": categories_map.get(found_p.category_id),
                            "canonical_group": resolve_canonical_group(None, found_p.title),
                            "location_name": found_p.location_name,
                            "detected_count": len(f_objs),
                            "embedded_count": f_emb_count,
                        },
                        "rank_lost_to_found": None,
                        "rank_found_to_lost": None,
                        "scores": None,
                        "top1_competitor": None,
                    }
                )
                continue

            ready_gt_count += 1
            gt_eval = evaluate_pair(lost_p, found_p)

            # Đánh giá chiều Lost -> Found cho từng cấu hình
            l2f_candidates_eval = [
                (cand_f, evaluate_pair(lost_p, cand_f)) for cand_f in embedded_found_posts
            ]
            # Đánh giá chiều Found -> Lost cho từng cấu hình
            f2l_candidates_eval = [
                (cand_l, evaluate_pair(cand_l, found_p)) for cand_l in embedded_lost_posts
            ]

            full_rank_l2f: int | None = None
            full_rank_f2l: int | None = None
            top1_competitor_info: dict[str, Any] | None = None

            for cfg_key, _ in ablation_keys:
                true_score = float(gt_eval[cfg_key])
                pos_scores_by_cfg[cfg_key].append(true_score)

                # Chiều Lost -> Found
                sorted_l2f = sorted(
                    [
                        (cand_f, ev[cfg_key])
                        for cand_f, ev in l2f_candidates_eval
                        if ev[cfg_key] > 0.0
                    ],
                    key=lambda x: (x[1], 1 if x[0].id == found_p.id else 0),
                    reverse=True,
                )
                rank_l2f = next(
                    (idx + 1 for idx, (cf, _) in enumerate(sorted_l2f) if cf.id == found_p.id),
                    None,
                )
                ranks_l2f_by_cfg[cfg_key].append(rank_l2f)

                neg_l2f = [sc for cf, sc in sorted_l2f if cf.id != found_p.id]
                if neg_l2f:
                    neg_scores_by_cfg[cfg_key].append(neg_l2f[0])

                # Chiều Found -> Lost
                sorted_f2l = sorted(
                    [
                        (cand_l, ev[cfg_key])
                        for cand_l, ev in f2l_candidates_eval
                        if ev[cfg_key] > 0.0
                    ],
                    key=lambda x: (x[1], 1 if x[0].id == lost_p.id else 0),
                    reverse=True,
                )
                rank_f2l = next(
                    (idx + 1 for idx, (cl, _) in enumerate(sorted_f2l) if cl.id == lost_p.id),
                    None,
                )
                ranks_f2l_by_cfg[cfg_key].append(rank_f2l)

                if cfg_key == "c4_full":
                    full_rank_l2f = rank_l2f
                    full_rank_f2l = rank_f2l
                    if sorted_l2f and sorted_l2f[0][0].id != found_p.id:
                        comp_post, comp_score = sorted_l2f[0]
                        top1_competitor_info = {
                            "id": str(comp_post.id),
                            "title": comp_post.title,
                            "score": round(float(comp_score), 4),
                        }

            bd = gt_eval["breakdown"]
            pair_details.append(
                {
                    "ground_truth_id": str(gt.id),
                    "data_status": "ready",
                    "notes": gt.notes,
                    "lost_post": {
                        "id": str(lost_p.id),
                        "title": lost_p.title,
                        "category_name": categories_map.get(lost_p.category_id),
                        "canonical_group": bd["canonical_lost_group"],
                        "location_name": lost_p.location_name,
                        "detected_count": len(l_objs),
                        "embedded_count": l_emb_count,
                    },
                    "found_post": {
                        "id": str(found_p.id),
                        "title": found_p.title,
                        "category_name": categories_map.get(found_p.category_id),
                        "canonical_group": bd["canonical_found_group"],
                        "location_name": found_p.location_name,
                        "detected_count": len(f_objs),
                        "embedded_count": f_emb_count,
                    },
                    "rank_lost_to_found": full_rank_l2f,
                    "rank_found_to_lost": full_rank_f2l,
                    "scores": {
                        "total_score": round(float(bd["total_score"]), 4),
                        "image_score": round(float(bd["image_score"]), 4),
                        "best_pair_image_score": round(float(bd["best_pair_image_score"]), 4),
                        "matched_views_count": int(bd["matched_views_count"]),
                        "category_score": round(float(bd["category_score"]), 4),
                        "location_score": round(float(bd["location_score"]), 4)
                        if bd["location_score"] is not None
                        else None,
                        "time_score": round(float(bd["time_score"]), 4)
                        if bd["time_score"] is not None
                        else None,
                        "active_weights_sum": bd["active_weights_sum"],
                        "canonical_lost_group": bd["canonical_lost_group"],
                        "canonical_found_group": bd["canonical_found_group"],
                    },
                    "top1_competitor": top1_competitor_info,
                }
            )

        # Tổng hợp bảng Ablation Study (Chiều chính Lost -> Found và Trung bình 2 chiều)
        ablation_table = []
        for cfg_key, cfg_label in ablation_keys:
            m_l2f = compute_ranking_metrics(
                ranks_l2f_by_cfg[cfg_key],
                positive_scores=pos_scores_by_cfg[cfg_key],
                hard_negative_scores=neg_scores_by_cfg[cfg_key],
            )
            m_f2l = compute_ranking_metrics(
                ranks_f2l_by_cfg[cfg_key],
                positive_scores=pos_scores_by_cfg[cfg_key],
                hard_negative_scores=neg_scores_by_cfg[cfg_key],
            )
            m_combined = compute_ranking_metrics(
                ranks_l2f_by_cfg[cfg_key] + ranks_f2l_by_cfg[cfg_key],
                positive_scores=pos_scores_by_cfg[cfg_key],
                hard_negative_scores=neg_scores_by_cfg[cfg_key],
            )
            ablation_table.append(
                {
                    "config_key": cfg_key,
                    "config_name": cfg_label,
                    "lost_to_found": m_l2f,
                    "found_to_lost": m_f2l,
                    "bidirectional": m_combined,
                }
            )

        # Kết quả của mô hình đề xuất đầy đủ (c4_full)
        full_entry = ablation_table[-1]

        return {
            "summary": {
                "total_ground_truths": len(gt_rows),
                "ready_pairs": ready_gt_count,
                "missing_data_pairs": missing_data_gt_count,
                "candidate_lost_posts_pool": len(embedded_lost_posts),
                "candidate_found_posts_pool": len(embedded_found_posts),
            },
            "metrics_lost_to_found": full_entry["lost_to_found"],
            "metrics_found_to_lost": full_entry["found_to_lost"],
            "metrics_bidirectional": full_entry["bidirectional"],
            "ablation_study": ablation_table,
            "pair_details": pair_details,
        }


evaluation_service = EvaluationService()
