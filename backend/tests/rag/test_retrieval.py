import uuid

import pytest
from recruitment_agent.rag.evaluation import evaluate_rankings
from recruitment_agent.rag.rerank import LexicalReranker
from recruitment_agent.rag.service import RetrievalService
from recruitment_agent.rag.store import InMemoryVectorStore
from recruitment_agent.rag.types import EvidenceChunk


class KeywordEmbedder:
    vocabulary = ("python", "java", "fastapi")

    @property
    def dimension(self) -> int:
        return len(self.vocabulary)

    def vector(self, text: str) -> list[float]:
        terms = text.casefold().split()
        return [float(terms.count(term)) for term in self.vocabulary]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self.vector(text)


def chunk(candidate_id: uuid.UUID, text: str, index: int) -> EvidenceChunk:
    return EvidenceChunk(
        id=uuid.uuid4(),
        candidate_id=candidate_id,
        document_id=uuid.uuid4(),
        text=text,
        page_number=1,
        source_block_start=index,
        source_block_end=index,
        chunk_index=index,
    )


def test_search_reranks_and_returns_citations() -> None:
    python_candidate = uuid.uuid4()
    java_candidate = uuid.uuid4()
    service = RetrievalService(KeywordEmbedder(), InMemoryVectorStore(), LexicalReranker())
    service.index(
        [
            chunk(python_candidate, "Python FastAPI production services", 0),
            chunk(java_candidate, "Java Spring backend services", 1),
        ]
    )
    hits = service.search("Python FastAPI", limit=1)
    assert hits[0].chunk.candidate_id == python_candidate
    assert hits[0].chunk.page_number == 1
    assert hits[0].rerank_score == 1.0


def test_search_filters_candidate_pool() -> None:
    first = uuid.uuid4()
    second = uuid.uuid4()
    service = RetrievalService(KeywordEmbedder(), InMemoryVectorStore(), LexicalReranker())
    service.index([chunk(first, "Python", 0), chunk(second, "Python FastAPI", 1)])
    hits = service.search("Python", candidate_ids=[str(first)])
    assert {hit.chunk.candidate_id for hit in hits} == {first}


def test_blank_query_is_rejected() -> None:
    service = RetrievalService(KeywordEmbedder(), InMemoryVectorStore(), LexicalReranker())
    with pytest.raises(ValueError, match="blank"):
        service.search("  ")


def test_vector_dimension_mismatch_is_rejected() -> None:
    store = InMemoryVectorStore()
    store.ensure_collection(2)
    with pytest.raises(ValueError, match="dimension"):
        store.upsert([chunk(uuid.uuid4(), "Python", 0)], [[1.0]])


def test_retrieval_metrics_are_calculated_from_rankings() -> None:
    metrics = evaluate_rankings(
        expected_ids=["a", "b", "c"],
        ranked_ids=[["a", "x"], ["x", "b"], ["x", "y"]],
        k=2,
    )
    assert metrics.recall_at_k == pytest.approx(2 / 3)
    assert metrics.mean_reciprocal_rank == pytest.approx(0.5)
    assert metrics.query_count == 3


def test_empty_evaluation_is_explicit() -> None:
    metrics = evaluate_rankings([], [], k=5)
    assert metrics.query_count == 0
    assert metrics.recall_at_k == 0
