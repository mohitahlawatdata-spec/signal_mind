"""Settings, read once from environment variables and checked at start-up."""

from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    Field,
    HttpUrl,
    PostgresDsn,
    SecretStr,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

# Models whose prices are in llm/catalog.py. A cap cannot hold for a model with no known price.
ModelId = Literal["claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"]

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
    # A Google API key. Without it, YouTube channels are not polled.
    youtube_api_key: SecretStr | None = None

    anthropic_api_key: SecretStr | None = None
    # Sorts, compares, checks and ranks
    llm_small_model: ModelId = "claude-haiku-5-5"
    # Writes up each event
    llm_writing_model: ModelId = "claude-opus-5-6"
    # Calls stop at these. Days and months are in UTC, and 0 stops every call.
    llm_daily_cap_usd: Decimal = Field(default=Decimal(10), ge=0)
    llm_monthly_cap_usd: Decimal = Field(default=Decimal(75), ge=0)
    llm_workspace_monthly_cap_usd: Decimal = Field(default=Decimal(2), ge=0)

    # How much each part of an event's score counts. Only their sizes relative to each other matter.
    rank_weight_topic_fit: float = Field(default=0.25, ge=0)
    rank_weight_project_match: float = Field(default=0.25, ge=0)
    rank_weight_impact: float = Field(default=0.2, ge=0)
    rank_weight_novelty: float = Field(default=0.1, ge=0)
    rank_weight_evidence: float = Field(default=0.1, ge=0)
    rank_weight_ratings: float = Field(default=0.1, ge=0)
    # An event below this score is left out, even if the brief is then short or empty.
    rank_minimum_score: float = Field(default=0.5, ge=0, le=1)

    otel_exporter_otlp_endpoint: HttpUrl | None = None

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

    @model_validator(mode="after")
    def _some_weight(self) -> Self:
        if not any(getattr(self, name) for name in type(self).model_fields if "_weight_" in name):
            raise ValueError("At least one RANK_WEIGHT must be above 0")
        return self

    # Where error alerts go. Without it there are none.
    sentry_dsn: SecretStr | None = None
    environment: str = "local"
    # Set by Render, our hosting service: the commit that is running.
    render_git_commit: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
