import inspect
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from time import perf_counter

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.rag.embeddings import EmbeddingProvider, validate_dimensions
from app.rag.repository import SemanticHit, search_chunks
from app.venue_scores import ScoreDimension


def _accepts_timeout(fn: Callable) -> bool:
    try:
        parameters = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return "timeout" in parameters or any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()
    )


def _apply_statement_timeout(db: Session, remaining: float) -> None:
    if remaining <= 0:
        raise TimeoutError("Semantic search deadline exhausted before database query")
    bind = getattr(db, "bind", None)
    if bind is not None and getattr(getattr(bind, "dialect", None), "name", None) == "postgresql":
        db.execute(
            text("SELECT set_config('statement_timeout', :timeout, true)"),
            {"timeout": f"{max(1, int(remaining * 1000))}ms"},
        )


def embed_search_query(provider: EmbeddingProvider, query: str, *, timeout: float | None = None) -> Sequence[float]:
    query = query.strip()
    if not query:
        raise ValueError("Semantic search requires a query")
    dimensions = provider.dimensions
    validate_dimensions(dimensions)
    if timeout is not None:
        if timeout <= 0:
            raise TimeoutError("Semantic search deadline exhausted before embedding")
        if _accepts_timeout(provider.embed_query):
            embedding = provider.embed_query(query, timeout=timeout)
        else:
            embedding = provider.embed_query(query)
    else:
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
    timeout: float | None = None,
    deadline: float | None = None,
    clock: Callable[[], float] = perf_counter,
    check_cancelled: Callable[[str], None] | None = None,
) -> list[SemanticHit]:
    if check_cancelled is not None:
        check_cancelled("before_embedding")
    embed_timeout = timeout
    if deadline is not None:
        remaining = deadline - clock()
        if remaining <= 0:
            raise TimeoutError("Semantic search deadline exhausted before embedding")
        embed_timeout = min(remaining, timeout) if timeout is not None else remaining
    vector = embed_search_query(provider, query, timeout=embed_timeout)
    if check_cancelled is not None:
        check_cancelled("after_embedding")
    if deadline is not None:
        _apply_statement_timeout(db, deadline - clock())
    return search_chunks(
        db,
        vector,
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
