import asyncio
import math
import re
import uuid
from decimal import Decimal
from typing import Any, Literal, cast

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from recruitment_agent.agents.workflow import ScreeningCrew
from recruitment_agent.auth import CurrentUser, require_roles
from recruitment_agent.ingestion.types import ExtractedBlock
from recruitment_agent.models import (
    Candidate,
    CandidateDisposition,
    CandidateScreening,
    CandidateScreeningStatus,
    HiringDecision,
    InterviewQuestionRecord,
    Job,
    ResumeDocument,
    RubricVersion,
    ScreeningRun,
    ScreeningRunStatus,
    UploadBatch,
    UserRole,
)
from recruitment_agent.providers.structured import build_structured_llm
from recruitment_agent.rag.chunking import chunk_blocks
from recruitment_agent.rag.embedding import SentenceTransformerEmbedder
from recruitment_agent.rag.rerank import CrossEncoderReranker
from recruitment_agent.rag.service import RetrievalService
from recruitment_agent.rag.store import QdrantVectorStore
from recruitment_agent.rag.types import RetrievalHit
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
)
from recruitment_agent.screening.service import rank_screenings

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
    retrieval_mode: str


class RankedCandidate(BaseModel):
    rank: int
    candidate_id: uuid.UUID
    total_score: Decimal
    status: CandidateScreeningStatus
    criterion_scores: list[dict[str, object]]
    reviewer_findings: list[dict[str, object]]


class DispositionInput(BaseModel):
    decision: HiringDecision
    note: str | None = Field(default=None, max_length=5000)


class ShortlistCandidate(RankedCandidate):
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
    rubric = await session.scalar(
        select(RubricVersion)
        .where(RubricVersion.job_id == job.id, RubricVersion.status == "approved")
        .order_by(RubricVersion.version.desc())
        .limit(1)
    )
    if rubric is None:
        version = await session.scalar(
            select(func.max(RubricVersion.version)).where(RubricVersion.job_id == job.id)
        )
        criteria = [
            RubricCriterion(
                name="Job requirements",
                description=f"{job.title}: {job.description}"[:1000],
                weight=Decimal(100),
            ),
        ]
        # A system-created baseline is available immediately, with no human approver recorded.
        rubric = RubricVersion(
            job_id=job.id,
            version=(version or 0) + 1,
            status="approved",
            criteria_json=[criterion.model_dump(mode="json") for criterion in criteria],
            created_by=batch.created_by,
        )
        session.add(rubric)
        await session.flush()
    return (await _queue_run(session, rubric, batch.created_by, candidate_ids)).id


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
            count = len(
                (
                    await session.scalars(
                        select(CandidateScreening.id).where(CandidateScreening.run_id == run.id)
                    )
                ).all()
            )
            responses.append(
                RunResponse(
                    id=run.id,
                    job_id=run.job_id,
                    rubric_id=run.rubric_id,
                    status=run.status,
                    candidate_count=count,
                    retrieval_mode=run.retrieval_mode,
                )
            )
        return responses


