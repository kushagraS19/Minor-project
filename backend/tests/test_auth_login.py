import asyncio
from datetime import timedelta
import uuid

import httpx
import jwt
from sqlalchemy import delete

from app.core.config import settings
from app.core.security import create_access_token, decode_access_token
from app.db.database import AsyncSessionLocal, engine
from app.main import app
from app.models.user import User


def _unique_suffix() -> str:
    return uuid.uuid4().hex[:8]


async def _cleanup_users(*usernames: str) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(delete(User).where(User.username.in_(usernames)))
        await session.commit()


def test_login_success():
    """Verify valid email and password return a signed JWT access token."""
    suffix = _unique_suffix()
    username = f"login_ok_{suffix}"
    email = f"login_ok_{suffix}@example.com"
    password = "StrongPassword123!"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                reg = await client.post(
                    "/api/auth/register",
                    json={
                        "username": username,
                        "email": email,
                        "password": password,
                        "role": "project_manager",
                    },
                )
                assert reg.status_code == 201
                registered = reg.json()

                login_resp = await client.post(
                    "/api/auth/login",
                    json={"email": email.upper(), "password": password},
                )
                assert login_resp.status_code == 200
                token_data = login_resp.json()
                assert token_data["token_type"] == "bearer"
                assert isinstance(token_data["access_token"], str)

                payload = decode_access_token(token_data["access_token"])
                assert payload["sub"] == str(registered["id"])
                assert payload["role"] == "project_manager"
        finally:
            await _cleanup_users(username)
            await engine.dispose()

    asyncio.run(run())


def test_login_incorrect_password():
    """Verify wrong password returns HTTP 401."""
    suffix = _unique_suffix()
    username = f"wrong_pw_{suffix}"
    email = f"wrong_pw_{suffix}@example.com"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                reg = await client.post(
                    "/api/auth/register",
                    json={
                        "username": username,
                        "email": email,
                        "password": "CorrectPassword123!",
                        "role": "site_engineer",
                    },
                )
                assert reg.status_code == 201

                resp = await client.post(
                    "/api/auth/login",
                    json={"email": email, "password": "WrongPassword123!"},
                )
                assert resp.status_code == 401
        finally:
            await _cleanup_users(username)
            await engine.dispose()

    asyncio.run(run())


def test_login_unknown_email():
    """Verify unknown email returns HTTP 401."""
    suffix = _unique_suffix()

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/auth/login",
                    json={
                        "email": f"unknown_{suffix}@example.com",
                        "password": "AnyPassword123!",
                    },
                )
                assert resp.status_code == 401
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_me_with_valid_token():
    """Verify GET /api/auth/me returns the authenticated user profile."""
    suffix = _unique_suffix()
    username = f"me_user_{suffix}"
    email = f"me_user_{suffix}@example.com"
    password = "StrongPassword123!"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                reg = await client.post(
                    "/api/auth/register",
                    json={
                        "username": username,
                        "email": email,
                        "password": password,
                        "role": "site_engineer",
                    },
                )
                assert reg.status_code == 201
                registered = reg.json()

                login_resp = await client.post(
                    "/api/auth/login",
                    json={"email": email, "password": password},
                )
                assert login_resp.status_code == 200
                token = login_resp.json()["access_token"]

                me_resp = await client.get(
                    "/api/auth/me",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert me_resp.status_code == 200
                me_data = me_resp.json()
                assert me_data["id"] == registered["id"]
                assert me_data["username"] == username
                assert me_data["email"] == email
                assert me_data["role"] == "site_engineer"
                assert "created_at" in me_data
                assert "password" not in me_data
                assert "password_hash" not in me_data
        finally:
            await _cleanup_users(username)
            await engine.dispose()

    asyncio.run(run())


def test_me_with_invalid_token():
    """Verify malformed or wrongly signed JWT tokens are rejected with HTTP 401."""

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                malformed_resp = await client.get(
                    "/api/auth/me",
                    headers={"Authorization": "Bearer not.a.valid.jwt"},
                )
                assert malformed_resp.status_code == 401

                wrong_sig_token = jwt.encode(
                    {"sub": "1", "role": "project_manager", "exp": 9999999999},
                    "wrong-signing-secret-key-at-least-32-bytes",
                    algorithm=settings.JWT_ALGORITHM,
                )
                wrong_sig_resp = await client.get(
                    "/api/auth/me",
                    headers={"Authorization": f"Bearer {wrong_sig_token}"},
                )
                assert wrong_sig_resp.status_code == 401
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_me_with_expired_token():
    """Verify expired JWT tokens are rejected with HTTP 401."""
    suffix = _unique_suffix()
    username = f"expired_{suffix}"
    email = f"expired_{suffix}@example.com"

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                reg = await client.post(
                    "/api/auth/register",
                    json={
                        "username": username,
                        "email": email,
                        "password": "StrongPassword123!",
                        "role": "project_manager",
                    },
                )
                assert reg.status_code == 201
                user_id = reg.json()["id"]

                expired_token = create_access_token(
                    user_id=user_id,
                    role="project_manager",
                    expires_delta=timedelta(seconds=-10),
                )
                resp = await client.get(
                    "/api/auth/me",
                    headers={"Authorization": f"Bearer {expired_token}"},
                )
                assert resp.status_code == 401
        finally:
            await _cleanup_users(username)
            await engine.dispose()

    asyncio.run(run())


def test_me_missing_authorization_header():
    """Verify missing Authorization header is rejected with HTTP 401."""

    async def run():
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/api/auth/me")
                assert resp.status_code == 401
        finally:
            await engine.dispose()

    asyncio.run(run())
