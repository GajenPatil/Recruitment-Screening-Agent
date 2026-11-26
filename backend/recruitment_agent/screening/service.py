from decimal import Decimal
from typing import cast

from recruitment_agent.models import CandidateScreening


def rank_screenings(screenings: list[CandidateScreening]) -> list[CandidateScreening]:
    eligible = [item for item in screenings if item.total_score is not None]
    return sorted(
        eligible,
        key=lambda item: (-cast(Decimal, item.total_score), str(item.candidate_id)),
    )
