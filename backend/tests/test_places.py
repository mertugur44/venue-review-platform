import json
from datetime import datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError


PUBLIC = "/api/v1/places"
ADMIN = "/api/v1/admin/places"


def public_fields(place):
    private_fields = {
        "status", "created_by", "updated_by", "created_by_display_name", "updated_by_display_name",
        "submitted_by", "submitted_at", "approved_by", "approved_at",
    }
    return {key: value for key, value in place.items() if key not in private_fields}


@pytest.fixture
def place_payload():
    return {
        "name": "  Kıyı Kahve  ",
        "city": "İstanbul",
        "district": "Moda",
        "address": "Sahil Sokak 12",
        "category": "Kafe",
        "overall_rating": 3.5,
        "short_review": "Sakin bir akşam.",
        "pros": "Kahve ve servis",
        "last_visit_date": "2026-11-01",
        "photos": [
            {"url": "https://example.com/cafe.jpg", "caption": "Salon"},
            {"url": "https://example.com/coffee.jpg"},
        ],
    }


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong-token"}, {"Authorization": "Basic dGVzdA=="}],
)
def test_admin_routes_require_authentication(request_api, admin_headers, headers):
    for method, path in (
        ("GET", ADMIN),
        ("GET", f"{ADMIN}/1"),
        ("GET", f"{ADMIN}/categories"),
        ("POST", ADMIN),
        ("PATCH", f"{ADMIN}/1"),
        ("DELETE", f"{ADMIN}/1"),
    ):
        response = request_api(method, path, headers=headers, json={})
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_unconfigured_admin_token_fails_closed(request_api, monkeypatch):
    monkeypatch.delenv("ADMIN_API_TOKEN", raising=False)
    response = request_api("GET", ADMIN, headers={"Authorization": "Bearer " + "x" * 32})
    assert response.status_code == 401


