from recruitment_agent.rag.embedding import Embedder
from recruitment_agent.rag.rerank import Reranker
from recruitment_agent.rag.store import VectorStore
from recruitment_agent.rag.types import EvidenceChunk, RetrievalHit


class RetrievalService:
    """Index resume passages as vectors and rerank the closest matches for screening."""

    def __init__(self, embedder: Embedder, store: VectorStore, reranker: Reranker) -> None:
        self.embedder = embedder
        self.store = store
        self.reranker = reranker

    def index(self, chunks: list[EvidenceChunk]) -> None:
        if not chunks:
            return
        self.store.ensure_collection(self.embedder.dimension)
        self.store.upsert(chunks, self.embedder.embed_documents([chunk.text for chunk in chunks]))

    def search(
        self,
        query: str,
        *,
        limit: int = 5,
        retrieval_limit: int = 20,
        candidate_ids: list[str] | None = None,
    ) -> list[RetrievalHit]:
        if not query.strip():
            raise ValueError("Search query cannot be blank")
        hits = self.store.search(
            self.embedder.embed_query(query),
            limit=max(limit, retrieval_limit),
            candidate_ids=candidate_ids,
        )
        return self.reranker.rerank(query, hits, limit)
