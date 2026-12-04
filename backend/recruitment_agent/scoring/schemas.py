import uuid
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class RubricStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"


class ScoreAnchor(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    min_score: Decimal = Field(ge=0, le=100)
    max_score: Decimal = Field(ge=0, le=100)
    description: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def valid_range(self) -> "ScoreAnchor":
        if self.min_score > self.max_score:
            raise ValueError("Score anchor minimum cannot exceed its maximum")
        return self


def default_score_anchors() -> list[ScoreAnchor]:
    return [
        ScoreAnchor(
            label="No evidence",
            min_score=Decimal(0),
            max_score=Decimal(0),
            description="The resume does not establish the criterion.",
        ),
        ScoreAnchor(
            label="Limited",
            min_score=Decimal(1),
            max_score=Decimal(39),
            description="Related evidence is weak, indirect, or lacks demonstrated delivery.",
        ),
        ScoreAnchor(
            label="Partial",
            min_score=Decimal(40),
            max_score=Decimal(74),
            description=(
                "Some relevant capability is demonstrated, but breadth, depth, recency, "
                "or impact is incomplete."
            ),
        ),
        ScoreAnchor(
            label="Full",
            min_score=Decimal(75),
            max_score=Decimal(89),
            description=(
                "Direct, credible evidence demonstrates the criterion at the level required "
                "for the role."
            ),
        ),
        ScoreAnchor(
            label="Exceptional",
            min_score=Decimal(90),
            max_score=Decimal(100),
            description=(
                "Direct evidence exceeds the role requirement through depth, ownership, "
                "or measurable impact."
            ),
        ),
    ]


class RubricCriterion(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=1000)
    weight: Decimal = Field(gt=0, le=100)
    required: bool = False
    anchors: list[ScoreAnchor] = Field(default_factory=default_score_anchors, min_length=2)

    @model_validator(mode="after")
    def anchors_cover_score_range(self) -> "RubricCriterion":
        ordered = sorted(self.anchors, key=lambda item: item.min_score)
        if ordered[0].min_score != 0 or ordered[-1].max_score != 100:
            raise ValueError("Score anchors must cover 0 through 100")
        for previous, current in zip(ordered, ordered[1:], strict=False):
            if current.min_score != previous.max_score + 1:
                raise ValueError("Score anchors must be contiguous and non-overlapping")
        return self


class RubricDefinition(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    job_id: uuid.UUID
    version: int = Field(ge=1)
    status: RubricStatus = RubricStatus.DRAFT
    criteria: list[RubricCriterion] = Field(min_length=1)

    @model_validator(mode="after")
    def weights_total_one_hundred(self) -> "RubricDefinition":
        if sum((item.weight for item in self.criteria), Decimal(0)) != Decimal(100):
            raise ValueError("Rubric criterion weights must total exactly 100")
        return self


class GeneratedRubric(BaseModel):
    criteria: list[RubricCriterion] = Field(min_length=3, max_length=7)

    @model_validator(mode="after")
    def weights_total_one_hundred(self) -> "GeneratedRubric":
        if sum((item.weight for item in self.criteria), Decimal(0)) != Decimal(100):
            raise ValueError("Generated rubric weights must total exactly 100")
        return self


class RecruitmentEmailDraft(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)


class EvidenceCitation(BaseModel):
    chunk_id: uuid.UUID
    candidate_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None
    page_number: int | None = Field(default=None, ge=1)
    text_location: str | None = Field(default=None, max_length=120)
    quote: str = Field(min_length=1, max_length=1000)


class CriterionScore(BaseModel):
    criterion_id: uuid.UUID
    score: Decimal = Field(ge=0, le=100)
    rationale: str = Field(min_length=1)
    evidence: list[EvidenceCitation] = Field(default_factory=list)
    missing_evidence: bool = False
    evidence_status: Literal[
        "unverified", "verified", "insufficient_evidence", "unsupported_claim", "processing_failure"
    ] = "unverified"

    @model_validator(mode="after")
    def evidence_required_for_positive_score(self) -> "CriterionScore":
        if self.score > 0 and not self.evidence:
            raise ValueError("A positive criterion score requires evidence")
        if self.missing_evidence and self.score > 0:
            raise ValueError("Missing evidence cannot produce a positive score")
        return self


class MatcherOutput(BaseModel):
    scores: list[CriterionScore]


class ReviewFinding(BaseModel):
    code: str
    message: str
    criterion_id: uuid.UUID | None = None


class ReviewerOutput(BaseModel):
    approved: bool
    findings: list[ReviewFinding] = Field(default_factory=list)


class InterviewQuestion(BaseModel):
    question: str = Field(min_length=1)
    competency: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    evidence_chunk_ids: list[uuid.UUID] = Field(default_factory=list)
    category: str = Field(pattern="^(technical|behavioral)$")


class InterviewQuestionSet(BaseModel):
    questions: list[InterviewQuestion]


class ScreeningOutcome(BaseModel):
    status: str
    scores: list[CriterionScore]
    total_score: Decimal | None
    reviewer_findings: list[ReviewFinding] = Field(default_factory=list)
    attempts: int = Field(ge=1)


def evidence_coverage(rubric: RubricDefinition, scores: list[CriterionScore]) -> Decimal:
    by_id = {score.criterion_id: score for score in scores}
    covered = sum(
        (
            criterion.weight
            for criterion in rubric.criteria
            if by_id.get(criterion.id) and by_id[criterion.id].evidence_status == "verified"
        ),
        Decimal(0),
    )
    return covered.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate_total(rubric: RubricDefinition, scores: list[CriterionScore]) -> Decimal:
    by_id = {score.criterion_id: score for score in scores}
    expected = {criterion.id for criterion in rubric.criteria}
    if set(by_id) != expected:
        raise ValueError("Scores must contain each rubric criterion exactly once")
    total = sum(
        (by_id[item.id].score * item.weight / Decimal(100) for item in rubric.criteria),
        Decimal(0),
    )
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
