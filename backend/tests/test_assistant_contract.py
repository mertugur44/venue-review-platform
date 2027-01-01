import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from sqlalchemy.orm import Session

from app.assistant import catalogue as assistant_catalogue, planner
from app.assistant.catalogue import split_sentences
from app.assistant.planner import SCHEMA, parse_plan
from app.db import get_db
from app.main import app
from app.models import Photo, Venue
from app.rag.providers.http import ProviderError
from app.rag import factory
from app.rag.providers.llm.interface import GenerationSettings
from test_semantic_search import add_place, add_review


CHAT = "/api/v1/assistant/chat"


class FakeModel:
    """Stands in for the hosted planner. It returns scripted plans and says nothing about model quality."""

    model_id = "test/planner"

    def __init__(self):
        self.plans = []
        self.calls = []
        self.timeouts = []

    def complete(self, messages, *, schema, timeout):
        self.calls.append(messages)
        self.timeouts.append(timeout)
        plan = self.plans.pop(0)
        if callable(plan):
            plan = plan()
        if isinstance(plan, Exception):
            raise plan
        return plan if isinstance(plan, str) else json.dumps(plan)


def _no_embeddings():
    raise AssertionError("A small catalogue must not need embeddings")


@pytest.fixture
def model(monkeypatch):
    fake = FakeModel()
    monkeypatch.setitem(app.dependency_overrides, factory.get_embedding_loader, lambda: _no_embeddings)
    monkeypatch.setitem(
        app.dependency_overrides, factory.get_generation_loader, lambda: lambda: GenerationSettings(fake, timeout=20),
    )
    return fake


@pytest.fixture
def data(postgres_connection):
    with Session(postgres_connection, expire_on_commit=False, join_transaction_mode="create_savepoint") as db:
        yield db


@pytest.fixture
def chat(db_api, model):
    def send(message, plan, previous=None):
        model.plans.append(plan)
        response = db_api("POST", CHAT, json={
            "message": message, "conversation": previous["conversation"] if previous else {},
        })
        assert response.status_code == 200, response.text
        return response.json()

    return send


def ids(reply):
    return [source["venue_id"] for source in reply["sources"]]


def scored(db, taste, price, atmosphere, location, **fields):
    from decimal import Decimal

    from app.venue_scores import derive_rating

    scores = [Decimal(str(value)) for value in (taste, price, atmosphere, location)]
    return add_place(
        db, taste_score=taste, price_score=price, atmosphere_score=atmosphere, location_score=location,
        overall_rating=derive_rating(scores), **fields,
    )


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


@pytest.mark.parametrize("invalid", [
    {"unknown_score": 3}, {"price_score": 0.5}, {"price_score": 6}, {"price_score": 3.2},
    {"price_score": "3"}, {"price_score": True},
])
def test_invalid_score_context_is_rejected(db_api, invalid):
    response = db_api("POST", CHAT, json={
        "message": "fiyatı uygun", "history": [{"user_message": "başka kriter yok", "score_filters": invalid}],
    })
    assert response.status_code == 422


def test_model_sees_only_the_published_catalogue_and_the_conversation(data, chat, model):
    place = add_place(data, name="Kıyı", short_review="Çay tazeydi. Bahçe sakin.")
    add_review(data, place, "Eski not.")
    add_place(data, name="Taslak", status="draft")
    add_place(data, name="Adressiz", address=None)
    data.commit()
    first = chat("Sakin bir yer", {
        "action": "recommend", "review_based": True, "venue_ids": [place.id], "evidence": [f"{place.id}.2"],
    })
    chat("Adresi ne?", {"action": "answer", "venue_ids": [place.id], "attributes": ["address"]}, first)
    system, user = model.calls[1]
    rows = [json.loads(line) for line in system["content"].splitlines() if line.startswith('{"id"')]
    assert [row["name"] for row in rows] == ["Kıyı"]
    assert rows[0]["reviews"] == {
        f"{place.id}.1": "Çay tazeydi.", f"{place.id}.2": "Bahçe sakin.", f"{place.id}.3": "Eski not.",
    }
    request = json.loads(user["content"])
    assert request["message"] == "Adresi ne?" and request["last_shown_venue_ids"] == [place.id]
    assert request["turns"] == [{"user": "Sakin bir yer", "action": "recommend", "venue_ids": [place.id]}]


