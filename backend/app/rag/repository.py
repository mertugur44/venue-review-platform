from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from hashlib import sha256

from pgvector import Vector
from sqlalchemy import and_, case, func, literal, literal_column, or_, select, union_all
from sqlalchemy.orm import Session

from app.models import Place, Review, ReviewChunk, Visit
from app.place_queries import place_filter_conditions, public_fields
from app.rag.embeddings import normalize_embedding, validate_dimensions
from app.venue_scores import ScoreDimension


MAX_SNIPPET_LENGTH = 320


@dataclass(frozen=True, slots=True)
class PlaceEvidence:
    review_id: int | None
    source_fingerprint: bytes | None
    source_field: str
    place_id: int
    place_name: str
    content: str
    district: str
    category: str
    rating: Decimal
    scores: dict[ScoreDimension, Decimal] = field(default_factory=dict, kw_only=True)

    @property
    def place_url(self) -> str:
        return f"/mekanlar/{self.place_id}"


@dataclass(frozen=True, slots=True)
class SemanticHit(PlaceEvidence):
    chunk_id: int
    cosine_distance: float


def _place_evidence_columns():
    return (
        Place.id.label("place_id"),
        Place.name.label("place_name"),
        Place.district,
        Place.category,
        Place.overall_rating.label("rating"),
    )


def _fingerprint_sql(source):
    return func.sha256(func.convert_to(source, literal_column("'UTF8'")))


def _live_sources(*, district: str | None, category: str | None, place_ids: Sequence[int] | None,
                  min_rating: Decimal | None = None, score_filters: Mapping[ScoreDimension, float] | None = None,
                  exact_scores: frozenset[ScoreDimension] = frozenset()):
    filters = (*public_fields, *place_filter_conditions(
        district=district, category=category, place_ids=place_ids, min_rating=min_rating, score_filters=score_filters, exact_scores=exact_scores,
    ))
    current = select(
        *_place_evidence_columns(), literal("short_review").label("source_field"),
        Place.short_review.label("content"), literal(None).label("review_id"),
        _fingerprint_sql(Place.short_review).label("source_fingerprint"),
    ).where(*filters)
    historical = select(
        *_place_evidence_columns(), literal("body").label("source_field"),
        Review.body.label("content"), Review.id.label("review_id"),
        _fingerprint_sql(Review.body).label("source_fingerprint"),
    ).select_from(Place).join(Visit).join(Review).where(*filters)
    return union_all(current, historical).subquery()


def live_place_sources(
    db: Session, *, district: str | None, category: str | None,
    place_ids: Sequence[int] | None, limit: int, max_content_length: int, min_rating: Decimal | None = None,
    score_filters: Mapping[ScoreDimension, float] | None = None,
    exact_scores: frozenset[ScoreDimension] = frozenset(),
    allow_review_prefix: bool = False,
) -> list[PlaceEvidence]:
    """Read current excerpts without relying on the vector index."""
    sources = _live_sources(district=district, category=category, place_ids=place_ids, min_rating=min_rating,
                            score_filters=score_filters, exact_scores=exact_scores)
    content = sources.c.content
    if allow_review_prefix:
        content = func.left(content, max_content_length).label("content")
    statement = (
        select(*(content if column.key == "content" else column for column in sources.c)).distinct(sources.c.place_id)
        .where(content.op("~")("[^[:space:]]"), func.char_length(content) <= max_content_length)
        .order_by(sources.c.place_id, sources.c.review_id.desc().nulls_last())
        .limit(limit)
    )
    return [PlaceEvidence(**row) for row in db.execute(statement).mappings()]


def revalidate_place_sources(
    db: Session, evidence: Sequence[PlaceEvidence], *, district: str | None, category: str | None,
    min_rating: Decimal | None = None,
    score_filters: Mapping[ScoreDimension, float] | None = None,
    exact_scores: frozenset[ScoreDimension] = frozenset(),
) -> list[PlaceEvidence]:
    """Refresh metadata and discard sources that changed while the model was running."""
    sources = _live_sources(district=district, category=category, place_ids=[item.place_id for item in evidence],
                            min_rating=min_rating, score_filters=score_filters, exact_scores=exact_scores)
    statement = select(sources).where(or_(*(
        and_(
            sources.c.place_id == item.place_id,
            sources.c.review_id == item.review_id,
            sources.c.source_fingerprint == item.source_fingerprint,
            func.strpos(sources.c.content, item.content) > 0,
        )
        for item in evidence
    )))
    current = {
        (row["place_id"], row["review_id"]): PlaceEvidence(**row)
        for row in db.execute(statement).mappings()
    }
    return [
        replace(live, content=item.content)
        for item in evidence
        if (live := current.get((item.place_id, item.review_id))) is not None
    ]


