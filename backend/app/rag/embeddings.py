import math
from collections.abc import Callable, Sequence
from typing import Protocol


PGVECTOR_MAX_DIMENSIONS = 16_000


def validate_dimensions(dimensions: int) -> None:
    if type(dimensions) is not int or not 1 <= dimensions <= PGVECTOR_MAX_DIMENSIONS:
        raise ValueError(f"Embedding dimensions must be an integer between 1 and {PGVECTOR_MAX_DIMENSIONS}")


def normalize_embedding(embedding: Sequence[float]) -> list[float]:
    validate_dimensions(len(embedding))
    if not all(map(math.isfinite, embedding)):
        raise ValueError("Embedding must contain only finite values")
    # Scaling first keeps the norm computable even for extremely large or small inputs.
    scale = max(map(abs, embedding))
    if not scale:
        raise ValueError("Embedding must be non-zero")
    scaled = [value / scale for value in embedding]
    norm = math.hypot(*scaled)
    return [value / norm for value in scaled]


class EmbeddingProvider(Protocol):
    """Interface for a retrieval embedding model."""

    @property
    def model_id(self) -> str:
        """Stable ID for model weights, revision, and embedding configuration."""
        ...

    @property
    def dimensions(self) -> int:
        ...

    def embed_query(self, text: str) -> Sequence[float]:
        ...

    def embed_documents(self, texts: Sequence[str]) -> Sequence[Sequence[float]]:
        """Embed passages in input order using the model's document configuration."""
        ...


class IndexEmbeddingProvider(EmbeddingProvider, Protocol):
    def document_fits(self, text: str) -> bool: ...


EmbeddingLoader = Callable[[], EmbeddingProvider]