def test_review_recommendation_quotes_published_text(data, chat):
    place = add_place(data, name="Kıyı", short_review="Çay tazeydi. Bahçe sakin.", overall_rating=4.5)
    data.add(Photo(place_id=place.id, position=0, url="https://example.test/photo.jpg"))
    other = add_place(data, name="Avlu")
    data.commit()
    reply = chat("Sakin bir yer", {
        "action": "recommend", "review_based": True, "venue_ids": [place.id, other.id], "evidence": [f"{place.id}.2"],
    })
    assert reply["status"] == "success"
    # The second venue has no supporting sentence and is not offered.
    assert reply["sources"] == [{
        "venue_id": place.id, "name": "Kıyı", "url": f"/mekanlar/{place.id}", "rating": 4.5, "category": "Kafe",
        "district": "Kadıköy", "cover_photo_url": "https://example.test/photo.jpg", "source_type": "short_review",
        "snippet": "Bahçe sakin.",
    }]
    assert "Kıyı · “Bahçe sakin.”" in reply["answer"]


@pytest.mark.parametrize("evidence", [[], ["9999.1"], ["{id}.9"], ["{id}.0"], ["{id}"], ["uydurma"], ["{id}.²"]])
def test_unsupported_review_claims_are_not_recommended(data, chat, evidence):
    place = add_place(data)
    data.commit()
    reply = chat("Sakin bir yer", {
        "action": "recommend", "review_based": True, "venue_ids": [place.id],
        "evidence": [item.replace("{id}", str(place.id)) for item in evidence],
    })
    assert reply["status"] == "insufficient_evidence" and not reply["sources"]


def test_server_enforces_filters_over_the_models_venue_choice(data, chat):
    excluded = add_place(data, district="Şişli", category="Hamburger", short_review="Ballı burger.")
    kept = add_place(data, district="Üsküdar", category="Hamburger", short_review="Yoğun et tadı.")
    data.commit()
    filters = {"categories": ["Hamburger"], "exclude_districts": ["şişli"]}
    assert ids(chat("Şişli'yi eleyelim, hamburger", {"action": "recommend", "filters": filters})) == [kept.id]
    reply = chat("Burgeri övülen, Şişli olmasın", {
        "action": "recommend", "filters": filters, "review_based": True, "venue_ids": [excluded.id, kept.id],
        "evidence": [f"{excluded.id}.1", f"{kept.id}.1"],
    })
    assert ids(reply) == [kept.id]
    assert reply["applied_filters"] == [{"type": "category", "label": "Kategori", "value": "Hamburger"}]


def test_the_plan_fully_replaces_filters_and_facts_leave_them_alone(data, chat):
    a = scored(data, 5, 4, 4, 4, name="A", category="Pizza")
    b = scored(data, 3, 2.5, 4, 5, name="B", category="Pizza", district="Beşiktaş")
    data.commit()
    first = chat("Kadıköy, lezzet 5, pizza", {"action": "recommend", "filters": {
        "districts": ["Kadıköy"], "categories": ["Pizza"], "scores": [{"field": "taste_score", "op": "=", "value": 5}],
    }})
    assert ids(first) == [a.id] and first["score_filters"] == {"taste_score": 5} and first["exact_scores"] == ["taste_score"]
    fact = chat("Adresi?", {"action": "answer", "venue_ids": [a.id], "attributes": ["address"]}, first)
    assert "Sahil Sokak" in fact["answer"]
    assert fact["conversation"]["filters"] == first["conversation"]["filters"]
    second = chat("Beşiktaş'ta olsun, lezzet şart değil, başka", {
        "action": "recommend", "filters": {"districts": ["Beşiktaş"], "categories": ["Pizza"]}, "exclude_shown": True,
    }, fact)
    assert ids(second) == [b.id] and second["score_filters"] is None
    third = chat("Başka?", {
        "action": "recommend", "filters": {"categories": ["Pizza"]}, "exclude_shown": True,
    }, second)
    assert third["status"] == "no_matching_venue" and "başka bir mekan kalmadı" in third["answer"]
    # An empty result still leaves the last cards available to "bu mekan".
    assert third["conversation"]["reference_ids"] == [b.id]


