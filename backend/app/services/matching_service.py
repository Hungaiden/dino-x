import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.matching.scorer import (
    DEFAULT_DB_MIN_SCORE,
    DEFAULT_ROUTE_RADIUS_METERS,
    DEFAULT_UI_MIN_SCORE,
    VALID_MULTI_IMAGE_ALGORITHMS,
    compute_image_score,
    compute_match_scores,
    compute_multi_image_algorithms,
    evaluate_route_match,
)
from app.ai.ocr.card_parser import (
    ParsedCardInfo,
    extract_card_info_from_post_text,
    is_card_category,
)
from app.ai.privacy.card_redactor import (
    is_card_post_context,
    resolve_public_crop_url,
    resolve_public_image_url,
)
from app.models.category import Category
from app.models.detected_object import DetectedObject
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum
from app.models.match_result import MatchResult
from app.models.object_embedding import ObjectEmbedding
from app.models.post import Post
from app.models.post_image import PostImage
from app.models.user import User
from app.repositories.card_ocr_repo import card_ocr_repo
from app.repositories.detected_object_repo import detected_object_repo
from app.repositories.match_result_repo import match_result_repo
from app.repositories.user_repo import user_repo
from app.services.notification_service import notification_service

logger = logging.getLogger(__name__)

# Thuật toán ghép đa ảnh sản phẩm mặc định theo chốt thiết kế (Greedy Bipartite)
DEFAULT_PRODUCTION_ALGORITHM = "greedy_bipartite"


def _serialize_contact(user: User | None) -> dict[str, Any] | None:
    if user is None:
        return None
    return {
        "id": str(user.id),
        "full_name": user.full_name,
        "phone": user.phone,
        "email": user.email,
    }


def _serialize_route(post: Post) -> list[dict[str, Any]]:
    lat = getattr(post, "latitude", None)
    lng = getattr(post, "longitude", None)
    route = getattr(post, "route_points", None)
    if route:
        return list(route)
    if lat is not None and lng is not None:
        return [{"order": 1, "latitude": float(lat), "longitude": float(lng)}]
    return []


