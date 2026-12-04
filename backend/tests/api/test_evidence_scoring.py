import asyncio
import json
import uuid
from decimal import Decimal

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from recruitment_agent.agents.workflow import ScreeningCrew
from recruitment_agent.models import (
    Candidate,
    Job,
    ResumeDocument,
    ResumeDocumentStatus,
    RubricVersion,
    UploadBatch,
    UploadBatchStatus,
    User,
    UserRole,
)
from recruitment_agent.providers.structured import ProviderError
from recruitment_agent.scoring.schemas import (
    CriterionScore,
    EvidenceCitation,
    MatcherOutput,
    ReviewerOutput,
)
from recruitment_agent.security import TokenType, create_token

# Page 1 of a synthetic Full-Stack Developer resume; no contact details.
RESUME_QUOTE = (
    "Built candidate search, application status and authenticated REST endpoints "
    "for an internal prototype."
)


class CitingModel:
    """Stub only the LLM call; keep retrieval, validation and API routes real."""

    def __init__(self, scenario: str) -> None:
        self.scenario = scenario
        self.reviewer_calls = 0
        self.matcher_calls = 0
        self.in_flight = 0
        self.max_in_flight = 0
        self.parallel_matchers = asyncio.Event()

    async def complete(
        self, *, schema: type, schema_name: str, system: str, user: str
    ) -> MatcherOutput | ReviewerOutput:
        if schema_name == "reviewer_output":
            self.reviewer_calls += 1
            return ReviewerOutput(approved=True)

        assert schema_name == "matcher_output"
        self.matcher_calls += 1
        if self.scenario == "rate-limited":
            raise ProviderError("rate_limited", retryable=True)
        if self.scenario == "parallel":
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
            if self.in_flight == 2:
                self.parallel_matchers.set()
            try:
                await asyncio.wait_for(self.parallel_matchers.wait(), timeout=3)
                await asyncio.sleep(0)
            finally:
                self.in_flight -= 1
        payload = json.loads(user)
        criterion_id = payload["rubric"]["criteria"][0]["id"]
        chunk_id = payload["evidence_by_criterion"][criterion_id][0]
        chunk = payload["passages"][chunk_id]
        assert RESUME_QUOTE in chunk["text"]
        missing = self.scenario == "missing"
        quote = (
            "Built authenticated REST endpoints for an international bank."
            if self.scenario == "invented"
            or (self.scenario == "recovered" and self.matcher_calls < 4)
            else RESUME_QUOTE
        )
        return MatcherOutput(
            scores=[
                CriterionScore(
                    criterion_id=criterion_id,
                    score=Decimal(0 if missing else 85),
                    rationale="Evidence checked against the REST API criterion.",
                    missing_evidence=missing,
                    evidence=[]
                    if missing
                    else [
                        EvidenceCitation(
                            chunk_id=chunk_id,
                            page_number=2 if self.scenario == "wrong-page" else 1,
                            quote=quote,
                        )
                    ],
                )
            ]
        )