@pytest.mark.parametrize(("op", "value", "expected"), [
    (">=", 4, "AB"), (">", 4, "A"), ("=", 4, "B"), ("<=", 4, "BC"), ("<", 4, "C"), (">=", 5.5, ""),
])
def test_score_conditions(data, chat, op, value, expected):
    places = {name: scored(data, taste, 4, 4, 4, name=name) for name, taste in (("A", 5), ("B", 4), ("C", 2.5))}
    add_place(data, name="Puansız")
    data.commit()
    reply = chat("puan", {"action": "recommend", "filters": {"scores": [{"field": "taste_score", "op": op, "value": value}]}})
    assert sorted(ids(reply)) == sorted(places[name].id for name in expected)


def test_location_filters_cover_city_address_and_unknown_values(data, chat):
    place = add_place(data, address="Çengelköy, Çengelköy Cd. No:33")
    add_place(data, address="Moda Cd.")
    data.commit()
    for filters, expected in (
        ({"address": "çengelköy"}, [place.id]), ({"address": "Çengel"}, []), ({"districts": ["İzmir"]}, []),
        ({"categories": ["Suşi"]}, []),
    ):
        assert ids(chat("yer", {"action": "recommend", "filters": filters})) == expected
    assert len(ids(chat("yer", {"action": "recommend", "filters": {"districts": ["İstanbul"], "categories": ["Cafe"]}}))) == 2


def test_ranking_orders_limits_and_reports_ties(data, chat):
    a = scored(data, 4, 3, 4, 5, name="A")
    b = scored(data, 5, 3, 4, 5, name="B")
    c = scored(data, 3, 2, 4, 3, name="C")
    d = scored(data, 3, 2, 4, 2, name="D")
    data.commit()
    reply = chat("en iyi konum", {"action": "recommend", "sort_by": "location_score", "limit": 1})
    assert ids(reply) == [b.id, a.id] and "Konum puanı 5/5" in reply["answer"]
    assert ids(chat("en kötü", {"action": "recommend", "sort_by": "location_score", "sort_order": "asc", "limit": 1})) == [d.id]
    reply = chat("hepsi", {"action": "recommend"})
    assert len(ids(reply)) == 3 and "Uygun 4 mekandan 3 tanesi" in reply["answer"]
    assert ids(chat("bunlardan", {"action": "recommend", "only_shown": True, "sort_by": "taste_score", "limit": 1}, reply)) == [b.id]
    assert c.id in ids(reply)


def test_comparison_uses_database_scores(data, chat):
    a = scored(data, 5, 4, 4, 4, name="A")
    b = scored(data, 3, 2.5, 4, 5, name="B")
    data.commit()
    table = chat("karşılaştır", {"action": "compare", "venue_ids": [a.id, b.id]})
    # This layout is parsed by the widget.
    assert table["answer"].split("\n") == [
        "1. A · Tadimetre 4,5/5", "2. B · Tadimetre 3,5/5", "Lezzet 5 / 3 (1. mekan önde)",
        "Fiyat 4 / 2,5 (1. mekan önde)", "Ortam 4 / 4 (eşit)", "Konum 4 / 5 (2. mekan önde)",
    ]
    reply = chat("ortam ve fiyat", {
        "action": "compare", "venue_ids": [b.id, a.id], "attributes": ["atmosphere_score", "price_score"],
    })
    assert reply["answer"].split("\n") == [
        "Ortam puanı · B 4/5, A 4/5. Eşitler.", "Fiyat puanı · B 2,5/5, A 4/5. A önde.",
    ]
    assert not chat("karşılaştır", {"action": "compare", "venue_ids": [a.id, 9999]})["sources"]


def test_scores_and_quotes_are_answered_together(data, chat):
    place = scored(data, 4.5, 3.5, 4.5, 5, name="Burgerci", short_review="Et tadı yoğun. Fiyatı biraz yüksek.")
    data.commit()
    reply = chat("fiyatı?", {
        "action": "answer", "venue_ids": [place.id], "attributes": ["price_score"], "evidence": [f"{place.id}.2"],
    })
    assert reply["answer"] == "Burgerci · Fiyat puanı 3,5/5 · “Fiyatı biraz yüksek.”"


@pytest.mark.parametrize("topic", ["reservation", "menu_price", "opening_hours", "not_in_records", "out_of_scope", None])
def test_unavailable_topics_never_show_a_venue(data, chat, topic):
    place = add_place(data)
    data.commit()
    reply = chat("Masa ayırt", {"action": "unavailable", "topic": topic, "venue_ids": [place.id]})
    assert reply["status"] == "insufficient_evidence" and not reply["sources"]


