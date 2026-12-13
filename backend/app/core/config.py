"""Application settings, read from the environment (prefix ``CROW_``) or a local ``.env``."""

from enum import StrEnum
from functools import lru_cache

from pydantic import Field, HttpUrl, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CROW_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Environment = Environment.DEVELOPMENT
    database_url: PostgresDsn
    database_echo: bool = False
    database_pool_size: int = 10
    stuck_sweep_interval_seconds: float = Field(default=30, gt=0)
    link_retry_interval_seconds: float = Field(default=60, gt=0)

    case_run_interval_seconds: float = Field(default=2, gt=0)

    # A source without an address is not polled.
    wallet_url: HttpUrl | None = None
    onelink_url: HttpUrl | None = None
    raast_url: HttpUrl | None = None
    source_poll_interval_seconds: float = Field(default=15, gt=0)
    source_timeout_seconds: float = Field(default=10, gt=0)


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loaded once on first use."""
    return Settings()
