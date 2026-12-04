from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel
from recruitment_agent import observability
from recruitment_agent.providers.structured import GeminiStructuredLLM, ProviderError


class ModelOutput(BaseModel):
    decision: str


def enable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RECRUITAI_LANGFUSE_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "local-test-public")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "local-test-secret")


def test_sdk_is_not_loaded_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RECRUITAI_LANGFUSE_ENABLED", raising=False)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "local-test-public")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "local-test-secret")

    def unexpected_import(_: str) -> None:
        pytest.fail("Langfuse must not load without opt-in")

    monkeypatch.setattr(observability, "import_module", unexpected_import)
    with observability.observe_llm_completion("groq", "fixture", "matcher_output"):
        pass


@pytest.mark.parametrize("valid", [True, False])
async def test_exports_only_metadata(
    monkeypatch: pytest.MonkeyPatch, valid: bool
) -> None:
    enable(monkeypatch)
    spans: list[dict[str, Any]] = []
    ended: list[bool] = []

    def record(**kwargs: Any) -> SimpleNamespace:
        spans.append(kwargs)
        return SimpleNamespace(end=lambda: ended.append(True))

    client = SimpleNamespace(start_observation=record)
    sdk = SimpleNamespace(get_client=lambda: client)
    monkeypatch.setattr(observability, "import_module", lambda _: sdk)

    async def fake_post(**_: Any) -> dict[str, Any]:
        content = '{"decision":"private result"}' if valid else "private invalid output"
        return {"candidates": [{"content": {"parts": [{"text": content}]}}]}

    monkeypatch.setattr("recruitment_agent.providers.structured._post_with_retries", fake_post)
    provider = GeminiStructuredLLM(api_key="provider key", model="gemini-test")
    if valid:
        result = await provider.complete(
            schema=ModelOutput,
            schema_name="matcher_output",
            system="internal instructions",
            user="private resume",
        )
        assert result.decision == "private result"
    else:
        with pytest.raises(ProviderError, match="invalid_output"):
            await provider.complete(
                schema=ModelOutput,
                schema_name="matcher_output",
                system="internal instructions",
                user="private resume",
            )

    assert ended == [True]
    assert len(spans) == 1
    span = spans[0]
    metadata = span.pop("metadata")
    assert span == {"name": "recruitai.structured_completion", "as_type": "span"}
    assert metadata.pop("duration_ms") >= 0
    assert metadata == {
        "provider": "gemini",
        "model": "gemini-test",
        "schema": "matcher_output",
        "status": "ok" if valid else "failed",
    }


def test_exporter_failure_cannot_mask_the_original_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    enable(monkeypatch)

    def missing_sdk(_: str) -> None:
        raise ImportError("fixture")

    monkeypatch.setattr(observability, "import_module", missing_sdk)
    with (
        pytest.raises(ValueError, match="original"),
        observability.observe_llm_completion("groq", "fixture", "reviewer_output"),
    ):
        raise ValueError("original")
