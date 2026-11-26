import uuid

from pydantic import BaseModel, Field


class EvidenceChunk(BaseModel):
    id: uuid.UUID
    candidate_id: uuid.UUID
    document_id: uuid.UUID
    text: str = Field(min_length=1)
    page_number: int | None = Field(default=None, ge=1)
    source_block_start: int = Field(ge=0)
    source_block_end: int = Field(ge=0)
    chunk_index: int = Field(ge=0)


class RetrievalHit(BaseModel):
    chunk: EvidenceChunk
    retrieval_score: float
    rerank_score: float | None = None


class RetrievalMetrics(BaseModel):
    recall_at_k: float = Field(ge=0, le=1)
    mean_reciprocal_rank: float = Field(ge=0, le=1)
    query_count: int = Field(ge=0)
