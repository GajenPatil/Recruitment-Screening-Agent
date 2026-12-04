import uuid
from decimal import Decimal
from typing import Any

from fastapi import FastAPI
from httpx import AsyncClient
from recruitment_agent.api.screening import (
    _lexical_evidence,
    _local_interview_questions,
    _local_screening_outcome,
)
from recruitment_agent.models import (
    Candidate,
    CandidateScreening,
    Job,
    ResumeDocument,
    ResumeDocumentStatus,
    RubricVersion,
    ScreeningRun,
    ScreeningRunStatus,
    UploadBatch,
    UploadBatchStatus,
    User,
    UserRole,
)
from recruitment_agent.rag.types import EvidenceChunk, RetrievalHit
from recruitment_agent.scoring.job_rubric import baseline_criteria
from recruitment_agent.scoring.schemas import (
    CriterionScore,
    EvidenceCitation,
    InterviewQuestion,
    InterviewQuestionSet,
    RecruitmentEmailDraft,
    RubricCriterion,
    RubricDefinition,
    RubricStatus,
    ScreeningOutcome,
)
from recruitment_agent.security import TokenType, create_token
from sqlalchemy import select


class FakeScreeningCrew:
    async def score(
        self, rubric: Any, evidence: Any, *, job_description: str = ""
    ) -> ScreeningOutcome:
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

    async def draft_email(self, **_: Any) -> RecruitmentEmailDraft:
        return RecruitmentEmailDraft(
            subject="Interview invitation",
            body="Hello Alex,\n\nWe would like to invite you to interview.",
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

    assert outcome.status == "incomplete"
    assert outcome.scores[0].evidence_status == "processing_failure"
    assert outcome.total_score == Decimal("84.28")
    assert outcome.scores[0].evidence[0].quote == chunk.text
    assert outcome.reviewer_findings[0].code == "deterministic_scoring"

    questions = _local_interview_questions(
        rubric, outcome, [RetrievalHit(chunk=chunk, retrieval_score=0.75)]
    )
    assert len([item for item in questions if item.category == "behavioral"]) == 5
    assert len([item for item in questions if item.category == "technical"]) == 5
    assert questions[5].evidence_chunk_ids == [chunk.id]


def test_local_scoring_combines_matches_across_resume_sections() -> None:
    candidate = Candidate(id=uuid.uuid4(), profile_json={"name": "Test Candidate"})
    document = ResumeDocument(
        id=uuid.uuid4(),
        extraction_json={
            "blocks": [
                {"text": "Built Python services", "block_index": 0},
                {"text": "Wrote SQL queries", "block_index": 1},
            ]
        },
    )
    criterion = RubricCriterion(name="Job requirements", description="Short draft", weight=100)
    result = _lexical_evidence(
        candidate,
        document,
        [criterion],
        job_description=(
            "About the role\nRequired technical skills\nPython, SQL\nPreferred skills\nJava"
        ),
    )[criterion.id]
    assert len(result) == 2
    assert result[0].retrieval_score == 1.0


def test_new_job_baseline_uses_requirements_not_preferences() -> None:
    rubric = baseline_criteria(
        "Platform Engineer",
        """Platform Engineer
## Responsibilities
- Operate production Kubernetes clusters.
**Minimum Qualifications:**
- Build CI pipelines with GitHub Actions.
- Maintain Terraform modules.
Preferred skills: Java
Benefits:
- Paid leave
""",
    )
    assert sum(item.weight for item in rubric) == 100
    assert [item.weight for item in rubric] == [38, 37, 25]
    assert [item.required for item in rubric] == [True, True, False]
    assert [item.description for item in rubric] == [
        "Build CI pipelines with GitHub Actions.",
        "Maintain Terraform modules.",
        "Operate production Kubernetes clusters.",
    ]
    informal = baseline_criteria(
        "Data analyst", "Analyze sales data with SQL.\nNice-to-have: Tableau"
    )
    assert informal[0].description == "Analyze sales data with SQL."
    full_stack = baseline_criteria(
        "Full Stack Engineer",
        "## Required qualifications and responsibilities\n"
        "- Ship React features.\n- Build Python APIs.\n"
        "## Preferred experience\n- Deploy Docker images.",
    )
    assert [item.description for item in full_stack] == [
        "Ship React features.", "Build Python APIs."
    ]


def test_resume_context_supplies_evidence_without_lexical_points() -> None:
    candidate = Candidate(id=uuid.uuid4(), profile_json={})
    document = ResumeDocument(
        id=uuid.uuid4(),
        extraction_json={
            "blocks": [
                {"text": "Authors dashboards in Power BI", "block_index": 0, "page_number": 1}
            ],
        },
    )
    criterion = RubricCriterion(name="Visualization", description="Visual reporting", weight=100)
    assert _lexical_evidence(candidate, document, [criterion])[criterion.id] == []
    (hit,) = _lexical_evidence(
        candidate, document, [criterion], include_resume_context=True
    )[criterion.id]
    assert hit.chunk.text == "Authors dashboards in Power BI"
    assert hit.chunk.candidate_id == candidate.id
    assert hit.retrieval_score == 0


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
        session.add(
            UploadBatch(
                id=batch_id,
                job_id=job_id,
                created_by=user_id,
                name="Candidates",
                status=UploadBatchStatus.COMPLETED,
            )
        )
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
    document_matches = await client.get(
        "/api/v1/candidates", params={"document_id": str(document_id)}, headers=headers
    )
    assert [row["id"] for row in document_matches.json()] == [str(candidate_id)]
    search = await client.get(
        "/api/v1/candidates/evidence-search",
        params={"q": "Python services", "job_id": str(job_id)},
        headers=headers,
    )
    assert search.status_code == 200
    assert search.json() == {
        "mode": "keyword",
        "hits": [
            {
                "candidate_id": str(candidate_id),
                "page_number": 1,
                "quote": "Built Python services",
            }
        ],
    }
    automatic_run = await client.post(f"/api/v1/jobs/{job_id}/screen-unscored", headers=headers)
    assert automatic_run.status_code == 202
    assert automatic_run.json()["candidate_count"] == 1
    repeated = await client.post(f"/api/v1/jobs/{job_id}/screen-unscored", headers=headers)
    assert repeated.status_code == 202
    assert repeated.json() is None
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
    manual_run = next(run for run in runs.json() if run["id"] == run_id)
    assert manual_run["processed_count"] == 1
    assert manual_run["status"] == "completed"
    assert manual_run["retrieval_mode"] == "vector_reranked"
    results = await client.get(f"/api/v1/screening-runs/{run_id}/results", headers=headers)
    assert results.json()[0]["total_score"] == "88.00"
    assert results.json()[0]["criterion_scores"][0]["evidence"][0]["quote"] == "Python services"
    blocked_questions = await client.post(
        f"/api/v1/jobs/{job_id}/candidates/{candidate_id}/interview-questions",
        headers=headers,
    )
    assert blocked_questions.status_code == 409
    draft = await client.post(
        f"/api/v1/candidates/{candidate_id}/email-draft",
        headers=headers,
        json={"draft_type": "interview_invite"},
    )
    assert draft.status_code == 200
    assert draft.json()["subject"] == "Interview invitation"
    assert draft.json()["requires_approval"] is True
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
    refreshed_results = await client.get(
        f"/api/v1/screening-runs/{run_id}/results", headers=headers
    )
    assert refreshed_results.status_code == 200
    assert refreshed_results.json()[0]["decision"] == "shortlisted"
    for decision in ("hold", "rejected"):
        update = await client.put(
            f"/api/v1/jobs/{job_id}/candidates/{candidate_id}/disposition",
            headers=headers,
            json={"decision": decision},
        )
        assert update.status_code == 200
        ranked = await client.get(f"/api/v1/jobs/{job_id}/shortlist", headers=headers)
        assert ranked.json()[0]["decision"] == decision
        refreshed_results = await client.get(
            f"/api/v1/screening-runs/{run_id}/results", headers=headers
        )
        assert refreshed_results.json()[0]["decision"] == decision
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
    assert (
        len([item for item in generated.json()["questions"] if item["category"] == "technical"])
        == 5
    )
    assert (
        len([item for item in generated.json()["questions"] if item["category"] == "behavioral"])
        == 5
    )
    history = await client.get(
        f"/api/v1/jobs/{job_id}/candidates/{candidate_id}/interview-questions",
        headers=headers,
    )
    assert len(history.json()) == 1

    run_path = f"/api/v1/screening-runs/{run_id}"
    assert (await client.delete(run_path)).status_code == 401
    active_run_id = uuid.uuid4()
    async with app.state.session_factory() as session:
        session.add(
            ScreeningRun(
                id=active_run_id,
                job_id=job_id,
                rubric_id=rubric_id,
                created_by=user_id,
                status=ScreeningRunStatus.PROCESSING,
            )
        )
        await session.commit()
    conflict = await client.delete(f"/api/v1/screening-runs/{active_run_id}", headers=headers)
    assert conflict.status_code == 409

    deleted = await client.delete(run_path, headers=headers)
    assert deleted.status_code == 200
    assert deleted.json() == {"id": run_id}
    assert (await client.get(f"{run_path}/results", headers=headers)).status_code == 404
    assert (await client.delete(run_path, headers=headers)).status_code == 404
    remaining = await client.get("/api/v1/screening-runs", headers=headers)
    assert {row["id"] for row in remaining.json()} == {
        automatic_run.json()["id"],
        str(active_run_id),
    }
    async with app.state.session_factory() as session:
        assert await session.get(ResumeDocument, document_id) is not None
        assert await session.get(Candidate, candidate_id) is not None
        assert (
            await session.scalar(
                select(CandidateScreening.id).where(CandidateScreening.run_id == uuid.UUID(run_id))
            )
            is None
        )
    ranked = await client.get(f"/api/v1/jobs/{job_id}/shortlist", headers=headers)
    assert ranked.json()[0]["decision"] == "shortlisted"

    # Deleting the final supporting result clears the shortlist, not the candidate.
    before = (
        await client.get(f"/api/v1/analytics/overview?job_id={job_id}", headers=headers)
    ).json()
    assert before["completed_screenings"] == 1
    assert before["human_decisions"] == 1
    automatic_path = f"/api/v1/screening-runs/{automatic_run.json()['id']}"
    assert (await client.delete(automatic_path, headers=headers)).status_code == 200
    for suffix in ("shortlist", "shortlisted-comparison"):
        response = await client.get(f"/api/v1/jobs/{job_id}/{suffix}", headers=headers)
        assert response.status_code == 200
        assert response.json() == []
    roster = await client.get(f"/api/v1/jobs/{job_id}/shortlist-roster", headers=headers)
    assert roster.status_code == 200
    (row,) = roster.json()
    assert row["candidate_id"] == str(candidate_id)
    assert row["decision"] is None
    assert row["recommended"] is False
    after = (
        await client.get(f"/api/v1/analytics/overview?job_id={job_id}", headers=headers)
    ).json()
    assert after["completed_screenings"] == after["human_decisions"] == 0
    assert after["candidates"] == after["documents"] == 1
