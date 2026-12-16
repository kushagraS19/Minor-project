"""Utility to safely assign or create a Super Admin user from environment/CLI inputs.

Usage (PowerShell, never commit credentials):
    $env:SITESIGHT_ADMIN_EMAIL="admin@example.com"
    $env:SITESIGHT_ADMIN_PASSWORD="..."
    python -m app.db.bootstrap_admin
"""

import asyncio
import os

from sqlalchemy import select

from app.core.security import hash_password
from app.db.database import AsyncSessionLocal, engine
from app.models.user import User, UserRole


async def ensure_super_admin(email: str, password: str, username: str | None = None) -> str:
    """Create or promote a user to super_admin using Argon2 password hashing."""
    normalized_email = email.strip().lower()
    if not normalized_email or not password:
        raise ValueError("Admin email and password must be non-empty.")

    async with AsyncSessionLocal() as db:
        existing = (
            await db.execute(select(User).where(User.email == normalized_email))
        ).scalar_one_or_none()

        hashed = hash_password(password)
        if existing is not None:
            existing.role = UserRole.SUPER_ADMIN.value
            existing.password_hash = hashed
            await db.commit()
            return f"updated:{existing.id}:{existing.username}"

        derived_username = (username or normalized_email.split("@")[0])[:100]
        user = User(
            username=derived_username,
            email=normalized_email,
            password_hash=hashed,
            role=UserRole.SUPER_ADMIN.value,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return f"created:{user.id}:{user.username}"


if __name__ == "__main__":
    admin_email = os.environ.get("SITESIGHT_ADMIN_EMAIL", "")
    admin_password = os.environ.get("SITESIGHT_ADMIN_PASSWORD", "")
    admin_username = os.environ.get("SITESIGHT_ADMIN_USERNAME")

    async def _main() -> None:
        try:
            outcome = await ensure_super_admin(admin_email, admin_password, admin_username)
            print("Super Admin status:", outcome)
        finally:
            await engine.dispose()

    asyncio.run(_main())
