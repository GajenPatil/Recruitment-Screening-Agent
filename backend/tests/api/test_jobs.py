import io
import uuid
from decimal import Decimal

from docx import Document
from fastapi import FastAPI
from httpx import AsyncClient
from recruitment_agent.models import User, UserRole
from recruitment_agent.scoring.schemas import GeneratedRubric, RubricCriterion
from recruitment_agent.security import TokenType, create_token


async def recruiter_headers(app: FastAPI) -> dict[str, str]:
    user_id = uuid.uuid4()
    async with app.state.session_factory() as session:
        session.add(
            User(
                id=user_id,
                email=f"jobs-{user_id}@example.test",
                password_hash="unused",
                role=UserRole.RECRUITER,
            )
        )
        await session.commit()
    token = create_token(
        subject=user_id,
        role=UserRole.RECRUITER.value,
        token_type=TokenType.ACCESS,
        settings=app.state.settings,
    )
    return {"Authorization": f"Bearer {token}"}


class FakeRubricCrew:
    async def generate_rubric(self, **_: object) -> GeneratedRubric:
        return GeneratedRubric(
            criteria=[
                RubricCriterion(name="Python", description="Python delivery", weight=Decimal(50)),
                RubricCriterion(name="API design", description="API ownership", weight=Decimal(30)),
                RubricCriterion(
                    name="Reliability", description="Testing and operations", weight=Decimal(20)
                ),
            ]
        )


async def test_job_and_rubric_approval_flow(client: AsyncClient, app: FastAPI) -> None:
    headers = await recruiter_headers(app)
    job_response = await client.post(
        "/api/v1/jobs",
        headers=headers,
        json={"title": "Python Engineer", "description": "Build FastAPI services"},
    )
    assert job_response.status_code == 201
    job_id = job_response.json()["id"]
    app.state.screening_crew = FakeRubricCrew()

    suggestion = await client.post(
        f"/api/v1/jobs/{job_id}/rubric-suggestion",
        headers=headers,
    )
    assert suggestion.status_code == 200
    assert sum(Decimal(item["weight"]) for item in suggestion.json()["criteria"]) == Decimal(100)

    rubric_response = await client.post(
        f"/api/v1/jobs/{job_id}/rubrics",
        headers=headers,
        json={
            "criteria": [
                {"name": "Python", "description": "Python delivery", "weight": "60"},
                {"name": "API", "description": "API design", "weight": "40"},
            ]
        },
    )
    assert rubric_response.status_code == 201
    assert rubric_response.json()["status"] == "draft"
    rubric_id = rubric_response.json()["id"]

    approved = await client.post(
        f"/api/v1/jobs/{job_id}/rubrics/{rubric_id}/approve",
        headers=headers,
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    listed = await client.get(f"/api/v1/jobs/{job_id}/rubrics", headers=headers)
    assert listed.status_code == 200
    assert listed.json()[0]["version"] == 1
    assert listed.json()[0]["status"] == "approved"
    assert len(listed.json()[0]["criteria"]) == 2

    repeated = await client.post(
        f"/api/v1/jobs/{job_id}/rubrics/{rubric_id}/approve",
        headers=headers,
    )
    assert repeated.status_code == 409


async def test_invalid_rubric_weights_are_rejected(client: AsyncClient, app: FastAPI) -> None:
    headers = await recruiter_headers(app)
    job = await client.post(
        "/api/v1/jobs",
        headers=headers,
        json={"title": "Engineer", "description": "Build services"},
    )
    response = await client.post(
        f"/api/v1/jobs/{job.json()['id']}/rubrics",
        headers=headers,
        json={"criteria": [{"name": "Python", "description": "Skill", "weight": "90"}]},
    )
    assert response.status_code == 422


async def test_jobs_can_be_listed(client: AsyncClient, app: FastAPI) -> None:
    headers = await recruiter_headers(app)
    await client.post(
        "/api/v1/jobs",
        headers=headers,
        json={"title": "Platform Engineer", "description": "Own platform reliability"},
    )
    response = await client.get("/api/v1/jobs", headers=headers)
    assert response.status_code == 200
    assert response.json()[0]["title"] == "Platform Engineer"
    deleted = await client.delete(f"/api/v1/jobs/{response.json()[0]['id']}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert (await client.get("/api/v1/jobs", headers=headers)).json() == []


async def test_job_description_can_be_extracted_from_docx(
    client: AsyncClient, app: FastAPI
) -> None:
    headers = await recruiter_headers(app)
    document = Document()
    document.add_heading("Senior Platform Engineer", level=1)
    document.add_paragraph("Build reliable Python services and cloud infrastructure.")
    content = io.BytesIO()
    document.save(content)

    response = await client.post(
        "/api/v1/jobs/description/extract",
        headers=headers,
        files={
            "file": (
                "platform-engineer.docx",
                content.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )

    assert response.status_code == 200
    assert response.json()["filename"] == "platform-engineer.docx"
    assert "Build reliable Python services" in response.json()["description"]
