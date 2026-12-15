from pathlib import Path

from pydantic import Field, SecretStr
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

    # Local media upload settings (stored outside publicly served paths)
    UPLOAD_DIR: str = str(Path(__file__).resolve().parents[2] / "uploads")
    MAX_PHOTO_SIZE_MB: int = Field(default=10, gt=0)
    MAX_VIDEO_SIZE_MB: int = Field(default=50, gt=0)
    MAX_GPS_ACCURACY_METERS: float = Field(default=100.0, gt=0)
    CORS_ALLOW_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # AI / LLM and Embedding settings (optional; app starts without GEMINI_API_KEY)
    LLM_PROVIDER: str = "gemini"
    GEMINI_API_KEY: SecretStr | None = None
    LLM_MODEL: str = "gemini-3.5-flash-lite"
    EMBEDDING_MODEL: str = "gemini-embedding-001"
    EMBEDDING_DIMENSION: int = Field(default=768, ge=128, le=3072)
    LLM_TIMEOUT_SECONDS: float = Field(default=15.0, gt=0)

    # Vision AI settings (independent from text LLM provider settings)
    VISION_PROVIDER: str = "gemini"
    VISION_MODEL: str = "gemini-3.5-flash-lite"
    VISION_TIMEOUT_SECONDS: float = Field(default=30.0, gt=0)

    model_config = SettingsConfigDict(
        env_file=ENV_FILE_PATH,
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