class MatchingService:
    """
    Bước 4 của pipeline Matching sản phẩm:
    - Ghép đa ảnh Nhóm A bằng thuật toán mặc định `greedy_bipartite` từ tập vector CLIP 512D L2.
    - Trộn 4 tín hiệu thích nghi Nhóm B (Full Model):
      Image + Category + Location Point-to-Segment/Text + Time, theo trọng số trong scorer.
      kèm Semantic Gate (x0.35).
    - Riêng nhánh giấy tờ/thẻ: hậu xử lý qua `compute_card_ocr_score` & `apply_card_ocr_adjustment`
      (đã tích hợp trong `compute_match_scores`).
    - Quản lý luồng xác nhận 2 chiều (Kiểu 2):
      Cả 2 bên cùng xác nhận -> `confirmed` & mở khóa liên hệ (SĐT/Email)
      -> Hoàn tất trao trả -> `resolve` đóng cả 2 bài sang `resolved`.
    """

    def _resolve_algorithm(self, algorithm: str | None) -> str:
        if algorithm and algorithm in VALID_MULTI_IMAGE_ALGORITHMS:
            return algorithm
        return DEFAULT_PRODUCTION_ALGORITHM

    _SPECIFIC_CARD_TYPES = {"cccd", "student_card", "bank_card", "driver_license"}

    def _resolve_post_card_ocr(
        self,
        post: Post,
        ocr_by_post: dict[uuid.UUID, list[Any]],
        *,
        categories_map: dict[uuid.UUID, Any] | None = None,
    ) -> Any | None:
        """
        Ưu tiên bản ghi CardOCRResult từ ảnh (độ tin cậy cao nhất) và tự động gộp bổ sung
        các trường định danh còn thiếu từ tiêu đề/mô tả bài đăng (chỉ áp dụng cho danh mục Thẻ / Giấy tờ).
        """
        cat = None
        post_cat_id = getattr(post, "category_id", None)
        if categories_map and post_cat_id is not None:
            cat = categories_map.get(post_cat_id)
        if cat is None:
            cat = getattr(post, "category", None)

        raw_name = getattr(cat, "name", None) if cat is not None else None
        raw_name_vi = getattr(cat, "name_vi", None) if cat is not None else None
        cat_name = raw_name if isinstance(raw_name, str) else None
        cat_name_vi = raw_name_vi if isinstance(raw_name_vi, str) else None

        if (cat_name is not None or cat_name_vi is not None) and not is_card_category(
            cat_name, cat_name_vi
        ):
            return None

        recs = ocr_by_post.get(post.id, [])
        text_info = extract_card_info_from_post_text(
            post.title,
            post.description,
            category_name=cat_name,
            category_name_vi=cat_name_vi,
        )
        if not recs:
            return text_info

        best_rec = max(
            recs,
            key=lambda r: (
                1
                if (getattr(r, "card_number_hash", None) or getattr(r, "holder_name_norm", None))
                else 0,
                1 if getattr(r, "card_number_last4", None) else 0,
                float(getattr(r, "ocr_confidence", None) or 0.0),
            ),
        )
        if text_info is None:
            return best_rec

        img_type = (getattr(best_rec, "card_type", None) or "").strip().lower()
        txt_type = (getattr(text_info, "card_type", None) or "").strip().lower()
        if (
            img_type in self._SPECIFIC_CARD_TYPES
            and txt_type in self._SPECIFIC_CARD_TYPES
            and img_type != txt_type
        ):
            return best_rec

        merged_type = (
            txt_type
            if (not img_type or img_type == "other_card") and txt_type in self._SPECIFIC_CARD_TYPES
            else (img_type or txt_type or "other_card")
        )
        rec_name_norm = getattr(best_rec, "holder_name_norm", None)
        rec_name = getattr(best_rec, "holder_name", None)
        rec_last4 = getattr(best_rec, "card_number_last4", None)
        rec_hash = getattr(best_rec, "card_number_hash", None)
        rec_masked = getattr(best_rec, "card_number_masked", None)
        rec_org = getattr(best_rec, "issuer_org", None)
        rec_org_norm = getattr(best_rec, "issuer_org_norm", None)
        rec_dob = getattr(best_rec, "birth_or_expiry", None)
        rec_conf = float(getattr(best_rec, "ocr_confidence", None) or 0.0)

        txt_name_norm = getattr(text_info, "holder_name_norm", None)
        txt_name = getattr(text_info, "holder_name", None)
        txt_last4 = getattr(text_info, "card_number_last4", None)
        txt_hash = getattr(text_info, "card_number_hash", None)
        txt_masked = getattr(text_info, "card_number_masked", None)
        txt_org = getattr(text_info, "issuer_org", None)
        txt_org_norm = getattr(text_info, "issuer_org_norm", None)
        txt_dob = getattr(text_info, "birth_or_expiry", None)

        can_fill_number = not rec_last4 or (
            bool(txt_last4) and str(rec_last4).strip().upper() == str(txt_last4).strip().upper()
        )
        merged_name_norm = rec_name_norm or txt_name_norm
        merged_name = rec_name or (txt_name if not rec_name_norm else None)
        merged_last4 = rec_last4 or txt_last4
        merged_hash = rec_hash or (txt_hash if can_fill_number else None)
        merged_masked = rec_masked or (txt_masked if can_fill_number else None)
        merged_org_norm = rec_org_norm or txt_org_norm
        merged_org = rec_org or (txt_org if not rec_org_norm else None)
        merged_dob = rec_dob or txt_dob

        supplemented_identity = bool(
            (not rec_name_norm and merged_name_norm)
            or (not rec_last4 and merged_last4)
            or (not rec_hash and merged_hash)
        )
        changed = bool(
            supplemented_identity
            or merged_type != (img_type or "other_card")
            or (not rec_org_norm and merged_org_norm)
            or (not rec_dob and merged_dob)
        )
        if not changed:
            return best_rec

        merged_conf = (
            max(rec_conf, float(getattr(text_info, "ocr_confidence", None) or 1.0))
            if supplemented_identity
            else rec_conf
        )
        return ParsedCardInfo(
            card_type=merged_type,
            holder_name=merged_name,
            holder_name_norm=merged_name_norm,
            card_number_masked=merged_masked,
            card_number_last4=merged_last4,
            card_number_hash=merged_hash,
            issuer_org=merged_org,
            issuer_org_norm=merged_org_norm,
            birth_or_expiry=merged_dob,
            raw_ocr_text=getattr(best_rec, "raw_ocr_text", None) or "",
            ocr_confidence=merged_conf,
            auto_description=getattr(best_rec, "auto_description", None) or "",
            extracted_metadata={"source": "image_and_post_text"},
        )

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

    def _evaluate_pair(
        self,
        *,
        lost_post: Post,
        found_post: Post,
        lost_objs_vecs: list[tuple[DetectedObject, list[float]]],
        found_objs_vecs: list[tuple[DetectedObject, list[float]]],
        lost_card_ocr: Any | None,
        found_card_ocr: Any | None,
        algorithm: str,
    ) -> dict[str, Any] | None:
        """Chấm điểm trọn gói Full Model (Greedy Bipartite, trọng số cấu hình, cổng ngữ nghĩa và Card OCR) cho 1 cặp (Lost, Found)."""
        if not lost_objs_vecs or not found_objs_vecs:
            return None

        lost_vecs_only = [v for _, v in lost_objs_vecs]
        found_vecs_only = [v for _, v in found_objs_vecs]
        pair_entries = []
        for l_obj, l_vec in lost_objs_vecs:
            for f_obj, f_vec in found_objs_vecs:
                sim = compute_image_score(vec_a=l_vec, vec_b=f_vec)
                pair_entries.append(
                    {
                        "row_id": l_obj.id,
                        "col_id": f_obj.id,
                        "similarity": sim,
                        "lost_obj": l_obj,
                        "found_obj": f_obj,
                    }
                )

        agg = compute_multi_image_algorithms(
            pair_entries,
            vecs_a=lost_vecs_only,
            vecs_b=found_vecs_only,
            algorithm=algorithm,
        )
        best_entry = agg["best_entry"]
        if best_entry is None:
            return None

        best_lost_obj: DetectedObject = best_entry["lost_obj"]
        best_found_obj: DetectedObject = best_entry["found_obj"]

        lost_radius = float(
            getattr(lost_post, "radius_meters", None) or DEFAULT_ROUTE_RADIUS_METERS
        )
        found_lat = getattr(found_post, "latitude", None)
        found_lng = getattr(found_post, "longitude", None)
        lost_lat = getattr(lost_post, "latitude", None)
        lost_lng = getattr(lost_post, "longitude", None)
        lost_route = getattr(lost_post, "route_points", None)

        full_scores = compute_match_scores(
            aggregated_image_score=float(agg["image_score"]),
            best_pair_image_score=float(agg["best_pair_score"]),
            matched_views_count=int(agg["matched_views_count"]),
            lost_category_id=lost_post.category_id,
            found_category_id=found_post.category_id,
            lost_label=best_lost_obj.label,
            found_label=best_found_obj.label,
            lost_title=lost_post.title,
            found_title=found_post.title,
            lost_location=lost_post.location_name,
            found_location=found_post.location_name,
            found_lat=found_lat,
            found_lng=found_lng,
            lost_route_points=lost_route,
            lost_lat=lost_lat,
            lost_lng=lost_lng,
            radius_meters=lost_radius,
            lost_event_time=lost_post.event_time,
            found_event_time=found_post.event_time,
            lost_card_ocr=lost_card_ocr,
            found_card_ocr=found_card_ocr,
        )
        geo_eval = evaluate_route_match(
            found_lat,
            found_lng,
            lost_route,
            lost_lat=lost_lat,
            lost_lng=lost_lng,
            radius_meters=lost_radius,
        )

        return {
            "lost_obj": best_lost_obj,
            "found_obj": best_found_obj,
            "algo_scores": {k: round(float(v), 4) for k, v in agg["algo_scores"].items()},
            "scores": full_scores,
            "geo_eval": geo_eval,
        }

    def match_post(
        self,
        db: Session,
        post_id: uuid.UUID,
        *,
        top_k: int = 10,
        min_score: float = DEFAULT_DB_MIN_SCORE,
        algorithm: str = DEFAULT_PRODUCTION_ALGORITHM,
    ) -> dict[str, Any]:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")

        selected_algo = self._resolve_algorithm(algorithm)
        if post.status != PostStatusEnum.active:
            return {
                "post_id": str(post.id),
                "post_type": post.post_type,
                "algorithm": selected_algo,
                "source_objects_total": 0,
                "source_objects_embedded": 0,
                "matches_created": 0,
                "matches_updated": 0,
            }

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

        all_post_ids_for_ocr = list(cand_posts_map.keys()) + [post.id]
        match_cat_ids = {
            p.category_id
            for p in [post, *cand_posts_map.values()]
            if getattr(p, "category_id", None) is not None
        }
        categories_map = (
            {c.id: c for c in db.query(Category).filter(Category.id.in_(match_cat_ids)).all()}
            if match_cat_ids
            else {}
        )
        ocr_by_post = card_ocr_repo.get_by_post_ids(db, all_post_ids_for_ocr)
        src_card_ocr = self._resolve_post_card_ocr(post, ocr_by_post, categories_map=categories_map)

        scored_post_candidates: list[
            tuple[Post, DetectedObject, DetectedObject, dict[str, Any]]
        ] = []

        is_source_lost = post.post_type == PostTypeEnum.lost
        for cand_post_id, cand_post in cand_posts_map.items():
            c_all = cand_objs_by_post.get(cand_post_id, [])
            c_primary = [(o, v) for o, v in c_all if o.is_primary]
            cand_objs_vecs = c_primary if c_primary else c_all
            if not cand_objs_vecs:
                continue

            cand_card_ocr = self._resolve_post_card_ocr(
                cand_post, ocr_by_post, categories_map=categories_map
            )
            if is_source_lost:
                eval_res = self._evaluate_pair(
                    lost_post=post,
                    found_post=cand_post,
                    lost_objs_vecs=src_objs_vecs,
                    found_objs_vecs=cand_objs_vecs,
                    lost_card_ocr=src_card_ocr,
                    found_card_ocr=cand_card_ocr,
                    algorithm=selected_algo,
                )
            else:
                eval_res = self._evaluate_pair(
                    lost_post=cand_post,
                    found_post=post,
                    lost_objs_vecs=cand_objs_vecs,
                    found_objs_vecs=src_objs_vecs,
                    lost_card_ocr=cand_card_ocr,
                    found_card_ocr=src_card_ocr,
                    algorithm=selected_algo,
                )

            if eval_res is None:
                continue

            scores = eval_res["scores"]
            if float(scores["total_score"]) >= min_score:
                scored_post_candidates.append(
                    (
                        cand_post,
                        eval_res["lost_obj"],
                        eval_res["found_obj"],
                        {
                            "total_score": float(scores["total_score"]),
                            "image_score": float(scores["image_score"]),
                            "category_score": float(scores["category_score"]),
                        },
                    )
                )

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
        newly_created_matches: list[tuple[Post, Post, MatchResult, float]] = []

        # Bài Lost giữ top_k gợi ý tốt nhất; bài Found chạy ngầm cần đẩy vào TẤT CẢ bài Lost đạt ngưỡng
        selected_candidates = (
            scored_post_candidates[:top_k] if is_source_lost else scored_post_candidates
        )

        for cand_post, lost_obj, found_obj, scores in selected_candidates:
            if is_source_lost:
                lost_post_id, found_post_id = post.id, cand_post.id
                lost_post_ref, found_post_ref = post, cand_post
            else:
                lost_post_id, found_post_id = cand_post.id, post.id
                lost_post_ref, found_post_ref = cand_post, post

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
                primary_rec.category_score = scores["category_score"]
                kept_match_ids.add(primary_rec.id)
                updated_count += 1
            else:
                new_rec = MatchResult(
                    id=uuid.uuid4(),
                    lost_post_id=lost_post_id,
                    found_post_id=found_post_id,
                    lost_object_id=lost_obj.id,
                    found_object_id=found_obj.id,
                    total_score=scores["total_score"],
                    image_score=scores["image_score"],
                    category_score=scores["category_score"],
                    status=MatchStatusEnum.pending,
                )
                if isinstance(db, Session):
                    try:
                        with db.begin_nested():
                            db.add(new_rec)
                            db.flush()
                        kept_match_ids.add(new_rec.id)
                        newly_created_matches.append(
                            (lost_post_ref, found_post_ref, new_rec, float(scores["total_score"]))
                        )
                        created_count += 1
                    except IntegrityError:
                        existing_concurrent = (
                            db.query(MatchResult)
                            .filter(
                                MatchResult.lost_post_id == lost_post_id,
                                MatchResult.found_post_id == found_post_id,
                            )
                            .first()
                        )
                        if existing_concurrent is not None:
                            existing_concurrent.lost_object_id = lost_obj.id
                            existing_concurrent.found_object_id = found_obj.id
                            existing_concurrent.total_score = scores["total_score"]
                            existing_concurrent.image_score = scores["image_score"]
                            existing_concurrent.category_score = scores["category_score"]
                            kept_match_ids.add(existing_concurrent.id)
                            updated_count += 1
                else:
                    db.add(new_rec)
                    newly_created_matches.append(
                        (lost_post_ref, found_post_ref, new_rec, float(scores["total_score"]))
                    )
                    created_count += 1

        for rec in existing_rows:
            has_any_confirmation = bool(
                getattr(rec, "lost_confirmed", False) or getattr(rec, "found_confirmed", False)
            )
            if (
                rec.status == MatchStatusEnum.pending
                and not has_any_confirmation
                and rec.id not in kept_match_ids
            ):
                db.delete(rec)

        if newly_created_matches:
            if isinstance(db, Session):
                db.flush()
            for lost_p, found_p, match_rec, score in newly_created_matches:
                if score >= DEFAULT_UI_MIN_SCORE:
                    notification_service.notify_match_suggested(
                        db,
                        lost_post=lost_p,
                        found_post=found_p,
                        match_id=match_rec.id,
                        total_score=score,
                    )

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
        min_score: float = DEFAULT_DB_MIN_SCORE,
        algorithm: str = DEFAULT_PRODUCTION_ALGORITHM,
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
        min_score: float = DEFAULT_DB_MIN_SCORE,
        algorithm: str = DEFAULT_PRODUCTION_ALGORITHM,
    ) -> dict[str, Any]:
        """
        Batch In-Memory: Tính điểm đồng nhất Full Model (Greedy Bipartite, trọng số cấu hình, cổng ngữ nghĩa và Card OCR)
        cho mọi cặp bài đăng active và đồng bộ vào bảng match_results trong 1 transaction.
        """
        selected_algo = self._resolve_algorithm(algorithm)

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

        backfill_cat_ids = {
            p.category_id for p in posts_map.values() if getattr(p, "category_id", None) is not None
        }
        categories_map = (
            {c.id: c for c in db.query(Category).filter(Category.id.in_(backfill_cat_ids)).all()}
            if backfill_cat_ids
            else {}
        )
        ocr_by_post = card_ocr_repo.get_by_post_ids(db, list(posts_map.keys()))
        resolved_ocr = {
            pid: self._resolve_post_card_ocr(p, ocr_by_post, categories_map=categories_map)
            for pid, p in posts_map.items()
        }

        existing_all = db.query(MatchResult).all()
        existing_by_pair: dict[tuple[uuid.UUID, uuid.UUID], list[MatchResult]] = {}
        for r in existing_all:
            if r.lost_post_id and r.found_post_id:
                existing_by_pair.setdefault((r.lost_post_id, r.found_post_id), []).append(r)

        pair_eval_cache: dict[tuple[uuid.UUID, uuid.UUID], dict[str, Any]] = {}
        for lp in lost_posts:
            l_all = objs_by_post.get(lp.id, [])
            l_prim = [(o, v) for o, v in l_all if o.is_primary]
            l_vecs = l_prim if l_prim else l_all

            for fp in found_posts:
                f_all = objs_by_post.get(fp.id, [])
                f_prim = [(o, v) for o, v in f_all if o.is_primary]
                f_vecs = f_prim if f_prim else f_all

                eval_res = self._evaluate_pair(
                    lost_post=lp,
                    found_post=fp,
                    lost_objs_vecs=l_vecs,
                    found_objs_vecs=f_vecs,
                    lost_card_ocr=resolved_ocr.get(lp.id),
                    found_card_ocr=resolved_ocr.get(fp.id),
                    algorithm=selected_algo,
                )
                if eval_res is not None:
                    pair_eval_cache[(lp.id, fp.id)] = eval_res

        scoped_lost_posts = lost_posts[:limit_posts]
        scoped_found_posts = found_posts[:limit_posts]
        scoped_post_ids = {p.id for p in scoped_lost_posts} | {p.id for p in scoped_found_posts}

        selected_pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
        for lp in scoped_lost_posts:
            cands = [
                (fp.id, float(pair_eval_cache[(lp.id, fp.id)]["scores"]["total_score"]))
                for fp in found_posts
                if (lp.id, fp.id) in pair_eval_cache
                and float(pair_eval_cache[(lp.id, fp.id)]["scores"]["total_score"]) >= min_score
            ]
            cands.sort(key=lambda x: x[1], reverse=True)
            for fp_id, _ in cands[:top_k]:
                selected_pairs.add((lp.id, fp_id))

        for fp in scoped_found_posts:
            cands = [
                (lp.id, float(pair_eval_cache[(lp.id, fp.id)]["scores"]["total_score"]))
                for lp in lost_posts
                if (lp.id, fp.id) in pair_eval_cache
                and float(pair_eval_cache[(lp.id, fp.id)]["scores"]["total_score"]) >= min_score
            ]
            cands.sort(key=lambda x: x[1], reverse=True)
            for lp_id, _ in cands[:top_k]:
                selected_pairs.add((lp_id, fp.id))

        total_created = 0
        total_updated = 0
        kept_ids: set[uuid.UUID] = set()

        for lp_id, fp_id in selected_pairs:
            eval_res = pair_eval_cache[(lp_id, fp_id)]
            lost_obj: DetectedObject = eval_res["lost_obj"]
            found_obj: DetectedObject = eval_res["found_obj"]
            scores = eval_res["scores"]

            existing_list = existing_by_pair.get((lp_id, fp_id), [])
            if existing_list:
                existing_list.sort(key=lambda r: 0 if r.status != MatchStatusEnum.pending else 1)
                primary_rec = existing_list[0]
                for extra in existing_list[1:]:
                    db.delete(extra)
                primary_rec.lost_object_id = lost_obj.id
                primary_rec.found_object_id = found_obj.id
                primary_rec.total_score = float(scores["total_score"])
                primary_rec.image_score = float(scores["image_score"])
                primary_rec.category_score = float(scores["category_score"])
                kept_ids.add(primary_rec.id)
                total_updated += 1
            else:
                new_rec = MatchResult(
                    lost_post_id=lp_id,
                    found_post_id=fp_id,
                    lost_object_id=lost_obj.id,
                    found_object_id=found_obj.id,
                    total_score=float(scores["total_score"]),
                    image_score=float(scores["image_score"]),
                    category_score=float(scores["category_score"]),
                    status=MatchStatusEnum.pending,
                )
                if isinstance(db, Session):
                    try:
                        with db.begin_nested():
                            db.add(new_rec)
                            db.flush()
                        kept_ids.add(new_rec.id)
                        total_created += 1
                    except IntegrityError:
                        existing_concurrent = (
                            db.query(MatchResult)
                            .filter(
                                MatchResult.lost_post_id == lp_id,
                                MatchResult.found_post_id == fp_id,
                            )
                            .first()
                        )
                        if existing_concurrent is not None:
                            existing_concurrent.lost_object_id = lost_obj.id
                            existing_concurrent.found_object_id = found_obj.id
                            existing_concurrent.total_score = float(scores["total_score"])
                            existing_concurrent.image_score = float(scores["image_score"])
                            existing_concurrent.category_score = float(scores["category_score"])
                            kept_ids.add(existing_concurrent.id)
                            total_updated += 1
                else:
                    db.add(new_rec)
                    total_created += 1

        for rec in existing_all:
            has_any_confirmation = bool(
                getattr(rec, "lost_confirmed", False) or getattr(rec, "found_confirmed", False)
            )
            in_scope = rec.lost_post_id in scoped_post_ids or rec.found_post_id in scoped_post_ids
            if (
                rec.status == MatchStatusEnum.pending
                and not has_any_confirmation
                and in_scope
                and rec.id not in kept_ids
            ):
                db.delete(rec)

        db.commit()
        return {
            "algorithm": selected_algo,
            "posts_processed": min(len(posts_map), limit_posts),
            "matches_created": total_created,
            "matches_updated": total_updated,
        }

    def assert_can_view_post_matches(self, post: Post, current_user: User | None) -> None:
        """
        Quy tắc phân quyền xem danh sách ghép cặp trên từng bài đăng:
        - Khách chưa đăng nhập hoặc người không phải chủ bài (trừ Admin) đều bị chặn.
        - Chủ bài Báo mất (`lost`) / Admin: xem được toàn bộ Gợi ý khớp AI của bài đó.
        - Chủ bài Nhặt được (`found`) / Admin: chỉ xem được các Yêu cầu nhận đồ đã có chủ đồ gửi xác minh.
        """
        if current_user is None:
            raise PermissionError(
                "Vui lòng đăng nhập bằng tài khoản chủ bài viết để xem thông tin ghép cặp."
            )
        is_admin = getattr(current_user, "role", "user") == "admin"
        is_owner = post.user_id is not None and post.user_id == current_user.id
        if not (is_owner or is_admin):
            raise PermissionError(
                "Chỉ chủ bài đăng hoặc Quản trị viên mới có quyền xem thông tin ghép cặp của bài viết này."
            )

    def assert_can_trigger_post_matching(
        self,
        db: Session,
        post_id: uuid.UUID,
        current_user: User,
    ) -> Post:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")
        if post.post_type != PostTypeEnum.lost:
            raise PermissionError("Chỉ chủ bài đăng Báo mất mới có thể quét lại gợi ý khớp AI.")
        self.assert_can_view_post_matches(post, current_user)
        return post

    def get_post_matches(
        self,
        db: Session,
        post_id: uuid.UUID,
        *,
        min_score: float = DEFAULT_UI_MIN_SCORE,
        limit: int = 20,
        algorithm: str = DEFAULT_PRODUCTION_ALGORITHM,
        current_user: User | None = None,
    ) -> dict[str, Any]:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None:
            raise LookupError(f"Post {post_id} not found.")
        self.assert_can_view_post_matches(post, current_user)

        selected_algo = self._resolve_algorithm(algorithm)
        is_source_lost = post.post_type == PostTypeEnum.lost

        query = db.query(MatchResult).filter(
            MatchResult.status != MatchStatusEnum.rejected,
            or_(
                MatchResult.lost_post_id == post.id,
                MatchResult.found_post_id == post.id,
            ),
        )
        # Bài Nhặt được (found): KHÔNG trả gợi ý AI thô; CHỈ trả yêu cầu nhận đồ đã được người mất gửi xác minh
        if not is_source_lost:
            query = query.filter(
                or_(
                    MatchResult.lost_confirmed.is_(True),
                    MatchResult.status == MatchStatusEnum.confirmed,
                )
            )

        records = query.order_by(MatchResult.total_score.desc()).all()
        records = [r for r in records if r.status != MatchStatusEnum.rejected]
        if not is_source_lost:
            records = [
                r
                for r in records
                if bool(getattr(r, "lost_confirmed", False))
                or r.status == MatchStatusEnum.confirmed
            ]
        if not records:
            return {
                "post_id": str(post.id),
                "post_type": post.post_type,
                "total": 0,
                "items": [],
            }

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

        user_ids = list(
            {
                p.user_id
                for p in [post, *cand_posts_map.values()]
                if getattr(p, "user_id", None) is not None
            }
        )
        users_map = user_repo.get_by_ids(db, user_ids)

        all_involved_post_ids = list(set(cand_post_ids) | {post.id})
        all_images = (
            db.query(PostImage)
            .filter(PostImage.post_id.in_(all_involved_post_ids))
            .order_by(PostImage.is_primary.desc(), PostImage.display_order.asc())
            .all()
        )
        images_by_post: dict[uuid.UUID, list[PostImage]] = {}
        images_by_id: dict[uuid.UUID, PostImage] = {}
        for img in all_images:
            images_by_post.setdefault(img.post_id, []).append(img)
            images_by_id[img.id] = img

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

        ocr_by_post = card_ocr_repo.get_by_post_ids(db, all_involved_post_ids)
        src_card_ocr = self._resolve_post_card_ocr(post, ocr_by_post, categories_map=categories_map)

        viewer_is_admin = (
            current_user is not None and getattr(current_user, "role", "user") == "admin"
        )
        items: list[dict[str, Any]] = []
        for r in deduped_records:
            cand_post_id = r.found_post_id if is_source_lost else r.lost_post_id
            src_obj_id = r.lost_object_id if is_source_lost else r.found_object_id
            cand_obj_id = r.found_object_id if is_source_lost else r.lost_object_id

            cand_post = cand_posts_map.get(cand_post_id) if cand_post_id else None
            if cand_post is None:
                continue
            if cand_post.status == PostStatusEnum.closed and not viewer_is_admin:
                continue

            src_obj = objs_by_id.get(src_obj_id) if src_obj_id else None
            cand_obj = objs_by_id.get(cand_obj_id) if cand_obj_id else None

            c_all = [(o, v) for o, v in objs_by_post.get(cand_post.id, []) if v is not None]
            c_primary = [(o, v) for o, v in c_all if o.is_primary]
            cand_objs_vecs = c_primary if c_primary else c_all

            cand_card_ocr = self._resolve_post_card_ocr(
                cand_post, ocr_by_post, categories_map=categories_map
            )
            lost_p = post if is_source_lost else cand_post
            found_p = cand_post if is_source_lost else post

            eval_res = self._evaluate_pair(
                lost_post=lost_p,
                found_post=found_p,
                lost_objs_vecs=src_objs_vecs if is_source_lost else cand_objs_vecs,
                found_objs_vecs=cand_objs_vecs if is_source_lost else src_objs_vecs,
                lost_card_ocr=src_card_ocr if is_source_lost else cand_card_ocr,
                found_card_ocr=cand_card_ocr if is_source_lost else src_card_ocr,
                algorithm=selected_algo,
            )

            if eval_res is not None:
                sc = eval_res["scores"]
                geo_eval = eval_res["geo_eval"]
                algo_scores = eval_res["algo_scores"]
                final_total_score = float(sc["total_score"])
            else:
                final_total_score = float(r.total_score or r.image_score or 0.0)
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
                algo_scores = {}
                sc = {
                    "total_score": final_total_score,
                    "image_score": float(r.image_score or final_total_score),
                    "best_pair_image_score": float(r.image_score or final_total_score),
                    "matched_views_count": 1,
                    "category_score": float(r.category_score)
                    if r.category_score is not None
                    else None,
                    "location_score": geo_eval["location_score"],
                    "time_score": None,
                    "ocr_score": None,
                    "ocr_identity_status": "neutral",
                    "raw_total_score": final_total_score,
                    "semantic_mismatch": False,
                    "active_weights_sum": 1.0,
                    "canonical_lost_group": None,
                    "canonical_found_group": None,
                }

            # Các cặp đã confirmed hoặc đã có người mất gửi xác minh (lost_confirmed=True)
            # LUÔN được giữ lại hiển thị bất kể điểm số để không bị mất liên hệ / yêu cầu đang trao đổi.
            is_protected_claim = r.status == MatchStatusEnum.confirmed or bool(
                getattr(r, "lost_confirmed", False)
            )
            if final_total_score < min_score and not is_protected_claim:
                continue

            cat_name = None
            raw_cat_name = None
            if cand_post.category_id and cand_post.category_id in categories_map:
                cat = categories_map[cand_post.category_id]
                cat_name = cat.name_vi or cat.name
                raw_cat_name = cat.name

            src_cat = (
                categories_map.get(post.category_id)
                if post.category_id and post.category_id in categories_map
                else None
            )
            src_is_card = is_card_post_context(
                post.title,
                post.description,
                src_cat.name if src_cat else None,
                src_cat.name_vi if src_cat else None,
            )
            cand_is_card = is_card_post_context(
                cand_post.title,
                cand_post.description,
                raw_cat_name,
                categories_map[cand_post.category_id].name_vi
                if cand_post.category_id and cand_post.category_id in categories_map
                else None,
            )
            cand_images = images_by_post.get(cand_post.id, [])
            image_urls = [
                u
                for u in (
                    resolve_public_image_url(img, is_card_post=cand_is_card) for img in cand_images
                )
                if u
            ]
            primary_img_url = image_urls[0] if image_urls else None

            cand_author = users_map.get(cand_post.user_id) if cand_post.user_id else None
            can_view_contact = (
                r.status == MatchStatusEnum.confirmed
                and current_user is not None
                and (
                    getattr(current_user, "role", "user") == "admin"
                    or current_user.id in (post.user_id, cand_post.user_id)
                )
            )
            contact_unlocked = r.status == MatchStatusEnum.confirmed
            counterpart_contact = _serialize_contact(cand_author) if can_view_contact else None

            cand_lat = getattr(cand_post, "latitude", None)
            cand_lng = getattr(cand_post, "longitude", None)
            cand_group = (
                sc["canonical_found_group"] if is_source_lost else sc["canonical_lost_group"]
            )

            is_handover_resolved = r.status == MatchStatusEnum.confirmed and (
                post.status == PostStatusEnum.resolved
                or cand_post.status == PostStatusEnum.resolved
            )

            items.append(
                {
                    "match_id": str(r.id),
                    "status": r.status,
                    "is_resolved": is_handover_resolved,
                    "lost_confirmed": bool(getattr(r, "lost_confirmed", False)),
                    "found_confirmed": bool(getattr(r, "found_confirmed", False)),
                    "confirmed_at": getattr(r, "confirmed_at", None),
                    "verification_note": getattr(r, "verification_note", None),
                    "contact_unlocked": contact_unlocked,
                    "counterpart_contact": counterpart_contact,
                    "created_at": r.created_at,
                    "scores": {
                        "total_score": round(final_total_score, 4),
                        "image_score": round(float(sc["image_score"]), 4),
                        "selected_algorithm": selected_algo,
                        "algo_scores": algo_scores,
                        "best_pair_image_score": round(float(sc["best_pair_image_score"]), 4),
                        "matched_views_count": int(sc["matched_views_count"]),
                        "category_score": (
                            round(float(sc["category_score"]), 4)
                            if sc["category_score"] is not None
                            else None
                        ),
                        "location_score": (
                            round(float(sc["location_score"]), 4)
                            if sc["location_score"] is not None
                            else None
                        ),
                        "distance_meters": geo_eval["distance_meters"],
                        "radius_meters": geo_eval["radius_meters"],
                        "is_location_matched": (
                            geo_eval["is_matched"]
                            if geo_eval["distance_meters"] is not None
                            else None
                        ),
                        "time_score": (
                            round(float(sc["time_score"]), 4)
                            if sc["time_score"] is not None
                            else None
                        ),
                        "ocr_score": sc["ocr_score"],
                        "ocr_identity_status": sc["ocr_identity_status"],
                        "raw_total_score": (
                            round(float(sc["raw_total_score"]), 4)
                            if sc.get("raw_total_score") is not None
                            else None
                        ),
                        "semantic_mismatch": bool(sc.get("semantic_mismatch", False)),
                        "active_weights_sum": float(sc.get("active_weights_sum", 1.0)),
                        "canonical_lost_group": sc.get("canonical_lost_group"),
                        "canonical_found_group": sc.get("canonical_found_group"),
                    },
                    "source_object": (
                        {
                            "id": str(src_obj.id),
                            "label": src_obj.label,
                            "confidence": float(src_obj.confidence),
                            "crop_image_url": resolve_public_crop_url(
                                src_obj,
                                images_by_id.get(src_obj.image_id),
                                is_card_post=src_is_card,
                            ),
                        }
                        if src_obj
                        else None
                    ),
                    "candidate_object": (
                        {
                            "id": str(cand_obj.id),
                            "label": cand_obj.label,
                            "confidence": float(cand_obj.confidence),
                            "crop_image_url": resolve_public_crop_url(
                                cand_obj,
                                images_by_id.get(cand_obj.image_id),
                                is_card_post=cand_is_card,
                            ),
                        }
                        if cand_obj
                        else None
                    ),
                    "candidate_post": {
                        "id": str(cand_post.id),
                        "title": cand_post.title,
                        "description": cand_post.description,
                        "post_type": cand_post.post_type,
                        "status": cand_post.status,
                        "category_id": str(cand_post.category_id)
                        if cand_post.category_id
                        else None,
                        "category_name": cat_name,
                        "canonical_group": cand_group,
                        "author": (
                            {"id": str(cand_author.id), "full_name": cand_author.full_name}
                            if cand_author
                            else None
                        ),
                        "location_name": cand_post.location_name,
                        "latitude": float(cand_lat) if cand_lat is not None else None,
                        "longitude": float(cand_lng) if cand_lng is not None else None,
                        "radius_meters": float(
                            getattr(cand_post, "radius_meters", None) or DEFAULT_ROUTE_RADIUS_METERS
                        ),
                        "route_points": _serialize_route(cand_post),
                        "event_time": cand_post.event_time,
                        "created_at": cand_post.created_at,
                        "primary_image_url": primary_img_url,
                        "image_urls": image_urls,
                    },
                }
            )

        items.sort(key=lambda item: item["scores"]["total_score"], reverse=True)
        total_matches = len(items)
        items = items[:limit]

        return {
            "post_id": str(post.id),
            "post_type": post.post_type,
            "total": total_matches,
            "items": items,
        }

    def _load_match_and_posts(
        self, db: Session, match_id: uuid.UUID, *, for_update: bool = False
    ) -> tuple[MatchResult, Post, Post]:
        """
        Tải MatchResult và 2 Post liên quan.
        Khi `for_update=True` trên Session thật, LUÔN tuân thủ thứ tự khóa toàn cục:
        1. Đọc `(lost_post_id, found_post_id)` không khóa.
        2. Khóa 2 bản ghi `Post` theo thứ tự `Post.id ASC FOR UPDATE`.
        3. Sau đó mới khóa `MatchResult` (`FOR UPDATE`).
        Thứ tự khóa Post -> MatchResult này triệt tiêu hoàn toàn nguy cơ deadlock AB-BA
        khi hai giao dịch trao trả có chung một bài đăng chạy đồng thời.
        """
        if for_update and isinstance(db, Session):
            pair_row = (
                db.query(MatchResult.lost_post_id, MatchResult.found_post_id)
                .filter(MatchResult.id == match_id)
                .first()
            )
            if pair_row is None:
                raise LookupError(f"MatchResult {match_id} not found.")
            post_ids = sorted({pid for pid in (pair_row[0], pair_row[1]) if pid is not None})
            locked_posts = (
                db.query(Post)
                .filter(Post.id.in_(post_ids))
                .order_by(Post.id.asc())
                .with_for_update()
                .all()
                if post_ids
                else []
            )
            posts = {p.id: p for p in locked_posts}
            record = (
                db.query(MatchResult).filter(MatchResult.id == match_id).with_for_update().first()
            )
            if record is None:
                raise LookupError(f"MatchResult {match_id} not found.")
        else:
            record = match_result_repo.get(db, match_id)
            if record is None:
                raise LookupError(f"MatchResult {match_id} not found.")
            post_ids = [
                pid for pid in (record.lost_post_id, record.found_post_id) if pid is not None
            ]
            posts = {p.id: p for p in db.query(Post).filter(Post.id.in_(post_ids)).all()}
        lost_post = posts.get(record.lost_post_id)
        found_post = posts.get(record.found_post_id)
        if lost_post is None or found_post is None:
            raise LookupError("Không tìm thấy bài đăng liên quan tới kết quả ghép cặp.")
        return record, lost_post, found_post

    def _resolve_actor_side(self, lost_post: Post, found_post: Post, current_user: User) -> str:
        # Ưu tiên xác định đúng vai trò chủ bài Mất / chủ bài Nhặt TRƯỚC khi xét role='admin'
        # để tài khoản admin khi đăng bài vẫn tuân thủ nghiêm ngặt xác nhận 2 chiều.
        is_lost_owner = lost_post.user_id is not None and lost_post.user_id == current_user.id
        is_found_owner = found_post.user_id is not None and found_post.user_id == current_user.id
        if is_lost_owner and not is_found_owner:
            return "lost"
        if is_found_owner and not is_lost_owner:
            return "found"
        if is_lost_owner and is_found_owner:
            return "both"
        if getattr(current_user, "role", "user") == "admin":
            return "admin"
        raise PermissionError(
            "Chỉ chủ bài đăng Mất, chủ bài đăng Nhặt hoặc Admin mới có quyền thao tác."
        )

    def confirm_match(
        self,
        db: Session,
        match_id: uuid.UUID,
        *,
        current_user: User,
        verification_note: str | None = None,
    ) -> dict[str, Any]:
        """
        Luồng xác nhận 2 chiều nghiêm ngặt (Kiểu 2):
        - Ghi nhận xác nhận từ phía người mất hoặc người nhặt (kèm đặc điểm bí mật đối soát nếu có).
        - Chỉ khi CẢ HAI phía cùng xác nhận (kể cả khi 1 trong 2 chủ bài có role='admin') thì mới
          chuyển sang `confirmed` và mở khóa thông tin liên hệ (SĐT/Email) của đối phương.
        """
        record, lost_post, found_post = self._load_match_and_posts(db, match_id, for_update=True)
        side = self._resolve_actor_side(lost_post, found_post, current_user)

        if record.status == MatchStatusEnum.rejected:
            raise ValueError("Gợi ý ghép cặp này đã bị từ chối trước đó.")
        if lost_post.status != PostStatusEnum.active or found_post.status != PostStatusEnum.active:
            raise ValueError(
                "Một trong hai bài đăng không còn đang hoạt động, không thể xác nhận ghép cặp."
            )

        was_already_confirmed = record.status == MatchStatusEnum.confirmed
        prev_lost_confirmed = bool(getattr(record, "lost_confirmed", False))
        prev_found_confirmed = bool(getattr(record, "found_confirmed", False))

        if (
            side != "found"
            and verification_note is not None
            and verification_note.strip()
            and not (getattr(record, "verification_note", None) or "").strip()
        ):
            record.verification_note = verification_note.strip()

        if side == "lost":
            record.lost_confirmed = True
            if found_post.user_id is None:
                record.found_confirmed = True
        elif side == "found":
            record.found_confirmed = True
            if lost_post.user_id is None:
                record.lost_confirmed = True
        elif side == "both":
            record.lost_confirmed = True
            record.found_confirmed = True
        elif side == "admin":
            if lost_post.user_id is not None and found_post.user_id is not None:
                raise PermissionError(
                    "Cần cả hai chủ bài đăng tự xác nhận để bảo vệ quyền riêng tư SĐT/Email."
                )
            record.lost_confirmed = True
            record.found_confirmed = True

        if record.lost_confirmed and record.found_confirmed:
            record.status = MatchStatusEnum.confirmed
            if record.confirmed_at is None:
                record.confirmed_at = datetime.now(timezone.utc)
        else:
            record.status = MatchStatusEnum.pending

        if record.status == MatchStatusEnum.confirmed and not was_already_confirmed:
            if side == "lost":
                notification_service.notify_match_confirmed(
                    db,
                    recipient_user_id=found_post.user_id,
                    actor=current_user,
                    target_post=found_post,
                    match_id=record.id,
                )
            elif side == "found":
                notification_service.notify_match_confirmed(
                    db,
                    recipient_user_id=lost_post.user_id,
                    actor=current_user,
                    target_post=lost_post,
                    match_id=record.id,
                )
        elif record.status == MatchStatusEnum.pending:
            is_new_claim = (side == "lost" and not prev_lost_confirmed) or (
                side == "found" and not prev_found_confirmed
            )
            if is_new_claim:
                target_post = found_post if side == "lost" else lost_post
                notification_service.notify_claim_received(
                    db,
                    recipient_user_id=target_post.user_id,
                    actor=current_user,
                    target_post=target_post,
                    match_id=record.id,
                    verification_note=getattr(record, "verification_note", None),
                )

        db.commit()

        contact_unlocked = record.status == MatchStatusEnum.confirmed
        counterpart_contact = None
        if contact_unlocked:
            counterpart_uid = found_post.user_id if side == "lost" else lost_post.user_id
            if side == "admin":
                counterpart_uid = found_post.user_id or lost_post.user_id
            if counterpart_uid is not None:
                users_map = user_repo.get_by_ids(db, [counterpart_uid])
                counterpart_contact = _serialize_contact(users_map.get(counterpart_uid))

        return {
            "match_id": str(record.id),
            "status": record.status,
            "lost_confirmed": bool(record.lost_confirmed),
            "found_confirmed": bool(record.found_confirmed),
            "confirmed_at": record.confirmed_at,
            "verification_note": getattr(record, "verification_note", None),
            "contact_unlocked": contact_unlocked,
            "counterpart_contact": counterpart_contact,
        }

    def reject_match(
        self,
        db: Session,
        match_id: uuid.UUID,
        *,
        current_user: User,
    ) -> dict[str, Any]:
        """Từ chối gợi ý ghép cặp (kể cả sau khi liên hệ không khớp); hai bài đăng giữ nguyên trạng thái active."""
        record, lost_post, found_post = self._load_match_and_posts(db, match_id, for_update=True)
        side = self._resolve_actor_side(lost_post, found_post, current_user)

        if (
            record.status == MatchStatusEnum.confirmed
            and lost_post.status == PostStatusEnum.resolved
            and found_post.status == PostStatusEnum.resolved
        ):
            raise ValueError("Giao dịch này đã hoàn tất bàn giao đồ, không thể hủy.")

        was_claimed = bool(
            getattr(record, "lost_confirmed", False)
            or getattr(record, "found_confirmed", False)
            or record.status == MatchStatusEnum.confirmed
        )

        record.status = MatchStatusEnum.rejected
        record.lost_confirmed = False
        record.found_confirmed = False
        record.confirmed_at = None

        if was_claimed:
            if side == "lost":
                notification_service.notify_claim_rejected(
                    db,
                    recipient_user_id=found_post.user_id,
                    actor=current_user,
                    target_post=found_post,
                    match_id=record.id,
                )
            elif side == "found":
                notification_service.notify_claim_rejected(
                    db,
                    recipient_user_id=lost_post.user_id,
                    actor=current_user,
                    target_post=lost_post,
                    match_id=record.id,
                )
            elif side == "admin":
                for target_p in (lost_post, found_post):
                    notification_service.notify_claim_rejected(
                        db,
                        recipient_user_id=target_p.user_id,
                        actor=current_user,
                        target_post=target_p,
                        match_id=record.id,
                    )

        db.commit()

        return {
            "match_id": str(record.id),
            "status": record.status,
            "lost_confirmed": False,
            "found_confirmed": False,
            "confirmed_at": None,
            "contact_unlocked": False,
            "counterpart_contact": None,
        }

    def resolve_match(
        self,
        db: Session,
        match_id: uuid.UUID,
        *,
        current_user: User,
    ) -> dict[str, Any]:
        """
        Hoàn tất trao trả đồ sau khi 2 bên đã xác nhận khớp (`confirmed`):
        1. Chuyển cả `lost_post` và `found_post` sang `resolved`.
        2. Đóng toàn bộ các `match_results` khác còn đang `pending` của 2 bài đăng này sang `rejected`.
        """
        record, lost_post, found_post = self._load_match_and_posts(db, match_id, for_update=True)
        side = self._resolve_actor_side(lost_post, found_post, current_user)

        if record.status != MatchStatusEnum.confirmed:
            raise ValueError("Cần cả hai bên xác nhận khớp (confirmed) trước khi hoàn tất trả đồ.")
        if lost_post.status != PostStatusEnum.active or found_post.status != PostStatusEnum.active:
            raise ValueError("Một trong hai bài đăng đã hoàn tất trao trả hoặc bị đóng trước đó.")

        lost_post.status = PostStatusEnum.resolved
        found_post.status = PostStatusEnum.resolved

        competing_query = db.query(MatchResult).filter(
            MatchResult.id != record.id,
            MatchResult.status != MatchStatusEnum.rejected,
            or_(
                MatchResult.lost_post_id == lost_post.id,
                MatchResult.found_post_id == lost_post.id,
                MatchResult.lost_post_id == found_post.id,
                MatchResult.found_post_id == found_post.id,
            ),
        )
        if isinstance(db, Session):
            competing_matches = (
                competing_query.order_by(MatchResult.id.asc()).with_for_update().all()
            )
        else:
            competing_matches = competing_query.all()
        claimed_competing_pairs: list[tuple[uuid.UUID, uuid.UUID]] = []
        for other in competing_matches:
            other_was_claimed = bool(
                getattr(other, "lost_confirmed", False)
                or getattr(other, "found_confirmed", False)
                or other.status == MatchStatusEnum.confirmed
            )
            if other_was_claimed:
                third_post_id = (
                    other.lost_post_id
                    if other.lost_post_id not in (lost_post.id, found_post.id)
                    else other.found_post_id
                )
                if third_post_id is not None:
                    claimed_competing_pairs.append((other.id, third_post_id))
            other.status = MatchStatusEnum.rejected
            other.lost_confirmed = False
            other.found_confirmed = False
            other.confirmed_at = None

        if side == "lost":
            notification_service.notify_handover_resolved(
                db,
                recipient_user_id=found_post.user_id,
                actor=current_user,
                target_post=found_post,
                match_id=record.id,
            )
        elif side == "found":
            notification_service.notify_handover_resolved(
                db,
                recipient_user_id=lost_post.user_id,
                actor=current_user,
                target_post=lost_post,
                match_id=record.id,
            )
        elif side == "admin":
            for target_p in (lost_post, found_post):
                notification_service.notify_handover_resolved(
                    db,
                    recipient_user_id=target_p.user_id,
                    actor=current_user,
                    target_post=target_p,
                    match_id=record.id,
                )

        if claimed_competing_pairs and isinstance(db, Session):
            third_post_ids = list({pid for _, pid in claimed_competing_pairs})
            third_posts_map = {
                p.id: p for p in db.query(Post).filter(Post.id.in_(third_post_ids)).all()
            }
            for other_match_id, third_pid in claimed_competing_pairs:
                third_post = third_posts_map.get(third_pid)
                if third_post is not None:
                    notification_service.notify_claim_closed_by_other(
                        db,
                        recipient_user_id=third_post.user_id,
                        target_post=third_post,
                        match_id=other_match_id,
                    )

        db.commit()
        return {
            "match_id": str(record.id),
            "resolved": True,
            "lost_post_id": str(lost_post.id),
            "found_post_id": str(found_post.id),
            "closed_pending_matches": len(competing_matches),
        }

    def update_match_status(
        self,
        db: Session,
        match_id: uuid.UUID,
        status: MatchStatusEnum,
        *,
        current_user: User,
        verification_note: str | None = None,
    ) -> dict[str, Any]:
        """Tương thích endpoint PATCH /{match_id}/status: điều hướng về luồng xác nhận 2 chiều / từ chối."""
        if status == MatchStatusEnum.confirmed:
            return self.confirm_match(
                db,
                match_id,
                current_user=current_user,
                verification_note=verification_note,
            )
        if status == MatchStatusEnum.rejected:
            return self.reject_match(db, match_id, current_user=current_user)

        # Đặt lại về pending chỉ cho admin (kiểm tra trực tiếp role thay vì side để Admin sở hữu bài vẫn thao tác được)
        if getattr(current_user, "role", "user") != "admin":
            raise PermissionError("Chỉ quản trị viên mới có thể đặt lại trạng thái về pending.")
        record, _, _ = self._load_match_and_posts(db, match_id, for_update=True)
        record.status = MatchStatusEnum.pending
        record.lost_confirmed = False
        record.found_confirmed = False
        record.confirmed_at = None
        db.commit()
        return {
            "match_id": str(record.id),
            "status": record.status,
            "lost_confirmed": False,
            "found_confirmed": False,
            "confirmed_at": None,
            "contact_unlocked": False,
            "counterpart_contact": None,
        }

    def get_my_matches(
        self,
        db: Session,
        current_user: User,
        *,
        status: MatchStatusEnum | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Lấy toàn bộ gợi ý ghép cặp liên quan tới các bài đăng của người dùng hiện tại."""
        my_posts = db.query(Post).filter(Post.user_id == current_user.id).all()
        if not my_posts:
            return {"user_id": str(current_user.id), "total": 0, "items": []}

        my_posts_map = {p.id: p for p in my_posts}
        my_post_ids = list(my_posts_map.keys())

        # Hộp thư Yêu cầu nhận / trả CHỈ chứa các ca đã có xác nhận/claim (loại bỏ sạch gợi ý AI thô cho cả Lost & Found)
        query = db.query(MatchResult).filter(
            and_(
                or_(
                    MatchResult.lost_post_id.in_(my_post_ids),
                    MatchResult.found_post_id.in_(my_post_ids),
                ),
                or_(
                    MatchResult.lost_confirmed.is_(True),
                    MatchResult.found_confirmed.is_(True),
                    MatchResult.status == MatchStatusEnum.confirmed,
                ),
            )
        )
        if status is not None:
            query = query.filter(MatchResult.status == status)

        records = query.order_by(MatchResult.total_score.desc()).limit(limit).all()
        if not records:
            return {"user_id": str(current_user.id), "total": 0, "items": []}

        counterpart_ids: set[uuid.UUID] = set()
        for r in records:
            if r.lost_post_id in my_posts_map and r.found_post_id:
                counterpart_ids.add(r.found_post_id)
            elif r.found_post_id in my_posts_map and r.lost_post_id:
                counterpart_ids.add(r.lost_post_id)

        cp_posts_map = (
            {p.id: p for p in db.query(Post).filter(Post.id.in_(counterpart_ids)).all()}
            if counterpart_ids
            else {}
        )
        cat_ids = {p.category_id for p in cp_posts_map.values() if p.category_id is not None}
        categories_map = (
            {c.id: c for c in db.query(Category).filter(Category.id.in_(cat_ids)).all()}
            if cat_ids
            else {}
        )
        cp_user_ids = list({p.user_id for p in cp_posts_map.values() if p.user_id is not None})
        users_map = user_repo.get_by_ids(db, cp_user_ids)

        all_images = (
            db.query(PostImage)
            .filter(PostImage.post_id.in_(counterpart_ids))
            .order_by(PostImage.is_primary.desc(), PostImage.display_order.asc())
            .all()
            if counterpart_ids
            else []
        )
        images_by_post: dict[uuid.UUID, list[PostImage]] = {}
        for img in all_images:
            images_by_post.setdefault(img.post_id, []).append(img)

        items: list[dict[str, Any]] = []
        for r in records:
            if r.lost_post_id in my_posts_map:
                my_post = my_posts_map[r.lost_post_id]
                cp_post = cp_posts_map.get(r.found_post_id) if r.found_post_id else None
                my_conf = bool(getattr(r, "lost_confirmed", False))
                cp_conf = bool(getattr(r, "found_confirmed", False))
            else:
                my_post = my_posts_map.get(r.found_post_id)
                cp_post = cp_posts_map.get(r.lost_post_id) if r.lost_post_id else None
                my_conf = bool(getattr(r, "found_confirmed", False))
                cp_conf = bool(getattr(r, "lost_confirmed", False))

            if my_post is None or cp_post is None:
                continue
            if cp_post.status == PostStatusEnum.closed:
                continue

            has_active_claim = (
                bool(getattr(r, "lost_confirmed", False))
                or bool(getattr(r, "found_confirmed", False))
                or r.status == MatchStatusEnum.confirmed
            )
            if not has_active_claim:
                continue

            cp_cat = categories_map.get(cp_post.category_id) if cp_post.category_id else None
            cp_author = users_map.get(cp_post.user_id) if cp_post.user_id else None
            cp_imgs = images_by_post.get(cp_post.id, [])
            cp_is_card = is_card_post_context(
                cp_post.title,
                cp_post.description,
                cp_cat.name if cp_cat else None,
                cp_cat.name_vi if cp_cat else None,
            )
            img_urls = [
                u
                for u in (resolve_public_image_url(img, is_card_post=cp_is_card) for img in cp_imgs)
                if u
            ]
            unlocked = (
                r.status == MatchStatusEnum.confirmed
                and my_post.status != PostStatusEnum.closed
                and cp_post.status != PostStatusEnum.closed
            )
            is_handover_resolved = unlocked and (
                my_post.status == PostStatusEnum.resolved
                or cp_post.status == PostStatusEnum.resolved
            )

            items.append(
                {
                    "match_id": str(r.id),
                    "status": r.status,
                    "is_resolved": is_handover_resolved,
                    "my_post_id": str(my_post.id),
                    "my_post_title": my_post.title,
                    "my_post_type": my_post.post_type,
                    "my_post_status": my_post.status,
                    "my_confirmed": my_conf,
                    "counterpart_confirmed": cp_conf,
                    "lost_confirmed": bool(getattr(r, "lost_confirmed", False)),
                    "found_confirmed": bool(getattr(r, "found_confirmed", False)),
                    "confirmed_at": getattr(r, "confirmed_at", None),
                    "verification_note": getattr(r, "verification_note", None),
                    "contact_unlocked": unlocked,
                    "counterpart_contact": _serialize_contact(cp_author) if unlocked else None,
                    "total_score": round(float(r.total_score or 0.0), 4),
                    "image_score": round(float(r.image_score or 0.0), 4),
                    "category_score": (
                        round(float(r.category_score), 4) if r.category_score is not None else None
                    ),
                    "created_at": r.created_at,
                    "counterpart_post": {
                        "id": str(cp_post.id),
                        "title": cp_post.title,
                        "description": cp_post.description,
                        "post_type": cp_post.post_type,
                        "status": cp_post.status,
                        "category_id": str(cp_post.category_id) if cp_post.category_id else None,
                        "category_name": (cp_cat.name_vi or cp_cat.name) if cp_cat else None,
                        "canonical_group": None,
                        "author": (
                            {"id": str(cp_author.id), "full_name": cp_author.full_name}
                            if cp_author
                            else None
                        ),
                        "location_name": cp_post.location_name,
                        "latitude": float(cp_post.latitude)
                        if cp_post.latitude is not None
                        else None,
                        "longitude": float(cp_post.longitude)
                        if cp_post.longitude is not None
                        else None,
                        "radius_meters": float(
                            getattr(cp_post, "radius_meters", None) or DEFAULT_ROUTE_RADIUS_METERS
                        ),
                        "route_points": _serialize_route(cp_post),
                        "event_time": cp_post.event_time,
                        "created_at": cp_post.created_at,
                        "primary_image_url": img_urls[0] if img_urls else None,
                        "image_urls": img_urls,
                    },
                }
            )

        return {"user_id": str(current_user.id), "total": len(items), "items": items}

    def get_stats(self, db: Session) -> dict[str, int]:
        return match_result_repo.get_stats(db)


matching_service = MatchingService()
