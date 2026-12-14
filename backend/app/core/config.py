"""Application settings, read from the environment (prefix ``CROW_``) or a local ``.env``."""

import secrets
from enum import StrEnum
from functools import lru_cache
from typing import Self

from pydantic import Field, HttpUrl, PostgresDsn, RedisDsn, SecretStr, model_validator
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
    route_watch_interval_seconds: float = Field(default=2, gt=0)

    case_run_interval_seconds: float = Field(default=2, gt=0)

    # Holds the agents' stop switch and draft limit. Without it agents always run, so
    # production refuses to start without one.
    redis_url: RedisDsn | None = None

    # Signs access tokens. The default changes on every start, which only means that the
    # console fetches a new token. It does not work for several processes side by side.
    token_secret: SecretStr = Field(
        default_factory=lambda: SecretStr(secrets.token_urlsafe(32)), min_length=32
    )

    # A source without an address is not polled.
    wallet_url: HttpUrl | None = None
    onelink_url: HttpUrl | None = None
    raast_url: HttpUrl | None = None
    source_poll_interval_seconds: float = Field(default=15, gt=0)
    source_timeout_seconds: float = Field(default=10, gt=0)

    # The language model that investigates cases. Any service with the OpenAI chat completions
    # API will do. Without one, the fixed rules make the finding.
    llm_url: HttpUrl | None = None
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=30, gt=0)

    # Shows the page that makes up a payment with a chosen problem. Never for real customers.
    demo: bool = False

    @model_validator(mode="after")
    def _has_own_secret_in_production(self) -> Self:
        is_set = "token_secret" in self.model_fields_set
        if self.environment is Environment.PRODUCTION and not is_set:
            raise ValueError("CROW_TOKEN_SECRET must be set in production")
        if self.environment is Environment.PRODUCTION and self.redis_url is None:
            raise ValueError("CROW_REDIS_URL must be set in production")
        return self

    @model_validator(mode="after")
    def _names_the_model(self) -> Self:
        if (self.llm_url is None) != (self.llm_model is None):
            raise ValueError("set CROW_LLM_URL and CROW_LLM_MODEL together, or neither")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loaded once on first use."""
    return Settings()
