import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError
from recruitment_agent.scoring.schemas import (
    CriterionScore,
    EvidenceCitation,
    RubricCriterion,
    RubricDefinition,
    RubricStatus,
    calculate_total,
)


def rubric() -> RubricDefinition:
    return RubricDefinition(
        job_id=uuid.uuid4(),
        version=1,
        status=RubricStatus.APPROVED,
        criteria=[
            RubricCriterion(name="Python", description="Python delivery", weight=Decimal(60)),
            RubricCriterion(name="APIs", description="API design", weight=Decimal(40)),
        ],
    )


def test_rubric_weights_must_total_one_hundred() -> None:
    with pytest.raises(ValidationError, match="exactly 100"):
        RubricDefinition(
            job_id=uuid.uuid4(),
            version=1,
            criteria=[RubricCriterion(name="Python", description="Skill", weight=Decimal(90))],
        )


def test_positive_score_requires_evidence() -> None:
    with pytest.raises(ValidationError, match="requires evidence"):
        CriterionScore(criterion_id=uuid.uuid4(), score=Decimal(80), rationale="Experienced")


def test_weighted_total_is_deterministic() -> None:
    value = rubric()
    scores = [
        CriterionScore(
            criterion_id=value.criteria[0].id,
            score=Decimal(80),
            rationale="Evidence",
            evidence=[EvidenceCitation(chunk_id=uuid.uuid4(), quote="Python")],
        ),
        CriterionScore(
            criterion_id=value.criteria[1].id,
            score=Decimal(50),
            rationale="Evidence",
            evidence=[EvidenceCitation(chunk_id=uuid.uuid4(), quote="API")],
        ),
    ]
    assert calculate_total(value, scores) == Decimal("68.00")


def test_total_rejects_missing_criterion() -> None:
    with pytest.raises(ValueError, match="exactly once"):
        calculate_total(rubric(), [])


def test_score_anchors_must_cover_full_range_without_gaps() -> None:
    with pytest.raises(ValidationError, match="cover 0 through 100"):
        RubricCriterion(
            name="Python",
            description="Python delivery",
            weight=Decimal(100),
            anchors=[
                {
                    "label": "Partial",
                    "min_score": 20,
                    "max_score": 60,
                    "description": "Some evidence",
                },
                {
                    "label": "Full",
                    "min_score": 61,
                    "max_score": 100,
                    "description": "Strong evidence",
                },
            ],
        )
