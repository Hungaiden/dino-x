from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.repositories.user_repo import user_repo


class EmailAlreadyRegisteredError(Exception):
    """Raised when attempting to register with an already-used email."""


class InvalidCredentialsError(Exception):
    """Raised when login email/password is invalid or user is inactive."""


class AuthService:
    def register(
        self,
        db: Session,
        *,
        email: str,
        password: str,
        full_name: str,
        phone: str | None = None,
    ) -> tuple[User, str]:
        normalized_email = email.strip().lower()
        existing = user_repo.get_by_email(db, normalized_email)
        if existing is not None:
            raise EmailAlreadyRegisteredError("Email đã được đăng ký.")

        user = user_repo.create_user(
            db,
            email=normalized_email,
            password_hash=hash_password(password),
            full_name=full_name,
            phone=phone,
            role="user",
        )
        try:
            db.commit()
        except IntegrityError as err:
            db.rollback()
            raise EmailAlreadyRegisteredError("Email đã được đăng ký.") from err
        db.refresh(user)
        token = create_access_token(
            subject=str(user.id),
            role=user.role or "user",
            token_version=int(getattr(user, "token_version", 1) or 1),
        )
        return user, token

    def login(self, db: Session, *, email: str, password: str) -> tuple[User, str]:
        user = user_repo.get_by_email(db, email)
        if user is None or not verify_password(password, user.password_hash):
            raise InvalidCredentialsError("Email hoặc mật khẩu không chính xác.")
        if not getattr(user, "is_active", True):
            raise InvalidCredentialsError("Tài khoản đã bị vô hiệu hóa.")

        token = create_access_token(
            subject=str(user.id),
            role=user.role or "user",
            token_version=int(getattr(user, "token_version", 1) or 1),
        )
        return user, token

    def update_profile(
        self,
        db: Session,
        user: User,
        *,
        full_name: str | None = None,
        phone: str | None = None,
    ) -> User:
        if full_name is not None:
            user.full_name = full_name.strip()
        if phone is not None:
            user.phone = phone.strip() or None
        db.commit()
        db.refresh(user)
        return user

    def change_password(
        self,
        db: Session,
        user: User,
        *,
        current_password: str,
        new_password: str,
    ) -> None:
        if not verify_password(current_password, user.password_hash):
            raise ValueError("Mật khẩu hiện tại không chính xác.")
        user.password_hash = hash_password(new_password)
        user.token_version = int(getattr(user, "token_version", 1) or 1) + 1
        db.commit()


auth_service = AuthService()