def metadata_place_sources(
    db: Session, *, district: str | None, category: str | None, place_ids: Sequence[int] | None,
    min_rating: Decimal | None, limit: int, score_filters: Mapping[ScoreDimension, float] | None = None,
    exact_scores: frozenset[ScoreDimension] = frozenset(),
    group_by_category: bool = False,
    include_scores: Sequence[ScoreDimension] = (),
) -> list[PlaceEvidence]:
    score_columns = [getattr(Place, dimension) for dimension in (score_filters or {})]
    selected_scores = tuple(dict.fromkeys([*(score_filters or {}), *include_scores]))
    order = [Place.overall_rating.desc(), Place.id]
    if score_columns:
        order.insert(0, sum(score_columns).desc())
    candidates = select(*_place_evidence_columns(), *(getattr(Place, dimension) for dimension in selected_scores)).where(
        *public_fields, *place_filter_conditions(
            district=district, category=category, place_ids=place_ids, min_rating=min_rating, score_filters=score_filters, exact_scores=exact_scores,
        ),
    )
    if group_by_category:
        ranked = candidates.add_columns(
            func.row_number().over(partition_by=Place.category, order_by=order).label("category_rank"),
            func.row_number().over(order_by=order).label("venue_rank"),
        ).subquery()
        statement = select(ranked).where(ranked.c.category_rank == 1).order_by(ranked.c.venue_rank).limit(limit)
    else:
        statement = candidates.order_by(*order).limit(limit)

    return [
        PlaceEvidence(
            review_id=None, source_fingerprint=None, source_field="metadata", content="",
            scores={dimension: row[dimension] for dimension in selected_scores if row[dimension] is not None},
            **{name: row[name] for name in ("place_id", "place_name", "district", "category", "rating")},
        )
        for row in db.execute(statement).mappings()
    ]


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
    limit: int | None = 20,
    max_distance: float | None = None,
    place_ids: Sequence[int] | None = None,
    distinct_places: bool = False,
    max_content_length: int | None = None,
    min_rating: Decimal | None = None,
    score_filters: Mapping[ScoreDimension, float] | None = None,
    exact_scores: frozenset[ScoreDimension] = frozenset(),
) -> list[SemanticHit]:
    if not model_id.strip():
        raise ValueError("Embedding model ID is required")
    if limit is None and not place_ids:
        raise ValueError("Unlimited evidence search requires a venue scope")
    if limit is not None and not 1 <= limit <= 100:
        raise ValueError("Search limit must be between 1 and 100")
    if max_distance is not None and not 0 <= max_distance <= 2:
        raise ValueError("Maximum cosine distance must be between 0 and 2")

    vector = Vector(normalize_embedding(query_embedding))

    source = case(
        (ReviewChunk.source_field == "short_review", Place.short_review),
        else_=Review.body,
    )
    live_fingerprint = _fingerprint_sql(source)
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
    content_filters = [ReviewChunk.content.op("~")("[^[:space:]]")]
    if max_content_length is not None:
        content_filters.append(func.char_length(ReviewChunk.content) <= max_content_length)
    candidates = (
        select(
            ReviewChunk.id.label("chunk_id"),
            ReviewChunk.review_id,
            ReviewChunk.source_fingerprint,
            func.coalesce(ReviewChunk.source_field, "body").label("source_field"),
            *_place_evidence_columns(),
            ReviewChunk.content,
            distance,
        )
        .select_from(ReviewChunk)
        .outerjoin(Review, Review.id == ReviewChunk.review_id)
        .outerjoin(Visit, Visit.id == Review.visit_id)
        .join(Place, Place.id == func.coalesce(ReviewChunk.place_id, Visit.place_id))
        .where(
            *public_fields,
            *place_filter_conditions(district=district, category=category, place_ids=place_ids,
                                     min_rating=min_rating, score_filters=score_filters, exact_scores=exact_scores),
            same_model,
            *content_filters,
            ReviewChunk.source_fingerprint == live_fingerprint,
            func.strpos(source, ReviewChunk.content) > 0,
        )
        .subquery()
    )
    rank = candidates.c.cosine_distance
    statement = select(candidates).where(rank.between(0, 2 if max_distance is None else max_distance))
    if distinct_places:
        best = statement.distinct(candidates.c.place_id).order_by(
            candidates.c.place_id, rank, candidates.c.chunk_id,
        ).subquery()
        statement = select(best).order_by(best.c.cosine_distance, best.c.chunk_id)
    else:
        statement = statement.order_by(rank, candidates.c.chunk_id)
    statement = statement.limit(limit)
    return [SemanticHit(**row) for row in db.execute(statement).mappings()]
