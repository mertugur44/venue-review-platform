import asyncio
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass

from sqlalchemy import Connection, and_, delete, func, select
from sqlalchemy.orm import Session

from app.db import application_engine
from app.models import Place, Review, ReviewChunk, Visit
from app.place_queries import public_fields
from app.rag.embeddings import IndexEmbeddingProvider, validate_dimensions
from app.rag.factory import cached_embeddings
from app.rag.repository import MAX_SNIPPET_LENGTH, source_fingerprint, store_chunk_embedding


logger = logging.getLogger(__name__)
INDEX_INTERVAL_SECONDS = 30
SENTENCE_END = re.compile(r"[.!?](?=\s)")


@dataclass(frozen=True)
class Source:
    place_id: int
    review_id: int | None = None
    visit_id: int | None = None

    @property
    def chunk_filter(self):
        return (
            ReviewChunk.place_id == self.place_id
            if self.review_id is None else ReviewChunk.review_id == self.review_id
        )


@dataclass(frozen=True)
class SourceSnapshot:
    text: str | None
    is_public: bool


@dataclass(frozen=True)
class ChunkState:
    id: int
    position: int
    content: str
    fingerprint: bytes | None
    model_id: str | None
    dimensions: int | None
    is_normalized: bool | None


@dataclass
class BackfillResult:
    indexed_chunks: int = 0
    removed_chunks: int = 0
    reused_chunks: int = 0
    failed_sources: int = 0
    changed_sources: int = 0


def _sources(db: Session, place_id: int | None) -> list[Source]:
    places = select(Place.id).order_by(Place.id)
    reviews = (
        select(Visit.place_id, Review.id, Visit.id)
        .join_from(Review, Visit, Review.visit_id == Visit.id)
        .order_by(Visit.place_id, Review.id)
    )
    if place_id is not None:
        places = places.where(Place.id == place_id)
        reviews = reviews.where(Visit.place_id == place_id)
    return [Source(pid) for pid in db.scalars(places)] + [
        Source(*row) for row in db.execute(reviews)
    ]


def _snapshot(db: Session, source: Source, *, lock: bool = False) -> SourceSnapshot | None:
    place = select(Place.short_review, and_(*public_fields)).where(Place.id == source.place_id)
    row = db.execute(place.with_for_update(of=Place) if lock else place).one_or_none()
    if row is None:
        return None
    text, is_public = row
    if source.review_id is not None:
        visit = select(Visit.id).where(Visit.id == source.visit_id, Visit.place_id == source.place_id)
        if db.scalar(visit.with_for_update(of=Visit) if lock else visit) is None:
            return None
        review = select(Review.body).where(Review.id == source.review_id, Review.visit_id == source.visit_id)
        text = db.scalar(review.with_for_update(of=Review) if lock else review)
        if text is None:
            return None
    return SourceSnapshot(text, is_public)


def _chunks(db: Session, source: Source, *, lock: bool = False) -> list[ChunkState]:
    statement = select(
        ReviewChunk.id,
        ReviewChunk.position,
        ReviewChunk.content,
        ReviewChunk.source_fingerprint,
        ReviewChunk.embedding_model,
        func.vector_dims(ReviewChunk.embedding),
        func.abs(func.vector_norm(ReviewChunk.embedding) - 1) <= 1e-5,
    ).where(source.chunk_filter).order_by(ReviewChunk.position)
    if lock:
        statement = statement.with_for_update(of=ReviewChunk)
    return [ChunkState(*row) for row in db.execute(statement)]


def _snippet_chunks(text: str) -> Iterator[str]:
    text = text.strip()
    while len(text) > MAX_SNIPPET_LENGTH:
        # Read one extra character to recognize a sentence ending exactly at the limit.
        window = text[:MAX_SNIPPET_LENGTH + 1]
        end = max((match.end() for match in SENTENCE_END.finditer(window)), default=0)
        if not end:
            end = max((match.start() for match in re.finditer(r"\s+", window)), default=MAX_SNIPPET_LENGTH)
        yield text[:end].rstrip()
        text = text[end:].lstrip()
    if text:
        yield text


