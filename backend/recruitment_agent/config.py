from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Recruitment Screening Agent"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    api_prefix: str = "/api/v1"
    secret_key: SecretStr = Field(
        default=SecretStr("development-only-secret-change-me"),
        min_length=32,
        alias="APP_SECRET_KEY",
    )
    database_url: str = "postgresql+asyncpg://recruitment:recruitment@localhost:5432/recruitment"
    cors_origins: list[str] = ["http://localhost:5173"]
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=1440)
    refresh_token_ttl_days: int = Field(default=7, ge=1, le=90)
    allow_public_registration: bool = True
    llm_provider: Literal["groq", "gemini"] = "groq"
    groq_model: str = "openai/gpt-oss-20b"
    gemini_model: str = "gemini-2.5-flash"
    agent_timeout_seconds: int = Field(default=90, ge=10, le=600)
    agent_max_retries: int = Field(default=3, ge=0, le=5)
    screening_parallelism: int = Field(default=2, ge=1, le=4)
    agent_max_steps: int = Field(default=6, ge=1, le=20)
    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = "candidate_evidence_v1"
    enable_semantic_pool_search: bool = False
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    rag_chunk_words: int = Field(default=180, ge=50, le=500)
    rag_chunk_overlap_words: int = Field(default=30, ge=0, le=100)
    document_intelligence_mcp_url: str | None = None
    document_intelligence_database_url: str | None = None
    upload_directory: str = "uploads"
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    extraction_timeout_seconds: int = Field(default=120, ge=10, le=600)

    @field_validator("database_url")
    @classmethod
    def validate_async_database_driver(cls, value: str) -> str:
        if not value.startswith(("postgresql+asyncpg://", "sqlite+aiosqlite://")):
            raise ValueError("database_url must use an approved asynchronous driver")
        return value

    def validate_production_safety(self) -> None:
        if self.app_env == "production":
            if self.secret_key.get_secret_value() == "development-only-secret-change-me":
                raise ValueError("APP_SECRET_KEY must be changed in production")
            provider_key = {
                "groq": self.groq_api_key,
                "gemini": self.gemini_api_key,
            }[self.llm_provider]
            if provider_key is None or not provider_key.get_secret_value():
                raise ValueError(f"API key is required for provider {self.llm_provider}")
            if self.allow_public_registration:
                raise ValueError("Public registration must be disabled in production")
            if any(origin == "*" for origin in self.cors_origins):
                raise ValueError("Wildcard CORS origins are not allowed in production")
            if self.database_url.startswith("sqlite+"):
                raise ValueError("SQLite is not supported in production")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.validate_production_safety()
    return settings
