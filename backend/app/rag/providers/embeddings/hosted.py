import json
from collections.abc import Sequence
from hashlib import sha256

from app.rag.embeddings import normalize_embedding, validate_dimensions
from app.rag.providers.http import JsonEndpoint


BATCH_SIZE = 8
MAX_RESPONSE_BYTES = 8 * 1024 * 1024


class HostedEmbeddingProvider:
    def __init__(
        self, endpoint: JsonEndpoint, model: str, dimensions: int, *, revision: str = "",
        query_prefix: str = "", document_prefix: str = "", max_input_bytes: int = 8192,
    ):
        validate_dimensions(dimensions)
        if not model or max_input_bytes < 1:
            raise ValueError("Hosted embeddings require a model and a positive input byte limit")
        self._endpoint = endpoint
        self._model = model
        self._query_prefix = query_prefix
        self._document_prefix = document_prefix
        self._max_input_bytes = max_input_bytes
        self.dimensions = dimensions
        config = [endpoint.base_url, model, revision, dimensions, query_prefix, document_prefix, max_input_bytes]
        self.model_id = f"hosted:{sha256(json.dumps(config).encode()).hexdigest()}"

    def document_fits(self, text: str) -> bool:
        return self._fits(self._document_prefix + text)

    def embed_query(self, text: str) -> list[float]:
        vector, = self._embed([self._query_prefix + text])
        return vector

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [
            vector
            for start in range(0, len(texts), BATCH_SIZE)
            for vector in self._embed([self._document_prefix + text for text in texts[start:start + BATCH_SIZE]])
        ]

    def _fits(self, text: str) -> bool:
        return len(text.encode()) <= self._max_input_bytes

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not all(map(self._fits, texts)):
            raise ValueError("Hosted embedding input exceeded the byte limit")
        result = self._endpoint.post("/embeddings", {
            "model": self._model, "input": texts, "encoding_format": "float",
        }, max_bytes=MAX_RESPONSE_BYTES)
        rows = result.get("data")
        if not isinstance(rows, list) or len(rows) != len(texts):
            raise ValueError("Hosted provider returned an unexpected number of embeddings")
        vectors = {}
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Invalid hosted embedding entry")
            index, vector = row.get("index"), row.get("embedding")
            if type(index) is not int or index not in range(len(texts)) or index in vectors:
                raise ValueError("Invalid hosted embedding index")
            if (
                not isinstance(vector, list) or len(vector) != self.dimensions
                or not all(type(value) in (float, int) for value in vector)
            ):
                raise ValueError("Hosted embedding must match the configured vector dimensions")
            vectors[index] = normalize_embedding(vector)
        return [vectors[index] for index in range(len(texts))]
