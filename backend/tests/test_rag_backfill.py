from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.db import get_db
from app.main import app
from app.models import EmbeddingJob, Place, Review, ReviewChunk, User, Venue, Visit
from app.rag import index_cli
from app.rag.indexing import backfill
from app.rag.repository import MAX_SNIPPET_LENGTH, source_fingerprint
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


@pytest.fixture
def committed_address(postgres_engine):
    # The API commits before returning a place ID. The address survives renames and
    # identifies only this test's venues even if the response or the place is gone.
    address = f"Sahil Sokak {uuid4().hex}"
    try:
        yield address
    finally:
        with postgres_engine.begin() as connection:
            owned = select(Venue.id).where(Venue.address == address)
            connection.execute(delete(Place).where(Place.venue_id.in_(owned)))
            connection.execute(delete(Venue).where(Venue.address == address))


def test_watch_indexes_admin_creates_edits_and_publishes_without_reembedding(
    request_api, admin_headers, postgres_engine, monkeypatch, committed_address,
):
    provider = FakeProvider(max_chars=500)
    endpoint = "/api/v1/admin/places"
    first_sentence = ("Fırından yeni çıkan pizza çok lezzetliydi. " * 5).strip()
    second_sentence = ("Ev yapımı sosu çok beğendim. " * 5).strip()
    long_review = f"{first_sentence} {second_sentence}"
    assert len(first_sentence) <= MAX_SNIPPET_LENGTH < len(long_review)
    new_body = "Yeni fırının pizzası ince hamurlu."
    draft_body = "Sakin bir bahçe."
    ids = []
    base = {
        "name": "İndekslenebilir mekan", "city": "İstanbul", "district": "Moda",
        "address": committed_address, "category": "Pizza", "overall_rating": 4, "last_visit_date": "2026-11-01",
    }

    def admin(method, path=endpoint, **payload):
        response = request_api(method, path, headers=admin_headers, json=payload)
        assert response.status_code in (200, 201), response.text
        return response.json()

    admin_pids = set()

    def separate_request_session():
        with Session(postgres_engine, expire_on_commit=False) as session:
            admin_pids.add(session.scalar(select(func.pg_backend_pid())))
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, separate_request_session)

    def chunks():
        with postgres_engine.connect() as connection:
            return chunk_rows(connection)

    def published():
        return [row for row in chunks() if row.place_id == ids[0]]

    def next_tick():
        assert not chunks()
        ids.append(admin("POST", **base, status="published", short_review=long_review)["id"])
        ids.append(admin("POST", **base, status="draft", short_review=draft_body)["id"])
        yield

        rows = published()
        assert len(rows) == len(chunks()) == 2
        assert all(row.content in long_review and len(row.content) <= MAX_SNIPPET_LENGTH for row in rows)
        assert all(row.source_fingerprint == source_fingerprint(long_review) for row in rows)
        with Session(postgres_engine) as session:
            assert semantic_search(session, provider, "pizza", max_content_length=MAX_SNIPPET_LENGTH)
        admin("PATCH", f"{endpoint}/{ids[0]}", short_review=new_body)
        admin("PATCH", f"{endpoint}/{ids[1]}", status="published")
        with Session(postgres_engine) as session:
            assert not semantic_search(session, provider, "pizza", place_ids=[ids[0]])
        yield

        assert [row.content for row in published()] == [new_body]
        assert {row.content for row in chunks()} == {new_body, draft_body}
        before = chunks()
        admin("PATCH", f"{endpoint}/{ids[0]}", name="Güncel isim")
        yield

        assert chunks() == before
        assert len(provider.embedded) == 4
        raise KeyboardInterrupt("watch complete")

    ticks = next_tick()

    def advance_poll(seconds):
        assert seconds == 30
        return next(ticks)

    monkeypatch.setattr(index_cli, "sleep", advance_poll)
    with postgres_engine.connect() as watcher:
        assert watcher.scalar(select(func.count()).select_from(Place)) == 0
        watcher_pid = watcher.scalar(select(func.pg_backend_pid()))
        watcher.commit()
        with pytest.raises(KeyboardInterrupt, match="watch complete"):
            index_cli.reconcile(watcher, provider, place_id=None, interval=30)
    assert admin_pids and watcher_pid not in admin_pids


def test_production_web_service_reconciles_admin_review_changes(
    admin_headers, postgres_engine, monkeypatch, committed_address,
):
    from time import monotonic, sleep

    from fastapi.testclient import TestClient

    from app.rag import indexing

    provider = FakeProvider(max_chars=500)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RAG_HOSTED_EMBEDDING_BASE_URL", "https://embeddings.example/v1")
    monkeypatch.delenv("RAG_INDEX_WATCH", raising=False)
    monkeypatch.setattr(indexing, "INDEX_INTERVAL_SECONDS", 0.05)
    monkeypatch.setattr(indexing, "application_engine", lambda: postgres_engine)
    monkeypatch.setattr(indexing, "cached_embeddings", lambda: provider)
    endpoint = "/api/v1/admin/places"

    def wait_for_chunk(text):
        deadline = monotonic() + 3
        while monotonic() < deadline:
            with postgres_engine.connect() as connection:
                if [row.content for row in chunk_rows(connection) if row.place_id == place_id] == [text]:
                    return
            sleep(0.02)
        pytest.fail(f"Published review did not become indexed: {text}")

    with TestClient(app, headers=admin_headers) as client:
        response = client.post(endpoint, json={
            "name": "Otomatik indeks", "city": "İstanbul", "district": "Moda", "address": committed_address,
            "category": "Pizza", "overall_rating": 4, "last_visit_date": "2026-11-01",
            "status": "published", "short_review": "İlk değerlendirme.",
        })
        assert response.status_code == 201, response.text
        place_id = response.json()["id"]
        wait_for_chunk("İlk değerlendirme.")
        detail = f"{endpoint}/{place_id}"
        response = client.patch(detail, json={"short_review": "Güncel değerlendirme."})
        assert response.status_code == 200, response.text
        wait_for_chunk("Güncel değerlendirme.")
        assert client.delete(detail).status_code == 204
        with postgres_engine.connect() as connection:
            assert not [row for row in chunk_rows(connection) if row.place_id == place_id]
    assert provider.embedded == ["İlk değerlendirme.", "Güncel değerlendirme."]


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
