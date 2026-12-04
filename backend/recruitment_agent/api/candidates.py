import asyncio
import logging
import re
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from recruitment_agent.api.screening import (
    _blind_chunks,
    _matching_terms,
    _retrieval_service,
    _screening_crew,
)
from recruitment_agent.auth import CurrentUser, require_roles
from recruitment_agent.ingestion.portfolio import portfolio_links
from recruitment_agent.models import (
    Candidate,
    CandidateScreening,
    Job,
    ResumeDocument,
    RubricVersion,
    ScreeningRun,
    UploadBatch,
    UserRole,
)
from recruitment_agent.rag.types import EvidenceChunk

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/candidates", tags=["candidates"])
recruiter = require_roles(UserRole.RECRUITER, UserRole.ADMIN)


class CandidateResponse(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    job_id: uuid.UUID
    profile: dict[str, Any]
    requires_human_review: bool
    document_status: str


class SimilarRole(BaseModel):
    id: uuid.UUID
    title: str
    matched_skills: list[str]


class ScreeningSummary(BaseModel):
    total_score: float
    status: str
    rubric_id: uuid.UUID
    rubric_version: int
    screening_mode: str = "blind"
    retrieval_mode: str
    evidence_coverage: float
    required_gaps: list[str] = Field(default_factory=list)
    criteria: list[dict[str, Any]] = Field(default_factory=list)


class CandidateDetail(CandidateResponse):
    resume_summary: str | None = None
    resume_skills: str | None = None
    resume_experience: list[str] = Field(default_factory=list)
    portfolio_links: list[str] = Field(default_factory=list)
    skill_gaps: list[str] = Field(default_factory=list)
    has_screening: bool = False
    similar_roles: list[SimilarRole] = Field(default_factory=list)
    latest_screening: ScreeningSummary | None = None


class EmailDraftRequest(BaseModel):
    draft_type: Literal["interview_invite", "rejection", "shortlist", "acknowledgment"]


class EmailDraftResponse(BaseModel):
    subject: str
    body: str
    requires_approval: bool = True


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
    document_id: uuid.UUID | None = None,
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
    if document_id is not None:
        statement = statement.where(ResumeDocument.id == document_id)
    async with request.app.state.session_factory() as session:
        rows = (await session.execute(statement)).all()
        return [
            candidate_response(candidate, document, batch) for candidate, document, batch in rows
        ]


class EvidenceSearchHit(BaseModel):
    candidate_id: uuid.UUID
    page_number: int | None
    quote: str


class EvidenceSearchResponse(BaseModel):
    mode: Literal["vector_reranked", "keyword"]
    hits: list[EvidenceSearchHit]


@router.get("/evidence-search", response_model=EvidenceSearchResponse)
async def search_evidence(
    request: Request,
    q: Annotated[str, Query(min_length=2, max_length=240)],
    job_id: uuid.UUID | None = None,
    _: CurrentUser = Depends(recruiter),
) -> EvidenceSearchResponse:
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Enter a resume search query")
    statement = (
        select(Candidate, ResumeDocument)
        .join(ResumeDocument, Candidate.document_id == ResumeDocument.id)
        .join(UploadBatch, ResumeDocument.batch_id == UploadBatch.id)
    )
    if job_id is not None:
        statement = statement.where(UploadBatch.job_id == job_id)
    async with request.app.state.session_factory() as session:
        rows = (await session.execute(statement)).all()
        chunks = [
            chunk for candidate, document in rows for chunk in _blind_chunks(candidate, document)
        ]
    if not chunks:
        return EvidenceSearchResponse(mode="keyword", hits=[])

    def render(chunk: EvidenceChunk) -> EvidenceSearchHit:
        return EvidenceSearchHit(
            candidate_id=chunk.candidate_id, page_number=chunk.page_number, quote=chunk.text[:500]
        )

    if request.app.state.settings.enable_semantic_pool_search:
        try:
            service = await asyncio.to_thread(_retrieval_service, request.app)
            await asyncio.to_thread(service.index, chunks)
            hits = await asyncio.to_thread(
                service.search,
                query,
                limit=20,
                candidate_ids=list({str(chunk.candidate_id) for chunk in chunks}),
            )
        except Exception:
            logger.warning("Semantic evidence search unavailable; using keyword search")
        else:
            allowed = {chunk.id: chunk for chunk in chunks}
            seen: set[uuid.UUID] = set()
            matched: list[EvidenceSearchHit] = []
            for hit in hits:
                safe = allowed.get(hit.chunk.id)
                if safe is not None and safe.candidate_id not in seen:
                    seen.add(safe.candidate_id)
                    matched.append(render(safe))
            return EvidenceSearchResponse(mode="vector_reranked", hits=matched[:10])

    terms = _matching_terms(query)
    scored = [(len(terms & _matching_terms(chunk.text)), chunk) for chunk in chunks]
    ranked = sorted(scored, key=lambda pair: (-pair[0], str(pair[1].id)))
    best: dict[uuid.UUID, EvidenceSearchHit] = {}
    for matches, chunk in ranked:
        if not matches:
            break
        best.setdefault(chunk.candidate_id, render(chunk))
        if len(best) == 10:
            break
    return EvidenceSearchResponse(mode="keyword", hits=list(best.values()))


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
        skills = _resume_section(resume, r"technical skills|core skills|skills", 400)
        listed = [item.strip() for item in re.split(r"[,;|•]", skills or "") if item.strip()]
        roles = []
        if listed:
            jobs = (await session.scalars(select(Job).where(Job.id != batch.job_id))).all()
            for job in jobs:
                text = f"{job.title} {job.description}"
                matched = [
                    skill
                    for skill in listed
                    if re.search(rf"(?<!\w){re.escape(skill)}(?!\w)", text, re.I)
                ]
                if matched:
                    roles.append(SimilarRole(id=job.id, title=job.title, matched_skills=matched))
            roles.sort(key=lambda role: (-len(role.matched_skills), role.title.casefold(), role.id))
        latest = (
            await session.execute(
                select(CandidateScreening, RubricVersion, ScreeningRun)
                .join(ScreeningRun, ScreeningRun.id == CandidateScreening.run_id)
                .join(RubricVersion, RubricVersion.id == ScreeningRun.rubric_id)
                .where(
                    CandidateScreening.candidate_id == candidate.id,
                    ScreeningRun.job_id == batch.job_id,
                    CandidateScreening.total_score.is_not(None),
                )
                .order_by(ScreeningRun.created_at.desc(), ScreeningRun.id.desc())
                .limit(1)
            )
        ).first()
        gaps = []
        screening_summary = None
        if latest:
            screening, rubric, run = latest
            criterion_by_id = {str(item.get("id")): item for item in rubric.criteria_json}
            missing = {
                str(score["criterion_id"])
                for score in screening.criterion_scores_json
                if score.get("missing_evidence")
            }
            gaps = [
                str(criterion["name"])
                for criterion in rubric.criteria_json
                if str(criterion.get("id")) in missing
            ]
            criteria = []
            verified_weight = 0.0
            required_gaps = []
            for score in screening.criterion_scores_json:
                definition = criterion_by_id.get(str(score.get("criterion_id")), {})
                status = score.get("evidence_status", "unverified")
                weight = float(definition.get("weight", 0))
                if status == "verified":
                    verified_weight += weight
                if definition.get("required") and score.get("missing_evidence"):
                    required_gaps.append(str(definition.get("name", "Required criterion")))
                criteria.append(
                    {
                        **score,
                        "name": definition.get("name", "Criterion"),
                        "description": definition.get("description", ""),
                        "weight": weight,
                        "required": bool(definition.get("required", False)),
                        "anchors": definition.get("anchors", []),
                    }
                )
            screening_summary = ScreeningSummary(
                total_score=float(screening.total_score),
                status=screening.status.value,
                rubric_id=rubric.id,
                rubric_version=rubric.version,
                retrieval_mode=run.retrieval_mode,
                evidence_coverage=round(verified_weight, 2),
                required_gaps=required_gaps,
                criteria=criteria,
            )
        return CandidateDetail(
            **candidate_response(candidate, document, batch).model_dump(),
            resume_summary=summary,
            resume_skills=skills,
            resume_experience=experience,
            portfolio_links=portfolio_links(resume),
            skill_gaps=gaps,
            has_screening=latest is not None,
            similar_roles=roles[:3],
            latest_screening=screening_summary,
        )


@router.post("/{candidate_id}/email-draft", response_model=EmailDraftResponse)
async def generate_email_draft(
    candidate_id: uuid.UUID,
    payload: EmailDraftRequest,
    request: Request,
    _: CurrentUser = Depends(recruiter),
) -> EmailDraftResponse:
    async with request.app.state.session_factory() as session:
        row = (
            await session.execute(
                select(Candidate, UploadBatch, Job)
                .join(ResumeDocument, Candidate.document_id == ResumeDocument.id)
                .join(UploadBatch, ResumeDocument.batch_id == UploadBatch.id)
                .join(Job, UploadBatch.job_id == Job.id)
                .where(Candidate.id == candidate_id)
            )
        ).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Candidate not found")
        candidate, _, job = row
    display_name = str(candidate.profile_json.get("name") or "Candidate").replace("_", " ")
    try:
        draft = await _screening_crew(request.app).draft_email(
            candidate_name=display_name,
            job_title=job.title,
            draft_type=payload.draft_type,
        )
    except Exception as error:
        raise HTTPException(
            status_code=503,
            detail="AI email drafting is unavailable. Check the configured LLM provider.",
        ) from error
    return EmailDraftResponse(subject=draft.subject, body=draft.body)
