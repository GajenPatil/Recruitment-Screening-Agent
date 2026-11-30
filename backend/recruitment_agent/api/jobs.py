import asyncio
import tempfile
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, func, or_, select

from recruitment_agent.api.screening import _screening_crew
from recruitment_agent.auth import CurrentUser, require_roles
from recruitment_agent.ingestion.extractor import DoclingExtractor
from recruitment_agent.ingestion.validation import UploadValidationError, validate_resume_upload
from recruitment_agent.models import (
    Candidate,
    CandidateDisposition,
    CandidateScreening,
    InterviewQuestionRecord,
    Job,
    ResumeDocument,
    RubricVersion,
    ScreeningRun,
    UploadBatch,
    UploadBatchStatus,
    UserRole,
)
from recruitment_agent.scoring.schemas import (
    RubricCriterion,
    RubricDefinition,
    RubricStatus,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])
recruiter = require_roles(UserRole.RECRUITER, UserRole.ADMIN)


class JobCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=50_000)


class JobResponse(JobCreate):
    id: uuid.UUID


class JobDeleteResponse(BaseModel):
    id: uuid.UUID
    deleted: bool


class JobDescriptionExtractionResponse(BaseModel):
    filename: str
    description: str
    warnings: list[str]


class RubricSuggestionResponse(BaseModel):
    criteria: list[RubricCriterion]


@router.get("", response_model=list[JobResponse])
async def list_jobs(
    request: Request,
    _: CurrentUser = Depends(recruiter),
) -> list[JobResponse]:
    async with request.app.state.session_factory() as session:
        jobs = (await session.scalars(select(Job).order_by(Job.created_at.desc()))).all()
        return [
            JobResponse(id=job.id, title=job.title, description=job.description) for job in jobs
        ]


class CriterionInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=1000)
    weight: Decimal = Field(gt=0, le=100)


class RubricCreate(BaseModel):
    criteria: list[CriterionInput] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_weights(self) -> "RubricCreate":
        if sum((item.weight for item in self.criteria), Decimal(0)) != Decimal(100):
            raise ValueError("Rubric criterion weights must total exactly 100")
        return self


def rubric_response(record: RubricVersion) -> RubricDefinition:
    return RubricDefinition(
        id=record.id,
        job_id=record.job_id,
        version=record.version,
        status=RubricStatus(record.status),
        criteria=[RubricCriterion.model_validate(item) for item in record.criteria_json],
    )


@router.post("", response_model=JobResponse, status_code=201)
async def create_job(
    payload: JobCreate,
    request: Request,
    user: CurrentUser = Depends(recruiter),
) -> JobResponse:
    async with request.app.state.session_factory() as session:
        job = Job(title=payload.title, description=payload.description, created_by=user.id)
        session.add(job)
        await session.commit()
        await session.refresh(job)
        return JobResponse(id=job.id, title=job.title, description=job.description)


@router.post("/description/extract", response_model=JobDescriptionExtractionResponse)
async def extract_job_description(
    request: Request,
    file: UploadFile = File(...),
    _: CurrentUser = Depends(recruiter),
) -> JobDescriptionExtractionResponse:
    settings = request.app.state.settings
    content = await file.read(settings.max_upload_bytes + 1)
    filename = file.filename or ""
    try:
        validate_resume_upload(filename, content, settings.max_upload_bytes)
    except UploadValidationError as error:
        raise HTTPException(
            status_code=422, detail={"code": error.code, "message": str(error)}
        ) from error

    suffix = Path(filename).suffix.casefold()
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary:
            temporary.write(content)
            temporary_path = Path(temporary.name)
        extractor = DoclingExtractor(timeout_seconds=settings.extraction_timeout_seconds)
        extracted = await asyncio.to_thread(extractor.extract, temporary_path)
    except (OSError, RuntimeError, ValueError) as error:
        raise HTTPException(
            status_code=422,
            detail={"code": "extraction_failed", "message": "No readable text was found"},
        ) from error
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    description = extracted.markdown.strip()
    if len(description) > 50_000:
        description = description[:50_000]
        extracted.warnings.append("Description was shortened to 50,000 characters")
    return JobDescriptionExtractionResponse(
        filename=filename,
        description=description,
        warnings=extracted.warnings,
    )


@router.get("/{job_id}", response_model=JobResponse)
async def get_job(
    job_id: uuid.UUID,
    request: Request,
    _: CurrentUser = Depends(recruiter),
) -> JobResponse:
    async with request.app.state.session_factory() as session:
        job = await session.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return JobResponse(id=job.id, title=job.title, description=job.description)


