from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.models.user import User
from app.schemas.auth import UserRegisterRequest


class UserAlreadyExistsError(Exception):
    """Raised when a username or email is already registered."""


class RegistrationError(Exception):
    """Raised when user registration fails due to a database constraint."""


class InvalidCredentialsError(Exception):
    """Raised when login credentials are invalid."""


async def register_user(db: AsyncSession, user_data: UserRegisterRequest) -> User:
    """Create and persist a new user with an Argon2-hashed password."""
    existing_result = await db.execute(
        select(User).where(
            (User.username == user_data.username) | (User.email == user_data.email)
        )
    )
    existing_user = existing_result.scalar_one_or_none()
    if existing_user is not None:
        if existing_user.username == user_data.username:
            raise UserAlreadyExistsError("Username is already registered.")
        raise UserAlreadyExistsError("Email is already registered.")

    new_user = User(
        username=user_data.username,
        email=user_data.email,
        password_hash=hash_password(user_data.password),
        role=user_data.role.value,
    )
    db.add(new_user)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        error_text = str(exc.orig).lower()
        sqlstate = getattr(exc.orig, "sqlstate", None)
        if sqlstate == "23505" or "unique" in error_text or "duplicate" in error_text:
            raise UserAlreadyExistsError("Username or email is already registered.") from exc
        raise RegistrationError("User data violated a database constraint.") from exc

    await db.refresh(new_user)
    return new_user


async def authenticate_user(db: AsyncSession, email: str, password: str) -> User:
    """Verify user email and password, returning the user if valid."""
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(password, user.password_hash):
        raise InvalidCredentialsError("Invalid email or password.")
    return user


async def get_user_by_id(db: AsyncSession, user_id: int) -> User | None:
    """Fetch a user record by primary key ID."""
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()