def test_evaluations_of_one_venue_are_one_recommendation(data, chat):
    first = add_place(data, name="Ortak", short_review="Kalabalık.", overall_rating=4)
    second = add_place(data, name="Ortak", short_review="Sakin bir köşesi var.", overall_rating=3)
    venue = Venue(name="Ortak", district="Kadıköy", category="Kafe")
    data.add(venue)
    first.venue = second.venue = venue
    data.commit()
    assert ids(chat("kafe", {"action": "recommend"})) == [first.id]
    reply = chat("sakin mi?", {"action": "answer", "venue_ids": [first.id], "evidence": [f"{second.id}.1"]})
    assert ids(reply) == [second.id] and "Sakin bir köşesi var." in reply["answer"]
    assert not chat("başka", {"action": "recommend", "exclude_shown": True}, reply)["sources"]


@pytest.mark.parametrize("change", ["unpublish", "edit", "delete"])
def test_records_changed_while_the_model_runs_are_not_used(data, chat, change):
    place = add_place(data, short_review="Sessiz köşe.")
    data.commit()
    identifier = place.id

    def plan():
        if change == "delete":
            data.delete(place)
        elif change == "edit":
            place.short_review = "Artık gürültülü."
        else:
            place.status = "draft"
        data.commit()
        return {"action": "recommend", "review_based": True, "venue_ids": [identifier], "evidence": [f"{identifier}.1"]}

    reply = chat("sessiz", plan)
    assert not reply["sources"] and "Sessiz köşe" not in reply["answer"]


@pytest.mark.parametrize("broken", [
    "metin", "{", '{"action":"dance"}', '{"action":"recommend","filters":{"sql":"DROP"}}', ProviderError(500, None),
    ProviderError(429, 3040),
])
def test_one_malformed_plan_is_retried(data, chat, model, broken, monkeypatch):
    add_place(data)
    data.commit()
    now = 0
    monkeypatch.setattr(planner, "perf_counter", lambda: now)

    def first_attempt():
        nonlocal now
        now = 17
        return broken

    model.plans.append(first_attempt)
    assert chat("kafe", {"action": "recommend"})["status"] == "success"
    assert model.timeouts == [20, 3]


@pytest.mark.parametrize("plans", [
    [TimeoutError()], ["{", "{"], [ProviderError(429, 3036)], [ProviderError(429, None)], [ProviderError(403, 5035)],
])
def test_provider_failure_is_reported_instead_of_guessed(db_api, data, model, plans):
    add_place(data)
    data.commit()
    model.plans = list(plans)
    response = db_api("POST", CHAT, json={"message": "kafe öner", "conversation": {}})
    assert response.status_code == 503 and response.json()["error"]["code"] == "assistant_unavailable"
    assert len(model.calls) == len(plans)


def test_retry_is_skipped_when_the_shared_deadline_is_too_close(db_api, model, monkeypatch):
    now = 0
    monkeypatch.setattr(planner, "perf_counter", lambda: now)

    def slow_failure():
        nonlocal now
        now = 18
        return ProviderError(500, None)

    model.plans = [slow_failure, {"action": "recommend"}]
    response = db_api("POST", CHAT, json={"message": "kafe öner"})
    assert response.status_code == 503 and response.json()["error"]["code"] == "assistant_unavailable"
    assert len(model.calls) == 1


def test_model_capacity_rejects_ninth_request_and_recovers_after_failures(request_api, model, postgres_engine, monkeypatch):
    def independent_session():
        with Session(postgres_engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, independent_session)
    entered = Barrier(9, timeout=10)
    release = Event()

    def blocked_provider():
        entered.wait()
        if not release.wait(timeout=10):
            raise AssertionError("Blocked requests were not released")
        return TimeoutError()

    def send():
        return request_api("POST", CHAT, json={"message": "kafe öner"})

    model.plans = [blocked_provider] * 8 + [{"action": "recommend"}]
    with ThreadPoolExecutor(max_workers=8) as pool:
        pending = [pool.submit(send) for _ in range(8)]
        try:
            entered.wait()
            busy = send()
            assert busy.status_code == 503 and busy.json()["error"]["code"] == "assistant_unavailable"
            assert len(model.calls) == 8
        finally:
            release.set()
        assert all(request.result().status_code == 503 for request in pending)

    assert send().status_code == 200
    assert len(model.calls) == 9


