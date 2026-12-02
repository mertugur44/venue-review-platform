from math import sqrt

import pytest
from sqlalchemy.orm import Session

from app.assistant import service
from app.main import app
from app.models import Photo, ReviewChunk
from app.rag.repository import store_chunk_embedding
from test_semantic_search import add_place, add_review


CHAT = "/api/v1/assistant/chat"


class FakeEmbedding:
    model_id = "test/assistant-v1"
    dimensions = 3

    def __init__(self):
        self.queries = []

    def embed_query(self, text):
        self.queries.append(text)
        return (1, 0, 0)


@pytest.fixture
def provider(monkeypatch):
    fake = FakeEmbedding()
    monkeypatch.setitem(app.dependency_overrides, service.get_embedding_loader, lambda: lambda: fake)
    monkeypatch.delenv("RAG_ASSISTANT_MAX_DISTANCE", raising=False)
    return fake


@pytest.fixture
def data(postgres_connection):
    with Session(postgres_connection, expire_on_commit=False, join_transaction_mode="create_savepoint") as db:
        yield db


def indexed(db, place, *, vector=(1, 0, 0), review=None, position=0):
    source = review.body if review else place.short_review
    chunk = ReviewChunk(content=source, position=position)
    if review:
        chunk.review_id = review.id
    else:
        chunk.place_id = place.id
        chunk.source_field = "short_review"
    store_chunk_embedding(chunk, vector, model_id=FakeEmbedding.model_id, dimensions=3, source_text=source)
    db.add(chunk)
    db.flush()
    return chunk


def test_semantic_search_returns_only_the_clear_best_distinct_source(db_api, data, provider):
    cafe = add_place(data, name="Kıyı Kahve", overall_rating=4.5)
    data.add(Photo(place_id=cafe.id, position=0, url="https://example.test/photo.jpg"))
    indexed(data, cafe)
    review = add_review(data, cafe, "Sessizce çalışabildim.")
    indexed(data, cafe, review=review)
    second = add_place(data, name="Avlu")
    review = add_review(data, second, "Pencere kenarında bilgisayarla çalıştım.")
    indexed(data, second, review=review, vector=(2, 1, 0))
    third = add_place(data)
    indexed(data, third, vector=(1, 1, 0))
    indexed(data, add_place(data), vector=(1, 2, 0))
    indexed(data, add_place(data, status="draft"))
    indexed(data, add_place(data, address=None))
    data.commit()

    response = db_api("POST", CHAT, json={"message": "  Sessiz çalışma  "})
    body = response.json()
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert body["status"] == "retrieval_only"
    assert body["applied_filters"] == []
    assert [source["venue_id"] for source in body["sources"]] == [cafe.id]
    assert body["sources"][0] == {
        "venue_id": cafe.id, "name": "Kıyı Kahve", "url": f"/mekanlar/{cafe.id}", "rating": 4.5,
        "category": "Kafe", "district": "Kadıköy", "cover_photo_url": "https://example.test/photo.jpg",
        "source_type": "short_review", "snippet": "Sessiz köşe",
    }
    assert provider.queries == ["Sessiz çalışma"]
    response = db_api("POST", CHAT, json={
        "message": "Bunlardan hangisi çalışmak için uygun?",
        "history": [{"user_message": "Çalışılacak yer", "venue_ids": [second.id]}],
    })
    assert response.status_code == 200
    source, = response.json()["sources"]
    assert source["source_type"] == "historical_review"
    assert source["snippet"] == review.body


def test_filters_are_resolved_from_text_and_run_before_inference(db_api, data, provider):
    wanted = add_place(data)
    indexed(data, wanted)
    indexed(data, add_place(data, district="Beşiktaş"))
    indexed(data, add_place(data, category="Restoran"))
    data.commit()

    response = db_api("POST", CHAT, json={"message": "KADIKÖY’de sessiz kafe arıyorum."})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "retrieval_only"
    assert [item["venue_id"] for item in body["sources"]] == [wanted.id]
    assert body["applied_filters"] == [
        {"type": "district", "label": "İlçe", "value": "Kadıköy"},
        {"type": "category", "label": "Kategori", "value": "Kafe"},
    ]
    assert provider.queries == ["sessiz arıyorum"]

    response = db_api("POST", CHAT, json={
        "message": "ilçe: Beşiktaş, kategori: Restoran, Sessiz bir yer",
    })
    assert response.status_code == 200
    assert response.json()["status"] == "no_matching_venue"
    assert response.json()["sources"] == []
    assert provider.queries == ["sessiz arıyorum"]


