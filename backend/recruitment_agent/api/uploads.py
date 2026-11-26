import asyncio
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from recruitment_agent.api.screening import _execute_run, queue_batch_screening
from recruitment_agent.auth import CurrentUser, require_roles
from recruitment_agent.ingestion.validation import (
    ArchiveResume,
    UploadValidationError,
    expand_resume_zip,
    validate_resume_upload,
)
from recruitment_agent.models import (
    Candidate,
    CandidateDisposition,
    CandidateScreening,
    InterviewQuestionRecord,
    Job,
    ResumeDocument,
    ResumeDocumentStatus,
    UploadBatch,
    UploadBatchStatus,
    UserRole,
)

router = APIRouter(prefix="/upload-batches", tags=["uploads"])
recruiter = require_roles(UserRole.RECRUITER, UserRole.ADMIN)


class BatchCreate(BaseModel):
    job_id: uuid.UUID
    name: str = Field(min_length=1, max_length=200)


class BatchResponse(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    name: str
    status: UploadBatchStatus
    document_count: int = 0


class UploadedDocumentResponse(BaseModel):
    id: uuid.UUID
    filename: str
    status: ResumeDocumentStatus
    size_bytes: int


class BatchDeleteResponse(BaseModel):
    id: uuid.UUID
    deleted: bool


@router.get("", response_model=list[BatchResponse])
async def list_batches(
    request: Request,
    _: CurrentUser = Depends(recruiter),
) -> list[BatchResponse]:
    async with request.app.state.session_factory() as session:
        rows = (
            await session.execute(
                select(UploadBatch, func.count(ResumeDocument.id))
                .outerjoin(ResumeDocument, ResumeDocument.batch_id == UploadBatch.id)
                .group_by(UploadBatch.id)
                .order_by(UploadBatch.created_at.desc())
            )
        ).all()
        return [
            BatchResponse(
                id=batch.id,
                job_id=batch.job_id,
                name=batch.name,
                status=batch.status,
                document_count=count,
            )
            for batch, count in rows
        ]


@router.post("", response_model=BatchResponse, status_code=201)
async def create_batch(
    payload: BatchCreate,
    request: Request,
    user: CurrentUser = Depends(recruiter),
) -> BatchResponse:
    async with request.app.state.session_factory() as session:
        job = await session.get(Job, payload.job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        batch = UploadBatch(job_id=payload.job_id, created_by=user.id, name=payload.name)
        session.add(batch)
        await session.commit()
        await session.refresh(batch)
        return BatchResponse(id=batch.id, job_id=batch.job_id, name=batch.name, status=batch.status)


@router.post(
    "/{batch_id}/documents", response_model=list[UploadedDocumentResponse], status_code=201
)
async def upload_documents(
    batch_id: uuid.UUID,
    request: Request,
    files: list[UploadFile] = File(...),
    _: CurrentUser = Depends(recruiter),
) -> list[UploadedDocumentResponse]:
    settings = request.app.state.settings
    storage = request.app.state.document_storage
    responses: list[UploadedDocumentResponse] = []
    async with request.app.state.session_factory() as session:
        batch = await session.get(UploadBatch, batch_id)
        if batch is None:
            raise HTTPException(status_code=404, detail="Upload batch not found")
        uploads: list[ArchiveResume] = []
        for file in files:
            content = await file.read(settings.max_upload_bytes + 1)
            try:
                if (file.filename or "").casefold().endswith(".zip"):
                    uploads.extend(
                        expand_resume_zip(file.filename or "", content, settings.max_upload_bytes)
                    )
                else:
                    validate_resume_upload(file.filename or "", content, settings.max_upload_bytes)
                    uploads.append(ArchiveResume(file.filename or "resume", content))
            except UploadValidationError as error:
                raise HTTPException(
                    status_code=422, detail={"code": error.code, "message": str(error)}
                ) from error
        if len(uploads) > 100:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "too_many_files",
                    "message": "A batch can contain at most 100 resumes",
                },
            )
        for upload in uploads:
            kind = validate_resume_upload(
                upload.filename, upload.content, settings.max_upload_bytes
            )
            stored = storage.save(filename=upload.filename, content=upload.content, kind=kind)
            document = ResumeDocument(
                id=uuid.UUID(stored.document_id),
                batch_id=batch.id,
                original_filename=stored.original_filename,
                storage_key=stored.storage_key,
                media_type="application/pdf"
                if kind.value == "pdf"
                else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                sha256=stored.sha256,
                size_bytes=stored.size_bytes,
                status=ResumeDocumentStatus.STORED,
            )
            session.add(document)
            responses.append(
                UploadedDocumentResponse(
                    id=document.id,
                    filename=document.original_filename,
                    status=document.status,
                    size_bytes=document.size_bytes,
                )
            )
        batch.status = UploadBatchStatus.READY
        await session.commit()
    return responses


