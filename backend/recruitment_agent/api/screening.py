import asyncio
import json
import math
import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal, cast

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from recruitment_agent.agents.workflow import ScreeningCrew
from recruitment_agent.auth import CurrentUser, require_roles
from recruitment_agent.ingestion.types import ExtractedBlock
from recruitment_agent.models import (
    AuditEvent,
    Candidate,
    CandidateDisposition,
    CandidateScreening,
    CandidateScreeningStatus,
    HiringDecision,
    InterviewQuestionRecord,
    Job,
    ResumeDocument,
    ResumeDocumentStatus,
    RubricVersion,
    ScreeningRun,
    ScreeningRunStatus,
    UploadBatch,
    UploadBatchStatus,
    UserRole,
)
from recruitment_agent.providers.structured import ProviderError, build_structured_llm
from recruitment_agent.rag.chunking import chunk_blocks
from recruitment_agent.rag.embedding import SentenceTransformerEmbedder
from recruitment_agent.rag.rerank import CrossEncoderReranker
from recruitment_agent.rag.service import RetrievalService
from recruitment_agent.rag.store import QdrantVectorStore
from recruitment_agent.rag.types import EvidenceChunk, RetrievalHit
from recruitment_agent.scoring.blind import blind_resume_blocks
from recruitment_agent.scoring.job_rubric import baseline_criteria
from recruitment_agent.scoring.schemas import (
    CriterionScore,
    EvidenceCitation,
    InterviewQuestion,
    ReviewFinding,
    RubricCriterion,
    RubricDefinition,
    RubricStatus,
    ScreeningOutcome,
    calculate_total,
    evidence_coverage,
)

router = APIRouter(tags=["screening"])
recruiter = require_roles(UserRole.RECRUITER, UserRole.ADMIN)


