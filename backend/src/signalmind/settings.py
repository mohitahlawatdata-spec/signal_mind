"""Settings, read once from environment variables and checked at start-up."""

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, HttpUrl, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Models whose prices are in llm/catalog.py. A cap cannot hold for a model with no known price.
ModelId = Literal["claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"]


class Settings(BaseSettings):
    # hide_input_in_errors keeps a mistyped secret out of the start-up error.
    model_config = SettingsConfigDict(hide_input_in_errors=True, env_ignore_empty=True)

    database_url: PostgresDsn = Field(repr=False)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    web_origin: str = "http://localhost:3000"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    # Off by default, so a laptop or a test run does not poll live sites.
    collect_sources: bool = False
    # Optional. Raises GitHub's limit from 60 to 5,000 requests an hour.
    github_token: SecretStr | None = None

    anthropic_api_key: SecretStr | None = None
    # Sorts, compares, checks and ranks
    llm_small_model: ModelId = "claude-haiku-5-5"
    # Writes up each event
    llm_writing_model: ModelId = "claude-opus-5-6"
    # Calls stop at these. Days and months are in UTC, and 0 stops every call.
    llm_daily_cap_usd: Decimal = Field(default=Decimal(10), ge=0)
    llm_monthly_cap_usd: Decimal = Field(default=Decimal(75), ge=0)
    llm_workspace_monthly_cap_usd: Decimal = Field(default=Decimal(2), ge=0)

    otel_exporter_otlp_endpoint: HttpUrl | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
