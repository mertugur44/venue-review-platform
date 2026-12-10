from datetime import date

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.models import Place, Review, ReviewChunk, User, Venue, Visit
from app.rag.repository import search_chunks, store_chunk_embedding
from app.rag.service import semantic_search


class FakeEmbedding:
    model_id = "test/cosine-v1"
    dimensions = 3
    vectors = {
        "sessiz çalışma": (1, 0, 0),
        "Sessiz köşe": (2, 0, 0),
        "Çalışmaya uygun": (1, 1, 0),
        "Çok gürültülü": (-1, 0, 0),
        "iyi": (1, 0, 0),
        "servis iyileşmedi": (1, 0, 0),
    }

    def embed_query(self, text):
        return self.vectors[text]

    def embed_documents(self, texts):
        return [self.vectors[text] for text in texts]


@pytest.fixture
def db(postgres_connection):
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as session:
        yield session


def add_place(db, **fields):
    defaults = {
        "name": "Kıyı Kahve",
        "city": "İstanbul",
        "district": "Kadıköy",
        "category": "Kafe",
        "address": "Sahil Sokak",
        "overall_rating": 4,
        "last_visit_date": date(2026, 11, 1),
        "short_review": "Sessiz köşe",
        "status": "published",
    }
    place = Place(**(defaults | fields))
    db.add(place)
    db.flush()
    return place


def add_review(db, place, body):
    author = User(display_name="Owner")
    visit = Visit(place_id=place.id, visited_on=place.last_visit_date)
    db.add_all([author, visit])
    db.flush()
    review = Review(visit_id=visit.id, author_id=author.id, body=body)
    db.add(review)
    db.flush()
    return review


def add_chunk(db, content, *, source_text=None, embedding_model=FakeEmbedding.model_id, **fields):
    provider = FakeEmbedding()
    chunk = ReviewChunk(content=content, **({"position": 0} | fields))
    if embedding_model is not None:
        store_chunk_embedding(
            chunk,
            provider.embed_documents([content])[0],
            model_id=embedding_model,
            dimensions=provider.dimensions,
            source_text=content if source_text is None else source_text,
        )
    db.add(chunk)
    db.flush()
    return chunk


def test_pgvector_orders_chunks_and_returns_source_links(db):
    assert db.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
    cafe = add_place(db, short_review="Sessiz köşe, birkaç masa.")
    restaurant = add_place(db, district="Beşiktaş", category="Restoran", short_review="Çok gürültülü")
    current = add_chunk(
        db, "Sessiz köşe", place_id=cafe.id, source_field="short_review", source_text=cafe.short_review,
    )
    review = add_review(db, cafe, "Çalışmaya uygun ve ferah.")
    historical = add_chunk(db, "Çalışmaya uygun", review_id=review.id, source_text=review.body)
    opposite = add_chunk(db, "Çok gürültülü", place_id=restaurant.id, source_field="short_review")

    provider = FakeEmbedding()
    hits = semantic_search(db, provider, " sessiz çalışma ")
    assert [hit.chunk_id for hit in hits] == [current.id, historical.id, opposite.id]
    assert [hit.cosine_distance for hit in hits] == pytest.approx([0, 1 - 2**-0.5, 2])
    assert hits[0].content == "Sessiz köşe"
    assert hits[0].place_name == "Kıyı Kahve"
    assert hits[0].place_id == cafe.id
    assert hits[0].place_url == f"/mekanlar/{cafe.id}"
    assert hits[0].source_field == "short_review"
    assert hits[1].review_id == review.id
    assert hits[1].source_field == "body"
    assert hits[2].source_field == "short_review"

    hits = semantic_search(db, provider, "sessiz çalışma", district=" Kadıköy ", category="kafe")
    assert [hit.chunk_id for hit in hits] == [current.id, historical.id]
    hits = semantic_search(db, provider, "sessiz çalışma", category="kafe", limit=1)
    assert [hit.chunk_id for hit in hits] == [current.id]
    assert semantic_search(
        db, provider, "sessiz çalışma", district="Beşiktaş", category="Kafe",
    ) == []
    assert semantic_search(
        db, provider, "sessiz çalışma", category="Restoran", max_distance=0.5,
    ) == []


def test_distinct_semantic_candidates_rank_physical_venues_before_limit(db):
    venue = Venue(name="Zula", district="Kadıköy", category="Kafe")
    first = add_place(db, name=venue.name, venue=venue)
    sibling = add_place(db, name=venue.name, venue=venue)
    other = add_place(db, short_review="Çalışmaya uygun")
    for evaluation in (first, sibling, other):
        add_chunk(db, evaluation.short_review, place_id=evaluation.id, source_field="short_review")

    hits = semantic_search(db, FakeEmbedding(), "sessiz çalışma", limit=2, distinct_places=True)
    assert [hit.place_id for hit in hits] == [first.id, other.id]