class RunCreate(BaseModel):
    job_id: uuid.UUID
    rubric_id: uuid.UUID
    candidate_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class RunResponse(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    rubric_id: uuid.UUID
    status: ScreeningRunStatus
    candidate_count: int
    processed_count: int = 0
    retrieval_mode: str


class RankedCandidate(BaseModel):
    rank: int
    candidate_id: uuid.UUID
    total_score: Decimal | None
    status: CandidateScreeningStatus
    criterion_scores: list[dict[str, object]]
    reviewer_findings: list[dict[str, object]]
    rubric_id: uuid.UUID | None = None
    rubric_version: int | None = None
    screening_mode: Literal["blind"] = "blind"
    retrieval_mode: str = "unknown"
    evidence_coverage: Decimal = Decimal(0)
    provisional: bool = False
    required_gaps: list[str] = Field(default_factory=list)


class DispositionInput(BaseModel):
    decision: HiringDecision
    note: str | None = Field(default=None, max_length=5000)


class ScoreOverrideInput(BaseModel):
    score: Decimal = Field(ge=0, le=100)
    reason: str = Field(min_length=10, max_length=2000)


class ShortlistCandidate(RankedCandidate):
    decision: HiringDecision | None = None


class ShortlistGap(BaseModel):
    name: str
    required: bool
    reason: Literal["missing", "limited"]


class ShortlistRosterRow(BaseModel):
    candidate_id: uuid.UUID
    name: str
    status: CandidateScreeningStatus | None
    recommended: bool = False
    gaps: list[ShortlistGap] = Field(default_factory=list)
    decision: HiringDecision | None = None


class QuestionSetResponse(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    candidate_id: uuid.UUID
    questions: list[InterviewQuestion]


class AutoShortlistInput(BaseModel):
    mode: Literal["percentage", "count"]
    value: int = Field(gt=0)

    @property
    def is_valid_percentage(self) -> bool:
        return self.mode != "percentage" or self.value <= 100


class AutoShortlistResponse(BaseModel):
    selected_candidate_ids: list[uuid.UUID]
    selected_count: int


@router.post("/screening-runs", response_model=RunResponse, status_code=202)
async def create_run(
    payload: RunCreate,
    background_tasks: BackgroundTasks,
    request: Request,
    user: CurrentUser = Depends(recruiter),
) -> RunResponse:
    if len(set(payload.candidate_ids)) != len(payload.candidate_ids):
        raise HTTPException(status_code=422, detail="Candidate IDs must be unique")
    async with request.app.state.session_factory() as session:
        rubric = await session.get(RubricVersion, payload.rubric_id)
        if rubric is None or rubric.job_id != payload.job_id:
            raise HTTPException(status_code=404, detail="Rubric not found")
        if rubric.status != "approved":
            raise HTTPException(status_code=409, detail="Rubric must be approved")
        found = list(
            (
                await session.scalars(
                    select(Candidate.id)
                    .join(ResumeDocument, Candidate.document_id == ResumeDocument.id)
                    .join(UploadBatch, ResumeDocument.batch_id == UploadBatch.id)
                    .where(
                        Candidate.id.in_(payload.candidate_ids),
                        UploadBatch.job_id == payload.job_id,
                    )
                )
            ).all()
        )
        if len(found) != len(payload.candidate_ids):
            raise HTTPException(status_code=404, detail="One or more candidates were not found")
        active_candidate = await session.scalar(
            select(CandidateScreening.candidate_id)
            .join(ScreeningRun, ScreeningRun.id == CandidateScreening.run_id)
            .where(
                ScreeningRun.job_id == payload.job_id,
                ScreeningRun.status.in_(
                    [ScreeningRunStatus.CREATED, ScreeningRunStatus.PROCESSING]
                ),
                CandidateScreening.candidate_id.in_(payload.candidate_ids),
            )
            .limit(1)
        )
        if active_candidate is not None:
            raise HTTPException(
                status_code=409,
                detail="One or more selected candidates already have an active screening run",
            )
        run = await _queue_run(session, rubric, user.id, payload.candidate_ids)
        await session.commit()
        background_tasks.add_task(_execute_run, request.app, run.id)
        return RunResponse(
            id=run.id,
            job_id=run.job_id,
            rubric_id=run.rubric_id,
            status=run.status,
            candidate_count=len(found),
            retrieval_mode=run.retrieval_mode,
        )


async def _queue_run(
    session: AsyncSession,
    rubric: RubricVersion,
    user_id: uuid.UUID,
    candidate_ids: list[uuid.UUID],
) -> ScreeningRun:
    run = ScreeningRun(
        job_id=rubric.job_id,
        rubric_id=rubric.id,
        created_by=user_id,
        status=ScreeningRunStatus.CREATED,
        created_at=datetime.now(UTC),
    )
    session.add(run)
    await session.flush()
    session.add_all(
        [
            CandidateScreening(
                run_id=run.id,
                candidate_id=candidate_id,
                status=CandidateScreeningStatus.PENDING,
                criterion_scores_json=[],
                reviewer_findings_json=[],
            )
            for candidate_id in candidate_ids
        ]
    )
    return run


async def queue_batch_screening(
    session: AsyncSession, batch: UploadBatch, candidate_ids: list[uuid.UUID]
) -> uuid.UUID:
    job = (await session.scalars(select(Job).where(Job.id == batch.job_id).with_for_update())).one()
    return (await _queue_auto_run(session, job, batch.created_by, candidate_ids)).id


async def _queue_auto_run(
    session: AsyncSession,
    job: Job,
    user_id: uuid.UUID,
    candidate_ids: list[uuid.UUID],
    *,
    upgrade_legacy: bool = False,
) -> ScreeningRun:
    rubric = await session.scalar(
        select(RubricVersion)
        .where(RubricVersion.job_id == job.id, RubricVersion.status == "approved")
        .order_by(RubricVersion.version.desc())
        .limit(1)
    )
    # Upgrade only on a full rescore. A partial retry must keep the old rubric so
    # verified results from the previous run remain comparable and visible.
    legacy_automatic = (
        rubric is not None
        and rubric.approved_by is None
        and tuple(item.get("name") for item in rubric.criteria_json)
        in {
            ("Job requirements",),
            (
                "Required skills", "Relevant experience", "Role alignment",
                "Delivery and impact", "Qualifications and growth",
            ),
        }
    )
    if rubric is None or (upgrade_legacy and legacy_automatic):
        version = await session.scalar(
            select(func.max(RubricVersion.version)).where(RubricVersion.job_id == job.id)
        )
        criteria = baseline_criteria(job.title, job.description)
        # A system-created baseline is available immediately, with no human approver recorded.
        rubric = RubricVersion(
            job_id=job.id,
            version=(version or 0) + 1,
            status="approved",
            criteria_json=[criterion.model_dump(mode="json") for criterion in criteria],
            created_by=user_id,
        )
        session.add(rubric)
        await session.flush()
    return await _queue_run(session, rubric, user_id, candidate_ids)


@router.post("/jobs/{job_id}/screen-unscored", response_model=RunResponse | None, status_code=202)
async def screen_unscored(
    job_id: uuid.UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    rescore: bool = False,
    retry_unverified: bool = False,
    user: CurrentUser = Depends(recruiter),
) -> RunResponse | None:
    if rescore and retry_unverified:
        raise HTTPException(status_code=422, detail="Choose a single screening mode")
    async with request.app.state.session_factory() as session:
        job = await session.scalar(select(Job).where(Job.id == job_id).with_for_update())
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")

        latest_approved = (
            select(RubricVersion.id)
            .where(RubricVersion.job_id == job_id, RubricVersion.status == "approved")
            .order_by(RubricVersion.version.desc())
            .limit(1)
            .scalar_subquery()
        )
        covered_by_score = (
            False
            if rescore
            else and_(
                CandidateScreening.status == CandidateScreeningStatus.COMPLETED,
                CandidateScreening.total_score.is_not(None),
                ScreeningRun.rubric_id == latest_approved,
            )
            if retry_unverified
            else CandidateScreening.total_score.is_not(None)
        )
        already_covered = (
            select(CandidateScreening.candidate_id)
            .join(ScreeningRun, ScreeningRun.id == CandidateScreening.run_id)
            .where(
                CandidateScreening.candidate_id == Candidate.id,
                ScreeningRun.job_id == job_id,
                or_(
                    covered_by_score,
                    ScreeningRun.status.in_(
                        [ScreeningRunStatus.CREATED, ScreeningRunStatus.PROCESSING]
                    ),
                ),
            )
            .exists()
        )
        candidate_ids = list(
            (
                await session.scalars(
                    select(Candidate.id)
                    .join(ResumeDocument, ResumeDocument.id == Candidate.document_id)
                    .join(UploadBatch, UploadBatch.id == ResumeDocument.batch_id)
                    .where(
                        UploadBatch.job_id == job_id,
                        UploadBatch.status.in_(
                            [UploadBatchStatus.COMPLETED, UploadBatchStatus.PARTIAL]
                        ),
                        ResumeDocument.status.in_(
                            [ResumeDocumentStatus.EXTRACTED, ResumeDocumentStatus.NEEDS_REVIEW]
                        ),
                        ~already_covered,
                    )
                )
            ).all()
        )
        if not candidate_ids:
            return None
        run = await _queue_auto_run(session, job, user.id, candidate_ids, upgrade_legacy=rescore)
        await session.commit()
        background_tasks.add_task(_execute_run, request.app, run.id)
        return RunResponse(
            id=run.id,
            job_id=run.job_id,
            rubric_id=run.rubric_id,
            status=run.status,
            candidate_count=len(candidate_ids),
            retrieval_mode=run.retrieval_mode,
        )


@router.get("/screening-runs", response_model=list[RunResponse])
async def list_runs(
    request: Request,
    job_id: uuid.UUID | None = None,
    _: CurrentUser = Depends(recruiter),
) -> list[RunResponse]:
    statement = select(ScreeningRun).order_by(ScreeningRun.created_at.desc())
    if job_id is not None:
        statement = statement.where(ScreeningRun.job_id == job_id)
    async with request.app.state.session_factory() as session:
        runs = (await session.scalars(statement)).all()
        responses: list[RunResponse] = []
        for run in runs:
            counts = await session.execute(
                select(
                    func.count(),
                    func.count().filter(
                        CandidateScreening.status.not_in(
                            [CandidateScreeningStatus.PENDING, CandidateScreeningStatus.PROCESSING]
                        )
                    ),
                ).where(CandidateScreening.run_id == run.id)
            )
            count, processed_count = counts.one()
            responses.append(
                RunResponse(
                    id=run.id,
                    job_id=run.job_id,
                    rubric_id=run.rubric_id,
                    status=run.status,
                    candidate_count=count,
                    processed_count=processed_count,
                    retrieval_mode=run.retrieval_mode,
                )
            )
        return responses


@router.delete("/screening-runs/{run_id}")
async def delete_run(
    run_id: uuid.UUID, request: Request, user: CurrentUser = Depends(recruiter)
) -> dict[str, uuid.UUID]:
    async with request.app.state.session_factory() as session:
        run = await session.get(ScreeningRun, run_id, with_for_update=True)
        if run is None:
            raise HTTPException(status_code=404, detail="Screening run not found")
        if run.status in (ScreeningRunStatus.CREATED, ScreeningRunStatus.PROCESSING):
            raise HTTPException(
                status_code=409, detail="Wait for screening to finish before deleting."
            )
        evaluated = (
            CandidateScreeningStatus.COMPLETED,
            CandidateScreeningStatus.NEEDS_HUMAN_REVIEW,
        )
        affected = select(CandidateScreening.candidate_id).where(
            CandidateScreening.run_id == run_id,
            CandidateScreening.status.in_(evaluated),
        )
        remaining = (
            select(CandidateScreening.candidate_id)
            .join(ScreeningRun, ScreeningRun.id == CandidateScreening.run_id)
            .where(
                ScreeningRun.id != run_id,
                ScreeningRun.job_id == run.job_id,
                ScreeningRun.status.in_(_FINISHED_RANKABLE),
            )
        )
        remaining_rubric = await session.scalar(
            select(ScreeningRun.rubric_id)
            .where(
                ScreeningRun.id != run_id,
                ScreeningRun.job_id == run.job_id,
                ScreeningRun.status.in_(_FINISHED_RANKABLE),
            )
            .order_by(ScreeningRun.created_at.desc(), ScreeningRun.id.desc())
            .limit(1)
        )
        remaining_verified = remaining.where(
            ScreeningRun.rubric_id == remaining_rubric,
            CandidateScreening.status == CandidateScreeningStatus.COMPLETED,
            CandidateScreening.total_score.is_not(None),
        )
        remaining_evaluated = remaining.where(CandidateScreening.status.in_(evaluated))
        # Clear only affected shortlist/hold decisions that lost their evaluation.
        # Keep the candidate, resume, final hiring decisions, and interview history.
        await session.execute(
            delete(CandidateDisposition).where(
                CandidateDisposition.job_id == run.job_id,
                CandidateDisposition.candidate_id.in_(affected),
                or_(
                    and_(
                        CandidateDisposition.decision == HiringDecision.SHORTLISTED,
                        CandidateDisposition.candidate_id.not_in(remaining_verified),
                    ),
                    and_(
                        CandidateDisposition.decision == HiringDecision.HOLD,
                        CandidateDisposition.candidate_id.not_in(remaining_evaluated),
                    ),
                ),
            )
        )
        await session.execute(delete(CandidateScreening).where(CandidateScreening.run_id == run_id))
        session.add(
            AuditEvent(
                actor_id=user.id,
                action="screening_run_deleted",
                resource_type="screening_run",
                resource_id=str(run_id),
                request_id=request.headers.get("X-Request-ID", str(uuid.uuid4()))[:64],
                detail_json=json.dumps({"job_id": str(run.job_id)}),
            )
        )
        await session.delete(run)
        await session.commit()
    return {"id": run_id}


def _blind_chunks(candidate: Candidate, document: ResumeDocument) -> list[EvidenceChunk]:
    extraction = document.extraction_json or {}
    blocks = [ExtractedBlock.model_validate(item) for item in extraction.get("blocks", [])]
    name = str(candidate.profile_json.get("name") or "")
    return chunk_blocks(
        candidate_id=candidate.id, document_id=document.id, blocks=blind_resume_blocks(blocks, name)
    )


def _lexical_evidence(
    candidate: Candidate,
    document: ResumeDocument,
    criteria: list[RubricCriterion],
    *,
    job_description: str | None = None,
    include_resume_context: bool = False,
) -> dict[uuid.UUID, list[RetrievalHit]]:
    chunks = _blind_chunks(candidate, document)
    indexed = [(chunk, _matching_terms(chunk.text)) for chunk in chunks]
    # For short resumes give the matcher the full redacted context. For longer documents
    # keep lexical hits and add a bounded sample across the document, not other candidates.
    context = chunks
    if len(chunks) > 24 or sum(len(chunk.text) for chunk in chunks) > 12_000:
        context = [chunks[(len(chunks) - 1) * index // 7] for index in range(8)] if chunks else []
        context = list({chunk.id: chunk for chunk in context}.values())
    evidence: dict[uuid.UUID, list[RetrievalHit]] = {}
    for criterion in criteria:
        query_tokens = _matching_terms(
            _job_requirements(job_description) if job_description else criterion.description
        )
        if not query_tokens:
            query_tokens = _matching_terms(criterion.name)
        matches = [(chunk, query_tokens & terms) for chunk, terms in indexed]
        matched = set().union(*(terms for _, terms in matches))
        coverage = len(matched) / max(1, len(query_tokens))
        ranked = sorted(
            ((chunk, terms) for chunk, terms in matches if terms),
            key=lambda item: (-len(item[1]), item[0].chunk_index),
        )
        hits = [RetrievalHit(chunk=chunk, retrieval_score=coverage) for chunk, _ in ranked[:5]]
        if include_resume_context:
            matched_ids = {hit.chunk.id for hit in hits}
            hits.extend(
                RetrievalHit(chunk=chunk, retrieval_score=0.0)
                for chunk in context
                if chunk.id not in matched_ids
            )
        evidence[criterion.id] = hits
    return evidence


_MATCH_STOPWORDS = frozenset(
    """a an the and or of to for from in on at as by is are be been being with within
    we you your our will can must should may have has had using use used work role
    job candidate candidates looking required requirement requirements preferred
    qualifications responsibilities overview description employment vacancy
    recruitment application testing sample fictional talent acquisition
    ability strong excellent relevant proven demonstrated experience years""".split()
)


def _job_requirements(description: str) -> str:
    """Prefer explicitly listed technical requirements over headings and boilerplate."""
    required = []
    collecting = False
    for line in description.splitlines():
        heading = line.strip(" #*:\t").casefold()
        if re.fullmatch(r"(?:required|essential|must.have) (?:technical )?skills", heading):
            collecting = True
            continue
        if collecting and re.fullmatch(
            r"(?:(?:minimum|preferred|required) )?(?:qualifications|skills|experience)|"
            r"(?:key )?responsibilities|education|benefits|about (?:us|the role)",
            heading,
        ):
            break
        if collecting:
            required.append(line)
    return "\n".join(required).strip() or description


def _matching_terms(text: str) -> set[str]:
    tokens = re.findall(r"[a-z][a-z0-9+#]*(?:\.[a-z0-9]+)*", text.casefold())
    terms = set()
    for token in tokens:
        if len(token) < 2 or token in _MATCH_STOPWORDS:
            continue
        if token.endswith("s") and len(token) > 4 and not token.endswith(("ss", "us", "is")):
            token = token[:-1]
        terms.add(token)
    return terms


def _retrieval_service(app: Any) -> RetrievalService:
    existing = getattr(app.state, "retrieval_service", None)
    if existing is not None:
        return cast(RetrievalService, existing)
    settings = app.state.settings
    service = RetrievalService(
        SentenceTransformerEmbedder(settings.embedding_model),
        QdrantVectorStore(
            settings.qdrant_url,
            settings.qdrant_collection,
            settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None,
        ),
        CrossEncoderReranker(settings.reranker_model),
    )
    app.state.retrieval_service = service
    return service


def _screening_crew(app: Any) -> ScreeningCrew:
    existing = getattr(app.state, "screening_crew", None)
    if existing is not None:
        return cast(ScreeningCrew, existing)
    return ScreeningCrew(
        build_structured_llm(app.state.settings),
        timeout_seconds=app.state.settings.agent_timeout_seconds,
        max_retries=app.state.settings.agent_max_retries,
    )


async def _criterion_evidence(
    app: Any,
    candidate: Candidate,
    document: ResumeDocument,
    criteria: list[RubricCriterion],
    *,
    include_resume_context: bool = False,
) -> tuple[dict[uuid.UUID, list[RetrievalHit]], str]:
    if (
        app.state.settings.app_env in {"development", "test"}
        and getattr(app.state, "retrieval_service", None) is None
    ):
        return _lexical_evidence(
            candidate, document, criteria, include_resume_context=include_resume_context
        ), "lexical_fallback"
    try:
        chunks = _blind_chunks(candidate, document)
        service = _retrieval_service(app)
        await asyncio.to_thread(service.index, chunks)
        allowed = {chunk.id: chunk.text for chunk in chunks}
        evidence: dict[uuid.UUID, list[RetrievalHit]] = {}
        for criterion in criteria:
            query = f"{criterion.name}: {criterion.description}"
            hits = await asyncio.to_thread(
                service.search,
                query,
                limit=5,
                retrieval_limit=20,
                candidate_ids=[str(candidate.id)],
            )
            # A shared vector collection may contain passages indexed before blind screening.
            evidence[criterion.id] = [
                hit for hit in hits if allowed.get(hit.chunk.id) == hit.chunk.text
            ]
        if include_resume_context and any(not hits for hits in evidence.values()):
            lexical = _lexical_evidence(candidate, document, criteria, include_resume_context=True)
            return {
                criterion_id: hits or lexical[criterion_id]
                for criterion_id, hits in evidence.items()
            }, "mixed_fallback"
        return evidence, "vector_reranked"
    except Exception:
        return _lexical_evidence(
            candidate, document, criteria, include_resume_context=include_resume_context
        ), "lexical_fallback"


def _local_screening_outcome(
    rubric: RubricDefinition,
    evidence: dict[uuid.UUID, list[RetrievalHit]],
) -> ScreeningOutcome:
    scores: list[CriterionScore] = []
    for criterion in rubric.criteria:
        hits = evidence.get(criterion.id, [])
        if not hits:
            scores.append(
                CriterionScore(
                    criterion_id=criterion.id,
                    score=Decimal(0),
                    rationale="No matching resume evidence was found for this criterion.",
                    missing_evidence=True,
                    evidence_status="processing_failure",
                )
            )
            continue
        best = hits[0]
        coverage = min(1.0, max(0.0, best.retrieval_score))
        # Resume/JD wording is rarely identical. A calibrated curve gives partial semantic
        # coverage appropriate credit while still reserving 85+ for strong evidence.
        calibrated = 100 * ((0.8 * math.sqrt(coverage)) + (0.2 * coverage))
        score = Decimal(str(round(calibrated, 2)))
        rating = (
            "exceptional"
            if score >= 90
            else "strong"
            if score >= 75
            else "moderate"
            if score >= 60
            else "limited"
            if score >= 40
            else "insufficient"
        )
        scores.append(
            CriterionScore(
                criterion_id=criterion.id,
                score=score,
                rationale=(
                    f"{rating.capitalize()} evidence: the resume supports approximately "
                    f"{round(coverage * 100)}% of the distinct requirements identified for "
                    "this criterion. The score reflects relevance and breadth of cited evidence."
                ),
                evidence=[
                    EvidenceCitation(
                        chunk_id=hit.chunk.id,
                        candidate_id=hit.chunk.candidate_id,
                        document_id=hit.chunk.document_id,
                        page_number=hit.chunk.page_number,
                        text_location=(
                            "text blocks "
                            f"{hit.chunk.source_block_start}-{hit.chunk.source_block_end}"
                        ),
                        quote=hit.chunk.text.strip()[:1000],
                    )
                    for hit in hits[:3]
                ],
                evidence_status="processing_failure",
            )
        )
    return ScreeningOutcome(
        status="incomplete",
        scores=scores,
        total_score=calculate_total(rubric, scores),
        reviewer_findings=[
            ReviewFinding(
                code="deterministic_scoring",
                message=(
                    "The AI provider was unavailable; deterministic evidence matching was used. "
                    "The same calibrated scoring standard was applied to every candidate."
                ),
            )
        ],
        attempts=1,
    )


def _local_interview_questions(
    rubric: RubricDefinition,
    outcome: ScreeningOutcome,
    evidence: list[RetrievalHit],
) -> list[InterviewQuestion]:
    hits_by_id = {hit.chunk.id: hit for hit in evidence}
    score_by_criterion = {score.criterion_id: score for score in outcome.scores}
    questions: list[InterviewQuestion] = [
        InterviewQuestion(
            question=(
                "Tell us about a role or project most relevant to this job, your personal "
                "contribution, and the outcome."
            ),
            competency="Role motivation and ownership",
            rationale="Connects the candidate's experience to the job description.",
            category="behavioral",
        ),
        InterviewQuestion(
            question=(
                "Describe a difficult workplace situation, how you communicated with others, "
                "and what you learned."
            ),
            competency="Communication and collaboration",
            rationale="Assesses an HR competency relevant across the role.",
            category="behavioral",
        ),
        InterviewQuestion(
            question=(
                "What attracted you to this role, and which parts of your experience would help "
                "you contribute during your first three months?"
            ),
            competency="Motivation and role alignment",
            rationale="Tests motivation, preparation, and realistic early contribution.",
            category="behavioral",
        ),
        InterviewQuestion(
            question=(
                "Tell us about a time you received difficult feedback. How did you respond, "
                "and what changed afterward?"
            ),
            competency="Coachability and self-awareness",
            rationale="Assesses openness to feedback and professional growth.",
            category="behavioral",
        ),
        InterviewQuestion(
            question=(
                "Describe a period when priorities changed unexpectedly. How did you decide "
                "what to do first and keep stakeholders informed?"
            ),
            competency="Adaptability and prioritization",
            rationale="Assesses judgment, planning, and stakeholder communication.",
            category="behavioral",
        ),
    ]
    technical_templates = [
        (
            "Walk me through a project where you applied {name}. What did you implement, "
            "and how did you verify that it worked?"
        ),
        (
            "Imagine you inherit a failing task involving {name}. How would you diagnose "
            "the problem and choose a fix?"
        ),
        (
            "Design a small solution that uses {name}. Explain the main components, "
            "trade-offs, and test strategy."
        ),
        (
            "What production risks would you watch for when working with {name}, and how "
            "would you monitor or reduce them?"
        ),
        (
            "Describe a difficult decision involving {name}. What alternatives did you "
            "consider, and what result did you measure?"
        ),
    ]
    criteria = rubric.criteria or []
    for index in range(5):
        criterion = criteria[index % len(criteria)]
        score = score_by_criterion.get(criterion.id)
        cited_ids = [citation.chunk_id for citation in score.evidence] if score else []
        cited_hit = next((hits_by_id[item] for item in cited_ids if item in hits_by_id), None)
        if cited_hit is not None:
            prompt = technical_templates[index].format(name=criterion.name)
            rationale = (
                "Validates claimed experience against the job criterion and resume evidence."
            )
            evidence_ids = [cited_hit.chunk.id]
        else:
            prompt = technical_templates[index].format(name=criterion.name)
            rationale = "Explores a job requirement for which the resume had limited evidence."
            evidence_ids = []
        questions.append(
            InterviewQuestion(
                question=prompt,
                competency=criterion.name,
                rationale=rationale,
                evidence_chunk_ids=evidence_ids,
                category="technical",
            )
        )
    return questions


def _complete_interview_pack(
    questions: list[InterviewQuestion],
    rubric: RubricDefinition,
    outcome: ScreeningOutcome,
    evidence: list[RetrievalHit],
) -> list[InterviewQuestion]:
    """Return a deduplicated interview pack with at least five HR and five technical items."""
    fallbacks = _local_interview_questions(rubric, outcome, evidence)
    completed: list[InterviewQuestion] = []
    seen: set[str] = set()
    # Keep technical questions first for API compatibility; the UI groups both categories.
    for category in ("technical", "behavioral"):
        available = [item for item in [*questions, *fallbacks] if item.category == category]
        for item in available:
            key = re.sub(r"\W+", " ", item.question.casefold()).strip()
            if key in seen:
                continue
            seen.add(key)
            completed.append(item)
            if len([entry for entry in completed if entry.category == category]) == 5:
                break
    return completed


def _fallback_screening(
    candidate: Candidate,
    document: ResumeDocument,
    rubric: RubricDefinition,
    evidence: dict[uuid.UUID, list[RetrievalHit]],
    retrieval_mode: str,
) -> ScreeningOutcome:
    # Context-only passages must not earn deterministic points.
    local_evidence = (
        {
            criterion_id: [hit for hit in hits if hit.retrieval_score > 0]
            for criterion_id, hits in evidence.items()
        }
        if retrieval_mode == "lexical_fallback"
        else _lexical_evidence(candidate, document, rubric.criteria)
    )
    return _local_screening_outcome(rubric, local_evidence)


async def _score_candidate(
    app: Any,
    slots: asyncio.Semaphore,
    crew: ScreeningCrew | None,
    rubric: RubricDefinition,
    screening: CandidateScreening,
    candidate: Candidate,
    document: ResumeDocument,
    evidence: dict[uuid.UUID, list[RetrievalHit]],
    retrieval_mode: str,
    job_description: str,
) -> tuple[CandidateScreening, ScreeningOutcome | None]:
    # Only model calls run concurrently. Keep retrieval and SQLite writes serialized.
    try:
        try:
            if crew is None:
                raise RuntimeError("AI provider is unavailable")
            async with slots:
                outcome = await crew.score(rubric, evidence, job_description=job_description)
        except ProviderError as error:
            if error.category != "rate_limited":
                outcome = _fallback_screening(
                    candidate, document, rubric, evidence, retrieval_mode
                )
            else:
                outcome = ScreeningOutcome(
                    status="incomplete",
                    scores=[],
                    total_score=None,
                    reviewer_findings=[
                        ReviewFinding(
                            code="provider_rate_limited",
                            message="No AI score: the provider reached its request limit.",
                        )
                    ],
                    attempts=1,
                )
        except Exception:
            outcome = _fallback_screening(candidate, document, rubric, evidence, retrieval_mode)
        settings = app.state.settings
        model_name = (
            settings.groq_model if settings.llm_provider == "groq" else settings.gemini_model
        )
        outcome.reviewer_findings.append(
            ReviewFinding(
                code="run_metadata",
                message=json.dumps(
                    {
                        "rubric_version": rubric.version,
                        "screening_mode": "blind",
                        "provider": settings.llm_provider,
                        "model": model_name,
                        "prompt_version": "screening-v4",
                        "retrieval_mode": retrieval_mode,
                        "verification_status": outcome.status,
                    },
                    sort_keys=True,
                ),
            )
        )
        return screening, outcome
    except Exception:
        return screening, None


async def _execute_run(app: Any, run_id: uuid.UUID) -> None:
    """Retrieve supporting passages for each criterion, score candidates, and save results."""
    async with app.state.session_factory() as session:
        run = await session.get(ScreeningRun, run_id)
        if run is None:
            return
        rubric_record = await session.get(RubricVersion, run.rubric_id)
        if rubric_record is None:
            run.status = ScreeningRunStatus.FAILED
            await session.commit()
            return
        rubric = RubricDefinition(
            id=rubric_record.id,
            job_id=rubric_record.job_id,
            version=rubric_record.version,
            status=RubricStatus(rubric_record.status),
            criteria=[RubricCriterion.model_validate(item) for item in rubric_record.criteria_json],
        )
        job = await session.get(Job, run.job_id)
        job_description = job.description if job is not None else ""
        try:
            crew = _screening_crew(app)
        except Exception:
            crew = None
        screenings = list(
            (
                await session.scalars(
                    select(CandidateScreening).where(CandidateScreening.run_id == run_id)
                )
            ).all()
        )
        run.status = ScreeningRunStatus.PROCESSING
        await session.commit()
        failures = 0
        parallelism = app.state.settings.screening_parallelism
        slots = getattr(app.state, "screening_provider_slots", None)
        if slots is None:
            slots = app.state.screening_provider_slots = asyncio.Semaphore(parallelism)
        for offset in range(0, len(screenings), parallelism):
            prepared = []
            for screening in screenings[offset : offset + parallelism]:
                try:
                    row = (
                        await session.execute(
                            select(Candidate, ResumeDocument)
                            .join(ResumeDocument, Candidate.document_id == ResumeDocument.id)
                            .where(Candidate.id == screening.candidate_id)
                        )
                    ).one()
                    candidate, document = row
                    evidence, retrieval_mode = await _criterion_evidence(
                        app, candidate, document, rubric.criteria, include_resume_context=True
                    )
                    if run.retrieval_mode == "pending":
                        run.retrieval_mode = retrieval_mode
                    elif run.retrieval_mode != retrieval_mode:
                        run.retrieval_mode = "mixed_fallback"
                    screening.status = CandidateScreeningStatus.PROCESSING
                    prepared.append((screening, candidate, document, evidence, retrieval_mode))
                except Exception:
                    failures += 1
                    screening.status = CandidateScreeningStatus.FAILED
            await session.commit()
            async with asyncio.TaskGroup() as group:
                tasks = [
                    group.create_task(
                        _score_candidate(app, slots, crew, rubric, *args, job_description)
                    )
                    for args in prepared
                ]
                for task in asyncio.as_completed(tasks):
                    screening, outcome = await task
                    if outcome is None:
                        failures += 1
                        screening.status = CandidateScreeningStatus.FAILED
                        await session.commit()
                        continue
                    screening.total_score = outcome.total_score
                    screening.criterion_scores_json = [
                        item.model_dump(mode="json") for item in outcome.scores
                    ]
                    screening.reviewer_findings_json = [
                        item.model_dump(mode="json") for item in outcome.reviewer_findings
                    ]
                    screening.status = (
                        CandidateScreeningStatus.COMPLETED
                        if outcome.status == "completed"
                        else CandidateScreeningStatus.NEEDS_HUMAN_REVIEW
                    )
                    await session.commit()
        run.status = (
            ScreeningRunStatus.FAILED
            if failures == len(screenings)
            else ScreeningRunStatus.PARTIAL
            if failures
            else ScreeningRunStatus.COMPLETED
        )
        await session.commit()


@router.post(
    "/jobs/{job_id}/candidates/{candidate_id}/interview-questions",
    response_model=QuestionSetResponse,
    status_code=201,
)
async def generate_interview_questions(
    job_id: uuid.UUID,
    candidate_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(recruiter),
) -> QuestionSetResponse:
    async with request.app.state.session_factory() as session:
        disposition = await session.scalar(
            select(CandidateDisposition).where(
                CandidateDisposition.job_id == job_id,
                CandidateDisposition.candidate_id == candidate_id,
                CandidateDisposition.decision == HiringDecision.SHORTLISTED,
            )
        )
        if disposition is None:
            raise HTTPException(
                status_code=409,
                detail="Interview questions can be generated only for shortlisted candidates",
            )
        row = (
            await session.execute(
                select(CandidateScreening, ScreeningRun, RubricVersion, Candidate, ResumeDocument)
                .join(ScreeningRun, CandidateScreening.run_id == ScreeningRun.id)
                .join(RubricVersion, ScreeningRun.rubric_id == RubricVersion.id)
                .join(Candidate, CandidateScreening.candidate_id == Candidate.id)
                .join(ResumeDocument, Candidate.document_id == ResumeDocument.id)
                .where(
                    ScreeningRun.job_id == job_id,
                    CandidateScreening.candidate_id == candidate_id,
                    CandidateScreening.status == CandidateScreeningStatus.COMPLETED,
                    CandidateScreening.total_score.is_not(None),
                )
                .order_by(ScreeningRun.created_at.desc())
                .limit(1)
            )
        ).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Completed screening result not found")
        screening, _, rubric_record, candidate, document = row
        rubric = RubricDefinition(
            id=rubric_record.id,
            job_id=rubric_record.job_id,
            version=rubric_record.version,
            status=RubricStatus(rubric_record.status),
            criteria=[RubricCriterion.model_validate(item) for item in rubric_record.criteria_json],
        )
        outcome = ScreeningOutcome(
            status=screening.status.value,
            scores=[
                CriterionScore.model_validate(item) for item in screening.criterion_scores_json
            ],
            total_score=screening.total_score,
            reviewer_findings=[
                ReviewFinding.model_validate(item) for item in screening.reviewer_findings_json
            ],
            attempts=1,
        )
        evidence_by_criterion, _ = await _criterion_evidence(
            request.app, candidate, document, rubric.criteria
        )
        evidence = [hit for hits in evidence_by_criterion.values() for hit in hits]
        try:
            generated = await _screening_crew(request.app).interview_questions(
                rubric, outcome, evidence
            )
            questions = generated.questions
        except Exception:
            questions = _local_interview_questions(rubric, outcome, evidence)
        questions = _complete_interview_pack(questions, rubric, outcome, evidence)
        record = InterviewQuestionRecord(
            job_id=job_id,
            candidate_id=candidate_id,
            questions_json=[item.model_dump(mode="json") for item in questions],
            created_by=user.id,
        )
        session.add(record)
        await session.commit()
        await session.refresh(record)
        return QuestionSetResponse(
            id=record.id,
            job_id=record.job_id,
            candidate_id=record.candidate_id,
            questions=questions,
        )


@router.get(
    "/jobs/{job_id}/candidates/{candidate_id}/interview-questions",
    response_model=list[QuestionSetResponse],
)
async def list_interview_questions(
    job_id: uuid.UUID,
    candidate_id: uuid.UUID,
    request: Request,
    _: CurrentUser = Depends(recruiter),
) -> list[QuestionSetResponse]:
    async with request.app.state.session_factory() as session:
        records = (
            await session.scalars(
                select(InterviewQuestionRecord).where(
                    InterviewQuestionRecord.job_id == job_id,
                    InterviewQuestionRecord.candidate_id == candidate_id,
                )
            )
        ).all()
        return [
            QuestionSetResponse(
                id=record.id,
                job_id=record.job_id,
                candidate_id=record.candidate_id,
                questions=[
                    InterviewQuestion.model_validate(item) for item in record.questions_json
                ],
            )
            for record in records
        ]


def rank_screenings(screenings: list[CandidateScreening]) -> list[CandidateScreening]:
    eligible = [
        item
        for item in screenings
        if item.total_score is not None and item.status == CandidateScreeningStatus.COMPLETED
    ]
    return sorted(
        eligible,
        key=lambda item: (-cast(Decimal, item.total_score), str(item.candidate_id)),
    )


def _quota_limited(item: CandidateScreening) -> bool:
    return item.status != CandidateScreeningStatus.COMPLETED and any(
        finding.get("code") == "provider_rate_limited"
        for finding in item.reviewer_findings_json
    )


def _ranked(
    items: list[CandidateScreening],
    limit: int = 100,
    *,
    run: ScreeningRun | None = None,
    rubric: RubricVersion | None = None,
    include_incomplete: bool = False,
    source_runs: dict[uuid.UUID, ScreeningRun] | None = None,
) -> list[RankedCandidate]:
    completed = rank_screenings(items)
    ordered = completed
    if include_incomplete:
        ordered = [
            *completed,
            *sorted(
                (
                    item for item in items
                    if item not in completed
                    and (item.total_score is not None or _quota_limited(item))
                ),
                key=lambda item: str(item.candidate_id),
            ),
        ]
    rubric_definition = (
        RubricDefinition(
            id=rubric.id,
            job_id=rubric.job_id,
            version=rubric.version,
            status=RubricStatus(rubric.status),
            criteria=[RubricCriterion.model_validate(entry) for entry in rubric.criteria_json],
        )
        if rubric
        else None
    )
    return [
        RankedCandidate(
            rank=index if item.status == CandidateScreeningStatus.COMPLETED else 0,
            candidate_id=item.candidate_id,
            total_score=None if _quota_limited(item) else item.total_score,
            status=item.status,
            criterion_scores=[] if _quota_limited(item) else item.criterion_scores_json,
            reviewer_findings=item.reviewer_findings_json,
            rubric_id=run.rubric_id if run else None,
            rubric_version=rubric.version if rubric else None,
            retrieval_mode=(
                source_runs[item.run_id].retrieval_mode
                if source_runs is not None
                else run.retrieval_mode
                if run
                else "unknown"
            ),
            evidence_coverage=(
                evidence_coverage(
                    rubric_definition,
                    [CriterionScore.model_validate(entry) for entry in item.criterion_scores_json],
                )
                if rubric_definition
                else Decimal(0)
            ),
            provisional=item.status != CandidateScreeningStatus.COMPLETED,
            required_gaps=(
                [
                    str(criterion["name"])
                    for criterion in rubric.criteria_json
                    if criterion.get("required")
                    and any(
                        str(score.get("criterion_id")) == str(criterion.get("id"))
                        and score.get("missing_evidence")
                        for score in item.criterion_scores_json
                    )
                ]
                if rubric
                else []
            ),
        )
        for index, item in enumerate(ordered[:limit], start=1)
        if item.total_score is not None or (include_incomplete and _quota_limited(item))
    ]


@router.get("/screening-runs/{run_id}/results", response_model=list[ShortlistCandidate])
async def results(
    run_id: uuid.UUID, request: Request, _: CurrentUser = Depends(recruiter)
) -> list[ShortlistCandidate]:
    async with request.app.state.session_factory() as session:
        run = await session.get(ScreeningRun, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Screening run not found")
        rubric = await session.get(RubricVersion, run.rubric_id)
        items = list(
            (
                await session.scalars(
                    select(CandidateScreening).where(CandidateScreening.run_id == run_id)
                )
            ).all()
        )
        dispositions = await session.execute(
            select(CandidateDisposition.candidate_id, CandidateDisposition.decision).where(
                CandidateDisposition.job_id == run.job_id
            )
        )
        decisions = {candidate_id: decision for candidate_id, decision in dispositions}
    return [
        ShortlistCandidate(**row.model_dump(), decision=decisions.get(row.candidate_id))
        for row in _ranked(items, run=run, rubric=rubric, include_incomplete=True)
    ]


_FINISHED_RANKABLE = (ScreeningRunStatus.COMPLETED, ScreeningRunStatus.PARTIAL)


async def _verified_for_latest_rubric(
    session: AsyncSession, job_id: uuid.UUID, candidate_ids: list[uuid.UUID] | None = None
) -> tuple[
    ScreeningRun | None,
    list[CandidateScreening],
    dict[uuid.UUID, ScreeningRun],
]:
    ordering = (ScreeningRun.created_at.desc(), ScreeningRun.id.desc())
    latest_run = await session.scalar(
        select(ScreeningRun)
        .where(ScreeningRun.job_id == job_id, ScreeningRun.status.in_(_FINISHED_RANKABLE))
        .order_by(*ordering)
        .limit(1)
    )
    if latest_run is None:
        return None, [], {}
    query = (
        select(
            CandidateScreening.id.label("score_id"),
            func.row_number()
            .over(partition_by=CandidateScreening.candidate_id, order_by=ordering)
            .label("latest_verified"),
        )
        .join(ScreeningRun, ScreeningRun.id == CandidateScreening.run_id)
        .where(
            ScreeningRun.job_id == job_id,
            ScreeningRun.rubric_id == latest_run.rubric_id,
            ScreeningRun.status.in_(_FINISHED_RANKABLE),
            CandidateScreening.status == CandidateScreeningStatus.COMPLETED,
            CandidateScreening.total_score.is_not(None),
        )
    )
    if candidate_ids is not None:
        query = query.where(CandidateScreening.candidate_id.in_(candidate_ids))
    latest = query.subquery()
    rows = await session.execute(
        select(CandidateScreening, ScreeningRun)
        .join(ScreeningRun, ScreeningRun.id == CandidateScreening.run_id)
        .join(latest, latest.c.score_id == CandidateScreening.id)
        .where(latest.c.latest_verified == 1)
    )
    scores: list[CandidateScreening] = []
    runs: dict[uuid.UUID, ScreeningRun] = {}
    for score, source in rows.all():
        scores.append(score)
        runs[source.id] = source
    return latest_run, scores, runs


@router.get("/jobs/{job_id}/shortlist-roster", response_model=list[ShortlistRosterRow])
async def shortlist_roster(
    job_id: uuid.UUID, request: Request, _: CurrentUser = Depends(recruiter)
) -> list[ShortlistRosterRow]:
    async with request.app.state.session_factory() as session:
        run, scores, _ = await _verified_for_latest_rubric(session, job_id)
        rubric = await session.get(RubricVersion, run.rubric_id) if run else None
        roster = (
            await session.execute(
                select(Candidate.id, Candidate.profile_json, CandidateDisposition.decision)
                .join(ResumeDocument, ResumeDocument.id == Candidate.document_id)
                .join(UploadBatch, UploadBatch.id == ResumeDocument.batch_id)
                .outerjoin(
                    CandidateDisposition,
                    and_(
                        CandidateDisposition.candidate_id == Candidate.id,
                        CandidateDisposition.job_id == job_id,
                    ),
                )
                .where(UploadBatch.job_id == job_id)
            )
        ).all()
        latest = (
            select(
                CandidateScreening.candidate_id,
                CandidateScreening.status,
                func.row_number()
                .over(
                    partition_by=CandidateScreening.candidate_id,
                    order_by=(ScreeningRun.created_at.desc(), ScreeningRun.id.desc()),
                )
                .label("most_recent"),
            )
            .join(ScreeningRun, ScreeningRun.id == CandidateScreening.run_id)
            .where(ScreeningRun.job_id == job_id)
            .subquery()
        )
        progress = dict(
            (
                await session.execute(
                    select(latest.c.candidate_id, latest.c.status).where(latest.c.most_recent == 1)
                )
            ).all()
        )
    verified = {score.candidate_id: score for score in scores}
    criteria = {str(item["id"]): item for item in rubric.criteria_json} if rubric else {}
    results = []
    for candidate_id, profile, decision in roster:
        score = verified.get(candidate_id)
        gaps = []
        if score is not None:
            for item in score.criterion_scores_json:
                criterion = criteria.get(str(item.get("criterion_id")))
                if criterion is None:
                    continue
                missing = bool(item.get("missing_evidence"))
                if missing or Decimal(str(item["score"])) < 40:
                    gaps.append(
                        ShortlistGap(
                            name=str(criterion["name"]),
                            required=bool(criterion.get("required")),
                            reason="missing" if missing else "limited",
                        )
                    )
        status = (
            CandidateScreeningStatus.COMPLETED if score is not None else progress.get(candidate_id)
        )
        if score is None and status == CandidateScreeningStatus.COMPLETED:
            # An older, incompatible rubric is not a verified result for this list.
            status = CandidateScreeningStatus.NEEDS_HUMAN_REVIEW
        results.append(
            ShortlistRosterRow(
                candidate_id=candidate_id,
                name=str(profile.get("name") or "Unnamed candidate").replace("_", " "),
                status=status,
                recommended=score is not None
                and score.total_score >= 75
                and not any(gap.required for gap in gaps),
                gaps=gaps,
                decision=decision,
            )
        )
    return sorted(
        results, key=lambda row: (not row.recommended, row.name.casefold(), str(row.candidate_id))
    )


@router.get("/jobs/{job_id}/shortlist", response_model=list[ShortlistCandidate])
# Screening scores determine rank. Saved recruiter decisions are read separately.
async def shortlist(
    job_id: uuid.UUID,
    request: Request,
    limit: int = 20,
    _: CurrentUser = Depends(recruiter),
) -> list[ShortlistCandidate]:
    async with request.app.state.session_factory() as session:
        run, items, sources = await _verified_for_latest_rubric(session, job_id)
        rubric = await session.get(RubricVersion, run.rubric_id) if run else None
        dispositions = await session.execute(
            select(CandidateDisposition.candidate_id, CandidateDisposition.decision).where(
                CandidateDisposition.job_id == job_id
            )
        )
        decisions = {candidate_id: decision for candidate_id, decision in dispositions}
    ranked = _ranked(items, max(1, min(limit, 100)), run=run, rubric=rubric, source_runs=sources)
    return [
        ShortlistCandidate(**item.model_dump(), decision=decisions.get(item.candidate_id))
        for item in ranked
    ]


@router.get("/jobs/{job_id}/shortlisted-comparison", response_model=list[RankedCandidate])
async def shortlisted_comparison(
    job_id: uuid.UUID,
    request: Request,
    limit: int = 3,
    _: CurrentUser = Depends(recruiter),
) -> list[RankedCandidate]:
    async with request.app.state.session_factory() as session:
        shortlisted_ids = list(
            (
                await session.scalars(
                    select(CandidateDisposition.candidate_id).where(
                        CandidateDisposition.job_id == job_id,
                        CandidateDisposition.decision == HiringDecision.SHORTLISTED,
                    )
                )
            ).all()
        )
        if not shortlisted_ids:
            return []
        run, items, sources = await _verified_for_latest_rubric(session, job_id, shortlisted_ids)
        rubric = await session.get(RubricVersion, run.rubric_id) if run else None
    return _ranked(items, max(1, min(limit, 100)), run=run, rubric=rubric, source_runs=sources)


@router.post("/jobs/{job_id}/auto-shortlist", response_model=AutoShortlistResponse)
async def auto_shortlist(
    job_id: uuid.UUID,
    payload: AutoShortlistInput,
    request: Request,
    user: CurrentUser = Depends(recruiter),
) -> AutoShortlistResponse:
    if not payload.is_valid_percentage:
        raise HTTPException(status_code=422, detail="Percentage must be between 1 and 100")
    async with request.app.state.session_factory() as session:
        _, items, _ = await _verified_for_latest_rubric(session, job_id)
        ranked = rank_screenings(items)
        if not ranked:
            raise HTTPException(status_code=409, detail="No scored candidates are available")
        requested = (
            math.ceil(len(ranked) * payload.value / 100)
            if payload.mode == "percentage"
            else payload.value
        )
        selected_ids = [item.candidate_id for item in ranked[: min(requested, len(ranked))]]
        existing = {
            record.candidate_id: record
            for record in (
                await session.scalars(
                    select(CandidateDisposition).where(
                        CandidateDisposition.job_id == job_id,
                        CandidateDisposition.candidate_id.in_(selected_ids),
                    )
                )
            ).all()
        }
        for candidate_id in selected_ids:
            record = existing.get(candidate_id)
            if record is None:
                session.add(
                    CandidateDisposition(
                        job_id=job_id,
                        candidate_id=candidate_id,
                        decided_by=user.id,
                        decision=HiringDecision.SHORTLISTED,
                        note="Automatically shortlisted by screening rank",
                    )
                )
            else:
                record.decision = HiringDecision.SHORTLISTED
                record.decided_by = user.id
                record.note = "Automatically shortlisted by screening rank"
        await session.commit()
    return AutoShortlistResponse(
        selected_candidate_ids=selected_ids,
        selected_count=len(selected_ids),
    )


@router.put("/jobs/{job_id}/candidates/{candidate_id}/disposition")
async def set_disposition(
    job_id: uuid.UUID,
    candidate_id: uuid.UUID,
    payload: DispositionInput,
    request: Request,
    user: CurrentUser = Depends(recruiter),
) -> dict[str, str | None]:
    async with request.app.state.session_factory() as session:
        belongs_to_job = await session.scalar(
            select(Candidate.id)
            .join(ResumeDocument, Candidate.document_id == ResumeDocument.id)
            .join(UploadBatch, ResumeDocument.batch_id == UploadBatch.id)
            .where(Candidate.id == candidate_id, UploadBatch.job_id == job_id)
        )
        if belongs_to_job is None:
            raise HTTPException(status_code=404, detail="Candidate not found")
        record = await session.scalar(
            select(CandidateDisposition).where(
                CandidateDisposition.job_id == job_id,
                CandidateDisposition.candidate_id == candidate_id,
            )
        )
        if record is None:
            record = CandidateDisposition(
                job_id=job_id,
                candidate_id=candidate_id,
                decided_by=user.id,
                decision=payload.decision,
                note=payload.note,
            )
            session.add(record)
        else:
            record.decision, record.decided_by = payload.decision, user.id
            if "note" in payload.model_fields_set:
                record.note = payload.note
        await session.commit()
        return {"decision": record.decision.value, "note": record.note}


@router.post("/jobs/{job_id}/candidates/{candidate_id}/score-override", status_code=201)
async def record_score_override(
    job_id: uuid.UUID,
    candidate_id: uuid.UUID,
    payload: ScoreOverrideInput,
    request: Request,
    user: CurrentUser = Depends(recruiter),
) -> dict[str, object]:
    """Audit a recruiter override without rewriting the immutable model evaluation."""
    async with request.app.state.session_factory() as session:
        row = (
            await session.execute(
                select(CandidateScreening, ScreeningRun)
                .join(ScreeningRun, ScreeningRun.id == CandidateScreening.run_id)
                .where(
                    ScreeningRun.job_id == job_id,
                    CandidateScreening.candidate_id == candidate_id,
                    CandidateScreening.total_score.is_not(None),
                )
                .order_by(ScreeningRun.created_at.desc(), ScreeningRun.id.desc())
                .limit(1)
            )
        ).one_or_none()
        if row is None:
            raise HTTPException(status_code=404, detail="Candidate evaluation not found")
        screening, run = row
        detail: dict[str, object] = {
            "candidate_id": str(candidate_id),
            "job_id": str(job_id),
            "run_id": str(run.id),
            "rubric_id": str(run.rubric_id),
            "original_score": str(screening.total_score),
            "override_score": str(payload.score),
            "reason": payload.reason,
        }
        session.add(
            AuditEvent(
                actor_id=user.id,
                action="candidate_score_override_recorded",
                resource_type="candidate_screening",
                resource_id=str(screening.id),
                request_id=request.headers.get("X-Request-ID", str(uuid.uuid4()))[:64],
                detail_json=json.dumps(detail),
            )
        )
        await session.commit()
        return detail
