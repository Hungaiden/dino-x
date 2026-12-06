import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.notification import Notification
from app.repositories.base_repo import CRUDBase


class NotificationRepository(CRUDBase[Notification]):
    def list_for_user(
        self,
        db: Session,
        user_id: uuid.UUID,
        *,
        unread_only: bool = False,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[Notification], int]:
        query = db.query(Notification).filter(Notification.user_id == user_id)
        if unread_only:
            query = query.filter(Notification.is_read.is_(False))
        total = query.count()
        items = (
            query.order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        return items, total

    def count_unread(self, db: Session, user_id: uuid.UUID) -> int:
        return (
            db.query(Notification)
            .filter(Notification.user_id == user_id, Notification.is_read.is_(False))
            .count()
        )

    def get_for_user(
        self,
        db: Session,
        notification_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Notification | None:
        return (
            db.query(Notification)
            .filter(Notification.id == notification_id, Notification.user_id == user_id)
            .first()
        )

    def exists_by_dedupe_key(
        self,
        db: Session,
        user_id: uuid.UUID,
        dedupe_key: str,
    ) -> bool:
        row = (
            db.query(Notification.id)
            .filter(Notification.user_id == user_id, Notification.dedupe_key == dedupe_key)
            .first()
        )
        return row is not None

    def mark_all_read(self, db: Session, user_id: uuid.UUID, read_at: datetime) -> int:
        return int(
            db.query(Notification)
            .filter(Notification.user_id == user_id, Notification.is_read.is_(False))
            .update(
                {Notification.is_read: True, Notification.read_at: read_at},
                synchronize_session=False,
            )
        )


notification_repo = NotificationRepository(Notification)