def test_search_excludes_ineligible_chunks(db):
    cafe = add_place(db)
    draft = add_place(db, status="draft")
    incomplete = add_place(db, address=None)
    first = add_chunk(db, "Sessiz köşe", place_id=cafe.id, source_field="short_review")
    review = add_review(db, cafe, "Sessiz köşe")
    old_review = add_chunk(db, "Sessiz köşe", review_id=review.id)
    add_chunk(db, "Sessiz köşe", place_id=draft.id, source_field="short_review")
    add_chunk(db, "Sessiz köşe", place_id=incomplete.id, source_field="short_review")
    source = {"place_id": cafe.id, "source_field": "short_review"}
    add_chunk(db, "Sessiz köşe", position=1, embedding_model="other-model", **source)
    wrong_dimensions = add_chunk(db, "Sessiz köşe", position=2, **source)
    wrong_dimensions.embedding = [1, 0]
    zero_vector = add_chunk(db, "Sessiz köşe", position=3, **source)
    zero_vector.embedding = [0, 0, 0]
    add_chunk(db, "Sessiz köşe", position=4, embedding_model=None, **source)

    provider = FakeEmbedding()
    hits = semantic_search(db, provider, "sessiz çalışma", max_distance=0)
    assert [hit.chunk_id for hit in hits] == [first.id, old_review.id]


def test_source_fingerprint_excludes_stale_substrings_until_reindexed(db):
    cafe = add_place(db, short_review="iyi")
    review = add_review(db, cafe, "iyi")
    current = add_chunk(db, "iyi", place_id=cafe.id, source_field="short_review")
    historical = add_chunk(db, "iyi", review_id=review.id)
    provider = FakeEmbedding()
    assert [hit.chunk_id for hit in semantic_search(db, provider, "sessiz çalışma")] == [
        current.id, historical.id,
    ]

    cafe.short_review = "servis iyileşmedi"
    review.body = "ortam iyileşmedi"
    assert semantic_search(db, provider, "sessiz çalışma") == []

    current.content = cafe.short_review
    store_chunk_embedding(
        current,
        provider.embed_documents([current.content])[0],
        model_id=provider.model_id,
        dimensions=provider.dimensions,
        source_text=cafe.short_review,
    )
    assert [hit.chunk_id for hit in semantic_search(db, provider, "sessiz çalışma")] == [current.id]


@pytest.mark.parametrize("source_field", ["short_review", "body"])
def test_search_excludes_chunk_content_changed_outside_its_source(db, source_field):
    cafe = add_place(db, cons="Yalnızca eksiler alanındaki metin")
    if source_field == "short_review":
        chunk = add_chunk(db, cafe.short_review, place_id=cafe.id, source_field=source_field)
    else:
        review = add_review(db, cafe, "Çalışmaya uygun")
        chunk = add_chunk(db, review.body, review_id=review.id)

    provider = FakeEmbedding()
    assert [hit.chunk_id for hit in semantic_search(db, provider, "sessiz çalışma")] == [chunk.id]

    fingerprint = db.scalar(
        text("""
            UPDATE review_chunks SET content = :content WHERE id = :id
            RETURNING source_fingerprint
        """),
        {"content": cafe.cons, "id": chunk.id},
    )
    assert fingerprint == chunk.source_fingerprint
    assert semantic_search(db, provider, "sessiz çalışma") == []


@pytest.mark.parametrize("stored", ["[1e30,0,0]", "[1e-30,0,0]"])
def test_cosine_normalizes_extreme_vectors_written_directly_to_postgres(db, stored):
    cafe = add_place(db)
    chunk = add_chunk(db, "Sessiz köşe", place_id=cafe.id, source_field="short_review")
    db.execute(
        text("UPDATE review_chunks SET embedding = CAST(:stored AS vector) WHERE id = :id"),
        {"stored": stored, "id": chunk.id},
    )

    hit, = semantic_search(db, FakeEmbedding(), "sessiz çalışma", max_distance=0.1)
    assert hit.chunk_id == chunk.id
    assert hit.cosine_distance == 0


