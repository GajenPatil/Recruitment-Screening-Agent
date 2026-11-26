import uuid
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


class RubricStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"


class RubricCriterion(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=1000)
    weight: Decimal = Field(gt=0, le=100)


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


class EvidenceCitation(BaseModel):
    chunk_id: uuid.UUID
    page_number: int | None = Field(default=None, ge=1)
    quote: str = Field(min_length=1, max_length=1000)


class CriterionScore(BaseModel):
    criterion_id: uuid.UUID
    score: Decimal = Field(ge=0, le=100)
    rationale: str = Field(min_length=1)
    evidence: list[EvidenceCitation] = Field(default_factory=list)
    missing_evidence: bool = False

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
    total_score: Decimal
    reviewer_findings: list[ReviewFinding] = Field(default_factory=list)
    attempts: int = Field(ge=1)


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
