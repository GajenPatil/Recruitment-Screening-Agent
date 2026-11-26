from pathlib import Path

import pytest
from recruitment_agent.ingestion.storage import LocalDocumentStorage
from recruitment_agent.ingestion.types import DocumentKind


def test_storage_normalizes_filename_and_preserves_content(tmp_path: Path) -> None:
    storage = LocalDocumentStorage(tmp_path)
    stored = storage.save(
        filename="../Gajen Resume (final).pdf",
        content=b"%PDF-test",
        kind=DocumentKind.PDF,
    )
    target = storage.resolve(stored.storage_key)
    assert target.read_bytes() == b"%PDF-test"
    assert ".." not in stored.storage_key
    assert stored.sha256


def test_storage_rejects_escape_key(tmp_path: Path) -> None:
    storage = LocalDocumentStorage(tmp_path)
    with pytest.raises(ValueError, match="escaped"):
        storage.resolve("../../outside.pdf")
