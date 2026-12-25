"""Application settings loaded from environment variables and .env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Twiggy Genie"
    app_env: str = "development"

    # Database: PostgreSQL in production (postgresql+psycopg://...), SQLite for local dev/tests
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'twiggy_genie.db').as_posix()}"

    # JWT auth
    jwt_secret_key: str = "dev-only-insecure-secret-change-me-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 120

    # Commerce & guardrails
    high_value_order_threshold_inr: int = 2000
    confirmation_token_ttl_seconds: int = 300
    delivery_fee_inr: int = 35
    free_delivery_threshold_inr: int = 499
    tax_rate: float = 0.05
    avg_travel_speed_kmph: float = 24.0
    base_dispatch_minutes: int = 6

    # Gemini AI Agent
    gemini_api_key: str = ""
    gemini_model: str = "gemini-helium"

    # MCP
    mcp_base_url: str = "http://localhost:8000/mcp"
    mcp_issuer_url: str = "http://localhost:8000"

    # CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Dataset
    dataset_dir: str = str(PROJECT_ROOT / "data" / "raw" / "twiggy_genie_v1")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def resolved_dataset_dir(self) -> Path:
        p = Path(self.dataset_dir)
        if p.is_absolute():
            return p
        return (PROJECT_ROOT / p).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
