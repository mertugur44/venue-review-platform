from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256

from pgvector import Vector
from sqlalchemy import and_, case, func, literal_column, select
from sqlalchemy.orm import Session

from app.models import Place, Review, ReviewChunk, Visit
from app.place_queries import place_filter_conditions, public_fields
from app.rag.embeddings import normalize_embedding, validate_dimensions


@dataclass(frozen=True, slots=True)
class SemanticHit:
    chunk_id: int
    review_id: int | None
    source_field: str
    place_id: int
    place_name: str
    content: str
    cosine_distance: float

    @property
    def place_url(self) -> str:
        return f"/mekanlar/{self.place_id}"


def source_fingerprint(source_text: str) -> bytes:
    return sha256(source_text.encode("utf-8")).digest()


def store_chunk_embedding(
    chunk: ReviewChunk,
    embedding: Sequence[float],
    *,
    model_id: str,
    dimensions: int,
    source_text: str,
) -> None:
    """Set embedding fields together using the full source snapshot used for chunking."""
    validate_dimensions(dimensions)
    if len(embedding) != dimensions:
        raise ValueError("Chunk embedding does not match the provider dimensions")
    if not model_id.strip():
        raise ValueError("Embedding model ID is required")
    if not chunk.content.strip() or chunk.content not in source_text:
        raise ValueError("Chunk content must be a non-blank excerpt of the source snapshot")
    normalized = normalize_embedding(embedding)
    fingerprint = source_fingerprint(source_text)
    chunk.embedding = normalized
    chunk.embedding_model = model_id
    chunk.source_fingerprint = fingerprint


def search_chunks(
    db: Session,
    query_embedding: Sequence[float],
    *,
    model_id: str,
    district: str | None = None,
    category: str | None = None,
    limit: int = 20,
    max_distance: float | None = None,
) -> list[SemanticHit]:
    if not model_id.strip():
        raise ValueError("Embedding model ID is required")
    if not 1 <= limit <= 100:
        raise ValueError("Search limit must be between 1 and 100")
    if max_distance is not None and not 0 <= max_distance <= 2:
        raise ValueError("Maximum cosine distance must be between 0 and 2")

    vector = Vector(normalize_embedding(query_embedding))

    source = case(
        (ReviewChunk.source_field == "short_review", Place.short_review),
        else_=Review.body,
    )
    live_fingerprint = func.sha256(func.convert_to(source, literal_column("'UTF8'")))
    embedding = ReviewChunk.embedding
    normalized = func.l2_normalize(embedding, type_=embedding.type)
    same_model = ReviewChunk.embedding_model == model_id
    # CASE guards the distance operator independently of SQL filter evaluation order.
    distance = case(
        (
            and_(
                same_model,
                func.vector_dims(embedding) == vector.dimensions(),
                func.vector_norm(embedding) > 0,
            ),
            normalized.cosine_distance(vector),
        ),
    ).label("cosine_distance")
    candidates = (
        select(
            ReviewChunk.id.label("chunk_id"),
            ReviewChunk.review_id,
            func.coalesce(ReviewChunk.source_field, "body").label("source_field"),
            Place.id.label("place_id"),
            Place.name.label("place_name"),
            ReviewChunk.content,
            distance,
        )
        .select_from(ReviewChunk)
        .outerjoin(Review, Review.id == ReviewChunk.review_id)
        .outerjoin(Visit, Visit.id == Review.visit_id)
        .join(Place, Place.id == func.coalesce(ReviewChunk.place_id, Visit.place_id))
        .where(
            *public_fields,
            *place_filter_conditions(district=district, category=category),
            same_model,
            ReviewChunk.content.op("~")("[^[:space:]]"),
            ReviewChunk.source_fingerprint == live_fingerprint,
            func.strpos(source, ReviewChunk.content) > 0,
        )
        .subquery()
    )
    rank = candidates.c.cosine_distance
    statement = (
        select(candidates)
        .where(rank.between(0, 2 if max_distance is None else max_distance))
        .order_by(rank, candidates.c.chunk_id)
        .limit(limit)
    )
    return [SemanticHit(**row) for row in db.execute(statement).mappings()]
