import uuid

import pytest
from recruitment_agent.ingestion.types import ExtractedBlock
from recruitment_agent.rag.chunking import chunk_blocks


def test_chunking_preserves_page_and_overlap() -> None:
    words = [f"word{index}" for index in range(12)]
    chunks = chunk_blocks(
        candidate_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        blocks=[ExtractedBlock(text=" ".join(words), page_number=3, block_index=4)],
        max_words=5,
        overlap_words=2,
    )
    assert len(chunks) == 4
    assert all(chunk.page_number == 3 for chunk in chunks)
    assert chunks[0].text.split()[-2:] == chunks[1].text.split()[:2]
    assert chunks[0].source_block_start == 4


def test_chunk_ids_are_reproducible() -> None:
    candidate_id = uuid.uuid4()
    document_id = uuid.uuid4()
    blocks = [ExtractedBlock(text="Python FastAPI PostgreSQL", page_number=1, block_index=0)]
    first = chunk_blocks(candidate_id=candidate_id, document_id=document_id, blocks=blocks)
    second = chunk_blocks(candidate_id=candidate_id, document_id=document_id, blocks=blocks)
    assert first[0].id == second[0].id


def test_overlap_must_be_smaller_than_chunk() -> None:
    with pytest.raises(ValueError, match="overlap"):
        chunk_blocks(
            candidate_id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            blocks=[],
            max_words=10,
            overlap_words=10,
        )