def test_chunk_write_persists_normalized_vector(db):
    cafe = add_place(db)
    chunk = add_chunk(db, "Sessiz köşe", place_id=cafe.id, source_field="short_review")
    store_chunk_embedding(
        chunk, [1e300, 1e300, 0], model_id=FakeEmbedding.model_id, dimensions=3,
        source_text=cafe.short_review,
    )
    db.flush()
    norm = db.scalar(text("SELECT vector_norm(embedding) FROM review_chunks WHERE id = :id"), {
        "id": chunk.id,
    })
    assert norm == pytest.approx(1)


@pytest.mark.parametrize(
    ("embedding", "message"),
    [
        ((1, 0), "provider dimensions"),
        ((0, 0, 0), "non-zero"),
        ((float("nan"), 0, 0), "finite"),
        ((float("inf"), 0, 0), "finite"),
        ((float("-inf"), 0, 0), "finite"),
    ],
)
def test_invalid_embeddings_are_rejected_at_query_and_write_boundaries(embedding, message):
    class InvalidEmbedding(FakeEmbedding):
        def embed_query(self, text):
            return embedding

    with pytest.raises(ValueError, match=message):
        semantic_search(None, InvalidEmbedding(), "sessiz çalışma")

    chunk = ReviewChunk(content="iyi")
    with pytest.raises(ValueError, match=message):
        store_chunk_embedding(
            chunk, embedding, model_id=FakeEmbedding.model_id, dimensions=3, source_text="iyi",
        )
    assert chunk.embedding is None
    assert chunk.source_fingerprint is None


@pytest.mark.parametrize("dimensions", [0, 16_001])
def test_unsupported_provider_dimensions_are_rejected_before_embedding(dimensions):
    class InvalidProvider(FakeEmbedding):
        def embed_query(self, text):
            pytest.fail("Provider called with an unsupported dimension")

    provider = InvalidProvider()
    provider.dimensions = dimensions
    with pytest.raises(ValueError, match="dimensions.*16000"):
        semantic_search(None, provider, "sessiz çalışma")


def test_repository_rejects_oversized_query_before_database_access():
    with pytest.raises(ValueError, match="dimensions.*16000"):
        search_chunks(None, [1] * 16_001, model_id=FakeEmbedding.model_id)


def test_rag_migration_preserves_historical_chunks_and_enforces_source(db):
    connection = db.connection()
    config = Config("alembic.ini", attributes={"connection": connection})
    place = add_place(db)
    review = add_review(db, place, "Sessiz köşe")
    command.downgrade(config, "0004_admin_places")
    chunk_id = connection.scalar(
        text("""
            INSERT INTO review_chunks (review_id, position, content, embedding, embedding_model)
            VALUES (:review_id, 0, :content, '[2,0,0]', :model_id) RETURNING id
        """),
        {"review_id": review.id, "content": "Sessiz köşe", "model_id": FakeEmbedding.model_id},
    )
    command.upgrade(config, "head")
    historical = db.get(ReviewChunk, chunk_id)
    assert historical.content == "Sessiz köşe"
    assert historical.embedding_model == FakeEmbedding.model_id
    assert historical.source_fingerprint is None
    assert semantic_search(db, FakeEmbedding(), "sessiz çalışma") == []
    store_chunk_embedding(
        historical, [2, 0, 0], model_id=FakeEmbedding.model_id, dimensions=3, source_text=review.body,
    )
    assert semantic_search(db, FakeEmbedding(), "sessiz çalışma")[0].chunk_id == chunk_id

    command.downgrade(config, "0004_admin_places")
    command.upgrade(config, "head")
    db.refresh(historical)
    assert historical.source_fingerprint is None
    assert historical.embedding is not None
    assert semantic_search(db, FakeEmbedding(), "sessiz çalışma") == []

    current = add_chunk(db, "Sessiz köşe", place_id=place.id, source_field="short_review")
    with pytest.raises(IntegrityError, match="ck_review_chunks_one_source"):
        with db.begin_nested():
            add_chunk(db, "Sessiz köşe", place_id=place.id)
    with pytest.raises(IntegrityError, match="ck_review_chunks_one_source"):
        with db.begin_nested():
            add_chunk(db, "Sessiz köşe", place_id=place.id, source_field="unsupported")
    with pytest.raises(IntegrityError, match="uq_review_chunks_place_id"):
        with db.begin_nested():
            add_chunk(db, "Sessiz köşe", place_id=place.id, source_field="short_review")
    with pytest.raises(DBAPIError, match="Downgrade would discard place review chunks"):
        with connection.begin_nested():
            command.downgrade(config, "0004_admin_places")

    ids = {"current": current.id, "historical": chunk_id}
    db.delete(place)
    db.flush()
    assert db.scalar(
        text("SELECT count(*) FROM review_chunks WHERE id IN (:current, :historical)"),
        ids,
    ) == 0
