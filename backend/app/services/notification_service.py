import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import NotificationTypeEnum, PostStatusEnum
from app.models.notification import Notification
from app.models.post import Post
from app.models.user import User
from app.repositories.notification_repo import notification_repo

logger = logging.getLogger(__name__)


def _clip_text(value: str | None, max_len: int = 120) -> str:
    clean = (value or "").strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


class NotificationService:
    def create_notification(
        self,
        db: Session,
        *,
        user_id: uuid.UUID | None,
        notification_type: NotificationTypeEnum | str,
        title: str,
        message: str,
        actor_id: uuid.UUID | None = None,
        post_id: uuid.UUID | None = None,
        match_id: uuid.UUID | None = None,
        link: str | None = None,
        dedupe_key: str | None = None,
        commit: bool = False,
    ) -> Notification | None:
        if user_id is None:
            return None
        if actor_id is not None and actor_id == user_id:
            return None

        type_str = (
            notification_type.value
            if isinstance(notification_type, NotificationTypeEnum)
            else str(notification_type)
        )

        # Kiểm tra chống trùng cho thông báo có dedupe_key (vd: match_suggested)
        if dedupe_key and isinstance(db, Session):
            if notification_repo.exists_by_dedupe_key(db, user_id, dedupe_key):
                return None

        notif = Notification(
            id=uuid.uuid4(),
            user_id=user_id,
            actor_id=actor_id,
            type=type_str,
            title=title[:200],
            message=message,
            post_id=post_id,
            match_id=match_id,
            link=link[:255] if link else None,
            dedupe_key=dedupe_key[:180] if dedupe_key else None,
            is_read=False,
        )

        try:
            if dedupe_key and isinstance(db, Session):
                with db.begin_nested():
                    db.add(notif)
                    db.flush()
            else:
                db.add(notif)
            if commit:
                db.commit()
                db.refresh(notif)
            return notif
        except IntegrityError:
            logger.debug("Skipped duplicate notification (dedupe_key=%s)", dedupe_key)
            return None
        except Exception as exc:
            logger.warning("Failed to create notification (%s): %s", type_str, exc)
            return None

    def notify_match_suggested(
        self,
        db: Session,
        *,
        lost_post: Post,
        found_post: Post,
        match_id: uuid.UUID | None,
        total_score: float,
    ) -> Notification | None:
        """Thông báo cho chủ bài Báo mất khi có gợi ý khớp mới đạt ngưỡng hiển thị UI."""
        if lost_post.user_id is None:
            return None
        if found_post.user_id is not None and found_post.user_id == lost_post.user_id:
            return None

        pct = max(1, min(100, int(round(float(total_score) * 100))))
        found_title = _clip_text(found_post.title, 80)
        lost_title = _clip_text(lost_post.title, 80)
        return self.create_notification(
            db,
            user_id=lost_post.user_id,
            actor_id=found_post.user_id,
            notification_type=NotificationTypeEnum.match_suggested,
            title="Có gợi ý khớp mới từ AI",
            message=(
                f'AI phát hiện tin nhặt được "{found_title}" có độ tương đồng {pct}% '
                f'với tin báo mất "{lost_title}" của bạn.'
            ),
            post_id=lost_post.id,
            match_id=match_id,
            link=f"/posts/{lost_post.id}",
            dedupe_key=f"match_suggested:{lost_post.id}:{found_post.id}",
        )

    def notify_claim_received(
        self,
        db: Session,
        *,
        recipient_user_id: uuid.UUID | None,
        actor: User | None,
        target_post: Post,
        match_id: uuid.UUID,
        verification_note: str | None = None,
    ) -> Notification | None:
        actor_name = (getattr(actor, "full_name", None) or "Một thành viên").strip()
        actor_id = getattr(actor, "id", None)
        post_title = _clip_text(target_post.title, 80)
        note_excerpt = _clip_text(verification_note, 120)
        if note_excerpt:
            msg = (
                f'{actor_name} đã gửi yêu cầu xác nhận cho tin "{post_title}" '
                f'kèm ghi chú đối soát: "{note_excerpt}"'
            )
        else:
            msg = f'{actor_name} đã gửi yêu cầu xác nhận khớp cho tin "{post_title}".'

        return self.create_notification(
            db,
            user_id=recipient_user_id,
            actor_id=actor_id,
            notification_type=NotificationTypeEnum.claim_received,
            title="Có yêu cầu xác nhận đồ mới",
            message=msg,
            post_id=target_post.id,
            match_id=match_id,
            link=f"/my-posts?tab=matches&match={match_id}",
        )

    def notify_match_confirmed(
        self,
        db: Session,
        *,
        recipient_user_id: uuid.UUID | None,
        actor: User | None,
        target_post: Post,
        match_id: uuid.UUID,
    ) -> Notification | None:
        actor_name = (getattr(actor, "full_name", None) or "Đối phương").strip()
        actor_id = getattr(actor, "id", None)
        post_title = _clip_text(target_post.title, 80)
        return self.create_notification(
            db,
            user_id=recipient_user_id,
            actor_id=actor_id,
            notification_type=NotificationTypeEnum.match_confirmed,
            title="Đối phương đã đồng ý xác nhận khớp",
            message=(
                f'{actor_name} đã đồng ý xác nhận cho tin "{post_title}". '
                "Thông tin liên hệ giữa hai bên đã được mở khóa!"
            ),
            post_id=target_post.id,
            match_id=match_id,
            link=f"/my-posts?tab=matches&match={match_id}",
        )

    def notify_claim_rejected(
        self,
        db: Session,
        *,
        recipient_user_id: uuid.UUID | None,
        actor: User | None,
        target_post: Post,
        match_id: uuid.UUID,
    ) -> Notification | None:
        actor_name = (getattr(actor, "full_name", None) or "Đối phương").strip()
        actor_id = getattr(actor, "id", None)
        post_title = _clip_text(target_post.title, 80)
        return self.create_notification(
            db,
            user_id=recipient_user_id,
            actor_id=actor_id,
            notification_type=NotificationTypeEnum.claim_rejected,
            title="Yêu cầu xác nhận đã bị từ chối",
            message=f'{actor_name} đã từ chối yêu cầu xác nhận khớp cho tin "{post_title}".',
            post_id=target_post.id,
            match_id=match_id,
            link="/my-posts?tab=matches",
        )

    def notify_handover_resolved(
        self,
        db: Session,
        *,
        recipient_user_id: uuid.UUID | None,
        actor: User | None,
        target_post: Post,
        match_id: uuid.UUID,
    ) -> Notification | None:
        actor_name = (getattr(actor, "full_name", None) or "Đối phương").strip()
        actor_id = getattr(actor, "id", None)
        post_title = _clip_text(target_post.title, 80)
        return self.create_notification(
            db,
            user_id=recipient_user_id,
            actor_id=actor_id,
            notification_type=NotificationTypeEnum.handover_resolved,
            title="Hoàn tất trao trả đồ thành công",
            message=f'{actor_name} đã đánh dấu hoàn tất trao trả cho tin "{post_title}".',
            post_id=target_post.id,
            match_id=match_id,
            link=f"/posts/{target_post.id}",
        )

    def notify_claim_closed_by_other(
        self,
        db: Session,
        *,
        recipient_user_id: uuid.UUID | None,
        target_post: Post,
        match_id: uuid.UUID,
    ) -> Notification | None:
        post_title = _clip_text(target_post.title, 80)
        return self.create_notification(
            db,
            user_id=recipient_user_id,
            actor_id=None,
            notification_type=NotificationTypeEnum.claim_closed_by_other,
            title="Yêu cầu xác nhận đã tự động đóng",
            message=(
                f'Bài đăng liên quan đến tin "{post_title}" đã hoàn tất trao trả cho người khác '
                "nên yêu cầu xác nhận của bạn đã được đóng."
            ),
            post_id=target_post.id,
            match_id=match_id,
            link="/my-posts?tab=matches",
        )

    def notify_post_moderated(
        self,
        db: Session,
        *,
        post: Post,
        admin_user: User | None,
        new_status: PostStatusEnum,
        reason: str | None = None,
    ) -> Notification | None:
        owner_id = getattr(post, "user_id", None)
        if owner_id is None:
            return None
        admin_id = getattr(admin_user, "id", None)
        if admin_id is not None and admin_id == owner_id:
            return None

        post_title = _clip_text(getattr(post, "title", ""), 80)
        if new_status == PostStatusEnum.closed:
            reason_clean = _clip_text(reason, 100)
            suffix = f" (Lý do: {reason_clean})" if reason_clean else ""
            return self.create_notification(
                db,
                user_id=owner_id,
                actor_id=admin_id,
                notification_type=NotificationTypeEnum.post_moderated,
                title="Bài đăng của bạn đã bị ẩn bởi Quản trị viên",
                message=f'Tin "{post_title}" đã được Quản trị viên ẩn/đóng{suffix}.',
                post_id=post.id,
                link="/my-posts",
            )
        if new_status == PostStatusEnum.active:
            return self.create_notification(
                db,
                user_id=owner_id,
                actor_id=admin_id,
                notification_type=NotificationTypeEnum.post_moderated,
                title="Bài đăng của bạn đã được mở lại",
                message=f'Quản trị viên đã mở lại hiển thị cho tin "{post_title}".',
                post_id=post.id,
                link=f"/posts/{post.id}",
            )
        return None

    def list_notifications(
        self,
        db: Session,
        current_user: User,
        *,
        unread_only: bool = False,
        skip: int = 0,
        limit: int = 20,
    ) -> dict[str, Any]:
        items, total = notification_repo.list_for_user(
            db,
            current_user.id,
            unread_only=unread_only,
            skip=skip,
            limit=limit,
        )
        unread_count = notification_repo.count_unread(db, current_user.id)
        return {
            "total": total,
            "unread_count": unread_count,
            "skip": skip,
            "limit": limit,
            "items": items,
        }

    def get_unread_count(self, db: Session, current_user: User) -> dict[str, int]:
        return {"unread_count": notification_repo.count_unread(db, current_user.id)}

    def mark_as_read(
        self,
        db: Session,
        current_user: User,
        notification_id: uuid.UUID,
    ) -> Notification:
        notif = notification_repo.get_for_user(db, notification_id, current_user.id)
        if notif is None:
            raise LookupError("Không tìm thấy thông báo.")
        if not notif.is_read:
            notif.is_read = True
            notif.read_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(notif)
        return notif

    def mark_all_as_read(self, db: Session, current_user: User) -> dict[str, int]:
        now = datetime.now(timezone.utc)
        updated = notification_repo.mark_all_read(db, current_user.id, now)
        db.commit()
        return {"updated_count": updated, "unread_count": 0}


notification_service = NotificationService()