def test_create_update_and_delete_place(db_api, admin_headers, place_payload, postgres_connection):
    response = db_api("POST", ADMIN, json=place_payload, headers=admin_headers)
    assert response.status_code == 201, response.text
    place = response.json()
    assert place["name"] == "Kıyı Kahve"
    assert place["overall_rating"] == 3.5
    assert place["cons"] is None
    assert place["updated_at"] == place["created_at"]
    assert [photo["caption"] for photo in place["photos"]] == ["Salon", None]
    assert set(place["photos"][0]) == {"id", "url", "caption", "focal_point"}
    assert place["photos"][0]["focal_point"] is None

    public_path = f"{PUBLIC}/{place['id']}"
    admin_path = f"{ADMIN}/{place['id']}"
    assert place["status"] == "published"
    assert db_api("GET", public_path).json() == public_fields(place)
    assert db_api("GET", admin_path, headers=admin_headers).json() == place

    response = db_api(
        "PATCH", admin_path, headers=admin_headers,
        json={"last_visit_date": "2026-11-29", "overall_rating": 4.5, "short_review": None},
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["id"] == place["id"]
    assert updated["created_at"] == place["created_at"]
    assert datetime.fromisoformat(updated["updated_at"]) > datetime.fromisoformat(place["updated_at"])
    assert updated["last_visit_date"] == "2026-11-29"
    assert updated["overall_rating"] == 4.5
    assert updated["short_review"] is None
    assert updated["photos"] == place["photos"]
    assert db_api("PATCH", admin_path, json={}, headers=admin_headers).json() == updated
    assert db_api("GET", public_path).json() == public_fields(updated)

    response = db_api(
        "PATCH", admin_path, headers=admin_headers, json={"photos": [{"url": "https://example.com/new.jpg"}]}
    )
    assert response.status_code == 200, response.text
    gallery_update = response.json()
    assert datetime.fromisoformat(gallery_update["updated_at"]) > datetime.fromisoformat(updated["updated_at"])
    assert [photo["url"] for photo in gallery_update["photos"]] == ["https://example.com/new.jpg"]
    assert db_api("PATCH", admin_path, json={"photos": []}, headers=admin_headers).json()["photos"] == []

    restored = db_api("PATCH", admin_path, json={"photos": place_payload["photos"]}, headers=admin_headers)
    assert restored.status_code == 200
    assert len(restored.json()["photos"]) == len(place_payload["photos"])
    response = db_api("DELETE", admin_path, headers=admin_headers)
    assert response.status_code == 204
    assert response.content == b""
    assert db_api("GET", public_path).status_code == 404
    assert db_api("PATCH", admin_path, json={}, headers=admin_headers).status_code == 404
    assert db_api("DELETE", admin_path, headers=admin_headers).status_code == 404
    assert not postgres_connection.scalar(
        text("SELECT count(*) FROM photos WHERE place_id = :id"), {"id": place["id"]}
    )


def test_category_catalog_reuses_canonical_names_and_preserves_legacy(
    db_api, admin_headers, place_payload, postgres_connection,
):
    legacy_id = postgres_connection.scalar(text("""
        INSERT INTO places (name, district, category, status)
        VALUES ('Eski kayıt', 'Moda', 'hamburgerci', 'draft')
        RETURNING id
    """))
    legacy_path = f"{ADMIN}/{legacy_id}"

    def create(category, **fields):
        return db_api(
            "POST", ADMIN, headers=admin_headers,
            json={**place_payload, "category": category, **fields},
        )

    defaults = [
        "Cafe", "Fırın", "Hamburger", "Pizza", "Pide", "Tatlı", "Tavuk",
        "Kebap", "Döner", "Esnaf Lokantası", "Restoran",
    ]
    assert db_api("GET", f"{ADMIN}/categories", headers=admin_headers).json() == defaults

    for supplied, expected in (
        ("Hamburger", "Hamburger"), (" hamburger ", "Hamburger"), ("hamburgerci", "Hamburger"),
        ("cafe", "Cafe"), (" KAFE ", "Cafe"), (" esnaf   lokantası ", "Esnaf Lokantası"),
    ):
        response = create(supplied)
        assert response.status_code == 201, response.text
        assert response.json()["category"] == expected

    custom = create("  Akdeniz   mutfağı ", status="draft")
    assert custom.status_code == 201, custom.text
    assert custom.json()["category"] == "Akdeniz Mutfağı"
    assert create("AKDENİZ\tMUTFAĞI").json()["category"] == "Akdeniz Mutfağı"
    assert db_api("GET", f"{ADMIN}/categories", headers=admin_headers).json() == [*defaults, "Akdeniz Mutfağı"]
    assert create(" \t ").status_code == 422

    filtered = db_api("GET", PUBLIC, params={"category": "Akdeniz Mutfağı"}).json()["items"]
    assert [place["category"] for place in filtered] == ["Akdeniz Mutfağı"]
    edited = db_api("PATCH", legacy_path, headers=admin_headers, json={"name": "Yeni ad"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["category"] == "hamburgerci"
    assert db_api("PATCH", legacy_path, headers=admin_headers, json={"category": "hamburgerci"}).json()["category"] == "hamburgerci"
    changed = db_api("PATCH", legacy_path, headers=admin_headers, json={"category": "Hamburger"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["category"] == "Hamburger"


def test_list_search_filters_and_pagination(db_api, admin_headers, place_payload):
    for name, district, category in (
        ("Coffee 100%", "Moda", "Kafe"),
        ("Coffee Corner", "Moda", "Restoran"),
        ("Coffee Garden", "Kadıköy", "Kafe"),
    ):
        response = db_api(
            "POST", ADMIN, headers=admin_headers,
            json={**place_payload, "name": name, "district": district, "category": category},
        )
        assert response.status_code == 201, response.text

    def list_page(**params):
        response = db_api("GET", PUBLIC, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    combined = list_page(q="  COFFEE ", district="moda", category="CAFE")
    assert [place["name"] for place in combined["items"]] == ["Coffee 100%"]
    assert combined["items"][0]["overall_rating"] == 3.5
    admin_list = db_api("GET", ADMIN, headers=admin_headers, params={"q": "Coffee 100%"})
    assert admin_list.status_code == 200, admin_list.text
    assert [public_fields(place) | {"creator_label": None} for place in admin_list.json()["items"]] == combined["items"]
    assert [place["name"] for place in list_page(q="%")["items"]] == ["Coffee 100%"]
    page = list_page(q="coffee", limit=1, offset=1)
    assert (page["limit"], page["offset"]) == (1, 1)
    assert [place["name"] for place in page["items"]] == ["Coffee Corner"]
    assert not list_page(q="missing")["items"]
    for params in ({"limit": 0}, {"offset": -1}, {"q": "  "}):
        assert db_api("GET", PUBLIC, params=params).status_code == 422


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", " "), ("city", None), ("district", 12), ("address", ""),
        ("category", "x" * 81), ("short_review", "bad\x00text"),
        ("last_visit_date", "2026-02-30"), ("last_visit_date", 0),
        ("photos", None), ("photos", [{"url": "file:///tmp/photo.jpg"}]),
        ("photos", [{"url": "https://user:pass@example.com/photo.jpg"}]),
        ("photos", [{"url": "https://example.com/photo.jpg"}] * 31),
        ("updated_at", "2026-11-01T00:00:00Z"),
    ],
)
def test_create_validation(db_api, admin_headers, place_payload, field, value):
    response = db_api(
        "POST", ADMIN, headers=admin_headers, json={**place_payload, field: value},
    )
    assert response.status_code == 422, response.text
    assert any(field in error["loc"] for error in response.json()["detail"])


def test_required_fields_and_invalid_patch(db_api, admin_headers, place_payload):
    for field in ("city", "address", "last_visit_date", "overall_rating"):
        response = db_api(
            "POST", ADMIN, headers=admin_headers,
            json={key: value for key, value in place_payload.items() if key != field},
        )
        assert response.status_code == 422
    response = db_api("POST", ADMIN, json=place_payload, headers=admin_headers)
    place = response.json()
    for patch in ({"city": None}, {"photos": None}, {"created_at": None}):
        response = db_api("PATCH", f"{ADMIN}/{place['id']}", headers=admin_headers, json=patch)
        assert response.status_code == 422, response.text
    assert db_api("GET", f"{PUBLIC}/{place['id']}").json() == public_fields(place)


@pytest.mark.parametrize(("rating", "updated_rating"), [
    (1.0, 5.0), (1.5, 1.0), (2.0, 1.5), (2.5, 2.0), (3.0, 2.5),
    (3.5, 3.0), (4, 3.5), (4.0, 4.5), (4.5, 4), (5.0, 4.0),
])
def test_create_and_patch_accept_valid_rating(db_api, admin_headers, place_payload, rating, updated_rating):
    response = db_api(
        "POST", ADMIN, headers=admin_headers, json={**place_payload, "overall_rating": rating},
    )
    assert response.status_code == 201, response.text
    place = response.json()
    assert place["overall_rating"] == rating
    response = db_api(
        "PATCH", f"{ADMIN}/{place['id']}", headers=admin_headers, json={"overall_rating": updated_rating},
    )
    assert response.status_code == 200, response.text
    assert response.json()["overall_rating"] == updated_rating


@pytest.mark.parametrize("rating", [0.5, 3.2, 3.5000000001, 5.5, True, "4", None])
def test_create_and_patch_reject_invalid_rating(db_api, admin_headers, place_payload, rating):
    result = db_api("POST", ADMIN, headers=admin_headers, json=place_payload)
    assert result.status_code == 201, result.text
    place = result.json()
    for method, path, payload in (
        ("POST", ADMIN, {**place_payload, "overall_rating": rating}),
        ("PATCH", f"{ADMIN}/{place['id']}", {"overall_rating": rating}),
    ):
        response = db_api(method, path, headers=admin_headers, json=payload)
        assert response.status_code == 422, response.text
        assert response.json()["detail"][0]["loc"] == ["body", "overall_rating"]
    assert db_api("GET", f"{PUBLIC}/{place['id']}").json() == public_fields(place)


@pytest.mark.parametrize("rating", ["3.5000000000000001", "5.0000000000000001", "0.99999999999999999"])
@pytest.mark.parametrize("method", ["POST", "PATCH"])
def test_rejects_raw_json_rating_that_would_round_to_valid_value(
    db_api, admin_headers, place_payload, rating, method,
):
    path, payload = ADMIN, place_payload
    if method == "PATCH":
        initial = db_api("POST", ADMIN, headers=admin_headers, json={**place_payload, "overall_rating": 2.5})
        assert initial.status_code == 201, initial.text
        place = initial.json()
        path, payload = f"{ADMIN}/{place['id']}", {}
    content = json.dumps({**payload, "overall_rating": "rating_token"}).replace('"rating_token"', rating)
    response = db_api(
        method, path, content=content, headers={**admin_headers, "Content-Type": "application/json"},
    )
    assert response.status_code == 422, response.text
    assert response.json()["detail"][0]["loc"] == ["body", "overall_rating"]
    if method == "PATCH":
        assert db_api("GET", f"{PUBLIC}/{place['id']}").json() == public_fields(place)


@pytest.mark.parametrize(
    ("rating", "constraint"),
    [("0.5", "range"), ("3.2", "step"), ("3.50001", "step"), ("5.5", "range")],
)
def test_database_rejects_invalid_rating(postgres_connection, rating, constraint):
    with pytest.raises(IntegrityError, match=f"ck_places_overall_rating_{constraint}"):
        postgres_connection.execute(text("""
            INSERT INTO places (name, district, category, overall_rating)
            VALUES ('Invalid score', 'Moda', 'Kafe', CAST(:rating AS numeric))
        """), {"rating": rating})
