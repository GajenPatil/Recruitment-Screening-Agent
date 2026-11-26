from pathlib import Path

from recruitment_agent.ingestion.extractor import DocumentExtractor
from recruitment_agent.ingestion.storage import LocalDocumentStorage
from recruitment_agent.ingestion.types import ExtractionResult, StoredDocument
from recruitment_agent.ingestion.validation import validate_resume_upload


class IngestionService:
    def __init__(
        self,
        *,
        storage: LocalDocumentStorage,
        extractor: DocumentExtractor,
        max_upload_bytes: int,
    ) -> None:
        self.storage = storage
        self.extractor = extractor
        self.max_upload_bytes = max_upload_bytes

    def ingest(self, filename: str, content: bytes) -> tuple[StoredDocument, ExtractionResult]:
        kind = validate_resume_upload(filename, content, self.max_upload_bytes)
        stored = self.storage.save(filename=filename, content=content, kind=kind)
        result = self.extractor.extract(self.storage.resolve(stored.storage_key))
        return stored, result


def build_local_ingestion_service(
    upload_directory: str,
    extractor: DocumentExtractor,
    max_upload_bytes: int,
) -> IngestionService:
    return IngestionService(
        storage=LocalDocumentStorage(Path(upload_directory)),
        extractor=extractor,
        max_upload_bytes=max_upload_bytes,
    )
