import re
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from recruitment_agent.auth import CurrentUser, require_roles
from recruitment_agent.models import Candidate, ResumeDocument, UploadBatch, UserRole

router = APIRouter(prefix="/candidates", tags=["candidates"])
recruiter = require_roles(UserRole.RECRUITER, UserRole.ADMIN)


class CandidateResponse(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    job_id: uuid.UUID
    profile: dict[str, Any]
    requires_human_review: bool
    document_status: str


class CandidateDetail(CandidateResponse):
    resume_summary: str | None = None
    resume_skills: str | None = None
    resume_experience: list[str] = []


_SECTION_BOUNDARY = (
    r"(?=\b(?:technical skills|core skills|skills|engineering practices|work experience|"
    r"professional experience|employment history|education|"
    r"certifications|projects)\b\s*[:#*\s]|$)"
)


def _resume_section(text: str, headings: str, limit: int) -> str | None:
    match = re.search(
        rf"\b(?:{headings})\b\s*[:#*\s]+(.+?){_SECTION_BOUNDARY}",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return None
    cleaned = re.sub(r"\s+", " ", match.group(1)).strip(" #*:-")
    if not cleaned:
        return None
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].rsplit(" ", 1)[0].rstrip(",;") + "…"
    return cleaned


def candidate_response(
    candidate: Candidate, document: ResumeDocument, batch: UploadBatch
) -> CandidateResponse:
    return CandidateResponse(
        id=candidate.id,
        document_id=candidate.document_id,
        job_id=batch.job_id,
        profile=candidate.profile_json,
        requires_human_review=candidate.requires_human_review,
        document_status=document.status.value,
    )


@router.get("", response_model=list[CandidateResponse])
async def list_candidates(
    request: Request,
    job_id: uuid.UUID | None = None,
    _: CurrentUser = Depends(recruiter),
) -> list[CandidateResponse]:
    statement = (
        select(Candidate, ResumeDocument, UploadBatch)
        .join(ResumeDocument, Candidate.document_id == ResumeDocument.id)
        .join(UploadBatch, ResumeDocument.batch_id == UploadBatch.id)
        .order_by(Candidate.created_at.desc())
    )
    if job_id is not None:
        statement = statement.where(UploadBatch.job_id == job_id)
    async with request.app.state.session_factory() as session:
        rows = (await session.execute(statement)).all()
        return [
            candidate_response(candidate, document, batch) for candidate, document, batch in rows
        ]


@router.get("/{candidate_id}", response_model=CandidateDetail)
async def get_candidate(
    candidate_id: uuid.UUID,
    request: Request,
    _: CurrentUser = Depends(recruiter),
) -> CandidateDetail:
    async with request.app.state.session_factory() as session:
        row = (
            await session.execute(
                select(Candidate, ResumeDocument, UploadBatch)
                .join(ResumeDocument, Candidate.document_id == ResumeDocument.id)
                .join(UploadBatch, ResumeDocument.batch_id == UploadBatch.id)
                .where(Candidate.id == candidate_id)
            )
        ).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Candidate not found")
        candidate, document, batch = row
        resume = document.extracted_markdown or ""
        summary = _resume_section(
            resume, r"professional summary|career summary|profile summary|summary", 700
        )
        experience = []
        if summary:
            lead = re.split(r"(?<=[.!?])\s+", summary, maxsplit=1)[0].strip()
            if lead and "@" not in lead:
                experience.append(lead)
        elif match := re.search(r"\b\d+(?:\.\d+)?\+?\s+years? of experience\b", resume, re.I):
            experience.append(match.group())
        return CandidateDetail(
            **candidate_response(candidate, document, batch).model_dump(),
            resume_summary=summary,
            resume_skills=_resume_section(resume, r"technical skills|core skills|skills", 400),
            resume_experience=experience,
        )
