import uuid
from typing import Any, Protocol

from pydantic import BaseModel, Field


class RecruitmentToolService(Protocol):
    async def parse_resume(self, document_id: uuid.UUID, blind_mode: bool) -> dict[str, Any]: ...

    async def score_candidate(
        self, candidate_id: uuid.UUID, job_id: uuid.UUID, rubric_id: uuid.UUID, blind_mode: bool
    ) -> dict[str, Any]: ...

    async def generate_interview_questions(
        self, candidate_id: uuid.UUID, job_id: uuid.UUID, count: int
    ) -> dict[str, Any]: ...


class ParseResumeInput(BaseModel):
    document_id: uuid.UUID
    blind_mode: bool = False


class ScoreCandidateInput(BaseModel):
    candidate_id: uuid.UUID
    job_id: uuid.UUID
    rubric_id: uuid.UUID
    blind_mode: bool = False


class InterviewInput(BaseModel):
    candidate_id: uuid.UUID
    job_id: uuid.UUID
    count: int = Field(default=10, ge=1, le=30)


def create_mcp_server(service: RecruitmentToolService):  # type: ignore[no-untyped-def]
    try:
        from mcp.server import MCPServer
    except ImportError as error:
        raise RuntimeError("Install the project with the mcp extra") from error

    server = MCPServer(
        "Recruitment Screening Agent",
        instructions="All scores require resume evidence; a recruiter makes final decisions.",
    )

    @server.tool()
    async def parse_resume(input: ParseResumeInput) -> dict[str, Any]:
        """Parse a stored resume into a structured, cited candidate profile."""
        return await service.parse_resume(input.document_id, input.blind_mode)

    @server.tool()
    async def score_candidate(input: ScoreCandidateInput) -> dict[str, Any]:
        """Score a candidate against an approved rubric using cited evidence."""
        return await service.score_candidate(
            input.candidate_id, input.job_id, input.rubric_id, input.blind_mode
        )

    @server.tool()
    async def generate_interview_questions(input: InterviewInput) -> dict[str, Any]:
        """Generate evidence-grounded technical and behavioral interview questions."""
        return await service.generate_interview_questions(
            input.candidate_id, input.job_id, input.count
        )

    return server