def test_unconfigured_model_is_unavailable(db_api, data, model, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, factory.get_generation_loader, lambda: lambda: None)
    assert db_api("POST", CHAT, json={"message": "kafe öner"}).status_code == 503


def test_older_clients_keep_their_context(db_api, data, model):
    place = add_place(data)
    data.commit()
    model.plans = [{"action": "recommend"}] * 2
    response = db_api("POST", CHAT, json={"message": "başka", "history": [{
        "user_message": "Kadıköy'de kafe", "filters": {"district": "Kadıköy"}, "score_filters": {"price_score": 4},
        "venue_ids": [place.id],
    }]})
    assert response.status_code == 200 and "conversation" not in response.json()
    request = json.loads(model.calls[0][1]["content"])
    assert request["last_shown_venue_ids"] == [place.id]
    expected = {"districts": ["Kadıköy"], "scores": [{"field": "price_score", "op": ">=", "value": 4.0}]}
    assert request["active_filters"] == expected
    # State held by a browser tab opened before this version.
    response = db_api("POST", CHAT, json={"message": "başka", "conversation": {
        "search": {"query": "", "district": "Kadıköy", "category": None, "score_filters": {"price_score": 4},
                   "exact_scores": [], "min_rating": None, "excluded_categories": [], "excluded_districts": [],
                   "confirmed_scores": False, "awaiting_preference": False, "venue_ids": [place.id]},
        "recommendation": None, "reference_ids": [place.id], "seen_venue_keys": [-place.id], "seen_limit_reached": False,
    }})
    assert response.status_code == 200
    assert json.loads(model.calls[1][1]["content"])["active_filters"] == expected


def test_long_conversations_stay_within_the_request_limit(data, chat):
    add_place(data)
    data.commit()
    reply = None
    for _ in range(8):
        reply = chat("ğ" * 500, {"action": "recommend"}, reply)
    assert len(reply["conversation"]["turns"]) == 6
    body = json.dumps({"message": "ğ" * 500, "history": [], "conversation": reply["conversation"]}, ensure_ascii=False)
    assert len(body.encode()) < 8 * 1024


def test_large_catalogues_send_only_relevant_reviews(data, chat, model, monkeypatch):
    far = add_place(data, name="Uzak", short_review="a" * 60, overall_rating=5)
    near = add_place(data, name="Yakın", short_review="b" * 60, overall_rating=3)
    data.commit()
    monkeypatch.setattr(assistant_catalogue, "MAX_REVIEW_CHARACTERS", 100)
    monkeypatch.setitem(app.dependency_overrides, factory.get_embedding_loader, lambda: lambda: None)
    hits = [type("Hit", (), {"place_id": near.id})]
    monkeypatch.setattr(assistant_catalogue, "semantic_search", lambda *args, **kwargs: hits)

    def rows():
        lines = [json.loads(line) for line in model.calls[-1][0]["content"].splitlines() if line.startswith('{"id"')]
        return {row["id"]: "reviews" in row for row in lines}

    chat("b", {"action": "recommend"})
    assert rows() == {far.id: False, near.id: True}
    monkeypatch.setattr(assistant_catalogue, "semantic_search", lambda *args, **kwargs: 1 / 0)
    chat("Uzak nasıl", {"action": "recommend"})
    assert rows() == {far.id: True, near.id: False}


def test_sentences_are_exact_and_bounded():
    text = "2-3 kez gittim... Fiyat 4.5 lira!  Güzel\n" + "uzun " * 100
    sentences = split_sentences(text)
    assert sentences[:3] == ["2-3 kez gittim...", "Fiyat 4.5 lira!", "Güzel"]
    assert all(len(s) <= 320 and s in text for s in sentences)


def test_plan_parsing_tolerates_nulls_and_fences_and_schema_is_strict():
    plan = parse_plan('```json\n{"action":"recommend","filters":{"districts":null,"address":null},"limit":null}\n```')
    assert plan.filters.districts == [] and plan.limit is None
    assert set(SCHEMA["required"]) == set(SCHEMA["properties"]) and SCHEMA["additionalProperties"] is False


