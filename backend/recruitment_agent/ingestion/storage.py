import hashlib
import re
import shutil
import uuid
from pathlib import Path

from recruitment_agent.ingestion.types import DocumentKind, StoredDocument

_SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")


class LocalDocumentStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, *, filename: str, content: bytes, kind: DocumentKind) -> StoredDocument:
        document_id = str(uuid.uuid4())
        digest = hashlib.sha256(content).hexdigest()
        safe_name = _SAFE_FILENAME.sub("_", Path(filename).name).strip("._") or f"resume.{kind}"
        relative = Path(digest[:2]) / document_id / safe_name
        target = (self.root / relative).resolve()
        if self.root not in target.parents:
            raise ValueError("Resolved storage path escaped the configured root")
        target.parent.mkdir(parents=True, exist_ok=False)
        target.write_bytes(content)
        return StoredDocument(
            document_id=document_id,
            sha256=digest,
            kind=kind,
            original_filename=Path(filename).name,
            storage_key=relative.as_posix(),
            size_bytes=len(content),
        )

    def resolve(self, storage_key: str) -> Path:
        target = (self.root / storage_key).resolve()
        if self.root not in target.parents:
            raise ValueError("Storage key escaped the configured root")
        return target

    def delete(self, storage_key: str) -> None:
        target = self.resolve(storage_key)
        if target.exists():
            target.unlink()
        document_directory = target.parent
        if document_directory != self.root and self.root in document_directory.parents:
            shutil.rmtree(document_directory, ignore_errors=True)
