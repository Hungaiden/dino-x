import uuid

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.user import User
from app.repositories.base_repo import CRUDBase


class UserRepository(CRUDBase[User]):
    def get_by_email(self, db: Session, email: str) -> User | None:
        normalized = email.strip().lower()
        return db.query(User).filter(func.lower(User.email) == normalized).first()

    def get_by_ids(self, db: Session, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, User]:
        if not user_ids:
            return {}
        rows = db.query(User).filter(User.id.in_(user_ids)).all()
        return {u.id: u for u in rows}

    def create_user(
        self,
        db: Session,
        *,
        email: str,
        password_hash: str,
        full_name: str,
        phone: str | None = None,
        role: str = "user",
    ) -> User:
        user = User(
            email=email.strip().lower(),
            password_hash=password_hash,
            full_name=full_name.strip(),
            phone=phone.strip() if phone else None,
            role=role,
            is_active=True,
        )
        db.add(user)
        db.flush()
        return user


user_repo = UserRepository(User)
