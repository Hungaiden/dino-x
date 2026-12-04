from datetime import datetime

from pydantic import UUID4, BaseModel, ConfigDict, EmailStr, Field, field_validator


class UserRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=120)
    phone: str | None = Field(None, max_length=32)

    @field_validator("full_name")
    @classmethod
    def _strip_full_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Họ tên phải có ít nhất 2 ký tự.")
        return cleaned


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class UserProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=120)
    phone: str | None = Field(None, max_length=32)

    @field_validator("full_name")
    @classmethod
    def _strip_optional_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Họ tên phải có ít nhất 2 ký tự.")
        return cleaned


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID4
    email: str
    full_name: str | None = None
    phone: str | None = None
    role: str = "user"
    is_active: bool = True
    created_at: datetime | None = None


class UserPublicSummary(BaseModel):
    """Thông tin công khai của người đăng bài (không lộ SĐT/Email)."""

    id: str
    full_name: str | None = None


class UserContactSummary(BaseModel):
    """Thông tin liên hệ chỉ mở khóa khi cả 2 bên đã xác nhận khớp (confirmed)."""

    id: str
    full_name: str | None = None
    phone: str | None = None
    email: str | None = None


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class MessageResponse(BaseModel):
    message: str
