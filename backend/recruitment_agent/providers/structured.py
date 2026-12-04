import asyncio
import json
import math
import time
from typing import Any, Protocol, TypeVar

import httpx
import structlog
from pydantic import BaseModel

from recruitment_agent.config import Settings
from recruitment_agent.observability import observe_llm_completion

T = TypeVar("T", bound=BaseModel)
logger = structlog.get_logger()


class ProviderError(RuntimeError):
    """Safe, classified provider failure that never includes prompts or credentials."""

    def __init__(self, category: str, *, retryable: bool) -> None:
        super().__init__(f"LLM provider request failed: {category}")
        self.category = category
        self.retryable = retryable


async def _post_with_retries(
    *, url: str, headers: dict[str, str], payload: dict[str, object], request_timeout: float
) -> dict[str, Any]:
    started = time.perf_counter()
    attempts = 3
    async with httpx.AsyncClient(timeout=request_timeout) as client:
        for attempt in range(1, attempts + 1):
            delay = 0.25 * (2 ** (attempt - 1))
            try:
                response = await client.post(url, headers=headers, json=payload)
            except httpx.TimeoutException as error:
                category, retryable = "timeout", True
                last_error: Exception = error
            except httpx.RequestError as error:
                category, retryable = "unavailable", True
                last_error = error
            else:
                if response.status_code in {401, 403}:
                    raise ProviderError("authentication", retryable=False)
                if response.status_code == 429:
                    category, retryable = "rate_limited", True
                    last_error = ProviderError(category, retryable=retryable)
                    try:
                        retry_after = float(response.headers.get("retry-after", ""))
                    except ValueError:
                        retry_after = 0
                    delay = (
                        max(retry_after, 1.0) + 0.25
                        if math.isfinite(retry_after) and retry_after > 0
                        else 2.0 ** attempt
                    )
                    remaining = request_timeout - (time.perf_counter() - started)
                    # Do not hold a screening request until a long quota reset.
                    if delay > 60.5 or delay + 5 >= remaining:
                        raise last_error
                elif response.status_code >= 500:
                    category, retryable = "unavailable", True
                    last_error = ProviderError(category, retryable=retryable)
                elif response.is_error:
                    raise ProviderError("request_rejected", retryable=False)
                else:
                    try:
                        result: dict[str, Any] = response.json()
                    except (ValueError, TypeError) as error:
                        raise ProviderError("invalid_output", retryable=False) from error
                    usage = result.get("usage") or result.get("usageMetadata") or {}
                    logger.info(
                        "llm_request_completed",
                        duration_ms=round((time.perf_counter() - started) * 1000),
                        attempts=attempt,
                        input_tokens=usage.get("prompt_tokens") or usage.get("promptTokenCount"),
                        output_tokens=usage.get("completion_tokens")
                        or usage.get("candidatesTokenCount"),
                    )
                    return result
            if not retryable or attempt == attempts:
                logger.warning(
                    "llm_request_failed",
                    category=category,
                    duration_ms=round((time.perf_counter() - started) * 1000),
                    attempts=attempt,
                )
                raise ProviderError(category, retryable=retryable) from last_error
            await asyncio.sleep(delay)
    raise ProviderError("unavailable", retryable=True)


class StructuredLLM(Protocol):
    async def complete(self, *, schema: type[T], schema_name: str, system: str, user: str) -> T: ...


class OpenAICompatibleStructuredLLM:
    def __init__(self, *, base_url: str, api_key: str, model: str, timeout: float = 90) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def complete(self, *, schema: type[T], schema_name: str, system: str, user: str) -> T:
        with observe_llm_completion("groq", self.model, schema_name):
            payload: dict[str, object] = {
                "model": self.model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": schema_name,
                        # Pydantic schemas can include optional fields; validate locally.
                        "strict": False,
                        "schema": schema.model_json_schema(),
                    },
                },
            }
            if self.model in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"} and schema_name in {
                "matcher_output", "reviewer_output"
            }:
                payload["reasoning_effort"] = "low"
            result = await _post_with_retries(
                url=f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                payload=payload,
                request_timeout=self.timeout,
            )
            try:
                choices = result["choices"]
                content = choices[0]["message"]["content"]
                return schema.model_validate(json.loads(content))
            except (KeyError, IndexError, TypeError, ValueError) as error:
                raise ProviderError("invalid_output", retryable=False) from error


class GeminiStructuredLLM:
    def __init__(self, *, api_key: str, model: str, timeout: float = 90) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def complete(self, *, schema: type[T], schema_name: str, system: str, user: str) -> T:
        with observe_llm_completion("gemini", self.model, schema_name):
            result = await _post_with_retries(
                url=(
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{self.model}:generateContent"
                ),
                headers={
                    "x-goog-api-key": self.api_key,
                    "content-type": "application/json",
                },
                payload={
                    "systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"role": "user", "parts": [{"text": user}]}],
                    "generationConfig": {
                        "temperature": 0,
                        "responseMimeType": "application/json",
                        "responseJsonSchema": schema.model_json_schema(),
                    },
                },
                request_timeout=self.timeout,
            )
            try:
                content = result["candidates"][0]["content"]["parts"][0]["text"]
                return schema.model_validate_json(content)
            except (KeyError, IndexError, TypeError, ValueError) as error:
                raise ProviderError("invalid_output", retryable=False) from error


def build_structured_llm(settings: Settings) -> StructuredLLM:
    keys = {
        "groq": settings.groq_api_key,
        "gemini": settings.gemini_api_key,
    }
    secret = keys[settings.llm_provider]
    if secret is None or not secret.get_secret_value():
        raise ValueError(f"API key is required for provider {settings.llm_provider}")
    api_key = secret.get_secret_value()
    if settings.llm_provider == "groq":
        return OpenAICompatibleStructuredLLM(
            base_url="https://api.groq.com/openai/v1",
            api_key=api_key,
            model=settings.groq_model,
            timeout=settings.agent_timeout_seconds,
        )
    return GeminiStructuredLLM(
        api_key=api_key,
        model=settings.gemini_model,
        timeout=settings.agent_timeout_seconds,
    )
