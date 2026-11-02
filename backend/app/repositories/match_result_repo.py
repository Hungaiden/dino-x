import uuid

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.detected_object import DetectedObject
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum
from app.models.match_result import MatchResult
from app.models.object_embedding import ObjectEmbedding
from app.models.post import Post
from app.repositories.base_repo import CRUDBase


class MatchResultRepository(CRUDBase[MatchResult]):
    def search_similar_candidates(
        self,
        db: Session,
        *,
        query_embedding: list[float],
        target_post_type: PostTypeEnum,
        exclude_post_id: uuid.UUID | None = None,
        limit: int = 40,
    ) -> list[tuple[DetectedObject, Post, float]]:
        """
        Dùng pgvector (cosine_distance) tìm các detected_objects thuộc bài đăng đối ứng
        (lost -> tìm found đang active, found -> tìm lost đang active).
        """
        distance_expr = ObjectEmbedding.image_embedding.cosine_distance(query_embedding).label(
            "cosine_distance"
        )

        query = (
            db.query(DetectedObject, Post, distance_expr)
            .join(Post, Post.id == DetectedObject.post_id)
            .join(ObjectEmbedding, ObjectEmbedding.object_id == DetectedObject.id)
            .filter(
                Post.post_type == target_post_type,
                Post.status == PostStatusEnum.active,
                ObjectEmbedding.image_embedding.isnot(None),
            )
        )

        if exclude_post_id is not None:
            query = query.filter(Post.id != exclude_post_id)

        rows = query.order_by(distance_expr.asc()).limit(limit).all()
        return [(obj, post, float(dist)) for obj, post, dist in rows]

    def get_by_post_pair(
        self,
        db: Session,
        *,
        lost_post_id: uuid.UUID,
        found_post_id: uuid.UUID,
    ) -> list[MatchResult]:
        return (
            db.query(MatchResult)
            .filter(
                MatchResult.lost_post_id == lost_post_id,
                MatchResult.found_post_id == found_post_id,
            )
            .order_by(MatchResult.total_score.desc())
            .all()
        )

    def upsert_match_result(
        self,
        db: Session,
        *,
        lost_post_id: uuid.UUID,
        found_post_id: uuid.UUID,
        lost_object_id: uuid.UUID,
        found_object_id: uuid.UUID,
        total_score: float,
        image_score: float,
        category_score: float,
    ) -> tuple[MatchResult, bool]:
        """
        Tạo mới hoặc cập nhật ĐÚNG 1 bản ghi duy nhất cho mỗi cặp bài đăng (lost_post_id, found_post_id).
        Nếu có nhiều bản ghi cũ bị trùng cho cùng cặp bài đăng, giữ lại 1 bản ghi (ưu tiên bản ghi
        đã confirmed/rejected) và xóa các bản ghi dư thừa.
        """
        existing_records = self.get_by_post_pair(
            db, lost_post_id=lost_post_id, found_post_id=found_post_id
        )
        if existing_records:
            # Ưu tiên giữ lại bản ghi đã được người dùng xác nhận/từ chối
            existing_records.sort(key=lambda r: 0 if r.status != MatchStatusEnum.pending else 1)
            primary_record = existing_records[0]
            for extra in existing_records[1:]:
                db.delete(extra)

            primary_record.lost_object_id = lost_object_id
            primary_record.found_object_id = found_object_id
            primary_record.total_score = total_score
            primary_record.image_score = image_score
            primary_record.category_score = category_score
            db.flush()
            return primary_record, False

        record = MatchResult(
            lost_post_id=lost_post_id,
            found_post_id=found_post_id,
            lost_object_id=lost_object_id,
            found_object_id=found_object_id,
            total_score=total_score,
            image_score=image_score,
            category_score=category_score,
            status=MatchStatusEnum.pending,
        )
        db.add(record)
        db.flush()
        return record, True

    def delete_stale_pending_for_post(
        self,
        db: Session,
        post_id: uuid.UUID,
        *,
        keep_match_ids: set[uuid.UUID],
    ) -> int:
        """
        Xóa các bản ghi pending cũ của post_id không còn nằm trong danh sách khớp hợp lệ mới
        (ví dụ các cặp ghép chéo khác loại đồ vật từ thuật toán cũ).
        """
        records = (
            db.query(MatchResult)
            .filter(
                or_(
                    MatchResult.lost_post_id == post_id,
                    MatchResult.found_post_id == post_id,
                ),
                MatchResult.status == MatchStatusEnum.pending,
            )
            .all()
        )
        deleted = 0
        for rec in records:
            if rec.id not in keep_match_ids:
                db.delete(rec)
                deleted += 1
        if deleted > 0:
            db.flush()
        return deleted

    def get_matches_for_post(
        self,
        db: Session,
        post_id: uuid.UUID,
        *,
        min_score: float = 0.0,
        limit: int = 20,
    ) -> list[MatchResult]:
        rows = (
            db.query(MatchResult)
            .filter(
                or_(
                    MatchResult.lost_post_id == post_id,
                    MatchResult.found_post_id == post_id,
                ),
                MatchResult.total_score >= min_score,
            )
            .order_by(MatchResult.total_score.desc())
            .all()
        )
        # Đảm bảo khử trùng lặp tuyệt đối theo bài đăng đối ứng khi đọc ra
        deduped: list[MatchResult] = []
        seen_counterparts: set[uuid.UUID] = set()
        for row in rows:
            counterpart_id = row.found_post_id if row.lost_post_id == post_id else row.lost_post_id
            if counterpart_id is None or counterpart_id in seen_counterparts:
                continue
            seen_counterparts.add(counterpart_id)
            deduped.append(row)
            if len(deduped) >= limit:
                break
        return deduped

    def update_status(
        self,
        db: Session,
        match_id: uuid.UUID,
        status: MatchStatusEnum,
    ) -> MatchResult | None:
        record = self.get(db, match_id)
        if record is None:
            return None
        record.status = status
        db.flush()
        return record

    def get_stats(self, db: Session) -> dict[str, int]:
        total = db.query(MatchResult).count()
        pending = (
            db.query(MatchResult).filter(MatchResult.status == MatchStatusEnum.pending).count()
        )
        confirmed = (
            db.query(MatchResult).filter(MatchResult.status == MatchStatusEnum.confirmed).count()
        )
        rejected = (
            db.query(MatchResult).filter(MatchResult.status == MatchStatusEnum.rejected).count()
        )
        return {
            "total_matches": total,
            "pending": pending,
            "confirmed": confirmed,
            "rejected": rejected,
        }


match_result_repo = MatchResultRepository(MatchResult)