def _split_for_tokens(text: str, provider: IndexEmbeddingProvider) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if provider.document_fits(text):
        return [text]
    midpoint = len(text) // 2
    if not midpoint:
        raise ValueError("A single source character exceeds the model input token limit")
    # Keep short sources intact and prefer a nearby text boundary for long ones.
    boundary = max(text.rfind(char, max(1, midpoint // 2), midpoint + 1) for char in (" ", "\n", "\t"))
    split_at = boundary if boundary > 0 else midpoint
    return _split_for_tokens(text[:split_at], provider) + _split_for_tokens(text[split_at:], provider)


def _split(text: str, provider: IndexEmbeddingProvider) -> list[str]:
    return [part for chunk in _snippet_chunks(text) for part in _split_for_tokens(chunk, provider)]


def _prepare(
    source: Source,
    snapshot: SourceSnapshot,
    chunks: list[ChunkState],
    provider: IndexEmbeddingProvider,
) -> tuple[set[int], list[ReviewChunk]]:
    text = snapshot.text or ""
    if not text.strip():
        return set(), []

    fingerprint = source_fingerprint(text)
    current = {
        chunk.position: chunk for chunk in chunks
        if chunk.fingerprint == fingerprint and chunk.is_normalized
        and chunk.content.strip() and chunk.content in text
    }
    if not snapshot.is_public:
        return {chunk.id for chunk in current.values()}, []

    keep = set()
    pending = []
    for position, content in enumerate(_split(text, provider)):
        chunk = current.get(position)
        if chunk is not None and (
            chunk.model_id == provider.model_id
            and chunk.dimensions == provider.dimensions
            and chunk.content == content
        ):
            keep.add(chunk.id)
        elif source.review_id is None:
            pending.append(ReviewChunk(
                place_id=source.place_id, source_field="short_review", position=position, content=content,
            ))
        else:
            pending.append(ReviewChunk(review_id=source.review_id, position=position, content=content))

    if pending:
        vectors = provider.embed_documents([chunk.content for chunk in pending])
        if len(vectors) != len(pending):
            raise ValueError("Embedding provider returned the wrong number of document vectors")
        for chunk, vector in zip(pending, vectors, strict=True):
            store_chunk_embedding(
                chunk, vector, model_id=provider.model_id, dimensions=provider.dimensions, source_text=text,
            )
    return keep, pending


def backfill(
    connection: Connection,
    provider: IndexEmbeddingProvider,
    *,
    place_id: int | None = None,
) -> BackfillResult:
    """Reconcile stored chunks one source at a time, without holding locks during inference."""
    validate_dimensions(provider.dimensions)
    if not provider.model_id.strip():
        raise ValueError("Embedding model ID is required")

    result = BackfillResult()
    with Session(connection, join_transaction_mode="create_savepoint") as db:
        with db.begin():
            sources = _sources(db, place_id)
        for source in sources:
            with db.begin():
                snapshot = _snapshot(db, source)
                if snapshot is None:
                    continue
                chunks = _chunks(db, source)

            try:
                keep, pending = _prepare(source, snapshot, chunks, provider)
            except Exception as exc:
                result.failed_sources += 1
                logger.error("Indexing failed for %s: %s", source, exc)
                continue

            remove = [chunk.id for chunk in chunks if chunk.id not in keep]
            if pending or remove:
                with db.begin():
                    if snapshot != _snapshot(db, source, lock=True) or chunks != _chunks(db, source, lock=True):
                        result.changed_sources += 1
                        logger.warning("Source changed during backfill: %s", source)
                        continue
                    if remove:
                        db.execute(delete(ReviewChunk).where(ReviewChunk.id.in_(remove)))
                    db.add_all(pending)
                result.indexed_chunks += len(pending)
                result.removed_chunks += len(remove)
            result.reused_chunks += len(keep)
    return result


def _reconcile_index() -> BackfillResult:
    provider = cached_embeddings()
    with application_engine().connect() as connection:
        return backfill(connection, provider)


async def watch_index() -> None:
    while True:
        try:
            result = await asyncio.to_thread(_reconcile_index)
            if result.indexed_chunks or result.removed_chunks or result.failed_sources or result.changed_sources:
                logger.info("Web review index reconciled: %s", result)
        except Exception as exc:
            logger.warning("Web review index reconciliation failed kind=%s", type(exc).__name__)
        await asyncio.sleep(INDEX_INTERVAL_SECONDS)
