import logging
import uuid
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.ai.matching.scorer import (
    DEFAULT_ROUTE_RADIUS_METERS,
    VALID_MULTI_IMAGE_ALGORITHMS,
    apply_card_ocr_adjustment,
    compute_card_ocr_score,
    compute_image_score,
    compute_multi_image_algorithms,
    evaluate_route_match,
)
from app.ai.ocr.card_parser import extract_card_info_from_post_text
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum
from app.models.match_result import MatchResult
from app.models.object_embedding import ObjectEmbedding
from app.models.post import Post
from app.models.post_image import PostImage
from app.repositories.card_ocr_repo import card_ocr_repo
from app.repositories.detected_object_repo import detected_object_repo
from app.repositories.match_result_repo import match_result_repo

logger = logging.getLogger(__name__)


class MatchingService:
    """
    Bước 4 của pipeline (Ngay sau bước trích xuất vector CLIP 512D và chuẩn hóa L2):
    - So sánh trực tiếp tập vector đã chuẩn hóa L2 của bài đăng Lost (N ảnh) và Found (M ảnh).
    - Hỗ trợ thử nghiệm và đối sánh 5 thuật toán ghép đa ảnh (Nhóm A):
      1. max_cosine (Max Cosine 1-1)
      2. mean_embedding (Mean Embedding / Centroid Cosine)
      3. topk_average (Top-K Average)
      4. greedy_bipartite (Greedy Bipartite - Trung bình các cặp độc lập)
      5. greedy_bipartite_bonus (Greedy Bipartite có Consensus Bonus)
    - Ở giai đoạn này: total_score = image_score (thuần thị giác từ vector L2 CLIP, chưa trộn Category/Location/Time).
    """

    def _resolve_post_card_ocr(
        self,
        post: Post,
        ocr_by_post: dict[uuid.UUID, list[Any]],
    ) -> Any | None:
        """Ưu tiên bản ghi CardOCRResult từ ảnh (có độ tin cậy cao nhất); nếu chưa có thì bóc tách từ title/description."""
        recs = ocr_by_post.get(post.id, [])
        if recs:
            best = max(
                recs,
                key=lambda r: (
                    1 if (r.card_number_hash or r.holder_name_norm) else 0,
                    float(r.ocr_confidence or 0.0),
                ),
            )
            return best
        return extract_card_info_from_post_text(post.title, post.description)

    def _get_post_embedded_objects(
        self,
        db: Session,
        post_id: uuid.UUID,
    ) -> list[tuple[DetectedObject, list[float]]]:
        rows = (
            db.query(DetectedObject, ObjectEmbedding)
            .join(ObjectEmbedding, ObjectEmbedding.object_id == DetectedObject.id)
            .filter(
                DetectedObject.post_id == post_id,
                ObjectEmbedding.image_embedding.isnot(None),
            )
            .all()
        )
        all_pairs = [(obj, [float(x) for x in emb.image_embedding]) for obj, emb in rows]
        primary_pairs = [(obj, vec) for obj, vec in all_pairs if obj.is_primary]
        return primary_pairs if primary_pairs else all_pairs

    def match_post(
        self,
        db: Session,
        post_id: uuid.UUID,
        *,
        top_k: int = 10,
        min_score: float = 0.30,
        algorithm: str = "greedy_bipartite_bonus",
    ) -> dict[str, Any]:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")

        selected_algo = (
            algorithm if algorithm in VALID_MULTI_IMAGE_ALGORITHMS else "greedy_bipartite_bonus"
        )
        target_post_type = (
            PostTypeEnum.found if post.post_type == PostTypeEnum.lost else PostTypeEnum.lost
        )

        all_objects = detected_object_repo.get_by_post_id(db, post.id)
        src_objs_vecs = self._get_post_embedded_objects(db, post.id)
        embedded_source_count = len(src_objs_vecs)

        if not src_objs_vecs:
            return {
                "post_id": str(post.id),
                "post_type": post.post_type,
                "algorithm": selected_algo,
                "source_objects_total": len(all_objects),
                "source_objects_embedded": 0,
                "matches_created": 0,
                "matches_updated": 0,
            }

        # Bước 1: Lấy tất cả bài đăng đối ứng đang active có vector L2 CLIP trong 1 query
        cand_rows = (
            db.query(DetectedObject, Post, ObjectEmbedding)
            .join(Post, Post.id == DetectedObject.post_id)
            .join(ObjectEmbedding, ObjectEmbedding.object_id == DetectedObject.id)
            .filter(
                Post.post_type == target_post_type,
                Post.status == PostStatusEnum.active,
                Post.id != post.id,
                ObjectEmbedding.image_embedding.isnot(None),
            )
            .all()
        )

        cand_posts_map: dict[uuid.UUID, Post] = {}
        cand_objs_by_post: dict[uuid.UUID, list[tuple[DetectedObject, list[float]]]] = {}
        for c_obj, c_post, c_emb in cand_rows:
            cand_posts_map[c_post.id] = c_post
            cand_objs_by_post.setdefault(c_post.id, []).append(
                (c_obj, [float(x) for x in c_emb.image_embedding])
            )

        # Bước 2: Tính ma trận N x M từ các vector L2 và chạy thuật toán Nhóm A được chọn + đối sánh OCR thẻ
        all_post_ids_for_ocr = list(cand_posts_map.keys()) + [post.id]
        ocr_by_post = card_ocr_repo.get_by_post_ids(db, all_post_ids_for_ocr)
        src_card_ocr = self._resolve_post_card_ocr(post, ocr_by_post)

        src_vecs_only = [v for _, v in src_objs_vecs]
        scored_post_candidates: list[
            tuple[Post, DetectedObject, DetectedObject, dict[str, Any]]
        ] = []

        for cand_post_id, cand_post in cand_posts_map.items():
            c_all = cand_objs_by_post.get(cand_post_id, [])
            c_primary = [(o, v) for o, v in c_all if o.is_primary]
            cand_objs_vecs = c_primary if c_primary else c_all
            if not cand_objs_vecs:
                continue

            cand_vecs_only = [v for _, v in cand_objs_vecs]
            pair_entries = []
            for s_obj, s_vec in src_objs_vecs:
                for c_obj, c_vec in cand_objs_vecs:
                    sim = compute_image_score(vec_a=s_vec, vec_b=c_vec)
                    pair_entries.append(
                        {
                            "row_id": s_obj.id,
                            "col_id": c_obj.id,
                            "similarity": sim,
                            "src_obj": s_obj,
                            "cand_obj": c_obj,
                        }
                    )

            agg = compute_multi_image_algorithms(
                pair_entries,
                vecs_a=src_vecs_only,
                vecs_b=cand_vecs_only,
                algorithm=selected_algo,
            )
            best_entry = agg["best_entry"]
            if best_entry is None:
                continue

            best_src_obj: DetectedObject = best_entry["src_obj"]
            best_cand_obj: DetectedObject = best_entry["cand_obj"]

            if post.post_type == PostTypeEnum.lost:
                lost_obj, found_obj = best_src_obj, best_cand_obj
            else:
                lost_obj, found_obj = best_cand_obj, best_src_obj

            img_score = float(agg["image_score"])
            cand_card_ocr = self._resolve_post_card_ocr(cand_post, ocr_by_post)
            ocr_eval = compute_card_ocr_score(src_card_ocr, cand_card_ocr)
            final_score = apply_card_ocr_adjustment(img_score, ocr_eval)

            if final_score >= min_score:
                scored_post_candidates.append(
                    (
                        cand_post,
                        lost_obj,
                        found_obj,
                        {
                            "total_score": final_score,
                            "image_score": img_score,
                            "algo_scores": agg["algo_scores"],
                        },
                    )
                )

        # Bước 3: Sắp xếp giảm dần theo điểm của thuật toán được chọn và lưu Top-K trong 1 batch
        scored_post_candidates.sort(key=lambda item: item[3]["total_score"], reverse=True)

        existing_rows = (
            db.query(MatchResult)
            .filter(
                or_(
                    MatchResult.lost_post_id == post.id,
                    MatchResult.found_post_id == post.id,
                )
            )
            .all()
        )
        existing_by_pair: dict[tuple[uuid.UUID, uuid.UUID], list[MatchResult]] = {}
        for r in existing_rows:
            if r.lost_post_id and r.found_post_id:
                existing_by_pair.setdefault((r.lost_post_id, r.found_post_id), []).append(r)

        created_count = 0
        updated_count = 0
        kept_match_ids: set[uuid.UUID] = set()

        for cand_post, lost_obj, found_obj, scores in scored_post_candidates[:top_k]:
            if post.post_type == PostTypeEnum.lost:
                lost_post_id, found_post_id = post.id, cand_post.id
            else:
                lost_post_id, found_post_id = cand_post.id, post.id

            pair_key = (lost_post_id, found_post_id)
            existing_list = existing_by_pair.get(pair_key, [])
            if existing_list:
                existing_list.sort(key=lambda r: 0 if r.status != MatchStatusEnum.pending else 1)
                primary_rec = existing_list[0]
                for extra in existing_list[1:]:
                    db.delete(extra)
                primary_rec.lost_object_id = lost_obj.id
                primary_rec.found_object_id = found_obj.id
                primary_rec.total_score = scores["total_score"]
                primary_rec.image_score = scores["image_score"]
                primary_rec.category_score = 0.0
                kept_match_ids.add(primary_rec.id)
                updated_count += 1
            else:
                new_rec = MatchResult(
                    lost_post_id=lost_post_id,
                    found_post_id=found_post_id,
                    lost_object_id=lost_obj.id,
                    found_object_id=found_obj.id,
                    total_score=scores["total_score"],
                    image_score=scores["image_score"],
                    category_score=0.0,
                    status=MatchStatusEnum.pending,
                )
                db.add(new_rec)
                created_count += 1

        for rec in existing_rows:
            if rec.status == MatchStatusEnum.pending and rec.id not in kept_match_ids:
                db.delete(rec)

        db.commit()
        return {
            "post_id": str(post.id),
            "post_type": post.post_type,
            "algorithm": selected_algo,
            "source_objects_total": len(all_objects),
            "source_objects_embedded": embedded_source_count,
            "matches_created": created_count,
            "matches_updated": updated_count,
        }

    def match_post_safely(
        self,
        db: Session,
        post_id: uuid.UUID,
        *,
        top_k: int = 10,
        min_score: float = 0.30,
        algorithm: str = "greedy_bipartite_bonus",
    ) -> dict[str, Any]:
        try:
            return self.match_post(
                db, post_id, top_k=top_k, min_score=min_score, algorithm=algorithm
            )
        except Exception as err:
            db.rollback()
            logger.error("Failed to match post %s: %s", post_id, err)
            return {
                "post_id": str(post_id),
                "post_type": "unknown",
                "algorithm": algorithm,
                "source_objects_total": 0,
                "source_objects_embedded": 0,
                "matches_created": 0,
                "matches_updated": 0,
            }

    def backfill_matches(
        self,
        db: Session,
        *,
        limit_posts: int = 200,
        top_k: int = 10,
        min_score: float = 0.30,
        algorithm: str = "greedy_bipartite_bonus",
    ) -> dict[str, Any]:
        """
        Tối ưu hóa Batch In-Memory: Tải toàn bộ bài đăng active + vector L2 CLIP trong 1 truy vấn,
        tính toán điểm theo thuật toán Nhóm A được chọn và đồng bộ vào bảng match_results trong 1 transaction.
        """
        selected_algo = (
            algorithm if algorithm in VALID_MULTI_IMAGE_ALGORITHMS else "greedy_bipartite_bonus"
        )

        rows = (
            db.query(DetectedObject, Post, ObjectEmbedding)
            .join(Post, Post.id == DetectedObject.post_id)
            .join(ObjectEmbedding, ObjectEmbedding.object_id == DetectedObject.id)
            .filter(
                Post.status == PostStatusEnum.active,
                ObjectEmbedding.image_embedding.isnot(None),
            )
            .all()
        )

        posts_map: dict[uuid.UUID, Post] = {}
        objs_by_post: dict[uuid.UUID, list[tuple[DetectedObject, list[float]]]] = {}
        for obj, post, emb in rows:
            posts_map[post.id] = post
            objs_by_post.setdefault(post.id, []).append(
                (obj, [float(x) for x in emb.image_embedding])
            )

        lost_posts = [p for p in posts_map.values() if p.post_type == PostTypeEnum.lost]
        found_posts = [p for p in posts_map.values() if p.post_type == PostTypeEnum.found]

        # Tải sẵn toàn bộ MatchResult hiện có để upsert nhanh trong bộ nhớ
        existing_all = db.query(MatchResult).all()
        existing_by_pair: dict[tuple[uuid.UUID, uuid.UUID], list[MatchResult]] = {}
        for r in existing_all:
            if r.lost_post_id and r.found_post_id:
                existing_by_pair.setdefault((r.lost_post_id, r.found_post_id), []).append(r)

        # Tính điểm cho mọi cặp (lost_post, found_post)
        pair_eval_cache: dict[tuple[uuid.UUID, uuid.UUID], dict[str, Any]] = {}
        for lp in lost_posts:
            l_all = objs_by_post.get(lp.id, [])
            l_prim = [(o, v) for o, v in l_all if o.is_primary]
            l_vecs = l_prim if l_prim else l_all
            l_vecs_only = [v for _, v in l_vecs]

            for fp in found_posts:
                f_all = objs_by_post.get(fp.id, [])
                f_prim = [(o, v) for o, v in f_all if o.is_primary]
                f_vecs = f_prim if f_prim else f_all
                f_vecs_only = [v for _, v in f_vecs]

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
                agg = compute_multi_image_algorithms(
                    pair_entries,
                    vecs_a=l_vecs_only,
                    vecs_b=f_vecs_only,
                    algorithm=selected_algo,
                )
                if agg["best_entry"] is not None:
                    pair_eval_cache[(lp.id, fp.id)] = agg

        # Chọn các cặp nằm trong Top-K của mỗi bài Lost hoặc mỗi bài Found
        selected_pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
        for lp in lost_posts[:limit_posts]:
            cands = [
                (fp.id, pair_eval_cache[(lp.id, fp.id)]["image_score"])
                for fp in found_posts
                if (lp.id, fp.id) in pair_eval_cache
                and pair_eval_cache[(lp.id, fp.id)]["image_score"] >= min_score
            ]
            cands.sort(key=lambda x: x[1], reverse=True)
            for fp_id, _ in cands[:top_k]:
                selected_pairs.add((lp.id, fp_id))

        for fp in found_posts[:limit_posts]:
            cands = [
                (lp.id, pair_eval_cache[(lp.id, fp.id)]["image_score"])
                for lp in lost_posts
                if (lp.id, fp.id) in pair_eval_cache
                and pair_eval_cache[(lp.id, fp.id)]["image_score"] >= min_score
            ]
            cands.sort(key=lambda x: x[1], reverse=True)
            for lp_id, _ in cands[:top_k]:
                selected_pairs.add((lp_id, fp.id))

        total_created = 0
        total_updated = 0
        kept_ids: set[uuid.UUID] = set()

        for lp_id, fp_id in selected_pairs:
            agg = pair_eval_cache[(lp_id, fp_id)]
            best_entry = agg["best_entry"]
            lost_obj: DetectedObject = best_entry["lost_obj"]
            found_obj: DetectedObject = best_entry["found_obj"]
            score_val = float(agg["image_score"])

            existing_list = existing_by_pair.get((lp_id, fp_id), [])
            if existing_list:
                existing_list.sort(key=lambda r: 0 if r.status != MatchStatusEnum.pending else 1)
                primary_rec = existing_list[0]
                for extra in existing_list[1:]:
                    db.delete(extra)
                primary_rec.lost_object_id = lost_obj.id
                primary_rec.found_object_id = found_obj.id
                primary_rec.total_score = score_val
                primary_rec.image_score = score_val
                primary_rec.category_score = 0.0
                kept_ids.add(primary_rec.id)
                total_updated += 1
            else:
                new_rec = MatchResult(
                    lost_post_id=lp_id,
                    found_post_id=fp_id,
                    lost_object_id=lost_obj.id,
                    found_object_id=found_obj.id,
                    total_score=score_val,
                    image_score=score_val,
                    category_score=0.0,
                    status=MatchStatusEnum.pending,
                )
                db.add(new_rec)
                total_created += 1

        # Xóa các bản ghi pending cũ không còn nằm trong selected_pairs
        for rec in existing_all:
            if rec.status == MatchStatusEnum.pending and rec.id not in kept_ids:
                db.delete(rec)

        db.commit()
        return {
            "posts_processed": min(len(posts_map), limit_posts),
            "matches_created": total_created,
            "matches_updated": total_updated,
        }

    def get_post_matches(
        self,
        db: Session,
        post_id: uuid.UUID,
        *,
        min_score: float = 0.0,
        limit: int = 20,
        algorithm: str = "greedy_bipartite_bonus",
    ) -> dict[str, Any]:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")

        selected_algo = (
            algorithm if algorithm in VALID_MULTI_IMAGE_ALGORITHMS else "greedy_bipartite_bonus"
        )

        records = (
            db.query(MatchResult)
            .filter(
                or_(
                    MatchResult.lost_post_id == post.id,
                    MatchResult.found_post_id == post.id,
                )
            )
            .order_by(MatchResult.total_score.desc())
            .all()
        )
        if not records:
            return {
                "post_id": str(post.id),
                "post_type": post.post_type,
                "total": 0,
                "items": [],
            }

        is_source_lost = post.post_type == PostTypeEnum.lost
        deduped_records: list[MatchResult] = []
        seen_counterparts: set[uuid.UUID] = set()
        for r in records:
            cp_id = r.found_post_id if is_source_lost else r.lost_post_id
            if cp_id is None or cp_id in seen_counterparts:
                continue
            seen_counterparts.add(cp_id)
            deduped_records.append(r)

        cand_post_ids = list(seen_counterparts)

        cand_posts_map = {p.id: p for p in db.query(Post).filter(Post.id.in_(cand_post_ids)).all()}
        cat_ids = {p.category_id for p in cand_posts_map.values() if p.category_id is not None}
        if post.category_id:
            cat_ids.add(post.category_id)
        categories_map = (
            {c.id: c for c in db.query(Category).filter(Category.id.in_(cat_ids)).all()}
            if cat_ids
            else {}
        )

        all_images = (
            db.query(PostImage)
            .filter(PostImage.post_id.in_(cand_post_ids))
            .order_by(PostImage.is_primary.desc(), PostImage.display_order.asc())
            .all()
        )
        images_by_post: dict[uuid.UUID, list[PostImage]] = {}
        for img in all_images:
            images_by_post.setdefault(img.post_id, []).append(img)

        all_involved_post_ids = list(set(cand_post_ids) | {post.id})
        all_objs_with_emb = (
            db.query(DetectedObject, ObjectEmbedding)
            .outerjoin(ObjectEmbedding, ObjectEmbedding.object_id == DetectedObject.id)
            .filter(DetectedObject.post_id.in_(all_involved_post_ids))
            .all()
        )
        objs_by_id: dict[uuid.UUID, DetectedObject] = {}
        objs_by_post: dict[uuid.UUID, list[tuple[DetectedObject, list[float] | None]]] = {}
        for obj, emb in all_objs_with_emb:
            objs_by_id[obj.id] = obj
            vec = (
                [float(x) for x in emb.image_embedding]
                if emb is not None and emb.image_embedding is not None
                else None
            )
            objs_by_post.setdefault(obj.post_id, []).append((obj, vec))

        s_all = [(o, v) for o, v in objs_by_post.get(post.id, []) if v is not None]
        s_primary = [(o, v) for o, v in s_all if o.is_primary]
        src_objs_vecs = s_primary if s_primary else s_all
        src_vecs_only = [v for _, v in src_objs_vecs if v is not None]

        ocr_by_post = card_ocr_repo.get_by_post_ids(db, all_involved_post_ids)
        src_card_ocr = self._resolve_post_card_ocr(post, ocr_by_post)

        items: list[dict[str, Any]] = []

        for r in deduped_records:
            cand_post_id = r.found_post_id if is_source_lost else r.lost_post_id
            src_obj_id = r.lost_object_id if is_source_lost else r.found_object_id
            cand_obj_id = r.found_object_id if is_source_lost else r.lost_object_id

            cand_post = cand_posts_map.get(cand_post_id) if cand_post_id else None
            if cand_post is None:
                continue

            src_obj = objs_by_id.get(src_obj_id) if src_obj_id else None
            cand_obj = objs_by_id.get(cand_obj_id) if cand_obj_id else None

            c_all = [(o, v) for o, v in objs_by_post.get(cand_post.id, []) if v is not None]
            c_primary = [(o, v) for o, v in c_all if o.is_primary]
            cand_objs_vecs = c_primary if c_primary else c_all
            cand_vecs_only = [v for _, v in cand_objs_vecs if v is not None]

            pair_entries = []
            for s_o, s_v in src_objs_vecs:
                for c_o, c_v in cand_objs_vecs:
                    if s_v is not None and c_v is not None:
                        sim = compute_image_score(vec_a=s_v, vec_b=c_v)
                        pair_entries.append({"row_id": s_o.id, "col_id": c_o.id, "similarity": sim})

            if pair_entries:
                agg = compute_multi_image_algorithms(
                    pair_entries,
                    vecs_a=src_vecs_only,
                    vecs_b=cand_vecs_only,
                    algorithm=selected_algo,
                )
                algo_score = float(agg["image_score"])
                best_pair_sim = float(agg["best_pair_score"])
                views_count = int(agg["matched_views_count"])
                algo_scores = {k: round(float(v), 4) for k, v in agg["algo_scores"].items()}
            else:
                algo_score = float(r.image_score or r.total_score or 0.0)
                best_pair_sim = algo_score
                views_count = 1
                algo_scores = {}

            cand_card_ocr = self._resolve_post_card_ocr(cand_post, ocr_by_post)
            ocr_eval = compute_card_ocr_score(src_card_ocr, cand_card_ocr)
            final_total_score = apply_card_ocr_adjustment(algo_score, ocr_eval)

            if final_total_score < min_score:
                continue

            cat_name = None
            if cand_post.category_id and cand_post.category_id in categories_map:
                cat = categories_map[cand_post.category_id]
                cat_name = cat.name_vi or cat.name

            cand_images = images_by_post.get(cand_post.id, [])
            image_urls = [img.original_url for img in cand_images if img.original_url]
            primary_img_url = image_urls[0] if image_urls else None

            lost_p = post if is_source_lost else cand_post
            found_p = cand_post if is_source_lost else post
            geo_eval = evaluate_route_match(
                getattr(found_p, "latitude", None),
                getattr(found_p, "longitude", None),
                getattr(lost_p, "route_points", None),
                lost_lat=getattr(lost_p, "latitude", None),
                lost_lng=getattr(lost_p, "longitude", None),
                radius_meters=float(
                    getattr(lost_p, "radius_meters", None) or DEFAULT_ROUTE_RADIUS_METERS
                ),
            )
            cand_lat = getattr(cand_post, "latitude", None)
            cand_lng = getattr(cand_post, "longitude", None)
            cand_route = getattr(cand_post, "route_points", None) or (
                [{"order": 1, "latitude": float(cand_lat), "longitude": float(cand_lng)}]
                if cand_lat is not None and cand_lng is not None
                else []
            )

            items.append(
                {
                    "match_id": str(r.id),
                    "status": r.status,
                    "created_at": r.created_at,
                    "scores": {
                        "total_score": round(final_total_score, 4),
                        "image_score": round(algo_score, 4),
                        "ocr_score": ocr_eval["ocr_score"],
                        "ocr_identity_status": ocr_eval["identity_status"],
                        "selected_algorithm": selected_algo,
                        "algo_scores": algo_scores,
                        "best_pair_image_score": round(best_pair_sim, 4),
                        "matched_views_count": views_count,
                        "category_score": None,
                        "location_score": (
                            round(float(geo_eval["location_score"]), 4)
                            if geo_eval["location_score"] is not None
                            else None
                        ),
                        "distance_meters": geo_eval["distance_meters"],
                        "radius_meters": geo_eval["radius_meters"],
                        "is_location_matched": (
                            geo_eval["is_matched"]
                            if geo_eval["distance_meters"] is not None
                            else None
                        ),
                        "time_score": None,
                        "active_weights_sum": 1.0,
                        "canonical_lost_group": None,
                        "canonical_found_group": None,
                    },
                    "source_object": {
                        "id": str(src_obj.id),
                        "label": src_obj.label,
                        "confidence": float(src_obj.confidence),
                        "crop_image_url": src_obj.crop_image_url,
                    }
                    if src_obj
                    else None,
                    "candidate_object": {
                        "id": str(cand_obj.id),
                        "label": cand_obj.label,
                        "confidence": float(cand_obj.confidence),
                        "crop_image_url": cand_obj.crop_image_url,
                    }
                    if cand_obj
                    else None,
                    "candidate_post": {
                        "id": str(cand_post.id),
                        "title": cand_post.title,
                        "description": cand_post.description,
                        "post_type": cand_post.post_type,
                        "category_id": str(cand_post.category_id)
                        if cand_post.category_id
                        else None,
                        "category_name": cat_name,
                        "canonical_group": None,
                        "location_name": cand_post.location_name,
                        "latitude": float(cand_lat) if cand_lat is not None else None,
                        "longitude": float(cand_lng) if cand_lng is not None else None,
                        "radius_meters": float(
                            getattr(cand_post, "radius_meters", None) or DEFAULT_ROUTE_RADIUS_METERS
                        ),
                        "route_points": cand_route,
                        "event_time": cand_post.event_time,
                        "created_at": cand_post.created_at,
                        "primary_image_url": primary_img_url,
                        "image_urls": image_urls,
                    },
                }
            )

        items.sort(key=lambda item: item["scores"]["total_score"], reverse=True)
        items = items[:limit]

        return {
            "post_id": str(post.id),
            "post_type": post.post_type,
            "total": len(items),
            "items": items,
        }

    def update_match_status(
        self,
        db: Session,
        match_id: uuid.UUID,
        status: MatchStatusEnum,
    ) -> dict[str, Any]:
        record = match_result_repo.update_status(db, match_id, status)
        if record is None:
            raise LookupError(f"MatchResult {match_id} not found.")
        db.commit()
        return {
            "match_id": str(record.id),
            "status": record.status,
        }

    def get_stats(self, db: Session) -> dict[str, int]:
        return match_result_repo.get_stats(db)


matching_service = MatchingService()
