import uuid

from recruitment_agent.ingestion.types import ExtractedBlock
from recruitment_agent.rag.types import EvidenceChunk


def chunk_blocks(
    *,
    candidate_id: uuid.UUID,
    document_id: uuid.UUID,
    blocks: list[ExtractedBlock],
    max_words: int = 180,
    overlap_words: int = 30,
) -> list[EvidenceChunk]:
    if overlap_words >= max_words:
        raise ValueError("overlap_words must be smaller than max_words")
    chunks: list[EvidenceChunk] = []
    for block in blocks:
        words = block.text.split()
        start = 0
        while start < len(words):
            end = min(len(words), start + max_words)
            text = " ".join(words[start:end]).strip()
            if text:
                chunks.append(
                    EvidenceChunk(
                        id=uuid.uuid5(
                            uuid.NAMESPACE_URL,
                            f"{document_id}:{block.block_index}:{start}:{end}",
                        ),
                        candidate_id=candidate_id,
                        document_id=document_id,
                        text=text,
                        page_number=block.page_number,
                        source_block_start=block.block_index,
                        source_block_end=block.block_index,
                        chunk_index=len(chunks),
                    )
                )
            if end == len(words):
                break
            start = end - overlap_words
    return chunks
