from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.user import UserRole


class UserRegisterRequest(BaseModel):
    """Request body for registering a new user."""

    username: str = Field(
        ...,
        min_length=3,
        max_length=100,
        pattern=r"^[a-zA-Z0-9_.-]+$",
        description="Unique username (letters, numbers, underscores, dots, or hyphens).",
    )
    email: EmailStr = Field(..., max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    role: UserRole

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        """Normalize email to lowercase so duplicates are caught consistently."""
        return str(value).strip().lower()

    @field_validator("password")
    @classmethod
    def validate_password_not_blank(cls, value: str) -> str:
        """Reject whitespace-only passwords."""
        if not value.strip():
            raise ValueError("Password cannot be blank or whitespace only.")
        return value

    @field_validator("role")
    @classmethod
    def reject_super_admin_self_registration(cls, value: UserRole) -> UserRole:
        """Prevent public self-registration as super_admin."""
        if value == UserRole.SUPER_ADMIN:
            raise ValueError("Self-registration with the super_admin role is not permitted.")
        return value


class UserLoginRequest(BaseModel):
    """Request body for logging in with email and password."""

    email: EmailStr = Field(..., max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        """Normalize email to lowercase to match stored user records."""
        return str(value).strip().lower()


class TokenResponse(BaseModel):
    """JWT access token response."""

    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    """Public user data returned after registration or /me (never includes password_hash)."""

    id: int
    username: str
    email: EmailStr
    role: UserRole
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
