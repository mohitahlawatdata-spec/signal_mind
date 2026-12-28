"""Settings, read once from environment variables and checked at start-up."""

from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, PostgresDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Address = Annotated[str, AfterValidator(lambda address: address.strip().lower())]
BaseUrl = Annotated[str, AfterValidator(lambda url: url.rstrip("/"))]


class Settings(BaseSettings):
    # hide_input_in_errors keeps a mistyped secret out of the start-up error.
    model_config = SettingsConfigDict(hide_input_in_errors=True, env_ignore_empty=True)

    database_url: PostgresDsn = Field(repr=False)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    web_origin: str = "http://localhost:3000"
    # The API's own address, for links in emails.
    api_url: BaseUrl = "http://localhost:8000"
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

    # Without a key or an inbox, no brief is built or sent.
    resend_api_key: SecretStr | None = None
    resend_webhook_secret: SecretStr | None = Field(default=None, repr=False)
    email_from: str = "SignalMind <signalmind@example.com>"
    # A test inbox (Mailpit) that gets every email instead of Resend.
    email_inbox_url: BaseUrl | None = None
    # Hold every brief until the reviewer approves it.
    review_briefs: bool = True
    # The one person who can open other people's briefs.
    reviewer_email: Address | None = None
    # How long before its time a brief is built, which is also the time to review it.
    brief_lead_hours: Annotated[int, Field(ge=1, le=23)] = 12

    @model_validator(mode="after")
    def _ready_to_send(self) -> Self:
        if self.resend_api_key and not self.email_inbox_url:
            if self.email_from.rstrip("> ").endswith("@example.com"):
                raise ValueError("RESEND_API_KEY needs EMAIL_FROM, an address on your own domain")
            if self.review_briefs and not self.reviewer_email:
                raise ValueError("RESEND_API_KEY needs REVIEWER_EMAIL while REVIEW_BRIEFS is on")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
