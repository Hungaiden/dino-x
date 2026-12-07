import csv
import io
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.privacy.card_redactor import resolve_public_image_url
from app.models.category import Category
from app.models.enums import MatchStatusEnum, PostStatusEnum, PostTypeEnum
from app.models.match_result import MatchResult
from app.models.post import Post
from app.models.post_image import PostImage
from app.models.post_report import PostReport
from app.models.user import User
from app.repositories.card_ocr_repo import card_ocr_repo
from app.repositories.user_repo import user_repo
from app.services.notification_service import notification_service

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_csv_cell(value: Any) -> str:
    """Chống CSV Formula Injection khi mở tệp CSV bằng Excel / Google Sheets."""
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""
    if text[0] in _CSV_FORMULA_PREFIXES or text.lstrip().startswith(_CSV_FORMULA_PREFIXES):
        return f"'{text}"
    return text


class AdminService:
    def create_post_report(
        self,
        db: Session,
        *,
        post_id: uuid.UUID,
        reporter: User,
        reason: str,
        details: str | None = None,
    ) -> PostReport:
        post = db.query(Post).filter(Post.id == post_id).first()
        if post is None or post.status == PostStatusEnum.closed:
            raise LookupError(f"Post {post_id} not found.")
        if post.user_id is not None and post.user_id == reporter.id:
            raise ValueError("Bạn không thể tự báo cáo bài đăng của chính mình.")

        existing_pending = (
            db.query(PostReport)
            .filter(
                PostReport.post_id == post.id,
                PostReport.reporter_id == reporter.id,
                PostReport.status == "pending",
            )
            .first()
        )
        if existing_pending is not None:
            raise FileExistsError(
                "Bạn đã gửi báo cáo cho bài đăng này và đang chờ quản trị viên duyệt."
            )

        report = PostReport(
            post_id=post.id,
            reporter_id=reporter.id,
            reason=reason,
            details=details.strip() if details else None,
            status="pending",
        )
        db.add(report)
        try:
            db.commit()
        except IntegrityError as err:
            db.rollback()
            raise FileExistsError(
                "Bạn đã gửi báo cáo cho bài đăng này và đang chờ quản trị viên duyệt."
            ) from err
        db.refresh(report)
        return report

    def _cascade_close_post_moderation(
        self,
        db: Session,
        post_ids: list[uuid.UUID],
        *,
        admin_user: User | None = None,
        exclude_report_id: uuid.UUID | None = None,
        reviewed_at: datetime | None = None,
    ) -> None:
        """
        Khi Admin ẩn/đóng bài (`closed`):
        1. Chuyển toàn bộ MatchResult đang `pending` liên quan sang `rejected` (reset cờ confirm).
        2. Đóng toàn bộ các PostReport `pending` khác của cùng bài đăng.
        """
        if not post_ids:
            return
        now = reviewed_at or datetime.now(timezone.utc)
        (
            db.query(MatchResult)
            .filter(
                MatchResult.status == MatchStatusEnum.pending,
                or_(
                    MatchResult.lost_post_id.in_(post_ids),
                    MatchResult.found_post_id.in_(post_ids),
                ),
            )
            .update(
                {
                    MatchResult.status: MatchStatusEnum.rejected,
                    MatchResult.lost_confirmed: False,
                    MatchResult.found_confirmed: False,
                    MatchResult.confirmed_at: None,
                },
                synchronize_session=False,
            )
        )
        report_q = db.query(PostReport).filter(
            PostReport.post_id.in_(post_ids),
            PostReport.status == "pending",
        )
        if exclude_report_id is not None:
            report_q = report_q.filter(PostReport.id != exclude_report_id)
        report_q.update(
            {
                PostReport.status: "resolved_hidden",
                PostReport.reviewed_by: admin_user.id if admin_user else None,
                PostReport.reviewed_at: now,
            },
            synchronize_session=False,
        )

    def _hydrate_reports(
        self,
        db: Session,
        reports: list[PostReport],
    ) -> list[dict[str, Any]]:
        if not reports:
            return []

        post_ids = list({r.post_id for r in reports if r.post_id is not None})
        posts_map = (
            {p.id: p for p in db.query(Post).filter(Post.id.in_(post_ids)).all()}
            if post_ids
            else {}
        )
        cat_ids = list({p.category_id for p in posts_map.values() if p.category_id is not None})
        categories_map = (
            {c.id: c for c in db.query(Category).filter(Category.id.in_(cat_ids)).all()}
            if cat_ids
            else {}
        )
        user_ids = list(
            {
                uid
                for uid in (
                    [r.reporter_id for r in reports] + [p.user_id for p in posts_map.values()]
                )
                if uid is not None
            }
        )
        users_map = user_repo.get_by_ids(db, user_ids)

        all_images = (
            db.query(PostImage)
            .filter(PostImage.post_id.in_(post_ids))
            .order_by(PostImage.is_primary.desc(), PostImage.display_order.asc())
            .all()
            if post_ids
            else []
        )
        images_by_post: dict[uuid.UUID, list[PostImage]] = {}
        for img in all_images:
            images_by_post.setdefault(img.post_id, []).append(img)

        ocr_by_post = card_ocr_repo.get_by_post_ids(db, post_ids)

        items: list[dict[str, Any]] = []
        for r in reports:
            post = posts_map.get(r.post_id)
            reporter = users_map.get(r.reporter_id) if r.reporter_id else None
            post_summary = None
            if post is not None:
                cat = categories_map.get(post.category_id) if post.category_id else None
                author = users_map.get(post.user_id) if post.user_id else None
                p_imgs = images_by_post.get(post.id, [])
                raw_img_urls = [
                    u
                    for u in (resolve_public_image_url(img, include_raw=True) for img in p_imgs)
                    if u
                ]
                blurred_img_urls = [img.blurred_url for img in p_imgs if img.blurred_url]
                post_summary = {
                    "id": str(post.id),
                    "title": post.title,
                    "post_type": post.post_type,
                    "status": post.status,
                    "category_name": (cat.name_vi or cat.name) if cat else None,
                    "location_name": post.location_name,
                    "author_name": author.full_name if author else None,
                    "primary_image_url": raw_img_urls[0] if raw_img_urls else None,
                    "image_urls": raw_img_urls,
                    "raw_image_urls": raw_img_urls,
                    "blurred_image_urls": blurred_img_urls,
                    "card_ocr_results": ocr_by_post.get(post.id, []),
                    "created_at": post.created_at,
                }

            items.append(
                {
                    "id": str(r.id),
                    "reason": r.reason,
                    "details": r.details,
                    "status": r.status,
                    "reporter_name": reporter.full_name if reporter else "Hệ thống / Ẩn danh",
                    "reporter_email": reporter.email if reporter else None,
                    "reviewed_at": r.reviewed_at,
                    "created_at": r.created_at,
                    "post": post_summary,
                }
            )
        return items

    def get_overview(self, db: Session, *, days: int = 30) -> dict[str, Any]:
        safe_days = max(7, min(int(days), 90))
        active_posts = db.query(Post).filter(Post.status == PostStatusEnum.active).count()
        active_lost = (
            db.query(Post)
            .filter(Post.status == PostStatusEnum.active, Post.post_type == PostTypeEnum.lost)
            .count()
        )
        active_found = (
            db.query(Post)
            .filter(Post.status == PostStatusEnum.active, Post.post_type == PostTypeEnum.found)
            .count()
        )
        resolved_posts = db.query(Post).filter(Post.status == PostStatusEnum.resolved).count()
        closed_posts = db.query(Post).filter(Post.status == PostStatusEnum.closed).count()

        pending_matches = (
            db.query(MatchResult).filter(MatchResult.status == MatchStatusEnum.pending).count()
        )
        confirmed_matches = (
            db.query(MatchResult).filter(MatchResult.status == MatchStatusEnum.confirmed).count()
        )
        pending_reports = db.query(PostReport).filter(PostReport.status == "pending").count()

        total_users = db.query(User).count()
        active_users = db.query(User).filter(User.is_active.is_(True)).count()
        total_categories = db.query(Category).count()

        # Biểu đồ hoạt động N ngày gần nhất
        today = datetime.now(timezone.utc).date()
        start_date = today - timedelta(days=safe_days - 1)
        start_dt = datetime(start_date.year, start_date.month, start_date.day, tzinfo=timezone.utc)

        recent_posts = db.query(Post).filter(Post.created_at >= start_dt).all()
        buckets: dict[str, dict[str, int]] = {}
        for offset in range(safe_days):
            d_str = (start_date + timedelta(days=offset)).isoformat()
            buckets[d_str] = {"lost": 0, "found": 0, "resolved": 0}

        for p in recent_posts:
            if p.created_at is None:
                continue
            d_str = p.created_at.astimezone(timezone.utc).date().isoformat()
            if d_str not in buckets:
                continue
            if p.post_type == PostTypeEnum.lost:
                buckets[d_str]["lost"] += 1
            else:
                buckets[d_str]["found"] += 1
            if p.status == PostStatusEnum.resolved:
                buckets[d_str]["resolved"] += 1

        daily_activity = [{"date": d_str, **counts} for d_str, counts in buckets.items()]

        # Phân bố bài đăng theo danh mục
        total_posts_all = db.query(Post).count()
        cat_counts = (
            db.query(Post.category_id, func.count(Post.id))
            .group_by(Post.category_id)
            .order_by(func.count(Post.id).desc())
            .all()
        )
        cat_ids = [cid for cid, _ in cat_counts if cid is not None]
        cats_map = (
            {c.id: c for c in db.query(Category).filter(Category.id.in_(cat_ids)).all()}
            if cat_ids
            else {}
        )
        category_distribution = []
        for cid, cnt in cat_counts:
            cat = cats_map.get(cid) if cid else None
            pct = round((cnt / total_posts_all) * 100.0, 1) if total_posts_all > 0 else 0.0
            category_distribution.append(
                {
                    "category_id": str(cid) if cid else None,
                    "name": (cat.name_vi or cat.name) if cat else "Chưa phân loại",
                    "count": int(cnt),
                    "percentage": pct,
                }
            )

        recent_reports = (
            db.query(PostReport)
            .filter(PostReport.status == "pending")
            .order_by(PostReport.created_at.desc())
            .limit(5)
            .all()
        )

        return {
            "active_posts": active_posts,
            "active_lost": active_lost,
            "active_found": active_found,
            "resolved_posts": resolved_posts,
            "closed_posts": closed_posts,
            "pending_matches": pending_matches,
            "confirmed_matches": confirmed_matches,
            "pending_reports": pending_reports,
            "total_users": total_users,
            "active_users": active_users,
            "total_categories": total_categories,
            "daily_activity": daily_activity,
            "category_distribution": category_distribution,
            "recent_pending_reports": self._hydrate_reports(db, recent_reports),
        }

    def list_reports(
        self,
        db: Session,
        *,
        status: str | None = None,
        post_type: PostTypeEnum | None = None,
        category_id: uuid.UUID | None = None,
        search: str | None = None,
        skip: int = 0,
        limit: int = 20,
    ) -> dict[str, Any]:
        query = db.query(PostReport).join(Post, Post.id == PostReport.post_id)
        if status:
            query = query.filter(PostReport.status == status)
        if post_type is not None:
            query = query.filter(Post.post_type == post_type)
        if category_id is not None:
            query = query.filter(Post.category_id == category_id)
        if search and search.strip():
            term = f"%{search.strip()}%"
            query = query.filter(
                or_(
                    Post.title.ilike(term),
                    Post.location_name.ilike(term),
                    PostReport.details.ilike(term),
                    PostReport.reason.ilike(term),
                )
            )

        total = query.count()
        pending_count = db.query(PostReport).filter(PostReport.status == "pending").count()
        rows = query.order_by(PostReport.created_at.desc()).offset(skip).limit(limit).all()

        return {
            "total": total,
            "pending_count": pending_count,
            "skip": skip,
            "limit": limit,
            "items": self._hydrate_reports(db, rows),
        }

    def review_report(
        self,
        db: Session,
        report_id: uuid.UUID,
        *,
        admin_user: User,
        action: str,
    ) -> dict[str, Any]:
        report = db.query(PostReport).filter(PostReport.id == report_id).first()
        if report is None:
            raise LookupError(f"PostReport {report_id} not found.")

        post = db.query(Post).filter(Post.id == report.post_id).first()
        if post is None:
            raise LookupError(f"Post {report.post_id} not found.")

        now = datetime.now(timezone.utc)
        if action == "hide_post":
            post.status = PostStatusEnum.closed
            report.status = "resolved_hidden"
            self._cascade_close_post_moderation(
                db,
                [post.id],
                admin_user=admin_user,
                exclude_report_id=report.id,
                reviewed_at=now,
            )
            notification_service.notify_post_moderated(
                db,
                post=post,
                admin_user=admin_user,
                new_status=PostStatusEnum.closed,
                reason=getattr(report, "reason", None),
            )
        elif action == "dismiss":
            report.status = "dismissed"
        else:
            raise ValueError(f"Hành động không hợp lệ: {action}")

        report.reviewed_by = admin_user.id
        report.reviewed_at = now
        db.commit()

        return {
            "report_id": str(report.id),
            "post_id": str(post.id),
            "status": report.status,
            "post_status": post.status,
        }

    def bulk_update_post_status(
        self,
        db: Session,
        *,
        post_ids: list[uuid.UUID],
        status: PostStatusEnum,
        admin_user: User | None = None,
    ) -> dict[str, Any]:
        affected_posts = (
            db.query(Post).filter(Post.id.in_(post_ids), Post.status != status).all()
            if post_ids and status in (PostStatusEnum.closed, PostStatusEnum.active)
            else []
        )
        updated = (
            db.query(Post)
            .filter(Post.id.in_(post_ids))
            .update({Post.status: status}, synchronize_session=False)
        )
        if status == PostStatusEnum.closed and post_ids:
            self._cascade_close_post_moderation(db, post_ids, admin_user=admin_user)
        for post in affected_posts:
            notification_service.notify_post_moderated(
                db,
                post=post,
                admin_user=admin_user,
                new_status=status,
            )
        db.commit()
        return {"updated_count": int(updated), "status": status}

    def list_users(
        self,
        db: Session,
        *,
        role: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        skip: int = 0,
        limit: int = 20,
    ) -> dict[str, Any]:
        query = db.query(User)
        if role:
            query = query.filter(User.role == role)
        if is_active is not None:
            query = query.filter(User.is_active.is_(is_active))
        if search and search.strip():
            term = f"%{search.strip()}%"
            query = query.filter(
                or_(
                    User.full_name.ilike(term),
                    User.email.ilike(term),
                    User.phone.ilike(term),
                )
            )

        total = query.count()
        active_count = db.query(User).filter(User.is_active.is_(True)).count()
        locked_count = db.query(User).filter(User.is_active.is_(False)).count()
        users = query.order_by(User.created_at.desc()).offset(skip).limit(limit).all()

        user_ids = [u.id for u in users]
        posts_count_map: dict[uuid.UUID, int] = {}
        resolved_count_map: dict[uuid.UUID, int] = {}
        if user_ids:
            p_rows = (
                db.query(Post.user_id, func.count(Post.id))
                .filter(Post.user_id.in_(user_ids))
                .group_by(Post.user_id)
                .all()
            )
            posts_count_map = {uid: int(cnt) for uid, cnt in p_rows}
            r_rows = (
                db.query(Post.user_id, func.count(Post.id))
                .filter(Post.user_id.in_(user_ids), Post.status == PostStatusEnum.resolved)
                .group_by(Post.user_id)
                .all()
            )
            resolved_count_map = {uid: int(cnt) for uid, cnt in r_rows}

        return {
            "total": total,
            "active_count": active_count,
            "locked_count": locked_count,
            "skip": skip,
            "limit": limit,
            "items": [
                {
                    "id": str(u.id),
                    "email": u.email,
                    "full_name": u.full_name,
                    "phone": u.phone,
                    "role": u.role or "user",
                    "is_active": bool(u.is_active),
                    "posts_count": posts_count_map.get(u.id, 0),
                    "resolved_count": resolved_count_map.get(u.id, 0),
                    "created_at": u.created_at,
                }
                for u in users
            ],
        }

    def update_user(
        self,
        db: Session,
        user_id: uuid.UUID,
        *,
        admin_user: User,
        role: str | None = None,
        is_active: bool | None = None,
    ) -> User:
        target = db.query(User).filter(User.id == user_id).first()
        if target is None:
            raise LookupError(f"User {user_id} not found.")

        if target.id == admin_user.id:
            if is_active is False:
                raise ValueError("Không thể tự khóa tài khoản quản trị viên của chính bạn.")
            if role is not None and role != "admin":
                raise ValueError("Không thể tự hạ quyền quản trị viên của chính bạn.")

        if role is not None:
            target.role = role
        if is_active is not None:
            target.is_active = is_active
            if is_active is False:
                target.token_version = int(getattr(target, "token_version", 1) or 1) + 1

        db.commit()
        db.refresh(target)
        return target

    def export_posts_csv(self, db: Session) -> str:
        """Xuất danh sách bài đăng định dạng CSV UTF-8 BOM mở chuẩn trên Excel."""
        posts = db.query(Post).order_by(Post.created_at.desc()).all()
        cat_ids = list({p.category_id for p in posts if p.category_id is not None})
        cats_map = (
            {c.id: c for c in db.query(Category).filter(Category.id.in_(cat_ids)).all()}
            if cat_ids
            else {}
        )
        user_ids = list({p.user_id for p in posts if p.user_id is not None})
        users_map = user_repo.get_by_ids(db, user_ids)

        buf = io.StringIO()
        buf.write("\ufeff")
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "post_type",
                "status",
                "title",
                "category",
                "location_name",
                "author_name",
                "author_email",
                "event_time",
                "created_at",
            ]
        )
        for p in posts:
            cat = cats_map.get(p.category_id) if p.category_id else None
            author = users_map.get(p.user_id) if p.user_id else None
            writer.writerow(
                [
                    _sanitize_csv_cell(str(p.id)),
                    _sanitize_csv_cell(getattr(p.post_type, "value", str(p.post_type))),
                    _sanitize_csv_cell(getattr(p.status, "value", str(p.status))),
                    _sanitize_csv_cell(p.title),
                    _sanitize_csv_cell((cat.name_vi or cat.name) if cat else ""),
                    _sanitize_csv_cell(p.location_name or ""),
                    _sanitize_csv_cell(author.full_name if author else ""),
                    _sanitize_csv_cell(author.email if author else ""),
                    _sanitize_csv_cell(p.event_time.isoformat() if p.event_time else ""),
                    _sanitize_csv_cell(p.created_at.isoformat() if p.created_at else ""),
                ]
            )
        return buf.getvalue()


admin_service = AdminService()