def test_structured_only_uses_live_allowed_source_without_embedding(db_api, data, provider):
    place = add_place(data, short_review=None)
    review = add_review(data, place, "Sakin bir avlu var.")
    photo = Photo(place_id=place.id, position=0, storage_key="admin-" + "a" * 32 + ".webp")
    data.add(photo)
    others = [add_place(data) for _ in range(3)]
    data.commit()

    response = db_api("POST", CHAT, json={"message": "Kadıköy’deki kafeleri göster"})
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "retrieval_only"
    assert [card["venue_id"] for card in result["sources"]] == [place.id, others[0].id, others[1].id]
    assert result["sources"][0]["snippet"] == review.body
    assert result["sources"][0]["cover_photo_url"] == f"/api/v1/places/{place.id}/photos/{photo.id}"
    assert provider.queries == []


@pytest.mark.parametrize("kind", ["short_review", "historical_review"])
def test_stale_and_manipulated_sources_are_excluded(db_api, data, provider, kind):
    first = add_place(data, short_review="iyi", cons="Yalnızca eksi metni")
    second = add_place(data, short_review="iyi", cons="Yalnızca eksi metni")
    first_review = add_review(data, first, "iyi") if kind == "historical_review" else None
    second_review = add_review(data, second, "iyi") if kind == "historical_review" else None
    indexed(data, first, review=first_review)
    manipulated = indexed(data, second, review=second_review)
    if first_review:
        first_review.body = "ortam iyileşmedi"
    else:
        first.short_review = "servis iyileşmedi"
    manipulated.content = second.cons
    indexed(data, add_place(data), vector=(0, 1, 0))
    data.commit()

    response = db_api("POST", CHAT, json={"message": "Rahat çalışabileceğim bir yer"})
    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_evidence"
    assert response.json()["sources"] == []


def test_source_edited_during_embedding_is_rechecked(db_api, data, provider, monkeypatch):
    place = add_place(data)
    indexed(data, place)
    data.commit()

    def embed_with_intervening_edit(query):
        place.short_review += " artık çok gürültülü."
        data.commit()
        return (1, 0, 0)

    monkeypatch.setattr(provider, "embed_query", embed_with_intervening_edit)
    response = db_api("POST", CHAT, json={"message": "sessiz çalışma"})
    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_evidence"
    assert response.json()["sources"] == []


def test_calibrated_distance_default_and_override(db_api, data, provider, monkeypatch):
    place = add_place(data)
    indexed(data, place, vector=(0.51, sqrt(1 - 0.51**2), 0))
    data.commit()

    response = db_api("POST", CHAT, json={"message": "sessiz çalışma"})
    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_evidence"

    monkeypatch.setenv("RAG_ASSISTANT_MAX_DISTANCE", "0.50")
    response = db_api("POST", CHAT, json={"message": "sessiz çalışma"})
    assert response.status_code == 200
    assert [card["venue_id"] for card in response.json()["sources"]] == [place.id]


def test_ambiguous_ranking_abstains_even_if_runner_up_is_just_outside_cutoff(db_api, data, provider):
    for similarity in (0.53, 0.51):
        indexed(data, add_place(data), vector=(similarity, sqrt(1 - similarity**2), 0))
    data.commit()

    response = db_api("POST", CHAT, json={"message": "sessiz çalışma"})
    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_evidence"
    assert response.json()["sources"] == []


def test_follow_up_uses_latest_cards_and_rechecks_public_state(db_api, data, provider):
    earlier = add_place(data)
    valid = add_place(data)
    draft = add_place(data)
    deleted = add_place(data)
    indexed(data, earlier, vector=(2, 1, 0))
    for place in (valid, draft, deleted):
        indexed(data, place)
    draft.status = "draft"
    data.delete(deleted)
    data.commit()
    history = [
        {"user_message": "sakin bir yer", "venue_ids": [earlier.id]},
        {"user_message": "bir kafe", "filters": {"category": "Kafe"},
         "venue_ids": [draft.id, valid.id, deleted.id]},
    ]

    result = db_api("POST", CHAT, json={
        "message": "Bunlardan hangisi çalışmak için daha iyi?", "history": history,
    }).json()
    assert result["status"] == "retrieval_only"
    assert [item["venue_id"] for item in result["sources"]] == [valid.id]
    assert result["applied_filters"][0]["value"] == "Kafe"

    result = db_api("POST", CHAT, json={"message": "Bunlardan hangisi?", "history": history}).json()
    assert result["status"] == "insufficient_evidence"
    assert result["sources"] == []

    history[-1]["venue_ids"] = [draft.id, deleted.id]
    result = db_api("POST", CHAT, json={"message": "Bunlardan hangisi daha sessiz?", "history": history}).json()
    assert result["status"] == "no_matching_venue"
    assert result["sources"] == []

    history[-1]["venue_ids"] = []
    result = db_api("POST", CHAT, json={"message": "Bunlardan hangisi daha sessiz?", "history": history}).json()
    assert result["status"] == "insufficient_evidence"
    assert result["sources"] == []

    result = db_api("POST", CHAT, json={"message": "Sessiz çalışma", "history": history}).json()
    assert [item["venue_id"] for item in result["sources"]] == [valid.id]