def _lexical_evidence(
    candidate: Candidate,
    document: ResumeDocument,
    criteria: list[RubricCriterion],
) -> dict[uuid.UUID, list[RetrievalHit]]:
    extraction = document.extraction_json or {}
    blocks = [ExtractedBlock.model_validate(item) for item in extraction.get("blocks", [])]
    chunks = chunk_blocks(candidate_id=candidate.id, document_id=document.id, blocks=blocks)
    evidence: dict[uuid.UUID, list[RetrievalHit]] = {}
    for criterion in criteria:
        query_tokens = set(
            re.findall(r"[a-z0-9+#.]+", f"{criterion.name} {criterion.description}".lower())
        )
        ranked: list[tuple[float, Any]] = []
        for chunk in chunks:
            text_tokens = set(re.findall(r"[a-z0-9+#.]+", chunk.text.lower()))
            score = len(query_tokens & text_tokens) / max(1, len(query_tokens))
            if score > 0:
                ranked.append((score, chunk))
        ranked.sort(key=lambda item: (-item[0], item[1].chunk_index))
        evidence[criterion.id] = [
            RetrievalHit(chunk=chunk, retrieval_score=score) for score, chunk in ranked[:5]
        ]
    return evidence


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
) -> tuple[dict[uuid.UUID, list[RetrievalHit]], str]:
    extraction = document.extraction_json or {}
    blocks = [ExtractedBlock.model_validate(item) for item in extraction.get("blocks", [])]
    chunks = chunk_blocks(candidate_id=candidate.id, document_id=document.id, blocks=blocks)
    if (
        app.state.settings.app_env in {"development", "test"}
        and getattr(app.state, "retrieval_service", None) is None
    ):
        return _lexical_evidence(candidate, document, criteria), "lexical_fallback"
    try:
        service = _retrieval_service(app)
        await asyncio.to_thread(service.index, chunks)
        evidence: dict[uuid.UUID, list[RetrievalHit]] = {}
        for criterion in criteria:
            query = f"{criterion.name}: {criterion.description}"
            evidence[criterion.id] = await asyncio.to_thread(
                service.search,
                query,
                limit=5,
                retrieval_limit=20,
                candidate_ids=[str(candidate.id)],
            )
        return evidence, "vector_reranked"
    except Exception:
        return _lexical_evidence(candidate, document, criteria), "lexical_fallback"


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
                )
            )
            continue
        best = hits[0]
        score = Decimal(str(round(min(100.0, max(1.0, best.retrieval_score * 100)), 2)))
        quote = best.chunk.text.strip()[:1000]
        scores.append(
            CriterionScore(
                criterion_id=criterion.id,
                score=score,
                rationale=(
                    "Local evidence matching was used because the configured AI provider was "
                    "unavailable. This score requires human review."
                ),
                evidence=[
                    EvidenceCitation(
                        chunk_id=best.chunk.id,
                        page_number=best.chunk.page_number,
                        quote=quote,
                    )
                ],
            )
        )
    return ScreeningOutcome(
        status="needs_human_review",
        scores=scores,
        total_score=calculate_total(rubric, scores),
        reviewer_findings=[
            ReviewFinding(
                code="local_scoring_fallback",
                message=(
                    "The AI provider was unavailable; deterministic evidence matching was used. "
                    "Review scores before making a hiring decision."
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
    ]
    for criterion in rubric.criteria:
        score = score_by_criterion.get(criterion.id)
        cited_ids = [citation.chunk_id for citation in score.evidence] if score else []
        cited_hit = next((hits_by_id[item] for item in cited_ids if item in hits_by_id), None)
        if cited_hit is not None:
            prompt = (
                f"Walk me through a project where you applied {criterion.name}. "
                "What did you implement, and how did you verify that it worked?"
            )
            rationale = (
                "Validates claimed experience against the job criterion and resume evidence."
            )
            evidence_ids = [cited_hit.chunk.id]
        else:
            prompt = (
                f"How would you approach a task that requires {criterion.name}? "
                "Describe your first steps and how you would test the result."
            )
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
        for screening in screenings:
            screening.status = CandidateScreeningStatus.PROCESSING
            await session.commit()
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
                    app, candidate, document, rubric.criteria
                )
                if run.retrieval_mode == "pending":
                    run.retrieval_mode = retrieval_mode
                elif run.retrieval_mode != retrieval_mode:
                    run.retrieval_mode = "mixed_fallback"
                try:
                    if crew is None:
                        raise RuntimeError("AI provider is unavailable")
                    outcome = await crew.score(rubric, evidence)
                except Exception:
                    # Keep a reviewable result when the scoring provider is unavailable.
                    outcome = _local_screening_outcome(rubric, evidence)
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
            except Exception:
                failures += 1
                screening.status = CandidateScreeningStatus.FAILED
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


def _ranked(items: list[CandidateScreening], limit: int = 100) -> list[RankedCandidate]:
    return [
        RankedCandidate(
            rank=index,
            candidate_id=item.candidate_id,
            total_score=item.total_score,
            status=item.status,
            criterion_scores=item.criterion_scores_json,
            reviewer_findings=item.reviewer_findings_json,
        )
        for index, item in enumerate(rank_screenings(items)[:limit], start=1)
        if item.total_score is not None
    ]


@router.get("/screening-runs/{run_id}/results", response_model=list[RankedCandidate])
async def results(
    run_id: uuid.UUID, request: Request, _: CurrentUser = Depends(recruiter)
) -> list[RankedCandidate]:
    async with request.app.state.session_factory() as session:
        if await session.get(ScreeningRun, run_id) is None:
            raise HTTPException(status_code=404, detail="Screening run not found")
        items = list(
            (
                await session.scalars(
                    select(CandidateScreening).where(CandidateScreening.run_id == run_id)
                )
            ).all()
        )
    return _ranked(items)


@router.get("/jobs/{job_id}/shortlist", response_model=list[ShortlistCandidate])
# Screening scores determine rank. Saved recruiter decisions are read separately.
async def shortlist(
    job_id: uuid.UUID,
    request: Request,
    limit: int = 20,
    _: CurrentUser = Depends(recruiter),
) -> list[ShortlistCandidate]:
    async with request.app.state.session_factory() as session:
        items = list(
            (
                await session.scalars(
                    select(CandidateScreening)
                    .join(ScreeningRun, CandidateScreening.run_id == ScreeningRun.id)
                    .where(ScreeningRun.job_id == job_id)
                )
            ).all()
        )
        dispositions = await session.execute(
            select(CandidateDisposition.candidate_id, CandidateDisposition.decision).where(
                CandidateDisposition.job_id == job_id
            )
        )
        decisions = {candidate_id: decision for candidate_id, decision in dispositions}
    best_by_candidate: dict[uuid.UUID, CandidateScreening] = {}
    for item in items:
        current = best_by_candidate.get(item.candidate_id)
        if item.total_score is not None and (
            current is None or current.total_score is None or item.total_score > current.total_score
        ):
            best_by_candidate[item.candidate_id] = item
    ranked = _ranked(list(best_by_candidate.values()), max(1, min(limit, 100)))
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
        items = list(
            (
                await session.scalars(
                    select(CandidateScreening)
                    .join(ScreeningRun, CandidateScreening.run_id == ScreeningRun.id)
                    .where(
                        ScreeningRun.job_id == job_id,
                        CandidateScreening.candidate_id.in_(shortlisted_ids),
                    )
                )
            ).all()
        )
    best_by_candidate: dict[uuid.UUID, CandidateScreening] = {}
    for item in items:
        current = best_by_candidate.get(item.candidate_id)
        if item.total_score is not None and (
            current is None or current.total_score is None or item.total_score > current.total_score
        ):
            best_by_candidate[item.candidate_id] = item
    return _ranked(list(best_by_candidate.values()), max(1, min(limit, 100)))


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
        items = list(
            (
                await session.scalars(
                    select(CandidateScreening)
                    .join(ScreeningRun, CandidateScreening.run_id == ScreeningRun.id)
                    .where(ScreeningRun.job_id == job_id)
                )
            ).all()
        )
        best_by_candidate: dict[uuid.UUID, CandidateScreening] = {}
        for item in items:
            current = best_by_candidate.get(item.candidate_id)
            if item.total_score is not None and (
                current is None
                or current.total_score is None
                or item.total_score > current.total_score
            ):
                best_by_candidate[item.candidate_id] = item
        ranked = rank_screenings(list(best_by_candidate.values()))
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
            record.decision, record.note, record.decided_by = (
                payload.decision,
                payload.note,
                user.id,
            )
        await session.commit()
        return {"decision": record.decision.value, "note": record.note}
