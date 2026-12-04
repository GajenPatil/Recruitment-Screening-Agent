import uuid
from decimal import Decimal
from typing import Any

import pytest
from pydantic import BaseModel
from recruitment_agent.agents.crewai_adapter import build_crewai_agents
from recruitment_agent.agents.workflow import ScreeningCrew, _compact_scoring_context
from recruitment_agent.providers.structured import ProviderError
from recruitment_agent.rag.types import EvidenceChunk, RetrievalHit
from recruitment_agent.scoring.schemas import (
    CriterionScore,
    EvidenceCitation,
    GeneratedRubric,
    InterviewQuestion,
    InterviewQuestionSet,
    MatcherOutput,
    RecruitmentEmailDraft,
    ReviewerOutput,
    RubricCriterion,
    RubricDefinition,
    RubricStatus,
)


class FakeLLM:
    def __init__(self, outputs: list[BaseModel | Exception]) -> None:
        self.outputs = outputs
        self.calls = 0

    async def complete(self, **_: Any) -> Any:
        output = self.outputs[self.calls]
        self.calls += 1
        if isinstance(output, Exception):
            raise output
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


async def test_wrong_page_citation_is_rejected() -> None:
    rubric, chunk, hits = evidence()
    invalid = MatcherOutput(
        scores=[
            CriterionScore(
                criterion_id=rubric.criteria[0].id,
                score=Decimal(85),
                rationale="Direct production experience",
                evidence=[
                    EvidenceCitation(
                        chunk_id=chunk.id, page_number=1, quote="Python FastAPI services"
                    )
                ],
            )
        ]
    )
    fake = FakeLLM([invalid] * 4)
    outcome = await ScreeningCrew(fake, max_retries=10).score(rubric, hits)
    assert outcome.status == "incomplete"
    assert outcome.attempts == 4
    assert fake.calls == 4
    assert outcome.scores[0].evidence_status == "unsupported_claim"


async def test_last_automatic_attempt_can_complete_verification() -> None:
    rubric, chunk, hits = evidence()
    claim = score(rubric.criteria[0].id, chunk.id, "Python FastAPI services")
    bad_claim = score(rubric.criteria[0].id, chunk.id, "unsupported experience")
    fake = FakeLLM([bad_claim] * 3 + [claim, ReviewerOutput(approved=True)])
    outcome = await ScreeningCrew(fake).score(rubric, hits)
    assert outcome.status == "completed"
    assert outcome.attempts == 4
    assert fake.calls == 5
    assert outcome.scores[0].evidence_status == "verified"


async def test_verified_first_pass_stops_immediately() -> None:
    rubric, chunk, hits = evidence()
    claim = score(rubric.criteria[0].id, chunk.id, "Python FastAPI services")
    fake = FakeLLM([claim, ReviewerOutput(approved=True)])
    outcome = await ScreeningCrew(fake).score(rubric, hits)
    assert outcome.attempts == 1
    assert outcome.status == "completed"
    assert fake.calls == 2


@pytest.mark.parametrize("category", ["rate_limited", "authentication", "request_rejected"])
async def test_provider_error_that_needs_intervention_does_not_restart(category: str) -> None:
    rubric, _, hits = evidence()
    fake = FakeLLM([ProviderError(category, retryable=(category == "rate_limited"))])
    with pytest.raises(ProviderError) as caught:
        await ScreeningCrew(fake).score(rubric, hits)
    assert caught.value.category == category
    assert fake.calls == 1


async def test_temporary_provider_failure_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    rubric, chunk, hits = evidence()
    claim = score(rubric.criteria[0].id, chunk.id, "Python FastAPI services")
    delays = []

    async def record_delay(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr("recruitment_agent.agents.workflow.asyncio.sleep", record_delay)
    fake = FakeLLM(
        [
            ProviderError("unavailable", retryable=True),
            ProviderError("invalid_output", retryable=False),
            claim,
            ReviewerOutput(approved=True),
        ]
    )
    outcome = await ScreeningCrew(fake).score(rubric, hits)
    assert outcome.status == "completed"
    assert outcome.attempts == 3
    assert delays == [1, 2]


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


async def test_rubric_and_email_generation_are_structured() -> None:
    generated = GeneratedRubric(
        criteria=[
            RubricCriterion(name="Skills", description="Required skills", weight=Decimal(50)),
            RubricCriterion(name="Experience", description="Relevant work", weight=Decimal(30)),
            RubricCriterion(name="Impact", description="Delivered outcomes", weight=Decimal(20)),
        ]
    )
    email = RecruitmentEmailDraft(subject="Application update", body="Hello, thank you.")
    crew = ScreeningCrew(FakeLLM([generated, email]))

    rubric = await crew.generate_rubric(job_title="Engineer", job_description="Build APIs")
    draft = await crew.draft_email(
        candidate_name="Alex", job_title="Engineer", draft_type="acknowledgment"
    )

    assert len(rubric.criteria) == 3
    assert draft.subject == "Application update"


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


def test_compact_scoring_context_preserves_criteria_and_deduplicates_passages() -> None:
    base, chunk, _ = evidence()
    first = base.criteria[0].model_copy(update={"weight": Decimal(50)})
    second = RubricCriterion(name="Delivery", description="Builds services", weight=Decimal(50))
    rubric = RubricDefinition(
        job_id=base.job_id, version=1, status=RubricStatus.APPROVED, criteria=[first, second]
    )
    hit = RetrievalHit(chunk=chunk, retrieval_score=0.9)
    context = _compact_scoring_context(rubric, {first.id: [hit], second.id: [hit]})
    assert context["passages"] == {str(chunk.id): {"page": 2, "text": chunk.text}}
    assert context["evidence_by_criterion"] == {
        str(item.id): [str(chunk.id)] for item in rubric.criteria
    }
    assert context["rubric"] == {
        "criteria": [
            {
                "id": str(item.id),
                "name": item.name,
                "description": item.description,
                "weight": "50",
                "required": False,
                "anchor_set": 0,
            }
            for item in rubric.criteria
        ],
        "anchor_sets": [first.model_dump(mode="json")["anchors"]],
    }