def test_follow_up_filter_can_be_replaced_or_removed(db_api, data, provider):
    first = add_place(data)
    second = add_place(data, district="Beşiktaş")
    indexed(data, first)
    indexed(data, second, vector=(2, 1, 0))
    data.commit()
    history = [
        {"user_message": "sakin bir yer"},
        {"user_message": "sakin kafe"},
        {"user_message": "Kadıköy’de sakin kafe", "filters": {"district": "Kadıköy", "category": "Kafe"},
         "venue_ids": [first.id, second.id]},
    ]
    result = db_api("POST", CHAT, json={"message": "Bunlardan Beşiktaş’ta hangisi sessiz?", "history": history}).json()
    assert [item["venue_id"] for item in result["sources"]] == [second.id]
    assert [item["value"] for item in result["applied_filters"]] == ["Beşiktaş", "Kafe"]

    result = db_api("POST", CHAT, json={
        "message": "Bunlardan hangisi sessiz? İlçe fark etmez.", "history": history,
    }).json()
    assert [item["venue_id"] for item in result["sources"]] == [first.id]
    assert [item["value"] for item in result["applied_filters"]] == ["Kafe"]


@pytest.mark.parametrize("body", [
    {}, {"message": "  "}, {"message": "x" * 501}, {"message": 1}, {"message": "abc\x00def"},
    {"message": "sakin", "category": "Kafe"}, {"message": "sakin", "history": None},
    {"message": "sakin", "history": [{"user_message": "a"}] * 4},
    *(
        {"message": "sakin", "history": [{"user_message": "önceki", **turn}]}
        for turn in (
            {"role": "assistant"}, {"filters": {"city": "İstanbul"}}, {"filters": {"district": " "}},
            {"filters": {"category": None}}, {"filters": {"category": "x" * 81}},
            {"venue_ids": [1, 1]}, {"venue_ids": [True]}, {"venue_ids": ["1"]},
            {"venue_ids": [0]}, {"venue_ids": [2_147_483_648]}, {"venue_ids": [1, 2, 3, 4]},
        )
    ),
])
def test_contract_rejects_invalid_inputs(request_api, body):
    response = request_api("POST", CHAT, json=body)
    assert response.status_code == 422
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["error"]["code"] == "validation_error"
    assert set(response.json()) == {"status", "error"}


def test_http_body_errors_are_endpoint_specific(request_api):
    for status, code, body, media in [
        (422, "validation_error", b"{", "application/json"),
        (422, "validation_error", b'{"message":"\xff"}', "application/json"),
        (413, "payload_too_large", b" " * 16385, "application/json"),
        (415, "unsupported_media_type", b'{"message":"abc"}', "text/plain"),
    ]:
        response = request_api("POST", CHAT, content=body, headers={"Content-Type": media})
        assert response.status_code == status
        assert response.json()["error"]["code"] == code
        assert response.headers["cache-control"] == "no-store"


def test_unknown_explicit_filter_is_rejected_before_inference(db_api, data, provider):
    add_place(data)
    data.commit()
    response = db_api("POST", CHAT, json={"message": "kategori: Bilinmeyen"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert provider.queries == []


@pytest.mark.parametrize("component", ["embedding", "retrieval"])
def test_model_and_retrieval_failure_return_unavailable(db_api, data, provider, monkeypatch, component):
    add_place(data)
    data.commit()

    def fail(*args, **kwargs):
        raise RuntimeError("internal database or model detail")

    if component == "embedding":
        monkeypatch.setattr(provider, "embed_query", fail)
    else:
        monkeypatch.setattr("app.rag.service.search_chunks", fail)
    response = db_api("POST", CHAT, json={"message": "sessiz bir yer"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "assistant_unavailable"
    assert "detail" not in response.text
