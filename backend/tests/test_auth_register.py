import asyncio
import uuid

import httpx
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.core.security import password_hasher
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.user import User


def _unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


async def _cleanup_users(*usernames: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(delete(User).where(User.username.in_(usernames)))
        await session.commit()


def test_register_project_manager_success():
    """Verify project_manager registration stores Argon2 hash and hides password."""
    suffix = _unique_suffix()
    username = f"pm_{suffix}"
    email = f"pm_{suffix}@example.com"
    raw_password = "StrongPassword123!"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.post(
                    "/api/auth/register",
                    json={
                        "username": username,
                        "email": email,
                        "password": raw_password,
                        "role": "project_manager",
                    },
                )

            assert response.status_code == 201
            data = response.json()
            assert data["username"] == username
            assert data["email"] == email
            assert data["role"] == "project_manager"
            assert "id" in data
            assert "created_at" in data
            assert "password" not in data
            assert "password_hash" not in data

            async with AsyncSessionLocal() as session:
                result = await session.execute(select(User).where(User.username == username))
                user = result.scalar_one()
                assert user.password_hash != raw_password
                assert user.password_hash.startswith("$argon2")
                assert password_hasher.verify(raw_password, user.password_hash)
        finally:
            await _cleanup_users(username)
            await engine.dispose()

    asyncio.run(run())


def test_register_site_engineer_success():
    """Verify site_engineer registration succeeds and omits password fields."""
    suffix = _unique_suffix()
    username = f"eng_{suffix}"
    email = f"eng_{suffix}@example.com"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.post(
                    "/api/auth/register",
                    json={
                        "username": username,
                        "email": email,
                        "password": "EngineerPass123!",
                        "role": "site_engineer",
                    },
                )

            assert response.status_code == 201
            data = response.json()
            assert data["username"] == username
            assert data["email"] == email
            assert data["role"] == "site_engineer"
            assert "password" not in data
            assert "password_hash" not in data
        finally:
            await _cleanup_users(username)
            await engine.dispose()

    asyncio.run(run())


def test_register_duplicate_username():
    """Verify duplicate username is rejected with HTTP 409."""
    suffix = _unique_suffix()
    username = f"dup_user_{suffix}"
    email_1 = f"dup1_{suffix}@example.com"
    email_2 = f"dup2_{suffix}@example.com"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                first = await client.post(
                    "/api/auth/register",
                    json={
                        "username": username,
                        "email": email_1,
                        "password": "StrongPassword123!",
                        "role": "project_manager",
                    },
                )
                assert first.status_code == 201

                second = await client.post(
                    "/api/auth/register",
                    json={
                        "username": username,
                        "email": email_2,
                        "password": "StrongPassword123!",
                        "role": "site_engineer",
                    },
                )
                assert second.status_code == 409
        finally:
            await _cleanup_users(username)
            await engine.dispose()

    asyncio.run(run())


def test_register_duplicate_email():
    """Verify duplicate email (including case-insensitive match) is rejected with HTTP 409."""
    suffix = _unique_suffix()
    username_1 = f"user1_{suffix}"
    username_2 = f"user2_{suffix}"
    email = f"dup_email_{suffix}@example.com"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                first = await client.post(
                    "/api/auth/register",
                    json={
                        "username": username_1,
                        "email": email,
                        "password": "StrongPassword123!",
                        "role": "project_manager",
                    },
                )
                assert first.status_code == 201

                second = await client.post(
                    "/api/auth/register",
                    json={
                        "username": username_2,
                        "email": email.upper(),
                        "password": "StrongPassword123!",
                        "role": "site_engineer",
                    },
                )
                assert second.status_code == 409
        finally:
            await _cleanup_users(username_1, username_2)
            await engine.dispose()

    asyncio.run(run())


def test_register_invalid_role():
    """Verify invalid role is rejected by both API validation and DB check constraint."""
    suffix = _unique_suffix()
    username = f"bad_role_{suffix}"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.post(
                    "/api/auth/register",
                    json={
                        "username": username,
                        "email": f"{username}@example.com",
                        "password": "StrongPassword123!",
                        "role": "admin",
                    },
                )
            assert response.status_code == 422

            # Also verify PostgreSQL check constraint blocks invalid role values directly
            async with AsyncSessionLocal() as session:
                session.add(
                    User(
                        username=username,
                        email=f"{username}@example.com",
                        password_hash="not_a_real_hash",
                        role="admin",
                    )
                )
                try:
                    await session.commit()
                    raise AssertionError("Expected IntegrityError for invalid role at DB level")
                except IntegrityError:
                    await session.rollback()
        finally:
            await _cleanup_users(username)
            await engine.dispose()

    asyncio.run(run())


def test_register_invalid_password_and_fields():
    """Verify invalid passwords, invalid email/username, and missing fields return 422."""
    suffix = _unique_suffix()

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                too_short = await client.post(
                    "/api/auth/register",
                    json={
                        "username": f"shortpw_{suffix}",
                        "email": f"shortpw_{suffix}@example.com",
                        "password": "123",
                        "role": "project_manager",
                    },
                )
                assert too_short.status_code == 422

                blank_pw = await client.post(
                    "/api/auth/register",
                    json={
                        "username": f"blankpw_{suffix}",
                        "email": f"blankpw_{suffix}@example.com",
                        "password": "        ",
                        "role": "project_manager",
                    },
                )
                assert blank_pw.status_code == 422

                bad_email = await client.post(
                    "/api/auth/register",
                    json={
                        "username": f"bademail_{suffix}",
                        "email": "not-an-email",
                        "password": "StrongPassword123!",
                        "role": "site_engineer",
                    },
                )
                assert bad_email.status_code == 422

                bad_username = await client.post(
                    "/api/auth/register",
                    json={
                        "username": "ab",
                        "email": f"baduser_{suffix}@example.com",
                        "password": "StrongPassword123!",
                        "role": "site_engineer",
                    },
                )
                assert bad_username.status_code == 422

                missing_role = await client.post(
                    "/api/auth/register",
                    json={
                        "username": f"norole_{suffix}",
                        "email": f"norole_{suffix}@example.com",
                        "password": "StrongPassword123!",
                    },
                )
                assert missing_role.status_code == 422
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_health_endpoint():
    """Verify existing /health endpoint continues to work."""

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.get("/health")
            assert response.status_code == 200
            assert response.json() == {
                "status": "healthy",
                "application": "SiteSightAI Backend",
            }
        finally:
            await engine.dispose()

    asyncio.run(run())
