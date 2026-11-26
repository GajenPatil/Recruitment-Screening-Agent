import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

from recruitment_agent.ingestion.types import DocumentKind


class UploadValidationError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ArchiveResume:
    filename: str
    content: bytes


def expand_resume_zip(
    filename: str, content: bytes, max_file_bytes: int, *, max_files: int = 100
) -> list[ArchiveResume]:
    if Path(filename).suffix.casefold() != ".zip":
        raise UploadValidationError("unsupported_type", "The archive must be a ZIP file")
    if not content:
        raise UploadValidationError("empty_file", "The uploaded ZIP file is empty")
    if len(content) > max_file_bytes:
        raise UploadValidationError("file_too_large", "The uploaded ZIP exceeds the size limit")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = [entry for entry in archive.infolist() if not entry.is_dir()]
            if not entries:
                raise UploadValidationError("empty_archive", "The ZIP contains no resumes")
            if len(entries) > max_files:
                raise UploadValidationError(
                    "too_many_files", f"A ZIP can contain at most {max_files} resumes"
                )
            resumes: list[ArchiveResume] = []
            for entry in entries:
                path = Path(entry.filename.replace("\\", "/"))
                if path.is_absolute() or ".." in path.parts:
                    raise UploadValidationError(
                        "unsafe_archive_path", "The ZIP contains an unsafe file path"
                    )
                if path.suffix.casefold() not in {".pdf", ".docx"}:
                    raise UploadValidationError(
                        "unsupported_archive_entry",
                        "ZIP files may contain only PDF and DOCX resumes",
                    )
                if entry.file_size > max_file_bytes:
                    raise UploadValidationError(
                        "file_too_large", f"{path.name} exceeds the size limit"
                    )
                extracted = archive.read(entry)
                validate_resume_upload(path.name, extracted, max_file_bytes)
                resumes.append(ArchiveResume(filename=path.name, content=extracted))
            return resumes
    except UploadValidationError:
        raise
    except (zipfile.BadZipFile, OSError, RuntimeError) as error:
        raise UploadValidationError("invalid_zip", "The uploaded ZIP is invalid") from error


def validate_resume_upload(filename: str, content: bytes, max_bytes: int) -> DocumentKind:
    if not filename or not Path(filename).name:
        raise UploadValidationError("missing_filename", "A filename is required")
    if not content:
        raise UploadValidationError("empty_file", "The uploaded file is empty")
    if len(content) > max_bytes:
        raise UploadValidationError("file_too_large", "The uploaded file exceeds the size limit")

    extension = Path(filename).suffix.casefold()
    if extension == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise UploadValidationError("mime_mismatch", "The file is not a valid PDF")
        return DocumentKind.PDF
    if extension == ".docx":
        if not _is_docx(content):
            raise UploadValidationError("mime_mismatch", "The file is not a valid DOCX")
        return DocumentKind.DOCX
    raise UploadValidationError("unsupported_type", "Only PDF and DOCX resumes are supported")


def _is_docx(content: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            names = set(archive.namelist())
            return "[Content_Types].xml" in names and "word/document.xml" in names
    except (zipfile.BadZipFile, OSError):
        return False
