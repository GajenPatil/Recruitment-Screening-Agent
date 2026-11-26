import uuid
from decimal import Decimal

from recruitment_agent.models import CandidateScreening, CandidateScreeningStatus
from recruitment_agent.screening.service import rank_screenings


def result(candidate_id: uuid.UUID, score: str | None) -> CandidateScreening:
    return CandidateScreening(
        id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        candidate_id=candidate_id,
        status=CandidateScreeningStatus.COMPLETED,
        total_score=Decimal(score) if score else None,
        criterion_scores_json=[],
        reviewer_findings_json=[],
    )


def test_rankings_are_score_descending_and_exclude_unscored() -> None:
    low, high, pending = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    ranked = rank_screenings([result(low, "61.25"), result(pending, None), result(high, "88.50")])
    assert [item.candidate_id for item in ranked] == [high, low]


def test_ties_are_reproducible_by_candidate_id() -> None:
    first = uuid.UUID(int=1)
    second = uuid.UUID(int=2)
    ranked = rank_screenings([result(second, "80"), result(first, "80")])
    assert [item.candidate_id for item in ranked] == [first, second]
