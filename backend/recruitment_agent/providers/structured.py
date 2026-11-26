import json
from typing import Protocol, TypeVar

import httpx
from pydantic import BaseModel

from recruitment_agent.config import Settings

T = TypeVar("T", bound=BaseModel)


class StructuredLLM(Protocol):
    async def complete(self, *, schema: type[T], schema_name: str, system: str, user: str) -> T: ...


class OpenAICompatibleStructuredLLM:
    def __init__(self, *, base_url: str, api_key: str, model: str, timeout: float = 90) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def complete(self, *, schema: type[T], schema_name: str, system: str, user: str) -> T:
        payload = {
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
                    "strict": True,
                    "schema": schema.model_json_schema(),
                },
            },
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
            )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return schema.model_validate(json.loads(content))


class AnthropicStructuredLLM:
    def __init__(self, *, api_key: str, model: str, timeout: float = 90) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def complete(self, *, schema: type[T], schema_name: str, system: str, user: str) -> T:
        tool = {
            "name": schema_name,
            "description": "Return the validated structured result",
            "input_schema": schema.model_json_schema(),
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": self.model,
                    "max_tokens": 4096,
                    "temperature": 0,
                    "system": system,
                    "messages": [{"role": "user", "content": user}],
                    "tools": [tool],
                    "tool_choice": {"type": "tool", "name": schema_name},
                },
            )
        response.raise_for_status()
        blocks = response.json()["content"]
        result = next(block["input"] for block in blocks if block.get("type") == "tool_use")
        return schema.model_validate(result)


def build_structured_llm(settings: Settings) -> StructuredLLM:
    keys = {
        "groq": settings.groq_api_key,
        "openai": settings.openai_api_key,
        "anthropic": settings.anthropic_api_key,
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
    if settings.llm_provider == "openai":
        return OpenAICompatibleStructuredLLM(
            base_url="https://api.openai.com/v1",
            api_key=api_key,
            model=settings.openai_model,
            timeout=settings.agent_timeout_seconds,
        )
    return AnthropicStructuredLLM(
        api_key=api_key,
        model=settings.anthropic_model,
        timeout=settings.agent_timeout_seconds,
    )
