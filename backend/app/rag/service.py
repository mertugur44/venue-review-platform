from sqlalchemy.orm import Session

from app.rag.embeddings import EmbeddingProvider, validate_dimensions
from app.rag.repository import SemanticHit, search_chunks


def semantic_search(
    db: Session,
    provider: EmbeddingProvider,
    query: str,
    *,
    district: str | None = None,
    category: str | None = None,
    limit: int = 20,
    max_distance: float | None = None,
) -> list[SemanticHit]:
    query = query.strip()
    if not query:
        raise ValueError("Semantic search requires a query")
    dimensions = provider.dimensions
    validate_dimensions(dimensions)
    embedding = provider.embed_query(query)
    if len(embedding) != dimensions:
        raise ValueError("Query embedding does not match the provider dimensions")
    return search_chunks(
        db,
        embedding,
        model_id=provider.model_id,
        district=district.strip() if district is not None else None,
        category=category.strip() if category is not None else None,
        limit=limit,
        max_distance=max_distance,
    )