@pytest.mark.parametrize("alias", ["Burger", "burger", "Burgerci", "burgerci", "Hamburgerci"])
def test_burger_and_burgerci_aliases_match_hamburger_category(data, chat, alias):
    from app.categories import canonical_category

    burger = add_place(data, name="Barto's", category="Hamburger", district="Üsküdar")
    add_place(data, name="Bronzo", category="Pizza", district="Kadıköy")
    data.commit()
    # Global custom category management must stay untouched for "Burger" / "Burgerci".
    assert canonical_category(data, "Burger") == "Burger"
    assert canonical_category(data, "Burgerci") == "Burgerci"
    reply = chat("burger öner", {"action": "recommend", "filters": {"categories": [alias]}})
    assert reply["status"] == "success"
    assert ids(reply) == [burger.id]
    assert reply["applied_filters"] == [{"type": "category", "label": "Kategori", "value": "Hamburger"}]


@pytest.mark.parametrize("transient_error", [
    ConnectionResetError("peer reset"),
    ProviderError(503, None),
    ProviderError(429, 3040),
])
def test_transient_failures_retry_once_with_bounded_backoff_and_privacy_safe_logs(
    data, chat, model, monkeypatch, caplog, transient_error,
):
    import ssl
    from http.client import RemoteDisconnected

    add_place(data)
    data.commit()
    now = 0.0
    sleeps = []
    monkeypatch.setattr(planner, "perf_counter", lambda: now)
    monkeypatch.setattr(planner, "wait_backoff", lambda seconds, _disc=None: sleeps.append(seconds))

    def fail_once():
        nonlocal now
        now = 2.0
        return transient_error

    model.plans = [fail_once, {"action": "recommend"}]
    with caplog.at_level("INFO", logger="app.assistant"):
        reply = chat("gizli-mesaj-buraya-sızmamalı", {"action": "recommend"})
    assert reply["status"] == "success"
    assert sleeps == [planner.RETRY_BACKOFF_SECONDS]
    assert len(model.calls) == 2
    assert "Assistant plan failed" in caplog.text
    assert "will_retry=True" in caplog.text
    assert "backoff_ms=500" in caplog.text
    assert "gizli-mesaj-buraya-sızmamalı" not in caplog.text

    # Also verify ssl.SSLError and http.client.HTTPException retry once cleanly.
    for extra in (ssl.SSLError("tls eof"), RemoteDisconnected("closed")):
        now = 0.0
        sleeps.clear()
        model.plans = [extra, {"action": "recommend"}]
        assert chat("kafe", {"action": "recommend"})["status"] == "success"
        assert sleeps == [planner.RETRY_BACKOFF_SECONDS]


@pytest.mark.parametrize("quota_error,expected_retry_after", [
    (ProviderError(429, 3036), None),
    (ProviderError(429, 3036, retry_after=120), "120"),
])
def test_confirmed_daily_quota_exhaustion_is_not_retried_and_returns_distinct_message(
    db_api, data, model, caplog, quota_error, expected_retry_after,
):
    add_place(data)
    data.commit()
    model.plans = [quota_error, {"action": "recommend"}]
    with caplog.at_level("WARNING", logger="app.assistant"):
        response = db_api("POST", CHAT, json={"message": "gizli-sorgu-kota", "conversation": {}})
    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "assistant_unavailable"
    assert "günlük kullanım kotası doldu" in body["error"]["message"]
    assert response.headers.get("Retry-After") == expected_retry_after
    assert len(model.calls) == 1
    assert "reason=provider_daily_quota_exhausted" in caplog.text
    assert "will_retry=False" in caplog.text
    assert "gizli-sorgu-kota" not in caplog.text


@pytest.mark.parametrize("rate_error,expected_retry_after", [
    (ProviderError(429, None), "5"),
    (ProviderError(429, 9999, retry_after=12), "12"),
])
def test_unknown_429_is_not_classified_as_daily_quota_exhaustion(
    db_api, data, model, caplog, rate_error, expected_retry_after,
):
    add_place(data)
    data.commit()
    model.plans = [rate_error, {"action": "recommend"}]
    with caplog.at_level("WARNING", logger="app.assistant"):
        response = db_api("POST", CHAT, json={"message": "kafe öner", "conversation": {}})
    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "assistant_unavailable"
    assert "günlük kullanım kotası doldu" not in body["error"]["message"]
    assert "yoğun" in body["error"]["message"]
    assert response.headers.get("Retry-After") == expected_retry_after
    assert len(model.calls) == 1
    assert "reason=provider_rate_limited" in caplog.text


