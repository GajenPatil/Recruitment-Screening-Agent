from typing import Any, Protocol


class Embedder(Protocol):
    @property
    def dimension(self) -> int: ...

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str, *, local_files_only: bool = False) -> None:
        self.model_name = model_name
        self.local_files_only = local_files_only
        self._model: Any | None = None

    def _get_model(self) -> Any:
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as error:
                raise RuntimeError("Install the project with the rag extra") from error
            self._model = SentenceTransformer(
                self.model_name, local_files_only=self.local_files_only
            )
        return self._model

    @property
    def dimension(self) -> int:
        value = self._get_model().get_sentence_embedding_dimension()
        if value is None:
            raise RuntimeError("Embedding model did not report its vector dimension")
        return int(value)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = self._get_model().encode_document(
            texts, normalize_embeddings=True, show_progress_bar=False
        )
        return [[float(value) for value in vector] for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        vector = self._get_model().encode_query(
            text, normalize_embeddings=True, show_progress_bar=False
        )
        return [float(value) for value in vector]
