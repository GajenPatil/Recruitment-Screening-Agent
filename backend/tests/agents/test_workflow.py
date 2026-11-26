import uuid
from decimal import Decimal
from typing import Any

import pytest
from pydantic import BaseModel
from recruitment_agent.agents.crewai_adapter import build_crewai_agents
from recruitment_agent.agents.workflow import ScreeningCrew
from recruitment_agent.rag.types import EvidenceChunk, RetrievalHit
from recruitment_agent.scoring.schemas import (
    CriterionScore,
    EvidenceCitation,
    InterviewQuestion,
    InterviewQuestionSet,
    MatcherOutput,
    ReviewerOutput,
    RubricCriterion,
    RubricDefinition,
    RubricStatus,
)


class FakeLLM:
    def __init__(self, outputs: list[BaseModel]) -> None:
        self.outputs = outputs
        self.calls = 0

    async def complete(self, **_: Any) -> Any:
        output = self.outputs[self.calls]
        self.calls += 1
        return output


def evidence() -> tuple[RubricDefinition, EvidenceChunk, dict[uuid.UUID, list[RetrievalHit]]]:
    criterion = RubricCriterion(
        name="Python", description="Builds Python services", weight=Decimal(100)
    )
    rubric = RubricDefinition(
        job_id=uuid.uuid4(),
        version=1,
        status=RubricStatus.APPROVED,
        criteria=[criterion],
    )
    chunk = EvidenceChunk(
        id=uuid.uuid4(),
        candidate_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        text="Built Python FastAPI services for three years",
        page_number=2,
        source_block_start=0,
        source_block_end=0,
        chunk_index=0,
    )
    return rubric, chunk, {criterion.id: [RetrievalHit(chunk=chunk, retrieval_score=0.9)]}


def score(criterion_id: uuid.UUID, chunk_id: uuid.UUID, quote: str) -> MatcherOutput:
    return MatcherOutput(
        scores=[
            CriterionScore(
                criterion_id=criterion_id,
                score=Decimal(85),
                rationale="Direct production experience",
                evidence=[EvidenceCitation(chunk_id=chunk_id, page_number=2, quote=quote)],
            )
        ]
    )


async def test_unsupported_citation_is_retried_then_approved() -> None:
    rubric, chunk, hits = evidence()
    fake = FakeLLM(
        [
            score(rubric.criteria[0].id, uuid.uuid4(), "invented evidence"),
            score(rubric.criteria[0].id, chunk.id, "Python FastAPI services"),
            ReviewerOutput(approved=True),
        ]
    )
    outcome = await ScreeningCrew(fake, max_retries=2).score(rubric, hits)
    assert outcome.status == "completed"
    assert outcome.total_score == Decimal("85.00")
    assert outcome.attempts == 2


async def test_draft_rubric_cannot_screen() -> None:
    rubric, _, hits = evidence()
    rubric.status = RubricStatus.DRAFT
    with pytest.raises(ValueError, match="approved"):
        await ScreeningCrew(FakeLLM([])).score(rubric, hits)


async def test_interview_questions_are_typed() -> None:
    rubric, chunk, hits = evidence()
    matcher = score(rubric.criteria[0].id, chunk.id, "Python FastAPI services")
    fake = FakeLLM(
        [
            matcher,
            ReviewerOutput(approved=True),
            InterviewQuestionSet(
                questions=[
                    InterviewQuestion(
                        question="Describe the FastAPI service architecture.",
                        competency="API design",
                        rationale="Resume cites FastAPI delivery",
                        evidence_chunk_ids=[chunk.id],
                        category="technical",
                    )
                ]
            ),
        ]
    )
    crew = ScreeningCrew(fake)
    outcome = await crew.score(rubric, hits)
    questions = await crew.interview_questions(rubric, outcome, hits[rubric.criteria[0].id])
    assert questions.questions[0].evidence_chunk_ids == [chunk.id]


def test_crewai_dependency_has_explicit_install_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins

    real_import = builtins.__import__

    def blocked_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "crewai":
            raise ImportError("blocked")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked_import)
    with pytest.raises(RuntimeError, match="agents extra"):
        build_crewai_agents(object())