def test_retry_respects_provider_retry_after_and_skips_when_deadline_cannot_fit(db_api, data, model, monkeypatch):
    add_place(data)
    data.commit()
    now = 0.0
    sleeps = []
    monkeypatch.setattr(planner, "perf_counter", lambda: now)

    def fake_wait(seconds, _disc=None):
        nonlocal now
        sleeps.append(seconds)
        now += seconds

    monkeypatch.setattr(planner, "wait_backoff", fake_wait)

    # Retry-After=18 + MIN_RETRY_SECONDS=3 > 20s budget -> must skip retry and return Retry-After: 18.
    model.plans = [ProviderError(429, 3040, retry_after=18), {"action": "recommend"}]
    response = db_api("POST", CHAT, json={"message": "kafe öner", "conversation": {}})
    assert response.status_code == 503
    assert response.headers.get("Retry-After") == "18"
    assert len(model.calls) == 1
    assert sleeps == []

    # Long and overflowing Retry-After directives must never become a short automatic retry or 5s header.
    from app.rag.providers.http import MAX_CLIENT_RETRY_AFTER, RetryAfter

    for directive, expected_header in [
        (45, "45"),
        (7200, "7200"),
        (10**9, str(MAX_CLIENT_RETRY_AFTER)),
        (RetryAfter(seconds=None, exceeds_cap=True), str(MAX_CLIENT_RETRY_AFTER)),
    ]:
        now = 0.0
        model.calls.clear()
        sleeps.clear()
        model.plans = [ProviderError(429, 3040, retry_after=directive), {"action": "recommend"}]
        response = db_api("POST", CHAT, json={"message": "kafe öner", "conversation": {}})
        assert response.status_code == 503
        assert response.headers.get("Retry-After") == expected_header
        assert len(model.calls) == 1
        assert sleeps == []

    # Retry-After=2 + MIN_RETRY_SECONDS=3 <= 20s budget -> sleeps 2s and succeeds on retry.
    now = 0.0
    model.calls.clear()
    model.timeouts.clear()
    model.plans = [ProviderError(429, 3040, retry_after=2), {"action": "recommend"}]
    response = db_api("POST", CHAT, json={"message": "kafe öner", "conversation": {}})
    assert response.status_code == 200
    assert sleeps == [2.0]
    assert model.timeouts == [20.0, 18.0]


def test_timeout_is_not_retried_logs_structured_cause_and_sets_retry_after(db_api, data, model, caplog):
    add_place(data)
    data.commit()
    model.plans = [TimeoutError("socket timed out"), {"action": "recommend"}]
    with caplog.at_level("WARNING", logger="app.assistant"):
        response = db_api("POST", CHAT, json={"message": "gizli-sorgu-zamanasimi", "conversation": {}})
    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "assistant_unavailable"
    assert "gecikti" in body["error"]["message"]
    assert response.headers.get("Retry-After") == "5"
    assert len(model.calls) == 1
    assert "Assistant plan failed reason=timeout" in caplog.text
    assert "Assistant unavailable reason=provider_timeout" in caplog.text
    assert "gizli-sorgu-zamanasimi" not in caplog.text


def test_end_to_end_deadline_propagates_to_embedding_and_rejects_late_completions(db_api, data, model, monkeypatch):
    add_place(data, name="Uzak", short_review="a" * 60, overall_rating=5)
    add_place(data, name="Yakın", short_review="b" * 60, overall_rating=3)
    data.commit()
    now = 0.0
    monkeypatch.setattr(planner, "perf_counter", lambda: now)
    monkeypatch.setattr(assistant_catalogue, "MAX_REVIEW_CHARACTERS", 100)
    monkeypatch.setitem(app.dependency_overrides, factory.get_embedding_loader, lambda: lambda: None)

    seen_embed_timeouts = []

    def slow_semantic_search(*args, timeout=None, **kwargs):
        nonlocal now
        seen_embed_timeouts.append(timeout)
        now += 12.0
        return []

    monkeypatch.setattr(assistant_catalogue, "semantic_search", slow_semantic_search)
    model.plans = [{"action": "recommend"}]
    response = db_api("POST", CHAT, json={"message": "sessiz yer", "conversation": {}})
    assert response.status_code == 200
    assert seen_embed_timeouts == [20.0]
    assert model.timeouts == [8.0]

    # A completion returning after the absolute deadline must be rejected as 503 timeout.
    now = 0.0
    model.calls.clear()

    def late_plan():
        nonlocal now
        now = 21.0
        return {"action": "recommend"}

    monkeypatch.setattr(assistant_catalogue, "MAX_REVIEW_CHARACTERS", 60_000)
    model.plans = [late_plan]
    late_response = db_api("POST", CHAT, json={"message": "kafe öner", "conversation": {}})
    assert late_response.status_code == 503
    assert late_response.headers.get("Retry-After") == "5"
    assert "gecikti" in late_response.json()["error"]["message"]


