import uuid
from decimal import Decimal
from typing import Any

from fastapi import FastAPI
from httpx import AsyncClient
from recruitment_agent.api.screening import _local_interview_questions, _local_screening_outcome
from recruitment_agent.models import (
    Candidate,
    Job,
    ResumeDocument,
    ResumeDocumentStatus,
    RubricVersion,
    UploadBatch,
    User,
    UserRole,
)
from recruitment_agent.rag.types import EvidenceChunk, RetrievalHit
from recruitment_agent.scoring.schemas import (
    CriterionScore,
    EvidenceCitation,
    InterviewQuestion,
    InterviewQuestionSet,
    RubricCriterion,
    RubricDefinition,
    RubricStatus,
    ScreeningOutcome,
)
from recruitment_agent.security import TokenType, create_token


class FakeScreeningCrew:
    async def score(self, rubric: Any, evidence: Any) -> ScreeningOutcome:
        criterion = rubric.criteria[0]
        hit = evidence[criterion.id][0]
        return ScreeningOutcome(
            status="completed",
            scores=[
                CriterionScore(
                    criterion_id=criterion.id,
                    score=Decimal(88),
                    rationale="Cited Python delivery",
                    evidence=[
                        EvidenceCitation(
                            chunk_id=hit.chunk.id,
                            page_number=1,
                            quote="Python services",
                        )
                    ],
                )
            ],
            total_score=Decimal("88.00"),
            attempts=1,
        )

    async def interview_questions(
        self, rubric: Any, outcome: Any, evidence: Any
    ) -> InterviewQuestionSet:
        return InterviewQuestionSet(
            questions=[
                InterviewQuestion(
                    question="How did you design the Python service?",
                    competency="Python architecture",
                    rationale="Validates the cited delivery evidence",
                    evidence_chunk_ids=[evidence[0].chunk.id],
                    category="technical",
                )
            ]
        )


class FakeRetrievalService:
    def __init__(self) -> None:
        self.chunks: list[Any] = []

    def index(self, chunks: list[Any]) -> None:
        self.chunks = chunks

    def search(self, _: str, **__: Any) -> list[RetrievalHit]:
        return [RetrievalHit(chunk=self.chunks[0], retrieval_score=0.95, rerank_score=0.99)]


def test_local_screening_fallback_is_cited_and_reviewable() -> None:
    criterion = RubricCriterion(name="Python", description="Python services", weight=Decimal(100))
    rubric = RubricDefinition(
        job_id=uuid.uuid4(), version=1, status=RubricStatus.APPROVED, criteria=[criterion]
    )
    chunk = EvidenceChunk(
        id=uuid.uuid4(),
        candidate_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        text="Built Python services for a payment platform.",
        page_number=2,
        source_block_start=0,
        source_block_end=0,
        chunk_index=0,
    )

    outcome = _local_screening_outcome(
        rubric, {criterion.id: [RetrievalHit(chunk=chunk, retrieval_score=0.75)]}
    )

    assert outcome.status == "needs_human_review"
    assert outcome.total_score == Decimal("75.00")
    assert outcome.scores[0].evidence[0].quote == chunk.text
    assert outcome.reviewer_findings[0].code == "local_scoring_fallback"

    questions = _local_interview_questions(
        rubric, outcome, [RetrievalHit(chunk=chunk, retrieval_score=0.75)]
    )
    assert len([item for item in questions if item.category == "behavioral"]) == 2
    assert len([item for item in questions if item.category == "technical"]) == 1
    assert questions[-1].evidence_chunk_ids == [chunk.id]



