import io
import zipfile

import pytest
from recruitment_agent.ingestion.types import DocumentKind
from recruitment_agent.ingestion.validation import UploadValidationError, validate_resume_upload


def make_docx() -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types />")
        archive.writestr("word/document.xml", "<document />")
    return stream.getvalue()


@pytest.mark.parametrize(
    ("filename", "content", "code"),
    [
        ("resume.pdf", b"", "empty_file"),
        ("resume.txt", b"hello", "unsupported_type"),
        ("resume.pdf", b"not a pdf", "mime_mismatch"),
        ("resume.docx", b"PK invalid", "mime_mismatch"),
        ("resume.exe", b"MZ", "unsupported_type"),
    ],
)
def test_rejects_invalid_uploads(filename: str, content: bytes, code: str) -> None:
    with pytest.raises(UploadValidationError) as raised:
        validate_resume_upload(filename, content, max_bytes=1024)
    assert raised.value.code == code


def test_rejects_oversized_upload() -> None:
    with pytest.raises(UploadValidationError) as raised:
        validate_resume_upload("resume.pdf", b"%PDF-" + b"x" * 100, max_bytes=20)
    assert raised.value.code == "file_too_large"


def test_accepts_pdf_signature() -> None:
    assert validate_resume_upload("resume.PDF", b"%PDF-1.7\n", 1024) is DocumentKind.PDF


def test_accepts_docx_container() -> None:
    assert validate_resume_upload("resume.docx", make_docx(), 4096) is DocumentKind.DOCX
