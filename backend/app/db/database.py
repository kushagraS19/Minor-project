from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

# Create the async SQLAlchemy engine using DATABASE_URL from .env / settings
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
)


# Session factory for creating AsyncSession instances
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Provide an async database session and close it after use."""
    async with AsyncSessionLocal() as session:
        yield session


async def check_database_connection() -> bool:
    """Execute SELECT 1 to verify that the database connection works."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(text("SELECT 1"))
        return result.scalar() == 1