async def test_screening_run_executes_and_persists_results(
    client: AsyncClient, app: FastAPI
) -> None:
    user_id, job_id, batch_id, document_id, candidate_id, rubric_id = [
        uuid.uuid4() for _ in range(6)
    ]
    criterion_id = uuid.uuid4()
    async with app.state.session_factory() as session:
        session.add(
            User(
                id=user_id, email="screen@example.test", password_hash="x", role=UserRole.RECRUITER
            )
        )
        session.add(Job(id=job_id, title="Engineer", description="Python", created_by=user_id))
        session.add(UploadBatch(id=batch_id, job_id=job_id, created_by=user_id, name="Candidates"))
        session.add(
            ResumeDocument(
                id=document_id,
                batch_id=batch_id,
                original_filename="alex.pdf",
                storage_key="test/alex.pdf",
                media_type="application/pdf",
                sha256="a" * 64,
                size_bytes=100,
                status=ResumeDocumentStatus.EXTRACTED,
                extraction_json={
                    "blocks": [
                        {"text": "Built Python services", "page_number": 1, "block_index": 0}
                    ]
                },
            )
        )
        session.add(
            Candidate(id=candidate_id, document_id=document_id, profile_json={"name": "Alex"})
        )
        session.add(
            RubricVersion(
                id=rubric_id,
                job_id=job_id,
                version=1,
                status="approved",
                criteria_json=[
                    {
                        "id": str(criterion_id),
                        "name": "Python",
                        "description": "Python services",
                        "weight": "100",
                    }
                ],
                created_by=user_id,
                approved_by=user_id,
            )
        )
        await session.commit()
    app.state.screening_crew = FakeScreeningCrew()
    app.state.retrieval_service = FakeRetrievalService()
    token = create_token(
        subject=user_id,
        role=UserRole.RECRUITER.value,
        token_type=TokenType.ACCESS,
        settings=app.state.settings,
    )
    headers = {"Authorization": f"Bearer {token}"}
    response = await client.post(
        "/api/v1/screening-runs",
        headers=headers,
        json={
            "job_id": str(job_id),
            "rubric_id": str(rubric_id),
            "candidate_ids": [str(candidate_id)],
        },
    )
    assert response.status_code == 202
    run_id = response.json()["id"]
    runs = await client.get(f"/api/v1/screening-runs?job_id={job_id}", headers=headers)
    assert runs.json()[0]["status"] == "completed"
    assert runs.json()[0]["retrieval_mode"] == "vector_reranked"
    results = await client.get(f"/api/v1/screening-runs/{run_id}/results", headers=headers)
    assert results.json()[0]["total_score"] == "88.00"
    assert results.json()[0]["criterion_scores"][0]["evidence"][0]["quote"] == "Python services"
    blocked_questions = await client.post(
        f"/api/v1/jobs/{job_id}/candidates/{candidate_id}/interview-questions",
        headers=headers,
    )
    assert blocked_questions.status_code == 409
    automatic = await client.post(
        f"/api/v1/jobs/{job_id}/auto-shortlist",
        headers=headers,
        json={"mode": "percentage", "value": 20},
    )
    assert automatic.status_code == 200
    assert automatic.json()["selected_candidate_ids"] == [str(candidate_id)]
    ranked = await client.get(f"/api/v1/jobs/{job_id}/shortlist", headers=headers)
    assert ranked.status_code == 200
    assert ranked.json()[0]["decision"] == "shortlisted"
    for decision in ("hold", "rejected"):
        update = await client.put(
            f"/api/v1/jobs/{job_id}/candidates/{candidate_id}/disposition",
            headers=headers,
            json={"decision": decision},
        )
        assert update.status_code == 200
        ranked = await client.get(f"/api/v1/jobs/{job_id}/shortlist", headers=headers)
        assert ranked.json()[0]["decision"] == decision
    disposition = await client.put(
        f"/api/v1/jobs/{job_id}/candidates/{candidate_id}/disposition",
        headers=headers,
        json={"decision": "shortlisted"},
    )
    assert disposition.status_code == 200
    comparison = await client.get(f"/api/v1/jobs/{job_id}/shortlisted-comparison", headers=headers)
    assert comparison.status_code == 200
    assert comparison.json()[0]["candidate_id"] == str(candidate_id)
    generated = await client.post(
        f"/api/v1/jobs/{job_id}/candidates/{candidate_id}/interview-questions",
        headers=headers,
    )
    assert generated.status_code == 201
    assert generated.json()["questions"][0]["category"] == "technical"
    history = await client.get(
        f"/api/v1/jobs/{job_id}/candidates/{candidate_id}/interview-questions",
        headers=headers,
    )
    assert len(history.json()) == 1
