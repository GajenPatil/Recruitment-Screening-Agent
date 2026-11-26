from typing import Any, Literal

from pydantic import BaseModel, Field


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


class RunAcceptedResponse(BaseModel):
    run_id: str
    status: Literal["accepted"] = "accepted"
