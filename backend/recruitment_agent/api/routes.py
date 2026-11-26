import uuid

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import text

from recruitment_agent import __version__
from recruitment_agent.schemas import (
    DependencyStatus,
    HealthResponse,
    ReadinessResponse,
    RunAcceptedResponse,
    RunRequest,
)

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
    response_model=RunAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["agent"],
)
async def run_agent(_: RunRequest) -> RunAcceptedResponse:
    """Reserve a typed, stable entry point; execution is added in the agent module."""
    return RunAcceptedResponse(run_id=str(uuid.uuid4()))
