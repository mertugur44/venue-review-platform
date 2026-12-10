from collections.abc import Mapping, Sequence
from decimal import Decimal

from sqlalchemy.orm import Session

from app.rag.embeddings import EmbeddingProvider, validate_dimensions
from app.rag.repository import SemanticHit, search_chunks
from app.venue_scores import ScoreDimension


def embed_search_query(provider: EmbeddingProvider, query: str) -> Sequence[float]:
    query = query.strip()
    if not query:
        raise ValueError("Semantic search requires a query")
    dimensions = provider.dimensions
    validate_dimensions(dimensions)
    embedding = provider.embed_query(query)
    if len(embedding) != dimensions:
        raise ValueError("Query embedding does not match the provider dimensions")
    return embedding


def semantic_search(
    db: Session,
    provider: EmbeddingProvider,
    query: str,
    *,
    district: str | None = None,
    category: str | None = None,
    limit: int | None = 20,
    max_distance: float | None = None,
    place_ids: Sequence[int] | None = None,
    distinct_places: bool = False,
    max_content_length: int | None = None,
    min_rating: Decimal | None = None,
    score_filters: Mapping[ScoreDimension, float] | None = None,
    exact_scores: frozenset[ScoreDimension] = frozenset(),
) -> list[SemanticHit]:
    return search_chunks(
        db,
        embed_search_query(provider, query),
        model_id=provider.model_id,
        district=district.strip() if district is not None else None,
        category=category.strip() if category is not None else None,
        limit=limit,
        max_distance=max_distance,
        place_ids=place_ids,
        distinct_places=distinct_places,
        max_content_length=max_content_length,
        min_rating=min_rating,
        score_filters=score_filters,
        exact_scores=exact_scores,
    )
