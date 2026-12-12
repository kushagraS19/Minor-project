from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    APP_NAME: str = "SiteSightAI Backend"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = True

    # Placeholder PostgreSQL settings for future database integration
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "sitesightai"
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "your_password_here"
    DATABASE_URL: str = "postgresql://postgres:your_password_here@localhost:5432/sitesightai"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
