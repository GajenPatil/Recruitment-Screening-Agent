import pytest
from recruitment_agent.config import Settings
from recruitment_agent.providers.structured import (
    AnthropicStructuredLLM,
    OpenAICompatibleStructuredLLM,
    build_structured_llm,
)


def test_groq_is_primary_provider() -> None:
    settings = Settings(_env_file=None, groq_api_key="test-key")
    provider = build_structured_llm(settings)
    assert isinstance(provider, OpenAICompatibleStructuredLLM)
    assert provider.base_url == "https://api.groq.com/openai/v1"


def test_openai_and_anthropic_are_configurable() -> None:
    openai = build_structured_llm(
        Settings(_env_file=None, llm_provider="openai", openai_api_key="test-key")
    )
    anthropic = build_structured_llm(
        Settings(_env_file=None, llm_provider="anthropic", anthropic_api_key="test-key")
    )
    assert isinstance(openai, OpenAICompatibleStructuredLLM)
    assert isinstance(anthropic, AnthropicStructuredLLM)


def test_selected_provider_requires_key() -> None:
    with pytest.raises(ValueError, match="groq"):
        build_structured_llm(Settings(_env_file=None))
