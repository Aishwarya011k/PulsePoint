"""Configuration management for the backend API."""
import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
        extra="ignore",
    )

    # Database
    database_url: str = "sqlite:///./pulsepoint.db"

    # Redis (optional for caching)
    redis_url: str | None = None

    # JWT
    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    # API
    api_port: int = 8000
    api_host: str = "0.0.0.0"
    internal_api_token: str = "dev-internal-token-change-me"
    cors_allowed_origins: str = "http://localhost:3000,http://localhost:30080"
    embedded_prober_enabled: bool = False
    embedded_prober_interval_seconds: int = 30
    embedded_prober_timeout_seconds: float = 10.0
    embedded_prober_concurrency: int = 5

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls,
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        """Use environment overrides when provided while keeping test defaults safe."""
        if os.getenv("PYTEST_CURRENT_TEST") or os.getenv("TESTING") == "1":
            return (
                init_settings,
                env_settings,
                file_secret_settings,
            )
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            file_secret_settings,
        )


settings = Settings()


def normalize_database_url(url: str) -> str:
    """Normalize PostgreSQL URLs accepted by Render and other hosts."""
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


def parse_cors_origins(value: str | None = None) -> list[str]:
    """Parse comma-separated CORS origins while preserving current defaults."""
    raw = value if value is not None else settings.cors_allowed_origins
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["http://localhost:3000", "http://localhost:30080"]
