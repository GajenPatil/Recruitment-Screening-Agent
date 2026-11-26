from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from recruitment_agent.auth import CurrentUser, require_roles
from recruitment_agent.models import UserRole

router = APIRouter(prefix="/settings", tags=["settings"])
viewer = require_roles(UserRole.RECRUITER, UserRole.ADMIN)


class IntegrationStatus(BaseModel):
    name: str
    configured: bool
    detail: str


class RuntimeSettingsResponse(BaseModel):
    environment: str
    llm_provider: str
    llm_model: str
    public_registration: bool
    max_upload_megabytes: float
    agent_timeout_seconds: int
    agent_max_retries: int
    integrations: list[IntegrationStatus]


@router.get("/runtime", response_model=RuntimeSettingsResponse)
async def runtime_settings(
    request: Request, _: CurrentUser = Depends(viewer)
) -> RuntimeSettingsResponse:
    settings = request.app.state.settings
    model = {
        "groq": settings.groq_model,
        "openai": settings.openai_model,
        "anthropic": settings.anthropic_model,
    }[settings.llm_provider]
    provider_key = {
        "groq": settings.groq_api_key,
        "openai": settings.openai_api_key,
        "anthropic": settings.anthropic_api_key,
    }[settings.llm_provider]
    return RuntimeSettingsResponse(
        environment=settings.app_env,
        llm_provider=settings.llm_provider,
        llm_model=model,
        public_registration=settings.allow_public_registration,
        max_upload_megabytes=round(settings.max_upload_bytes / 1024 / 1024, 2),
        agent_timeout_seconds=settings.agent_timeout_seconds,
        agent_max_retries=settings.agent_max_retries,
        integrations=[
            IntegrationStatus(
                name="LLM provider",
                configured=bool(provider_key and provider_key.get_secret_value()),
                detail=f"{settings.llm_provider} / {model}",
            ),
            IntegrationStatus(
                name="Qdrant",
                configured=bool(settings.qdrant_url),
                detail=settings.qdrant_collection,
            ),
            IntegrationStatus(
                name="Document Intelligence MCP",
                configured=bool(settings.document_intelligence_mcp_url),
                detail="Cross-team document extraction",
            ),
        ],
    )
