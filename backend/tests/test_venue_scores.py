import json
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.venue_scores import SCORE_DIMENSIONS, derive_rating, round_rating


ADMIN = "/api/v1/admin/places"
PUBLIC = "/api/v1/places"
VENUE = {
    "name": "Puanlı mekan",
    "city": "İstanbul",
    "district": "Moda",
    "address": "Sahil Sokak",
    "category": "Cafe",
    "last_visit_date": "2026-11-01",
}
SCORES = dict(zip(SCORE_DIMENSIONS, (3, 3.5, 3, 3.5), strict=True))


@pytest.mark.parametrize(("average", "expected"), [
    ("1.0", "1.0"), ("3.15", "3.0"), ("3.25", "3.5"),
    ("3.35", "3.5"), ("4.75", "5.0"), ("5.0", "5.0"),
])
def test_round_rating_half_up(average, expected):
    assert round_rating(Decimal(average)) == Decimal(expected)


def test_equal_weight_average():
    scores = tuple(map(Decimal, ("1", "2.5", "3.5", "4")))
    for index in range(len(scores)):
        assert derive_rating(scores[index:] + scores[:index]) == Decimal("3")
    assert derive_rating(tuple(map(Decimal, ("1", "2", "3", "4")))) == Decimal("2.5")


@pytest.mark.parametrize(("values", "expected"), [
    ((1, 1, 1, 1), 1), ((3, 3.5, 3, 3.5), 3.5), ((4.5, 5, 4.5, 5), 5), ((5, 5, 5, 5), 5),
])
def test_create_publishes_dimensions_and_derived_rating(db_api, admin_headers, values, expected):
    dimensions = dict(zip(SCORE_DIMENSIONS, values, strict=True))
    response = db_api("POST", ADMIN, headers=admin_headers, json={**VENUE, **dimensions})
    assert response.status_code == 201, response.text
    saved = response.json()
    for result in (saved, db_api("GET", f"{PUBLIC}/{saved['id']}").json()):
        assert {field: result[field] for field in SCORE_DIMENSIONS} == dimensions
        assert result["overall_rating"] == result["rating"] == expected


@pytest.mark.parametrize("value", [0.5, 5.5, 3.15, 3.25, "4.5", "NaN", None, True])
def test_invalid_dimension_is_rejected_on_create_and_patch(db_api, admin_headers, value):
    created = db_api("POST", ADMIN, headers=admin_headers, json={**VENUE, **SCORES})
    assert created.status_code == 201, created.text
    path = f"{ADMIN}/{created.json()['id']}"
    for method, url, payload in (
        ("POST", ADMIN, {**VENUE, **SCORES, "taste_score": value}),
        ("PATCH", path, {"taste_score": value}),
    ):
        response = db_api(method, url, headers=admin_headers, json=payload)
        assert response.status_code == 422, response.text
        assert response.json()["detail"][0]["loc"] == ["body", "taste_score"]
    assert db_api("GET", path, headers=admin_headers).json() == created.json()


def test_invalid_raw_nan_and_incomplete_dimensions_are_rejected(db_api, admin_headers):
    headers = {**admin_headers, "Content-Type": "application/json"}
    payload = json.dumps({**VENUE, **SCORES, "price_score": "NONFINITE"}).replace('"NONFINITE"', "NaN")
    response = db_api("POST", ADMIN, headers=headers, content=payload)
    assert response.status_code == 422, response.text
    assert response.json()["detail"][0]["loc"] == ["body", "price_score"]
    for payload in ({**VENUE, "taste_score": 3}, {**VENUE, "taste_score": 3, "overall_rating": 4}):
        assert db_api("POST", ADMIN, headers=admin_headers, json=payload).status_code == 422


