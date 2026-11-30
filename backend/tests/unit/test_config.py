import pytest
from pydantic import ValidationError
from recruitment_agent.config import Settings


def test_rejects_synchronous_database_driver() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="postgresql://localhost/example")


def test_production_rejects_default_secret() -> None:
    settings = Settings(_env_file=None, app_env="production", groq_api_key="set")
    with pytest.raises(ValueError, match="APP_SECRET_KEY"):
        settings.validate_production_safety()


def test_production_requires_selected_provider_key() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        APP_SECRET_KEY="production-secret-that-is-at-least-32-characters",
        llm_provider="groq",
    )
    with pytest.raises(ValueError, match="groq"):
        settings.validate_production_safety()


def test_production_disables_public_registration() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        APP_SECRET_KEY="production-secret-that-is-at-least-32-characters",
        llm_provider="groq",
        groq_api_key="configured",
        allow_public_registration=True,
    )
    with pytest.raises(ValueError, match="Public registration"):
        settings.validate_production_safety()


def test_production_rejects_wildcard_cors() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        APP_SECRET_KEY="production-secret-that-is-at-least-32-characters",
        groq_api_key="configured",
        allow_public_registration=False,
        cors_origins=["*"],
    )
    with pytest.raises(ValueError, match="CORS"):
        settings.validate_production_safety()


def test_production_rejects_sqlite() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        APP_SECRET_KEY="production-secret-that-is-at-least-32-characters",
        groq_api_key="configured",
        allow_public_registration=False,
        database_url="sqlite+aiosqlite:///production.db",
    )
    with pytest.raises(ValueError, match="SQLite"):
        settings.validate_production_safety()