def test_client_disconnect_prevents_subsequent_retry(data, model):
    from app.assistant.planner import ClientDisconnected
    from app.assistant.schemas import ChatRequest
    from app.assistant.service import respond

    add_place(data)
    data.commit()
    disconnected = Event()

    def fail_then_disconnect():
        disconnected.set()
        return ProviderError(500, None)

    model.plans = [fail_then_disconnect, {"action": "recommend"}]
    with pytest.raises(ClientDisconnected):
        respond(
            data,
            ChatRequest(message="kafe öner", conversation={}),
            _no_embeddings,
            lambda: GenerationSettings(model, timeout=20),
            disconnected=disconnected,
        )
    assert len(model.calls) == 1


def test_embedding_loader_and_post_embedding_recheck_deadline_and_disconnect(data, model, monkeypatch):
    from app.assistant.planner import ClientDisconnected
    from app.assistant.schemas import ChatRequest
    from app.assistant.service import AssistantUnavailable, respond
    from app.rag import service as rag_service

    add_place(data, name="Uzak", short_review="a" * 60, overall_rating=5)
    add_place(data, name="Yakın", short_review="b" * 60, overall_rating=3)
    data.commit()
    monkeypatch.setattr(assistant_catalogue, "MAX_REVIEW_CHARACTERS", 100)

    # 1. Disconnect during loader() prevents embed_query from ever running.
    disconnected = Event()
    embed_calls = []

    class RecordingProvider:
        dimensions = 3
        model_id = "test:rec"

        def embed_query(self, text: str, *, timeout: float | None = None):
            embed_calls.append(timeout)
            return [1.0, 0.0, 0.0]

    def disconnecting_loader():
        disconnected.set()
        return RecordingProvider()

    with pytest.raises(ClientDisconnected):
        respond(
            data, ChatRequest(message="sakin", conversation={}),
            disconnecting_loader, lambda: GenerationSettings(model, timeout=20),
            disconnected=disconnected,
        )
    assert embed_calls == []

    # 2. Deadline exhaustion during embed_query prevents search_chunks DB retrieval.
    now = 0.0
    monkeypatch.setattr(planner, "perf_counter", lambda: now)
    search_chunks_called = []
    monkeypatch.setattr(rag_service, "search_chunks", lambda *args, **kwargs: search_chunks_called.append(True) or [])

    class SlowEmbeddingProvider:
        dimensions = 3
        model_id = "test:slow"

        def embed_query(self, text: str, *, timeout: float | None = None):
            nonlocal now
            embed_calls.append(timeout)
            now += 25.0
            return [1.0, 0.0, 0.0]

    with pytest.raises(AssistantUnavailable) as exc_info:
        respond(
            data, ChatRequest(message="sakin", conversation={}),
            lambda: SlowEmbeddingProvider(), lambda: GenerationSettings(model, timeout=20),
        )
    assert exc_info.value.reason == "provider_timeout"
    assert embed_calls == [20.0]
    assert search_chunks_called == []
    assert model.calls == []


def test_retry_stops_if_backoff_exhausts_deadline(db_api, data, model, monkeypatch):
    add_place(data)
    data.commit()
    now = 0.0
    monkeypatch.setattr(planner, "perf_counter", lambda: now)

    def advance_during_sleep(_seconds, _disc=None):
        nonlocal now
        now = 25.0

    monkeypatch.setattr(planner, "wait_backoff", advance_during_sleep)
    model.plans = [ProviderError(500, None), {"action": "recommend"}]
    response = db_api("POST", CHAT, json={"message": "kafe öner", "conversation": {}})
    assert response.status_code == 503
    assert response.headers.get("Retry-After") == "5"
    assert len(model.calls) == 1
