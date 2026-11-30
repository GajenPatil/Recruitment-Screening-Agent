from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import text

from recruitment_agent import __version__


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str


class DependencyStatus(BaseModel):
    name: str
    status: Literal["ok", "unavailable"]
    detail: str | None = None


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    dependencies: list[DependencyStatus]


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str
    fields: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class RunRequest(BaseModel):
    operation: Literal["parse_resume", "score_candidate", "generate_interview_questions"]
    payload: dict[str, Any] = Field(default_factory=dict)


router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["platform"])
async def health(request: Request) -> HealthResponse:
    return HealthResponse(service=request.app.state.settings.app_name, version=__version__)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse}},
    tags=["platform"],
)
async def ready(request: Request, response: Response) -> ReadinessResponse:
    dependency = DependencyStatus(name="database", status="ok")
    try:
        async with request.app.state.session_factory() as session:
            await session.execute(text("SELECT 1"))
    except Exception:
        dependency = DependencyStatus(
            name="database", status="unavailable", detail="Database health check failed"
        )
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ready" if dependency.status == "ok" else "not_ready",
        dependencies=[dependency],
    )


@router.post(
    "/run",
    status_code=status.HTTP_501_NOT_IMPLEMENTED,
    tags=["agent"],
)
async def run_agent(_: RunRequest) -> None:
    """Do not claim work was queued when no generic task runner exists."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=(
            "Generic agent execution is not enabled. Use the typed upload, screening, "
            "and interview endpoints so every operation is authorized and persisted."
        ),
    )