@router.delete("/{batch_id}", response_model=BatchDeleteResponse)
async def delete_batch(
    batch_id: uuid.UUID,
    request: Request,
    _: CurrentUser = Depends(recruiter),
) -> BatchDeleteResponse:
    storage_keys: list[str] = []
    async with request.app.state.session_factory() as session:
        batch = await session.get(UploadBatch, batch_id)
        if batch is None:
            raise HTTPException(status_code=404, detail="Upload batch not found")
        if batch.status is UploadBatchStatus.PROCESSING:
            raise HTTPException(status_code=409, detail="A processing batch cannot be deleted")
        documents = list(
            (
                await session.scalars(
                    select(ResumeDocument).where(ResumeDocument.batch_id == batch_id)
                )
            ).all()
        )
        storage_keys = [document.storage_key for document in documents]
        document_ids = [document.id for document in documents]
        if document_ids:
            candidate_ids = list(
                (
                    await session.scalars(
                        select(Candidate.id).where(Candidate.document_id.in_(document_ids))
                    )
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
                await session.execute(
                    delete(CandidateScreening).where(
                        CandidateScreening.candidate_id.in_(candidate_ids)
                    )
                )
                await session.execute(delete(Candidate).where(Candidate.id.in_(candidate_ids)))
            await session.execute(delete(ResumeDocument).where(ResumeDocument.id.in_(document_ids)))
        await session.delete(batch)
        await session.commit()
    for storage_key in storage_keys:
        request.app.state.document_storage.delete(storage_key)
    return BatchDeleteResponse(id=batch_id, deleted=True)


@router.post("/{batch_id}/process", response_model=BatchResponse, status_code=202)
async def process_batch(
    batch_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    request: Request,
    _: CurrentUser = Depends(recruiter),
) -> BatchResponse:
    async with request.app.state.session_factory() as session:
        batch = await session.get(UploadBatch, batch_id)
        if batch is None:
            raise HTTPException(status_code=404, detail="Upload batch not found")
        if batch.status is not UploadBatchStatus.READY:
            raise HTTPException(status_code=409, detail="Batch is not ready for processing")
        batch.status = UploadBatchStatus.PROCESSING
        count = await session.scalar(
            select(func.count())
            .select_from(ResumeDocument)
            .where(ResumeDocument.batch_id == batch.id)
        )
        await session.commit()
        background_tasks.add_task(_extract_batch, request.app, batch.id)
        return BatchResponse(
            id=batch.id,
            job_id=batch.job_id,
            name=batch.name,
            status=batch.status,
            document_count=count or 0,
        )


async def _extract_batch(app, batch_id: uuid.UUID) -> None:  # type: ignore[no-untyped-def]
    """Extract resume text in the background and create the job's candidate records."""
    run_id = None
    async with app.state.session_factory() as session:
        documents = list(
            (
                await session.scalars(
                    select(ResumeDocument).where(ResumeDocument.batch_id == batch_id)
                )
            ).all()
        )
        failures = 0
        extracted_ids = []
        for document in documents:
            document.status = ResumeDocumentStatus.PROCESSING
            await session.commit()
            try:
                path = app.state.document_storage.resolve(document.storage_key)
                result = await asyncio.to_thread(app.state.document_extractor.extract, path)
                document.extracted_markdown = result.markdown
                document.extraction_json = result.model_dump(mode="json")
                document.error_code = None
                document.status = (
                    ResumeDocumentStatus.NEEDS_REVIEW
                    if result.injection_findings
                    else ResumeDocumentStatus.EXTRACTED
                )
                candidate = await session.scalar(
                    select(Candidate).where(Candidate.document_id == document.id)
                )
                if candidate is None:
                    candidate = Candidate(
                        document_id=document.id,
                        profile_json={
                            "name": document.original_filename.rsplit(".", 1)[0],
                            "source_filename": document.original_filename,
                            "summary": result.markdown[:500],
                        },
                        requires_human_review=bool(result.injection_findings),
                    )
                    session.add(candidate)
                    await session.flush()
                extracted_ids.append(candidate.id)
            except Exception:
                failures += 1
                document.status = ResumeDocumentStatus.FAILED
                document.error_code = "extraction_failed"
            await session.commit()
        batch = await session.get(UploadBatch, batch_id)
        if batch is not None:
            batch.status = (
                UploadBatchStatus.FAILED
                if failures == len(documents)
                else UploadBatchStatus.PARTIAL
                if failures
                else UploadBatchStatus.COMPLETED
            )
            if extracted_ids:
                run_id = await queue_batch_screening(session, batch, extracted_ids)
            await session.commit()
    if run_id is not None:
        await _execute_run(app, run_id)
