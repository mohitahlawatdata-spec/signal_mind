import pytest
from pydantic import ValidationError

from signalmind.settings import Settings


def test_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@host/name")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    settings = Settings()
    assert settings.log_level == "WARNING"
    assert "secret" not in repr(settings)


def test_a_missing_database_url_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError, match="database_url"):
        Settings()


def test_a_bad_value_is_not_repeated_in_the_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "not-a-url-but-secret")
    with pytest.raises(ValidationError) as error:
        Settings()
    assert "not-a-url-but-secret" not in str(error.value)


@pytest.mark.parametrize(
    ("given", "problem"),
    [
        ({}, "EMAIL_FROM"),
        ({"EMAIL_FROM": "SignalMind <brief@mail.example.org>"}, "REVIEWER_EMAIL"),
    ],
)
def test_real_email_needs_a_sender_and_a_reviewer(
    monkeypatch: pytest.MonkeyPatch, given: dict[str, str], problem: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@host/name")
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    for name, value in given.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match=problem):
        Settings()
