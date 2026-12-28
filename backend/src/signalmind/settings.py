"""Settings, read once from environment variables and checked at start-up."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # hide_input_in_errors keeps a mistyped secret out of the start-up error.
    model_config = SettingsConfigDict(hide_input_in_errors=True, env_ignore_empty=True)

    database_url: PostgresDsn = Field(repr=False)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    web_origin: str = "http://localhost:3000"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    # Where error alerts go. Without it there are none.
    sentry_dsn: SecretStr | None = None
    environment: str = "local"
    # Set by Render, our hosting service: the commit that is running.
    render_git_commit: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