@pytest.mark.parametrize(
    "scenario",
    ["valid", "invented", "wrong-page", "missing", "recovered", "parallel", "rate-limited"],
)
async def test_screening_results_verify_resume_citations(
    app: FastAPI, client: AsyncClient, scenario: str
) -> None:
    user_id, job_id, batch_id, document_id, candidate_id, rubric_id, criterion_id = (
        uuid.uuid4() for _ in range(7)
    )
    async with app.state.session_factory() as session:
        session.add(
            User(
                id=user_id,
                email="evidence@example.test",
                password_hash="unused",
                role=UserRole.RECRUITER,
            )
        )
        session.add(
            Job(
                id=job_id, title="Full-Stack Developer", description="REST APIs", created_by=user_id
            )
        )
        session.add(
            UploadBatch(
                id=batch_id,
                job_id=job_id,
                created_by=user_id,
                name="Synthetic resumes",
                status=UploadBatchStatus.COMPLETED,
            )
        )
        session.add(
            ResumeDocument(
                id=document_id,
                batch_id=batch_id,
                original_filename="synthetic_full_stack.pdf",
                storage_key="test/synthetic_full_stack.pdf",
                media_type="application/pdf",
                sha256="e" * 64,
                size_bytes=100,
                status=ResumeDocumentStatus.EXTRACTED,
                extraction_json={
                    "blocks": [{"text": RESUME_QUOTE, "page_number": 1, "block_index": 0}]
                },
            )
        )
        session.add(Candidate(id=candidate_id, document_id=document_id, profile_json={}))
        session.add(
            RubricVersion(
                id=rubric_id,
                job_id=job_id,
                version=1,
                status="approved",
                criteria_json=[
                    {
                        "id": str(criterion_id),
                        "name": "REST API delivery",
                        "description": "Built authenticated REST endpoints",
                        "weight": "100",
                    }
                ],
                created_by=user_id,
                approved_by=user_id,
            )
        )
        candidate_ids = [candidate_id]
        if scenario == "parallel":
            for _ in range(2):
                extra_document_id = uuid.uuid4()
                extra_candidate_id = uuid.uuid4()
                candidate_ids.append(extra_candidate_id)
                session.add(
                    ResumeDocument(
                        id=extra_document_id,
                        batch_id=batch_id,
                        original_filename="fictional_parallel.pdf",
                        storage_key=f"test/{extra_document_id}.pdf",
                        media_type="application/pdf",
                        sha256=extra_document_id.hex * 2,
                        size_bytes=100,
                        status=ResumeDocumentStatus.EXTRACTED,
                        extraction_json={
                            "blocks": [{"text": RESUME_QUOTE, "page_number": 1, "block_index": 0}]
                        },
                    )
                )
                session.add(
                    Candidate(id=extra_candidate_id, document_id=extra_document_id, profile_json={})
                )
        await session.commit()

    model = CitingModel(scenario)
    app.state.screening_crew = ScreeningCrew(model)  # type: ignore[arg-type]
    token = create_token(
        subject=user_id,
        role=UserRole.RECRUITER.value,
        token_type=TokenType.ACCESS,
        settings=app.state.settings,
    )
    headers = {"Authorization": f"Bearer {token}"}
    started = await client.post(
        "/api/v1/screening-runs",
        headers=headers,
        json={
            "job_id": str(job_id),
            "rubric_id": str(rubric_id),
            "candidate_ids": [str(item) for item in candidate_ids],
        },
    )
    assert started.status_code == 202, started.text
    run_id = started.json()["id"]
    results = await client.get(f"/api/v1/screening-runs/{run_id}/results", headers=headers)
    assert results.status_code == 200, results.text
    if scenario == "parallel":
        rows = results.json()
        assert len(rows) == 3
        assert all(row["status"] == "completed" and not row["provisional"] for row in rows)
        assert model.max_in_flight == 2
        assert model.matcher_calls == model.reviewer_calls == 3
        return
    (candidate,) = results.json()
    if scenario == "rate-limited":
        assert candidate["status"] == "needs_human_review"
        assert candidate["total_score"] is None
        assert candidate["rank"] == 0
        assert not candidate["criterion_scores"]
        assert candidate["reviewer_findings"][0]["code"] == "provider_rate_limited"
        assert model.matcher_calls == 1
        app.state.screening_crew = ScreeningCrew(CitingModel("valid"))  # type: ignore[arg-type]
        retry = await client.post(
            f"/api/v1/jobs/{job_id}/screen-unscored",
            params={"retry_unverified": "true"},
            headers=headers,
        )
        assert retry.status_code == 202
        recovered = await client.get(
            f"/api/v1/screening-runs/{retry.json()['id']}/results", headers=headers
        )
        assert recovered.json()[0]["total_score"] == "85.00"
        return
    (score,) = candidate["criterion_scores"]

    if scenario == "valid":
        assert candidate["total_score"] == "85.00"
        assert candidate["provisional"] is False
        assert score["evidence_status"] == "verified"
        (citation,) = score["evidence"]
        assert citation["quote"] == RESUME_QUOTE
        assert citation["page_number"] == 1
        assert model.reviewer_calls == 1
        second_id, second_doc = uuid.uuid4(), uuid.uuid4()
        async with app.state.session_factory() as session:
            session.add(
                ResumeDocument(
                    id=second_doc,
                    batch_id=batch_id,
                    original_filename="synthetic_retry.pdf",
                    storage_key="test/synthetic_retry.pdf",
                    media_type="application/pdf",
                    sha256="b" * 64,
                    size_bytes=100,
                    status=ResumeDocumentStatus.EXTRACTED,
                    extraction_json={
                        "blocks": [{"text": RESUME_QUOTE, "page_number": 1, "block_index": 0}]
                    },
                )
            )
            session.add(Candidate(id=second_id, document_id=second_doc, profile_json={}))
            await session.commit()
        app.state.screening_crew = ScreeningCrew(CitingModel("invented"))  # type: ignore[arg-type]
        pending = await client.post(f"/api/v1/jobs/{job_id}/screen-unscored", headers=headers)
        assert pending.json()["candidate_count"] == 1
        eligible = await client.get(f"/api/v1/jobs/{job_id}/shortlist", headers=headers)
        assert {row["candidate_id"] for row in eligible.json()} == {str(candidate_id)}
        roster = await client.get(f"/api/v1/jobs/{job_id}/shortlist-roster", headers=headers)
        assert roster.status_code == 200, roster.text
        by_id = {item["candidate_id"]: item for item in roster.json()}
        assert by_id[str(candidate_id)]["recommended"] is True
        assert by_id[str(second_id)]["status"] == "needs_human_review"
        assert by_id[str(second_id)]["recommended"] is False
        assert all("total_score" not in item for item in by_id.values())

        app.state.screening_crew = ScreeningCrew(model)  # type: ignore[arg-type]
        retry = await client.post(
            f"/api/v1/jobs/{job_id}/screen-unscored",
            params={"retry_unverified": "true"},
            headers=headers,
        )
        assert retry.status_code == 202, retry.text
        assert retry.json()["candidate_count"] == 1
        retried = await client.get(
            f"/api/v1/screening-runs/{retry.json()['id']}/results", headers=headers
        )
        assert [row["candidate_id"] for row in retried.json()] == [str(second_id)]
        assert model.matcher_calls == 2
        eligible = await client.get(f"/api/v1/jobs/{job_id}/shortlist", headers=headers)
        assert {row["candidate_id"] for row in eligible.json()} == {
            str(candidate_id),
            str(second_id),
        }
        assert all(row["decision"] is None for row in eligible.json())
        assert {row["rubric_id"] for row in eligible.json()} == {str(rubric_id)}
        no_retry = await client.post(
            f"/api/v1/jobs/{job_id}/screen-unscored",
            params={"retry_unverified": "true"},
            headers=headers,
        )
        assert no_retry.json() is None
    elif scenario == "recovered":
        assert candidate["status"] == "completed"
        assert candidate["provisional"] is False
        assert score["evidence_status"] == "verified"
        assert model.matcher_calls == 4
        assert model.reviewer_calls == 1
    elif scenario == "missing":
        assert candidate["total_score"] == "0.00"
        assert score["missing_evidence"] is True
        assert score["evidence_status"] == "insufficient_evidence"
        assert score["evidence"] == []
        roster = await client.get(f"/api/v1/jobs/{job_id}/shortlist-roster", headers=headers)
        (row,) = roster.json()
        assert row["recommended"] is False
        assert row["gaps"] == [
            {"name": "REST API delivery", "required": False, "reason": "missing"}
        ]

    else:
        assert candidate["status"] == "needs_human_review"
        assert candidate["provisional"] is True
        assert candidate["rank"] == 0
        assert score["evidence_status"] == "unsupported_claim"
        assert any(
            finding["code"] == "unsupported_citation" for finding in candidate["reviewer_findings"]
        )
        assert model.matcher_calls == 4
        assert model.reviewer_calls == 0
