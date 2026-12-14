import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import AsyncSessionLocal, check_database_connection, engine, get_db


def test_database_connection():
    """Verify PostgreSQL connectivity and session lifecycle using SELECT 1."""

    async def run_check():
        try:
            is_connected = await check_database_connection()
            assert is_connected is True

            async with AsyncSessionLocal() as session:
                result = await session.execute(text("SELECT 1"))
                assert result.scalar() == 1

            async for session in get_db():
                assert isinstance(session, AsyncSession)
                result = await session.execute(text("SELECT 1"))
                assert result.scalar() == 1
        finally:
            await engine.dispose()

    asyncio.run(run_check())


if __name__ == "__main__":
    test_database_connection()
    print("Database connection test passed.")
