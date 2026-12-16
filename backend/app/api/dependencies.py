import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.db.database import get_db
from app.models.user import User, UserRole
from app.services.auth_service import get_user_by_id

bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized_error(detail: str = "Could not validate credentials.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Validate the Bearer JWT token and load the authenticated user from PostgreSQL."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise _unauthorized_error("Authentication credentials were not provided.")

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized_error("Authentication token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise _unauthorized_error("Invalid authentication token.") from exc

    subject = payload.get("sub")
    role_value = payload.get("role")
    if subject is None or role_value is None:
        raise _unauthorized_error("Invalid authentication token payload.")

    try:
        user_id = int(subject)
        token_role = UserRole(role_value)
    except (ValueError, TypeError) as exc:
        raise _unauthorized_error("Invalid authentication token payload.") from exc

    user = await get_user_by_id(db, user_id)
    if user is None or user.role != token_role.value:
        raise _unauthorized_error("User not found or role mismatch.")

    return user


def require_role(required_role: UserRole):
    """Build a dependency that allows only users with the given role."""

    async def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role != required_role.value:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires the {required_role.value} role.",
            )
        return current_user

    return role_checker


require_project_manager = require_role(UserRole.PROJECT_MANAGER)
require_site_engineer = require_role(UserRole.SITE_ENGINEER)
require_super_admin = require_role(UserRole.SUPER_ADMIN)
