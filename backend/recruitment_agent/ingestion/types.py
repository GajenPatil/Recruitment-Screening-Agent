from enum import StrEnum

from pydantic import BaseModel, Field


class DocumentKind(StrEnum):
    PDF = "pdf"
    DOCX = "docx"


class InjectionSeverity(StrEnum):
    LOW = "low"
    HIGH = "high"


class InjectionFinding(BaseModel):
    pattern: str
    excerpt: str
    severity: InjectionSeverity


class ExtractedBlock(BaseModel):
    text: str = Field(min_length=1)
    page_number: int | None = Field(default=None, ge=1)
    block_index: int = Field(ge=0)


class ExtractionResult(BaseModel):
    blocks: list[ExtractedBlock]
    markdown: str
    used_ocr: bool
    warnings: list[str] = Field(default_factory=list)
    injection_findings: list[InjectionFinding] = Field(default_factory=list)

    @property
    def full_text(self) -> str:
        return "\n".join(block.text for block in self.blocks)


class StoredDocument(BaseModel):
    document_id: str
    sha256: str
    kind: DocumentKind
    original_filename: str
    storage_key: str
    size_bytes: int
