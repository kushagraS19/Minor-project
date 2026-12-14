from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE_PATH = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    APP_NAME: str = "SiteSightAI Backend"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = True

    # Async PostgreSQL connection URL
    DATABASE_URL: str = "postgresql+asyncpg://username:password@localhost:5432/sitesightai"

    # JWT Authentication Settings (JWT_SECRET_KEY must be provided via .env / environment)
    JWT_SECRET_KEY: str = Field(..., min_length=16)
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30, gt=0)

    model_config = SettingsConfigDict(
        env_file=ENV_FILE_PATH,
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
