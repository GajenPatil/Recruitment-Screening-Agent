from pathlib import Path

from docx import Document
from recruitment_agent.ingestion.extractor import DoclingExtractor, _blocks_from_docling


def test_maps_docling_text_provenance() -> None:
    blocks = _blocks_from_docling(
        {
            "texts": [
                {"text": "Python developer", "prov": [{"page_no": 1}]},
                {"text": "FastAPI", "prov": [{"page_no": 2}]},
            ]
        },
        "fallback",
    )
    assert [block.page_number for block in blocks] == [1, 2]
    assert [block.block_index for block in blocks] == [0, 1]


def test_uses_markdown_fallback_when_structured_blocks_are_empty() -> None:
    blocks = _blocks_from_docling({}, "Candidate profile")
    assert blocks[0].text == "Candidate profile"
    assert blocks[0].page_number is None


def test_uses_offline_docx_fallback_when_docling_is_unavailable(
    tmp_path: Path, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "resume.docx"
    document = Document()
    document.add_paragraph("Python and FastAPI delivery")
    document.save(source)
    extractor = DoclingExtractor()

    def unavailable():  # type: ignore[no-untyped-def]
        raise RuntimeError("models offline")

    monkeypatch.setattr(extractor, "_get_converter", unavailable)
    result = extractor.extract(source)
    assert result.blocks[0].text == "Python and FastAPI delivery"
    assert result.used_ocr is False
    assert "offline embedded-text" in result.warnings[0]
