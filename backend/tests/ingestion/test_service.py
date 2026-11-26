from pathlib import Path

from recruitment_agent.ingestion.service import IngestionService
from recruitment_agent.ingestion.storage import LocalDocumentStorage
from recruitment_agent.ingestion.types import ExtractedBlock, ExtractionResult


class FakeExtractor:
    def extract(self, source: Path) -> ExtractionResult:
        assert source.exists()
        return ExtractionResult(
            blocks=[ExtractedBlock(text="Python developer", page_number=1, block_index=0)],
            markdown="Python developer",
            used_ocr=False,
        )


def test_ingestion_validates_stores_and_extracts(tmp_path: Path) -> None:
    service = IngestionService(
        storage=LocalDocumentStorage(tmp_path),
        extractor=FakeExtractor(),
        max_upload_bytes=1024,
    )
    stored, extracted = service.ingest("resume.pdf", b"%PDF-1.7\nexample")
    assert stored.original_filename == "resume.pdf"
    assert extracted.full_text == "Python developer"
