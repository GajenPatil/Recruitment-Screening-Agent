from typing import Any

import httpx
import pytest
from pydantic import BaseModel
from recruitment_agent.config import Settings
from recruitment_agent.providers.structured import (
    GeminiStructuredLLM,
    OpenAICompatibleStructuredLLM,
    ProviderError,
    _post_with_retries,
    build_structured_llm,
)


def test_groq_is_primary_provider() -> None:
    settings = Settings(_env_file=None, groq_api_key="test-key")
    provider = build_structured_llm(settings)
    assert isinstance(provider, OpenAICompatibleStructuredLLM)
    assert provider.base_url == "https://api.groq.com/openai/v1"


def test_gemini_is_configurable() -> None:
    gemini = build_structured_llm(
        Settings(_env_file=None, llm_provider="gemini", gemini_api_key="test-key")
    )
    assert isinstance(gemini, GeminiStructuredLLM)


async def test_gemini_validates_structured_output(monkeypatch: pytest.MonkeyPatch) -> None:
    class Result(BaseModel):
        decision: str

    captured: dict[str, Any] = {}

    async def fake_post(**kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {
            "candidates": [
                {"content": {"parts": [{"text": '{"decision":"review"}'}]}}
            ]
        }

    monkeypatch.setattr("recruitment_agent.providers.structured._post_with_retries", fake_post)
    provider = GeminiStructuredLLM(api_key="secret", model="gemini-test")
    result = await provider.complete(
        schema=Result,
        schema_name="result",
        system="Return a decision.",
        user="Candidate evidence",
    )

    assert result.decision == "review"
    assert captured["headers"]["x-goog-api-key"] == "secret"
    assert "secret" not in captured["url"]
    config = captured["payload"]["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"]["required"] == ["decision"]


def test_selected_provider_requires_key() -> None:
    with pytest.raises(ValueError, match="groq"):
        build_structured_llm(Settings(_env_file=None))


async def test_provider_retries_transient_server_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts = 0
    real_client = httpx.AsyncClient

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"result": "ok"})

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    async def no_delay(_: float) -> None:
        return None

    monkeypatch.setattr(httpx, "AsyncClient", client)
    monkeypatch.setattr("recruitment_agent.providers.structured.asyncio.sleep", no_delay)

    result = await _post_with_retries(
        url="https://provider.example/test",
        headers={},
        payload={},
        request_timeout=1,
    )

    assert result == {"result": "ok"}
    assert attempts == 3


async def test_provider_does_not_retry_authentication_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0
    real_client = httpx.AsyncClient

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(401)

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client)

    with pytest.raises(ProviderError, match="authentication"):
        await _post_with_retries(
            url="https://provider.example/test",
            headers={},
            payload={},
            request_timeout=1,
        )
    assert attempts == 1
