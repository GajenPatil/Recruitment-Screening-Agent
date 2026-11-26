from pathlib import Path
from typing import Any, Protocol

from recruitment_agent.ingestion.guardrails import detect_prompt_injection
from recruitment_agent.ingestion.types import ExtractedBlock, ExtractionResult


class DocumentExtractor(Protocol):
    def extract(self, source: Path) -> ExtractionResult: ...


class DoclingExtractor:
    """Docling adapter. Heavy model imports and initialization are intentionally lazy."""

    def __init__(self, timeout_seconds: int = 120) -> None:
        self.timeout_seconds = timeout_seconds
        self._converter: Any | None = None

    def _get_converter(self) -> Any:
        if self._converter is None:
            try:
                from docling.datamodel.base_models import InputFormat
                from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
                from docling.document_converter import DocumentConverter, PdfFormatOption
            except ImportError as error:
                raise RuntimeError(
                    "Docling is unavailable; install the project with the ingestion extra"
                ) from error
            options = PdfPipelineOptions(
                do_ocr=True,
                ocr_options=RapidOcrOptions(replace_broken_text_layer=True),
                document_timeout=float(self.timeout_seconds),
            )
            self._converter = DocumentConverter(
                allowed_formats=[InputFormat.PDF, InputFormat.DOCX],
                format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
            )
        return self._converter

    def extract(self, source: Path) -> ExtractionResult:
        fallback_warning: str | None = None
        try:
            result = self._get_converter().convert(source)
            markdown = result.document.export_to_markdown().strip()
            if not markdown:
                raise ValueError("Document extraction produced no usable text")
            blocks = _blocks_from_docling(result.document.export_to_dict(), markdown)
            used_ocr = source.suffix.casefold() == ".pdf"
        except Exception as docling_error:
            try:
                blocks, markdown = _offline_text_fallback(source)
            except Exception:
                raise RuntimeError("Document extraction failed") from docling_error
            fallback_warning = "Docling models unavailable; used offline embedded-text extraction"
            used_ocr = False
        findings = detect_prompt_injection("\n".join(block.text for block in blocks))
        warnings = [fallback_warning] if fallback_warning else []
        if findings:
            warnings.append("Potential prompt injection detected")
        return ExtractionResult(
            blocks=blocks,
            markdown=markdown,
            used_ocr=used_ocr,
            warnings=warnings,
            injection_findings=findings,
        )


def _offline_text_fallback(source: Path) -> tuple[list[ExtractedBlock], str]:
    suffix = source.suffix.casefold()
    blocks: list[ExtractedBlock] = []
    if suffix == ".pdf":
        import pypdfium2

        document = pypdfium2.PdfDocument(source)
        try:
            for page_index, page in enumerate(document):
                text_page = page.get_textpage()
                text = text_page.get_text_range().strip()
                text_page.close()
                page.close()
                if text:
                    blocks.append(
                        ExtractedBlock(
                            text=text,
                            page_number=page_index + 1,
                            block_index=len(blocks),
                        )
                    )
        finally:
            document.close()
    elif suffix == ".docx":
        from docx import Document

        document = Document(str(source))
        for paragraph in document.paragraphs:
            text = paragraph.text.strip()
            if text:
                blocks.append(ExtractedBlock(text=text, page_number=None, block_index=len(blocks)))
    if not blocks:
        raise ValueError("Offline extraction found no embedded text")
    markdown = "\n\n".join(block.text for block in blocks)
    return blocks, markdown


def _blocks_from_docling(data: dict[str, Any], fallback: str) -> list[ExtractedBlock]:
    blocks: list[ExtractedBlock] = []
    for item in data.get("texts", []):
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        page_number = None
        provenance = item.get("prov") or []
        if provenance and isinstance(provenance[0], dict):
            raw_page = provenance[0].get("page_no")
            if isinstance(raw_page, int):
                page_number = raw_page
        blocks.append(ExtractedBlock(text=text, page_number=page_number, block_index=len(blocks)))
    if blocks:
        return blocks
    return [ExtractedBlock(text=fallback, page_number=None, block_index=0)]
