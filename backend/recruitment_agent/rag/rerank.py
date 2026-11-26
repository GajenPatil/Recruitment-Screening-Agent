from typing import Any, Protocol

from recruitment_agent.rag.types import RetrievalHit


class Reranker(Protocol):
    def rerank(self, query: str, hits: list[RetrievalHit], limit: int) -> list[RetrievalHit]: ...


class LexicalReranker:
    def rerank(self, query: str, hits: list[RetrievalHit], limit: int) -> list[RetrievalHit]:
        query_terms = set(query.casefold().split())
        for hit in hits:
            terms = set(hit.chunk.text.casefold().split())
            hit.rerank_score = len(query_terms & terms) / max(1, len(query_terms))
        return sorted(
            hits,
            key=lambda hit: (hit.rerank_score or 0.0, hit.retrieval_score),
            reverse=True,
        )[:limit]


class CrossEncoderReranker:
    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model: Any | None = None

    def rerank(self, query: str, hits: list[RetrievalHit], limit: int) -> list[RetrievalHit]:
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name)
        scores = self._model.predict([(query, hit.chunk.text) for hit in hits])
        for hit, score in zip(hits, scores, strict=True):
            hit.rerank_score = float(score)
        return sorted(hits, key=lambda hit: hit.rerank_score or 0.0, reverse=True)[:limit]
