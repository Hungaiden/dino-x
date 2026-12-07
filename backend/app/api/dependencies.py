import uuid
from collections.abc import Generator

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import decode_access_token
from app.models.user import User
from app.repositories.user_repo import user_repo

_bearer_scheme = HTTPBearer(auto_error=False)


def get_db() -> Generator[Session, None, None]:
    """Dependency to yield database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _resolve_user_from_credentials(
    credentials: HTTPAuthorizationCredentials | None,
    db: Session,
    *,
    required: bool,
) -> User | None:
    if credentials is None or credentials.scheme.lower() != "bearer":
        if required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Yêu cầu đăng nhập để thực hiện thao tác này.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return None

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(str(payload["sub"]))
    except (ValueError, KeyError) as err:
        if required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token xác thực không hợp lệ hoặc đã hết hạn.",
                headers={"WWW-Authenticate": "Bearer"},
            ) from err
        return None

    user = user_repo.get(db, user_id)
    if user is None or not getattr(user, "is_active", True):
        if required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Tài khoản không tồn tại hoặc đã bị khóa.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return None

    token_tv = payload.get("tv")
    if token_tv is None:
        # Token cũ phát hành trước khi bổ sung claim `tv` được coi là phiên bản khởi tạo (1)
        # để vẫn thu hồi được ngay khi user đổi mật khẩu hoặc bị khóa tài khoản (`token_version > 1`).
        token_tv_int = 1
    else:
        try:
            token_tv_int = int(token_tv)
        except (TypeError, ValueError):
            token_tv_int = -1
    current_tv = int(getattr(user, "token_version", 1) or 1)
    if token_tv_int != current_tv:
        if required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Phiên đăng nhập đã hết hiệu lực. Vui lòng đăng nhập lại.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return None

    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Require an authenticated active user via Bearer JWT."""
    user = _resolve_user_from_credentials(credentials, db, required=True)
    assert user is not None
    return user


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """Return authenticated user if Bearer JWT is valid, otherwise None."""
    return _resolve_user_from_credentials(credentials, db, required=False)


def get_current_admin(current_user: User = Depends(get_current_user)) -> User:
    """Require an authenticated user with admin role."""
    if getattr(current_user, "role", "user") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ quản trị viên mới có quyền thực hiện thao tác này.",
        )
    return current_user
