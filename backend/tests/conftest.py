from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from recruitment_agent.app import create_app
from recruitment_agent.config import Settings
from recruitment_agent.db import Base


@pytest.fixture
def test_settings(tmp_path) -> Settings:  # type: ignore[no-untyped-def]
    return Settings(
        _env_file=None,
        APP_SECRET_KEY="test-secret-key-that-is-at-least-32-characters",
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        upload_directory=str(tmp_path / "uploads"),
    )


@pytest.fixture
def app(test_settings: Settings) -> FastAPI:
    return create_app(test_settings)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with app.router.lifespan_context(app):
        async with app.state.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as value:
            yield value
