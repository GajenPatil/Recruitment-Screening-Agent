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
async def overview(request: Request, _: CurrentUser = Depends(viewer)) -> AnalyticsOverview:
    async with request.app.state.session_factory() as session:
        jobs = await _count(session, Job)
        batches = await _count(session, UploadBatch)
        documents = await _count(session, ResumeDocument)
        candidates = await _count(session, Candidate)
        needs_review = await _count(session, Candidate, Candidate.requires_human_review.is_(True))
        completed = await _count(
            session,
            CandidateScreening,
            CandidateScreening.status.in_(
                [
                    CandidateScreeningStatus.COMPLETED,
                    CandidateScreeningStatus.NEEDS_HUMAN_REVIEW,
                ]
            ),
        )
        decisions_total = await _count(session, CandidateDisposition)
        average = await session.scalar(
            select(func.avg(CandidateScreening.total_score)).where(
                CandidateScreening.total_score.is_not(None)
            )
        )
        run_counts = dict(
            (
                await session.execute(
                    select(ScreeningRun.status, func.count()).group_by(ScreeningRun.status)
                )
            ).all()
        )
        decision_counts = dict(
            (
                await session.execute(
                    select(CandidateDisposition.decision, func.count()).group_by(
                        CandidateDisposition.decision
                    )
                )
            ).all()
        )
        retrieval_counts = dict(
            (
                await session.execute(
                    select(ScreeningRun.retrieval_mode, func.count()).group_by(
                        ScreeningRun.retrieval_mode
                    )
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
