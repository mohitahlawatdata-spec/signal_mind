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
    # Supabase Auth, as the browser reaches it: https://<project>.supabase.co/auth/v1
    auth_url: str = "http://localhost:9999"
    # Only when the API reaches it at another address, as inside Docker Compose.
    auth_keys_url: str | None = None
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    # Off by default, so a laptop or a test run does not poll live sites.
    collect_sources: bool = False
    # Optional. Raises GitHub's limit from 60 to 5,000 requests an hour.
    github_token: SecretStr | None = None
    # A Google API key. Without it, YouTube channels are not polled.
    youtube_api_key: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
