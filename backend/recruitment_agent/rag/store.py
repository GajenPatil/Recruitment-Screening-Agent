import math
from typing import Any, Protocol

from recruitment_agent.rag.types import EvidenceChunk, RetrievalHit


class VectorStore(Protocol):
    def ensure_collection(self, dimension: int) -> None: ...

    def upsert(self, chunks: list[EvidenceChunk], vectors: list[list[float]]) -> None: ...

    def search(
        self, vector: list[float], *, limit: int, candidate_ids: list[str] | None = None
    ) -> list[RetrievalHit]: ...


class InMemoryVectorStore:
    def __init__(self) -> None:
        self.dimension: int | None = None
        self._items: dict[str, tuple[EvidenceChunk, list[float]]] = {}

    def ensure_collection(self, dimension: int) -> None:
        if self.dimension is not None and self.dimension != dimension:
            raise ValueError("Vector dimension does not match the collection")
        self.dimension = dimension

    def upsert(self, chunks: list[EvidenceChunk], vectors: list[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("Every chunk must have exactly one vector")
        for chunk, vector in zip(chunks, vectors, strict=True):
            if self.dimension != len(vector):
                raise ValueError("Vector dimension does not match the collection")
            self._items[str(chunk.id)] = (chunk, vector)

    def search(
        self, vector: list[float], *, limit: int, candidate_ids: list[str] | None = None
    ) -> list[RetrievalHit]:
        allowed = set(candidate_ids) if candidate_ids else None
        hits = [
            RetrievalHit(chunk=chunk, retrieval_score=_cosine(vector, item_vector))
            for chunk, item_vector in self._items.values()
            if allowed is None or str(chunk.candidate_id) in allowed
        ]
        return sorted(hits, key=lambda hit: hit.retrieval_score, reverse=True)[:limit]


def _cosine(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    return dot / (left_norm * right_norm) if left_norm and right_norm else 0.0


class QdrantVectorStore:
    def __init__(self, url: str, collection: str, api_key: str | None = None) -> None:
        try:
            from qdrant_client import QdrantClient
        except ImportError as error:
            raise RuntimeError("Install the project with the rag extra") from error
        self.client: Any = QdrantClient(url=url, api_key=api_key)
        self.collection = collection

    def ensure_collection(self, dimension: int) -> None:
        from qdrant_client import models

        if not self.client.collection_exists(self.collection):
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=models.VectorParams(size=dimension, distance=models.Distance.COSINE),
            )

    def upsert(self, chunks: list[EvidenceChunk], vectors: list[list[float]]) -> None:
        from qdrant_client import models

        points = [
            models.PointStruct(
                id=str(chunk.id), vector=vector, payload=chunk.model_dump(mode="json")
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        self.client.upsert(collection_name=self.collection, points=points, wait=True)

    def search(
        self, vector: list[float], *, limit: int, candidate_ids: list[str] | None = None
    ) -> list[RetrievalHit]:
        from qdrant_client import models

        query_filter = None
        if candidate_ids:
            query_filter = models.Filter(
                must=[
                    models.FieldCondition(
                        key="candidate_id", match=models.MatchAny(any=candidate_ids)
                    )
                ]
            )
        response = self.client.query_points(
            collection_name=self.collection,
            query=vector,
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )
        return [
            RetrievalHit(
                chunk=EvidenceChunk.model_validate(point.payload), retrieval_score=point.score
            )
            for point in response.points
            if point.payload is not None
        ]
