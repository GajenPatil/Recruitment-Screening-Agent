import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import func, select

from recruitment_agent.auth import CurrentUser, require_roles
from recruitment_agent.models import (
    Candidate,
    CandidateDisposition,
    CandidateScreening,
    CandidateScreeningStatus,
    HiringDecision,
    Job,
    ResumeDocument,
    ScreeningRun,
    ScreeningRunStatus,
    UploadBatch,
    UserRole,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])
viewer = require_roles(UserRole.RECRUITER, UserRole.ADMIN)


class NamedCount(BaseModel):
    name: str
    value: int


class AnalyticsOverview(BaseModel):
    jobs: int
    upload_batches: int
    documents: int
    candidates: int
    candidates_needing_review: int
    completed_screenings: int
    verified_screenings: int
    screenings_needing_review: int
    average_score: Decimal | None
    human_decisions: int
    pipeline: list[NamedCount]
    run_statuses: list[NamedCount]
    decisions: list[NamedCount]
    retrieval_modes: list[NamedCount]


async def _count(session, model, *conditions) -> int:  # type: ignore[no-untyped-def]
    value = await session.scalar(select(func.count()).select_from(model).where(*conditions))
    return int(value or 0)


@router.get("/overview", response_model=AnalyticsOverview)
async def overview(
    request: Request, job_id: uuid.UUID | None = None, _: CurrentUser = Depends(viewer)
) -> AnalyticsOverview:
    async with request.app.state.session_factory() as session:
        job_filter = (Job.id == job_id,) if job_id else ()
        batch_filter = (UploadBatch.job_id == job_id,) if job_id else ()
        document_ids = select(ResumeDocument.id).join(UploadBatch).where(*batch_filter)
        document_filter = (ResumeDocument.id.in_(document_ids),) if job_id else ()
        candidate_filter = (Candidate.document_id.in_(document_ids),) if job_id else ()
        run_filter = (ScreeningRun.job_id == job_id,) if job_id else ()
        screening_filter = (
            (CandidateScreening.run_id.in_(select(ScreeningRun.id).where(*run_filter)),)
            if job_id
            else ()
        )
        decision_filter = (CandidateDisposition.job_id == job_id,) if job_id else ()
        jobs = await _count(session, Job, *job_filter)
        batches = await _count(session, UploadBatch, *batch_filter)
        documents = await _count(session, ResumeDocument, *document_filter)
        candidates = await _count(session, Candidate, *candidate_filter)
        needs_review = await _count(
            session, Candidate, *candidate_filter, Candidate.requires_human_review.is_(True)
        )
        result_counts = dict(
            (
                await session.execute(
                    select(CandidateScreening.status, func.count())
                    .where(
                        *screening_filter,
                        CandidateScreening.status.in_(
                            (
                                CandidateScreeningStatus.COMPLETED,
                                CandidateScreeningStatus.NEEDS_HUMAN_REVIEW,
                            )
                        ),
                    )
                    .group_by(CandidateScreening.status)
                )
            ).all()
        )
        verified = int(result_counts.get(CandidateScreeningStatus.COMPLETED, 0))
        screening_review = int(result_counts.get(CandidateScreeningStatus.NEEDS_HUMAN_REVIEW, 0))
        completed = verified + screening_review
        decisions_total = await _count(session, CandidateDisposition, *decision_filter)
        average = await session.scalar(
            select(func.avg(CandidateScreening.total_score)).where(
                *screening_filter, CandidateScreening.total_score.is_not(None)
            )
        )
        run_counts = dict(
            (
                await session.execute(
                    select(ScreeningRun.status, func.count())
                    .where(*run_filter)
                    .group_by(ScreeningRun.status)
                )
            ).all()
        )
        decision_counts = dict(
            (
                await session.execute(
                    select(CandidateDisposition.decision, func.count())
                    .where(*decision_filter)
                    .group_by(CandidateDisposition.decision)
                )
            ).all()
        )
        retrieval_counts = dict(
            (
                await session.execute(
                    select(ScreeningRun.retrieval_mode, func.count())
                    .where(*run_filter)
                    .group_by(ScreeningRun.retrieval_mode)
                )
            ).all()
        )
        shortlisted = int(decision_counts.get(HiringDecision.SHORTLISTED, 0))
        return AnalyticsOverview(
            jobs=jobs,
            upload_batches=batches,
            documents=documents,
            candidates=candidates,
            candidates_needing_review=needs_review,
            completed_screenings=completed,
            verified_screenings=verified,
            screenings_needing_review=screening_review,
            average_score=(
                Decimal(str(average)).quantize(Decimal("0.01")) if average is not None else None
            ),
            human_decisions=decisions_total,
            pipeline=[
                NamedCount(name="Documents", value=documents),
                NamedCount(name="Candidates", value=candidates),
                NamedCount(name="Scored", value=completed),
                NamedCount(name="Shortlisted", value=shortlisted),
            ],
            run_statuses=[
                NamedCount(name=status.value, value=int(run_counts.get(status, 0)))
                for status in ScreeningRunStatus
            ],
            decisions=[
                NamedCount(name=decision.value, value=int(decision_counts.get(decision, 0)))
                for decision in HiringDecision
            ],
            retrieval_modes=[
                NamedCount(name=str(mode), value=int(count))
                for mode, count in sorted(retrieval_counts.items())
            ],
        )
