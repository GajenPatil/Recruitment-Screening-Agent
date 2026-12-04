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
        return {"candidates": [{"content": {"parts": [{"text": '{"decision":"review"}'}]}}]}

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


@pytest.mark.parametrize(
    ("content", "expected"),
    [('{"decision":"review"}', "review"), ("{}", None)],
)
async def test_groq_uses_best_effort_schema_and_validates_locally(
    monkeypatch: pytest.MonkeyPatch, content: str, expected: str | None
) -> None:
    class Result(BaseModel):
        decision: str
        note: str | None = None

    async def fake_post(**kwargs: Any) -> dict[str, Any]:
        response_format = kwargs["payload"]["response_format"]
        assert response_format["type"] == "json_schema"
        assert response_format["json_schema"]["strict"] is False
        assert response_format["json_schema"]["schema"] == Result.model_json_schema()
        return {"choices": [{"message": {"content": content}}]}

    monkeypatch.setattr("recruitment_agent.providers.structured._post_with_retries", fake_post)
    provider = OpenAICompatibleStructuredLLM(
        base_url="https://api.groq.com/openai/v1", api_key="test", model="groq-test"
    )
    request = provider.complete(
        schema=Result, schema_name="result", system="Return a decision.", user="Sample."
    )
    if expected is None:
        with pytest.raises(ProviderError, match="invalid_output"):
            await request
    else:
        assert (await request).decision == expected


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

@pytest.mark.parametrize("retry_after", [12.0, 3600.0])
async def test_rate_limit_respects_retry_after(
    monkeypatch: pytest.MonkeyPatch, retry_after: float
) -> None:
    attempts = 0
    sleeps: list[float] = []
    real_client = httpx.AsyncClient

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": str(retry_after)})
        return httpx.Response(200, json={"result": "ok"})

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    async def record_delay(delay: float) -> None:
        sleeps.append(delay)

    async def request() -> dict[str, Any]:
        return await _post_with_retries(
            url="https://provider.example/test", headers={}, payload={}, request_timeout=90
        )

    monkeypatch.setattr(httpx, "AsyncClient", client)
    monkeypatch.setattr("recruitment_agent.providers.structured.asyncio.sleep", record_delay)
    if retry_after > 60:
        with pytest.raises(ProviderError, match="rate_limited"):
            await request()
        assert attempts == 1
        assert not sleeps
    else:
        assert await request() == {"result": "ok"}
        assert attempts == 2
        assert sleeps == [12.25]
