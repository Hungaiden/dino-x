import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.ai.matching.scorer import (
    WEIGHT_CATEGORY,
    WEIGHT_IMAGE,
    WEIGHT_LOCATION,
    WEIGHT_TIME,
    aggregate_multi_image_scores,
    compute_image_score,
    compute_location_score,
    compute_match_scores,
    compute_time_score,
    resolve_canonical_group,
)
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum
from app.models.object_embedding import ObjectEmbedding
from app.models.post import Post
from app.models.post_image import PostImage
from app.repositories.detected_object_repo import detected_object_repo
from app.repositories.match_result_repo import match_result_repo
from app.repositories.object_embedding_repo import object_embedding_repo

logger = logging.getLogger(__name__)


class MatchingService:
    """
    Bước 4 của pipeline (v2):
    - Tìm kiếm tương đồng vector (pgvector) giữa bài đăng Lost và Found.
    - Gom ứng viên theo cấp Bài đăng (Post-Level Multi-Image Bipartite Aggregation: Chọn Max s1 + Gạch Hàng/Cột).
    - Chấm điểm 4 chỉ số (image_score, category_score theo 24 nhóm ITEM_RULES, location_score, time_score).
    - Chặn ghép chéo khác nhóm đồ vật (category_score == 0.0) và lưu khử trùng lặp 1 dòng / cặp bài đăng.
    """

    def match_post(
        self,
        db: Session,
        post_id: uuid.UUID,
        *,
        top_k: int = 10,
        min_score: float = 0.45,
    ) -> dict[str, Any]:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")

        target_post_type = (
            PostTypeEnum.found if post.post_type == PostTypeEnum.lost else PostTypeEnum.lost
        )

        all_objects = detected_object_repo.get_by_post_id(db, post.id)
        primary_objects = [o for o in all_objects if o.is_primary]
        source_objects = primary_objects if primary_objects else all_objects

        # Bước 1: Thu thập các cặp (src_obj, cand_obj) và gom nhóm theo bài đăng ứng viên cand_post.id
        candidates_by_post: dict[uuid.UUID, dict[str, Any]] = {}
        embedded_source_count = 0

        for src_obj in source_objects:
            emb_record = object_embedding_repo.get_by_object_id(db, src_obj.id)
            if emb_record is None or emb_record.image_embedding is None:
                continue

            embedded_source_count += 1
            query_vec = [float(x) for x in emb_record.image_embedding]

            candidates = match_result_repo.search_similar_candidates(
                db,
                query_embedding=query_vec,
                target_post_type=target_post_type,
                exclude_post_id=post.id,
                limit=max(top_k * 4, 40),
            )

            for cand_obj, cand_post, cosine_dist in candidates:
                pair_sim = compute_image_score(cosine_distance=cosine_dist)
                bucket = candidates_by_post.setdefault(
                    cand_post.id,
                    {
                        "cand_post": cand_post,
                        "pair_entries": [],
                    },
                )
                bucket["pair_entries"].append(
                    {
                        "row_id": src_obj.id,
                        "col_id": cand_obj.id,
                        "similarity": pair_sim,
                        "src_obj": src_obj,
                        "cand_obj": cand_obj,
                    }
                )

        # Bước 2: Với mỗi bài đăng ứng viên, gộp ma trận N x M ảnh và chấm điểm 4 tiêu chí
        scored_post_candidates: list[
            tuple[Post, DetectedObject, DetectedObject, dict[str, Any]]
        ] = []

        for bucket in candidates_by_post.values():
            cand_post: Post = bucket["cand_post"]
            agg = aggregate_multi_image_scores(bucket["pair_entries"])
            best_entry = agg["best_entry"]
            if best_entry is None:
                continue

            best_src_obj: DetectedObject = best_entry["src_obj"]
            best_cand_obj: DetectedObject = best_entry["cand_obj"]

            if post.post_type == PostTypeEnum.lost:
                lost_post, found_post = post, cand_post
                lost_obj, found_obj = best_src_obj, best_cand_obj
            else:
                lost_post, found_post = cand_post, post
                lost_obj, found_obj = best_cand_obj, best_src_obj

            scores = compute_match_scores(
                aggregated_image_score=agg["image_score"],
                best_pair_image_score=agg["best_pair_score"],
                matched_views_count=agg["matched_views_count"],
                lost_category_id=lost_post.category_id,
                found_category_id=found_post.category_id,
                lost_label=lost_obj.label,
                found_label=found_obj.label,
                lost_title=lost_post.title,
                found_title=found_post.title,
                lost_location=lost_post.location_name,
                found_location=found_post.location_name,
                lost_event_time=lost_post.event_time,
                found_event_time=found_post.event_time,
            )

            # Chốt chặn ngữ nghĩa (Semantic Gate): Loại bỏ ngay nếu khác loại đồ vật (category_score == 0.0)
            if scores["category_score"] <= 0.0:
                continue

            if scores["total_score"] >= min_score:
                scored_post_candidates.append((cand_post, lost_obj, found_obj, scores))

        # Bước 3: Sắp xếp giảm dần theo total_score và lưu Top-K bài viết đối ứng
        scored_post_candidates.sort(key=lambda item: item[3]["total_score"], reverse=True)

        created_count = 0
        updated_count = 0
        kept_match_ids: set[uuid.UUID] = set()

        for cand_post, lost_obj, found_obj, scores in scored_post_candidates[:top_k]:
            if post.post_type == PostTypeEnum.lost:
                lost_post_id, found_post_id = post.id, cand_post.id
            else:
                lost_post_id, found_post_id = cand_post.id, post.id

            record, is_new = match_result_repo.upsert_match_result(
                db,
                lost_post_id=lost_post_id,
                found_post_id=found_post_id,
                lost_object_id=lost_obj.id,
                found_object_id=found_obj.id,
                total_score=scores["total_score"],
                image_score=scores["image_score"],
                category_score=scores["category_score"],
            )
            kept_match_ids.add(record.id)
            if is_new:
                created_count += 1
            else:
                updated_count += 1

        # Dọn dẹp các bản ghi pending cũ không còn hợp lệ của bài đăng này
        match_result_repo.delete_stale_pending_for_post(db, post.id, keep_match_ids=kept_match_ids)

        db.commit()
        return {
            "post_id": str(post.id),
            "post_type": post.post_type,
            "source_objects_total": len(source_objects),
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
        min_score: float = 0.45,
    ) -> dict[str, Any]:
        try:
            return self.match_post(db, post_id, top_k=top_k, min_score=min_score)
        except Exception as err:
            db.rollback()
            logger.error("Failed to match post %s: %s", post_id, err)
            return {
                "post_id": str(post_id),
                "post_type": "unknown",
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
        min_score: float = 0.45,
    ) -> dict[str, int]:
        post_ids_rows = (
            db.query(DetectedObject.post_id)
            .join(ObjectEmbedding, ObjectEmbedding.object_id == DetectedObject.id)
            .join(Post, Post.id == DetectedObject.post_id)
            .filter(
                Post.status == PostStatusEnum.active,
                ObjectEmbedding.image_embedding.isnot(None),
            )
            .distinct()
            .limit(limit_posts)
            .all()
        )

        posts_processed = 0
        total_created = 0
        total_updated = 0

        for (p_id,) in post_ids_rows:
            summary = self.match_post_safely(db, p_id, top_k=top_k, min_score=min_score)
            posts_processed += 1
            total_created += summary.get("matches_created", 0)
            total_updated += summary.get("matches_updated", 0)

        return {
            "posts_processed": posts_processed,
            "matches_created": total_created,
            "matches_updated": total_updated,
        }

    def get_post_matches(
        self,
        db: Session,
        post_id: uuid.UUID,
        *,
        min_score: float = 0.45,
        limit: int = 20,
    ) -> dict[str, Any]:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")

        records = match_result_repo.get_matches_for_post(
            db, post.id, min_score=min_score, limit=limit
        )
        if not records:
            return {
                "post_id": str(post.id),
                "post_type": post.post_type,
                "total": 0,
                "items": [],
            }

        is_source_lost = post.post_type == PostTypeEnum.lost
        cand_post_ids = [
            (r.found_post_id if is_source_lost else r.lost_post_id)
            for r in records
            if (r.found_post_id if is_source_lost else r.lost_post_id) is not None
        ]

        # Batch load Posts, Categories, PostImages, DetectedObjects & Embeddings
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

        src_objs_vecs = [(o, v) for o, v in objs_by_post.get(post.id, []) if v is not None]

        items: list[dict[str, Any]] = []

        for r in records:
            if r.category_score is not None and float(r.category_score) <= 0.0:
                continue

            cand_post_id = r.found_post_id if is_source_lost else r.lost_post_id
            src_obj_id = r.lost_object_id if is_source_lost else r.found_object_id
            cand_obj_id = r.found_object_id if is_source_lost else r.lost_object_id

            cand_post = cand_posts_map.get(cand_post_id) if cand_post_id else None
            if cand_post is None:
                continue

            src_obj = objs_by_id.get(src_obj_id) if src_obj_id else None
            cand_obj = objs_by_id.get(cand_obj_id) if cand_obj_id else None

            lost_post = post if is_source_lost else cand_post
            found_post = cand_post if is_source_lost else post
            lost_obj = src_obj if is_source_lost else cand_obj
            found_obj = cand_obj if is_source_lost else src_obj

            canonical_lost = resolve_canonical_group(
                lost_obj.label if lost_obj else None, lost_post.title
            )
            canonical_found = resolve_canonical_group(
                found_obj.label if found_obj else None, found_post.title
            )
            if (
                canonical_lost is not None
                and canonical_found is not None
                and canonical_lost != canonical_found
            ):
                continue

            # Tính lại ma trận N x M giữa post và cand_post để lấy chính xác s1 và số góc chụp khớp
            cand_objs_vecs = [
                (o, v) for o, v in objs_by_post.get(cand_post.id, []) if v is not None
            ]
            pair_entries = []
            for s_o, s_v in src_objs_vecs:
                for c_o, c_v in cand_objs_vecs:
                    sim = compute_image_score(vec_a=s_v, vec_b=c_v)
                    pair_entries.append({"row_id": s_o.id, "col_id": c_o.id, "similarity": sim})

            if pair_entries:
                agg = aggregate_multi_image_scores(pair_entries)
                best_pair_sim = agg["best_pair_score"]
                views_count = agg["matched_views_count"]
            else:
                best_pair_sim = float(r.image_score or 0.0)
                views_count = 1

            cat_name = None
            if cand_post.category_id and cand_post.category_id in categories_map:
                cat = categories_map[cand_post.category_id]
                cat_name = cat.name_vi or cat.name

            cand_images = images_by_post.get(cand_post.id, [])
            image_urls = [img.original_url for img in cand_images if img.original_url]
            primary_img_url = image_urls[0] if image_urls else None

            loc_score = compute_location_score(lost_post.location_name, found_post.location_name)
            t_score = compute_time_score(lost_post.event_time, found_post.event_time)

            active_w = WEIGHT_IMAGE + WEIGHT_CATEGORY
            if loc_score is not None:
                active_w += WEIGHT_LOCATION
            if t_score is not None:
                active_w += WEIGHT_TIME

            cand_canonical = canonical_found if is_source_lost else canonical_lost

            items.append(
                {
                    "match_id": str(r.id),
                    "status": r.status,
                    "created_at": r.created_at,
                    "scores": {
                        "total_score": round(float(r.total_score or 0.0), 4),
                        "image_score": round(float(r.image_score or 0.0), 4),
                        "best_pair_image_score": round(float(best_pair_sim), 4),
                        "matched_views_count": int(views_count),
                        "category_score": round(float(r.category_score or 0.0), 4),
                        "location_score": round(float(loc_score), 4)
                        if loc_score is not None
                        else None,
                        "time_score": round(float(t_score), 4) if t_score is not None else None,
                        "active_weights_sum": round(float(active_w), 4),
                        "canonical_lost_group": canonical_lost,
                        "canonical_found_group": canonical_found,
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
                        "canonical_group": cand_canonical,
                        "location_name": cand_post.location_name,
                        "event_time": cand_post.event_time,
                        "created_at": cand_post.created_at,
                        "primary_image_url": primary_img_url,
                        "image_urls": image_urls,
                    },
                }
            )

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
