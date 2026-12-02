from datetime import date

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import EmbeddingJob, Place, Review, ReviewChunk, User, Visit
from app.rag.indexing import backfill
from app.rag.repository import source_fingerprint
from app.rag.service import semantic_search


class FakeProvider:
    def __init__(self, model_id="test/backfill", dimensions=3, max_chars=32):
        self.model_id = model_id
        self.dimensions = dimensions
        self.max_chars = max_chars
        self.embedded = []

    def document_fits(self, text):
        return len(text) <= self.max_chars

    def embed_query(self, text):
        return [2.0] + [0.0] * (self.dimensions - 1)

    def embed_documents(self, texts):
        self.embedded.extend(texts)
        return [self.embed_query(text) for text in texts]


@pytest.fixture
def corpus(postgres_connection):
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as db, db.begin():
        author = User(display_name="Test")
        db.add(author)
        db.flush()
        places = []
        reviews = []
        for status, address in (("published", "Sahil sokak"), ("draft", "Sahil sokak"), ("published", None)):
            place = Place(
                name="Test Kahve", city="İstanbul", district="Kadıköy", category="Kafe",
                overall_rating=4, address=address, last_visit_date=date(2026, 11, 1),
                short_review="  Sessiz köşe  ", pros="Sadece artılar", cons="Sadece eksiler", status=status,
            )
            db.add(place)
            db.flush()
            visit = Visit(place_id=place.id, visited_on=place.last_visit_date)
            db.add(visit)
            db.flush()
            review = Review(visit_id=visit.id, author_id=author.id, body="Geçmiş ziyaret sakindi.")
            db.add(review)
            db.flush()
            places.append(place.id)
            reviews.append(review.id)
        return places, reviews


def chunk_rows(connection):
    return connection.execute(select(
        ReviewChunk.id, ReviewChunk.place_id, ReviewChunk.review_id, ReviewChunk.position,
        ReviewChunk.content, ReviewChunk.source_fingerprint, ReviewChunk.embedding_model,
        func.vector_dims(ReviewChunk.embedding).label("dimensions"),
        func.vector_norm(ReviewChunk.embedding).label("norm"),
    ).order_by(ReviewChunk.id)).all()


def test_backfill_indexes_allowed_sources_and_reuses_ready_chunks(postgres_connection, corpus):
    places, reviews = corpus
    db = postgres_connection
    provider = FakeProvider()
    assert backfill(db, provider).indexed_chunks == 2
    current, historical = rows = chunk_rows(db)
    assert (current.place_id, current.review_id, current.content) == (places[0], None, "Sessiz köşe")
    assert (historical.place_id, historical.review_id, historical.content) == (
        None, reviews[0], "Geçmiş ziyaret sakindi.",
    )
    assert current.source_fingerprint == source_fingerprint("  Sessiz köşe  ")
    assert all(
        row.embedding_model == provider.model_id and row.dimensions == 3 and row.norm == 1
        for row in rows
    )
    result = backfill(db, provider)
    assert (result.indexed_chunks, result.removed_chunks, result.reused_chunks) == (0, 0, 2)
    assert provider.embedded == [current.content, historical.content]
    assert chunk_rows(db) == rows


def test_backfill_replaces_updated_source_and_removes_obsolete_chunks_and_jobs(postgres_connection, corpus):
    places, reviews = corpus
    db = postgres_connection
    provider = FakeProvider(max_chars=12)
    db.execute(update(Place).where(Place.id == places[0]).values(short_review="Sessiz ve ferah bir çalışma köşesi"))
    backfill(db, provider, place_id=places[0])
    old = chunk_rows(db)
    old_current = [row for row in old if row.place_id == places[0]]
    assert len(old_current) > 1
    db.execute(EmbeddingJob.__table__.insert().values(review_chunk_id=old_current[0].id))
    db.execute(update(Place).where(Place.id == places[0]).values(short_review="Ferah"))
    db.execute(update(Review).where(Review.id == reviews[0]).values(body=" \n "))
    result = backfill(db, provider, place_id=places[0])
    assert result.removed_chunks == len(old)
    assert result.indexed_chunks == 1
    row, = chunk_rows(db)
    assert row.content == "Ferah"
    assert row.source_fingerprint == source_fingerprint("Ferah")
    assert not db.scalar(select(func.count()).select_from(EmbeddingJob))


def test_draft_preserves_fresh_vectors_for_republication_but_removes_stale_ones(postgres_connection, corpus):
    places, _ = corpus
    db = postgres_connection
    provider = FakeProvider()
    backfill(db, provider)
    live = update(Place).where(Place.id == places[0])
    db.execute(live.values(status="draft"))
    assert backfill(db, provider).reused_chunks == 2
    with Session(db, join_transaction_mode="create_savepoint") as session:
        assert semantic_search(session, provider, "sessiz") == []
    db.execute(live.values(status="published"))
    assert backfill(db, provider).indexed_chunks == 0
    db.execute(live.values(status="draft", short_review="Değişen taslak"))
    assert backfill(db, provider).removed_chunks == 1
    assert provider.embedded == ["Sessiz köşe", "Geçmiş ziyaret sakindi."]
    assert all(row.place_id is None for row in chunk_rows(db))


def test_backfill_replaces_incompatible_model_and_dimension(postgres_connection, corpus):
    db = postgres_connection
    backfill(db, FakeProvider())
    changed = FakeProvider("test/new-model", dimensions=4)
    assert backfill(db, changed).indexed_chunks == 2
    assert {(row.embedding_model, row.dimensions) for row in chunk_rows(db)} == {("test/new-model", 4)}
    with Session(db, join_transaction_mode="create_savepoint") as session:
        assert semantic_search(session, FakeProvider(), "sessiz") == []
        assert len(semantic_search(session, changed, "sessiz")) == 2
    assert backfill(db, FakeProvider("test/new-model", dimensions=5)).indexed_chunks == 2
    assert {row.dimensions for row in chunk_rows(db)} == {5}


def test_embedding_failure_leaves_chunks_in_place_and_search_rejects_stale_sources(postgres_connection, corpus):
    places, _ = corpus
    db = postgres_connection
    provider = FakeProvider()
    backfill(db, provider)
    original = chunk_rows(db)
    db.execute(update(Place).where(Place.id == places[0]).values(short_review="Yeni yorum"))

    class FailingProvider(FakeProvider):
        def embed_documents(self, texts):
            raise RuntimeError("deterministic test failure")

    result = backfill(db, FailingProvider())
    assert (result.failed_sources, result.indexed_chunks, result.removed_chunks) == (1, 0, 0)
    assert chunk_rows(db) == original
    with Session(db, join_transaction_mode="create_savepoint") as session:
        assert [hit.content for hit in semantic_search(session, provider, "sessiz")] == [
            "Geçmiş ziyaret sakindi.",
        ]
    assert backfill(db, provider).indexed_chunks == 1


def test_concurrent_source_edit_during_inference_discards_result(postgres_connection, corpus):
    places, _ = corpus
    db = postgres_connection

    class EditingProvider(FakeProvider):
        def embed_documents(self, texts):
            if texts == ["Sessiz köşe"]:
                db.execute(update(Place).where(Place.id == places[0]).values(short_review="Yeni yorum"))
            return super().embed_documents(texts)

    result = backfill(db, EditingProvider())
    assert result.changed_sources == 1
    assert all(row.place_id is None for row in chunk_rows(db))
    assert backfill(db, FakeProvider()).indexed_chunks == 1