def test_legacy_rating_and_structured_edit(db_api, admin_headers):
    legacy = db_api("POST", ADMIN, headers=admin_headers, json={**VENUE, "overall_rating": 2.5})
    assert legacy.status_code == 201, legacy.text
    place = legacy.json()
    assert place["rating"] == place["overall_rating"] == 2.5
    assert all(place[field] is None for field in SCORE_DIMENSIONS)
    path = f"{ADMIN}/{place['id']}"

    edited = db_api("PATCH", path, headers=admin_headers, json={"short_review": "Yorum"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["rating"] == 2.5
    assert db_api("PATCH", path, headers=admin_headers, json={"taste_score": 4}).status_code == 422

    converted = db_api("PATCH", path, headers=admin_headers, json={**SCORES, "overall_rating": 2})
    assert converted.status_code == 200, converted.text
    assert converted.json()["rating"] == 3.5
    changed = db_api("PATCH", path, headers=admin_headers, json={"price_score": 5})
    assert changed.status_code == 200, changed.text
    assert changed.json()["rating"] == changed.json()["overall_rating"] == 3.5
    changed = db_api("PATCH", path, headers=admin_headers, json={"taste_score": 5, "overall_rating": 1})
    assert changed.status_code == 200, changed.text
    assert changed.json()["rating"] == 4
    assert changed.json()["price_score"] == 5
    assert changed.json()["updated_at"] != place["updated_at"]
    assert db_api("GET", f"{PUBLIC}/{place['id']}").json()["rating"] == 4


def test_score_migration_round_trip_and_data_loss_guard(db_api, admin_headers, postgres_connection):
    connection = postgres_connection
    config = Config("alembic.ini", attributes={"connection": connection})
    command.downgrade(config, "0005_rag_foundation")
    place_id = connection.scalar(text("""
        INSERT INTO places (name, city, district, category, address, overall_rating, last_visit_date, short_review, status)
        VALUES ('Existing', 'Istanbul', 'Moda', 'Cafe', 'Address', 3.5, '2026-11-01', 'Original review', 'published')
        RETURNING id
    """))
    keys = {"id": place_id}
    photo_id = connection.scalar(text("""
        INSERT INTO photos (place_id, url, position) VALUES (:id, 'https://example.com/venue.jpg', 0)
        RETURNING id
    """), keys)
    chunk_id = connection.scalar(text("""
        INSERT INTO review_chunks (place_id, source_field, position, content)
        VALUES (:id, 'short_review', 0, 'Original review') RETURNING id
    """), keys)
    read_original = text("SELECT id, status, overall_rating, updated_at FROM places WHERE id = :id")
    original = connection.execute(read_original, keys).one()

    command.upgrade(config, "head")
    public = db_api("GET", f"{PUBLIC}/{place_id}")
    assert public.status_code == 200
    assert public.json()["rating"] == 3.5
    assert all(public.json()[field] is None for field in SCORE_DIMENSIONS)
    assert public.json()["photos"][0]["id"] == photo_id
    command.downgrade(config, "0005_rag_foundation")
    assert connection.execute(read_original, keys).one() == original
    assert connection.scalar(text("SELECT id FROM review_chunks WHERE place_id = :id"), keys) == chunk_id
    command.upgrade(config, "head")

    for assignments, constraint in (
        (
            "taste_score = 3.2, price_score = 3.5, atmosphere_score = 3, location_score = 3.5",
            "ck_places_taste_score_valid",
        ),
        ("taste_score = 3.5", "ck_places_derived_rating"),
        ("taste_score = 5, price_score = 5, atmosphere_score = 5, location_score = 5", "ck_places_derived_rating"),
    ):
        with pytest.raises(IntegrityError, match=constraint), connection.begin_nested():
            connection.execute(text(f"UPDATE places SET {assignments} WHERE id = :id"), keys)

    scored = db_api("PATCH", f"{ADMIN}/{place_id}", headers=admin_headers, json=SCORES)
    assert scored.status_code == 200, scored.text
    with pytest.raises(DBAPIError, match="Downgrade would discard venue scoring dimensions"):
        with connection.begin_nested():
            command.downgrade(config, "0005_rag_foundation")
    assert db_api("GET", f"{PUBLIC}/{place_id}").json()["taste_score"] == 3
