import io
import uuid
import zipfile
from pathlib import Path

from fastapi import FastAPI
from httpx import AsyncClient
from recruitment_agent.ingestion.types import ExtractedBlock, ExtractionResult
from recruitment_agent.models import (
    Candidate,
    Job,
    ResumeDocument,
    UploadBatch,
    UploadBatchStatus,
    User,
    UserRole,
)
from recruitment_agent.security import TokenType, create_token
from sqlalchemy import select


class FakeExtractor:
    def extract(self, source: Path) -> ExtractionResult:
        return ExtractionResult(
            blocks=[ExtractedBlock(text="Python and FastAPI", page_number=1, block_index=0)],
            markdown="Python and FastAPI",
            used_ocr=False,
        )


async def seed_job(app: FastAPI) -> tuple[uuid.UUID, uuid.UUID]:
    user_id = uuid.uuid4()
    job_id = uuid.uuid4()
    async with app.state.session_factory() as session:
        session.add(
            User(
                id=user_id,
                email=f"{user_id}@example.test",
                password_hash="not-used-in-this-test",
                role=UserRole.RECRUITER,
            )
        )
        session.add(
            Job(
                id=job_id,
                title="Backend Engineer",
                description="Python and FastAPI",
                created_by=user_id,
            )
        )
        await session.commit()
    return user_id, job_id


def auth_header(
    app: FastAPI, user_id: uuid.UUID, role: UserRole = UserRole.RECRUITER
) -> dict[str, str]:
    token = create_token(
        subject=user_id,
        role=role.value,
        token_type=TokenType.ACCESS,
        settings=app.state.settings,
    )
    return {"Authorization": f"Bearer {token}"}


async def test_batch_creation_requires_authentication(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/upload-batches",
        json={"job_id": str(uuid.uuid4()), "name": "Applicants"},
    )
    assert response.status_code == 401


async def test_bulk_upload_and_background_extraction(client: AsyncClient, app: FastAPI) -> None:
    app.state.document_extractor = FakeExtractor()
    user_id, job_id = await seed_job(app)
    headers = auth_header(app, user_id)
    created = await client.post(
        "/api/v1/upload-batches",
        headers=headers,
        json={"job_id": str(job_id), "name": "November applicants"},
    )
    assert created.status_code == 201
    batch_id = created.json()["id"]

    uploaded = await client.post(
        f"/api/v1/upload-batches/{batch_id}/documents",
        headers=headers,
        files=[
            ("files", ("one.pdf", b"%PDF-1.7\none", "application/pdf")),
            ("files", ("two.pdf", b"%PDF-1.7\ntwo", "application/pdf")),
        ],
    )
    assert uploaded.status_code == 201
    assert len(uploaded.json()) == 2

    processed = await client.post(
        f"/api/v1/upload-batches/{batch_id}/process",
        headers=headers,
    )
    assert processed.status_code == 202
    assert processed.json()["document_count"] == 2

    runs = await client.get(f"/api/v1/screening-runs?job_id={job_id}", headers=headers)
    assert runs.status_code == 200
    assert len(runs.json()) == 1
    assert runs.json()[0]["candidate_count"] == 2
    assert runs.json()[0]["status"] == "completed"

    async with app.state.session_factory() as session:
        batch = await session.get(UploadBatch, uuid.UUID(batch_id))
        assert batch is not None
        assert batch.status is UploadBatchStatus.COMPLETED
        documents = list((await session.scalars(select(ResumeDocument))).all())
        assert len(documents) == 2
        candidates = list((await session.scalars(select(Candidate))).all())
        assert len(candidates) == 2
        directory = await client.get(f"/api/v1/candidates?job_id={job_id}", headers=headers)
        assert directory.status_code == 200
        assert len(directory.json()) == 2


async def test_upload_rejects_spoofed_pdf(client: AsyncClient, app: FastAPI) -> None:
    user_id, job_id = await seed_job(app)
    headers = auth_header(app, user_id)
    created = await client.post(
        "/api/v1/upload-batches",
        headers=headers,
        json={"job_id": str(job_id), "name": "Applicants"},
    )
    batch_id = created.json()["id"]
    response = await client.post(
        f"/api/v1/upload-batches/{batch_id}/documents",
        headers=headers,
        files={"files": ("resume.pdf", b"not a pdf", "application/pdf")},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "mime_mismatch"


async def test_batches_can_be_listed(client: AsyncClient, app: FastAPI) -> None:
    user_id, job_id = await seed_job(app)
    headers = auth_header(app, user_id)
    await client.post(
        "/api/v1/upload-batches",
        headers=headers,
        json={"job_id": str(job_id), "name": "December applicants"},
    )
    response = await client.get("/api/v1/upload-batches", headers=headers)
    assert response.status_code == 200
    assert response.json()[0]["name"] == "December applicants"
    assert response.json()[0]["document_count"] == 0


async def test_zip_bulk_upload_and_batch_delete(client: AsyncClient, app: FastAPI) -> None:
    user_id, job_id = await seed_job(app)
    headers = auth_header(app, user_id)
    created = await client.post(
        "/api/v1/upload-batches",
        headers=headers,
        json={"job_id": str(job_id), "name": "ZIP applicants"},
    )
    batch_id = created.json()["id"]
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w") as archive:
        archive.writestr("resumes/one.pdf", b"%PDF-1.7\none")
        archive.writestr("resumes/two.pdf", b"%PDF-1.7\ntwo")
    uploaded = await client.post(
        f"/api/v1/upload-batches/{batch_id}/documents",
        headers=headers,
        files={"files": ("resumes.zip", archive_buffer.getvalue(), "application/zip")},
    )
    assert uploaded.status_code == 201
    assert [item["filename"] for item in uploaded.json()] == ["one.pdf", "two.pdf"]
    storage_keys: list[str]
    async with app.state.session_factory() as session:
        storage_keys = list(
            (
                await session.scalars(
                    select(ResumeDocument.storage_key).where(
                        ResumeDocument.batch_id == uuid.UUID(batch_id)
                    )
                )
            ).all()
        )
    deleted = await client.delete(f"/api/v1/upload-batches/{batch_id}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json() == {"id": batch_id, "deleted": True}
    async with app.state.session_factory() as session:
        assert await session.get(UploadBatch, uuid.UUID(batch_id)) is None
    assert all(not app.state.document_storage.resolve(key).exists() for key in storage_keys)


async def test_zip_rejects_unsafe_or_unsupported_entries(client: AsyncClient, app: FastAPI) -> None:
    user_id, job_id = await seed_job(app)
    headers = auth_header(app, user_id)
    created = await client.post(
        "/api/v1/upload-batches",
        headers=headers,
        json={"job_id": str(job_id), "name": "Unsafe ZIP"},
    )
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w") as archive:
        archive.writestr("../resume.pdf", b"%PDF-1.7\nunsafe")
    response = await client.post(
        f"/api/v1/upload-batches/{created.json()['id']}/documents",
        headers=headers,
        files={"files": ("resumes.zip", archive_buffer.getvalue(), "application/zip")},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "unsafe_archive_path"
