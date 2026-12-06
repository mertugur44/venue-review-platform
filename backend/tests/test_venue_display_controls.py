import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


ADMIN = "/api/v1/admin/places"
PUBLIC = "/api/v1/places"
VENUE = {
    "name": "Display test", "city": "Istanbul", "district": "Moda",
    "category": "Cafe", "address": "Street", "overall_rating": 4,
    "last_visit_date": "2026-11-23",
}


@pytest.mark.parametrize("visit_date", ["2026", "2026-11", "2026-11-23", "2024-02-29"])
def test_visit_precision_round_trips_through_create_edit_and_public_api(db_api, admin_headers, visit_date):
    created = db_api("POST", ADMIN, headers=admin_headers, json={**VENUE, "last_visit_date": visit_date})
    assert created.status_code == 201, created.text
    place = created.json()
    assert place["last_visit_date"] == visit_date
    edited = db_api("PATCH", f"{ADMIN}/{place['id']}", headers=admin_headers, json={"name": "Edited"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["last_visit_date"] == visit_date
    assert db_api("GET", f"{PUBLIC}/{place['id']}").json()["last_visit_date"] == visit_date


@pytest.mark.parametrize("invalid", ["0000", "2026-00", "2026-13", "2026-2", "2026-02-29", "2026-11-31", 2026])
def test_invalid_visit_date_is_rejected(db_api, admin_headers, invalid):
    response = db_api("POST", ADMIN, headers=admin_headers, json={**VENUE, "last_visit_date": invalid})
    assert response.status_code == 422, response.text


def test_framing_follows_photo_and_can_be_reset(db_api, admin_headers, postgres_connection):
    point = {"x": 21, "y": 75, "zoom": 140}
    urls = ["https://example.test/first.jpg", "https://example.test/second.jpg"]
    created = db_api("POST", ADMIN, headers=admin_headers, json={
        **VENUE, "photos": [{"url": urls[0], "focal_point": point}, {"url": urls[1]}],
    })
    assert created.status_code == 201, created.text
    place = created.json()
    first, second = place["photos"]
    assert first["focal_point"] == point
    config = Config("alembic.ini", attributes={"connection": postgres_connection})
    with pytest.raises(DBAPIError, match="discard photo zoom"), postgres_connection.begin_nested():
        command.downgrade(config, "0007_venue_display_controls")
    assert second["focal_point"] is None
    public = f"{PUBLIC}/{place['id']}"
    assert db_api("GET", public).json()["photos"] == [first, second]
    path = f"{ADMIN}/{place['id']}"
    photos = [{"photo_id": second["id"]}, {"photo_id": first["id"], "focal_point": {"x": 5, "y": 90}}]
    edited = db_api("PATCH", path, headers=admin_headers, json={"photos": photos, "last_visit_date": "2026"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["last_visit_date"] == "2026"
    assert edited.json()["updated_at"] != place["updated_at"]
    assert db_api("GET", public).json()["photos"][1]["focal_point"] == {"x": 5, "y": 90}
    assert [p["url"] for p in edited.json()["photos"]] == urls[::-1]

    photos[1]["focal_point"] = None
    reset = db_api("PATCH", path, headers=admin_headers, json={"photos": photos})
    assert reset.status_code == 200, reset.text
    assert reset.json()["photos"][1]["focal_point"] is None
    assert reset.json()["updated_at"] != edited.json()["updated_at"]


@pytest.mark.parametrize("point", [
    {"x": -1, "y": 50}, {"x": 50, "y": 101}, {"x": "50", "y": 50}, {"x": 50},
    {"x": 50, "y": 50, "zoom": 99}, {"x": 50, "y": 50, "zoom": 201},
    {"x": 50, "y": 50, "zoom": "140"},
])
def test_invalid_focal_point_is_rejected(db_api, admin_headers, point):
    response = db_api("POST", ADMIN, headers=admin_headers, json={
        **VENUE, "photos": [{"url": "https://example.test/photo.jpg", "focal_point": point}],
    })
    assert response.status_code == 422, response.text


def test_display_migration_preserves_legacy_and_guards_downgrade(db_api, admin_headers, postgres_connection):
    connection = postgres_connection
    config = Config("alembic.ini", attributes={"connection": connection})
    previous = "0006_venue_score_dimensions"
    command.downgrade(config, previous)
    venue_id = connection.scalar(text("""
        INSERT INTO places (name, city, district, category, address, overall_rating, last_visit_date, status)
        VALUES ('Old place', 'Istanbul', 'Moda', 'Cafe', 'Street', 4, '2026-11-23', 'published')
        RETURNING id
    """))
    params = {"id": venue_id}
    photo_id = connection.scalar(text("""
        INSERT INTO photos (place_id, position, url)
        VALUES (:id, 0, 'https://example.test/legacy.jpg') RETURNING id
    """), params)
    with pytest.raises(DBAPIError, match="outside supported year range"), connection.begin_nested():
        connection.execute(text("UPDATE places SET last_visit_date = DATE '0001-01-01 BC' WHERE id = :id"), params)
        command.upgrade(config, "head")

    command.upgrade(config, "head")
    public = f"{PUBLIC}/{venue_id}"
    original = db_api("GET", public).json()
    assert original["last_visit_date"] == "2026-11-23"
    assert original["photos"][0]["id"] == photo_id
    assert original["photos"][0]["focal_point"] is None
    command.downgrade(config, previous)
    command.upgrade(config, "head")
    assert db_api("GET", public).json() == original

    path = f"{ADMIN}/{venue_id}"
    partial = db_api("PATCH", path, headers=admin_headers, json={"last_visit_date": "2026-11"})
    assert partial.status_code == 200, partial.text
    with pytest.raises(DBAPIError, match="discard visit date precision"), connection.begin_nested():
        command.downgrade(config, previous)

    framed = db_api("PATCH", path, headers=admin_headers, json={
        "last_visit_date": VENUE["last_visit_date"],
        "photos": [{"photo_id": photo_id, "focal_point": {"x": 10, "y": 90}}],
    })
    assert framed.status_code == 200, framed.text
    with pytest.raises(DBAPIError, match="discard photo framing"), connection.begin_nested():
        command.downgrade(config, previous)
    assert db_api("GET", public).json()["photos"][0]["focal_point"] == {"x": 10, "y": 90}