@router.delete("/{job_id}", response_model=JobDeleteResponse)
async def delete_job(
    job_id: uuid.UUID,
    request: Request,
    _: CurrentUser = Depends(recruiter),
) -> JobDeleteResponse:
    storage_keys: list[str] = []
    async with request.app.state.session_factory() as session:
        job = await session.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        processing = await session.scalar(
            select(func.count())
            .select_from(UploadBatch)
            .where(
                UploadBatch.job_id == job_id,
                UploadBatch.status == UploadBatchStatus.PROCESSING,
            )
        )
        if processing:
            raise HTTPException(status_code=409, detail="A processing upload batch blocks deletion")
        batch_ids = list(
            (
                await session.scalars(select(UploadBatch.id).where(UploadBatch.job_id == job_id))
            ).all()
        )
        documents = []
        if batch_ids:
            documents = list(
                (
                    await session.scalars(
                        select(ResumeDocument).where(ResumeDocument.batch_id.in_(batch_ids))
                    )
                ).all()
            )
        document_ids = [document.id for document in documents]
        storage_keys = [document.storage_key for document in documents]
        candidate_ids = []
        if document_ids:
            candidate_ids = list(
                (
                    await session.scalars(
                        select(Candidate.id).where(Candidate.document_id.in_(document_ids))
                    )
                ).all()
            )
        run_ids = list(
            (
                await session.scalars(select(ScreeningRun.id).where(ScreeningRun.job_id == job_id))
            ).all()
        )
        if candidate_ids:
            await session.execute(
                delete(CandidateDisposition).where(
                    CandidateDisposition.candidate_id.in_(candidate_ids)
                )
            )
            await session.execute(
                delete(InterviewQuestionRecord).where(
                    InterviewQuestionRecord.candidate_id.in_(candidate_ids)
                )
            )
        if candidate_ids or run_ids:
            conditions = []
            if candidate_ids:
                conditions.append(CandidateScreening.candidate_id.in_(candidate_ids))
            if run_ids:
                conditions.append(CandidateScreening.run_id.in_(run_ids))
            await session.execute(delete(CandidateScreening).where(or_(*conditions)))
        if run_ids:
            await session.execute(delete(ScreeningRun).where(ScreeningRun.id.in_(run_ids)))
        if candidate_ids:
            await session.execute(delete(Candidate).where(Candidate.id.in_(candidate_ids)))
        if document_ids:
            await session.execute(delete(ResumeDocument).where(ResumeDocument.id.in_(document_ids)))
        if batch_ids:
            await session.execute(delete(UploadBatch).where(UploadBatch.id.in_(batch_ids)))
        await session.execute(delete(RubricVersion).where(RubricVersion.job_id == job_id))
        await session.delete(job)
        await session.commit()
    for storage_key in storage_keys:
        request.app.state.document_storage.delete(storage_key)
    return JobDeleteResponse(id=job_id, deleted=True)


@router.get("/{job_id}/rubrics", response_model=list[RubricDefinition])
async def list_rubrics(
    job_id: uuid.UUID,
    request: Request,
    _: CurrentUser = Depends(recruiter),
) -> list[RubricDefinition]:
    async with request.app.state.session_factory() as session:
        if await session.get(Job, job_id) is None:
            raise HTTPException(status_code=404, detail="Job not found")
        records = (
            await session.scalars(
                select(RubricVersion)
                .where(RubricVersion.job_id == job_id)
                .order_by(RubricVersion.version.desc())
            )
        ).all()
        return [rubric_response(record) for record in records]


@router.post("/{job_id}/rubric-suggestion", response_model=RubricSuggestionResponse)
async def suggest_rubric(
    job_id: uuid.UUID,
    request: Request,
    _: CurrentUser = Depends(recruiter),
) -> RubricSuggestionResponse:
    async with request.app.state.session_factory() as session:
        job = await session.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
    try:
        generated = await _screening_crew(request.app).generate_rubric(
            job_title=job.title,
            job_description=job.description,
        )
    except Exception as error:
        raise HTTPException(
            status_code=503,
            detail="AI rubric generation is unavailable. Check the configured LLM provider.",
        ) from error
    return RubricSuggestionResponse(criteria=generated.criteria)


@router.post("/{job_id}/rubrics", response_model=RubricDefinition, status_code=201)
async def create_rubric(
    job_id: uuid.UUID,
    payload: RubricCreate,
    request: Request,
    user: CurrentUser = Depends(recruiter),
) -> RubricDefinition:
    async with request.app.state.session_factory() as session:
        if await session.get(Job, job_id) is None:
            raise HTTPException(status_code=404, detail="Job not found")
        current = await session.scalar(
            select(func.max(RubricVersion.version)).where(RubricVersion.job_id == job_id)
        )
        definition = RubricDefinition(
            job_id=job_id,
            version=(current or 0) + 1,
            criteria=[RubricCriterion(**item.model_dump()) for item in payload.criteria],
        )
        record = RubricVersion(
            id=definition.id,
            job_id=job_id,
            version=definition.version,
            status=definition.status.value,
            criteria_json=[item.model_dump(mode="json") for item in definition.criteria],
            created_by=user.id,
        )
        session.add(record)
        await session.commit()
        return definition


@router.post("/{job_id}/rubrics/{rubric_id}/approve", response_model=RubricDefinition)
async def approve_rubric(
    job_id: uuid.UUID,
    rubric_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(recruiter),
) -> RubricDefinition:
    async with request.app.state.session_factory() as session:
        record = await session.get(RubricVersion, rubric_id)
        if record is None or record.job_id != job_id:
            raise HTTPException(status_code=404, detail="Rubric not found")
        if record.status != RubricStatus.DRAFT.value:
            raise HTTPException(status_code=409, detail="Rubric is already approved")
        record.status = RubricStatus.APPROVED.value
        record.approved_by = user.id
        record.approved_at = datetime.now(UTC)
        await session.commit()
        return rubric_response(record)
