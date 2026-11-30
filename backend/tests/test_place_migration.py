import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


def test_foundation_data_is_preserved_and_can_be_published(db_api, postgres_connection, admin_headers):
    connection = postgres_connection
    assert connection.scalar(text("SELECT count(*) FROM places")) == 0, "Use an empty test database"
    config = Config("alembic.ini", attributes={"connection": connection})
    command.downgrade(config, "0001_initial_schema")

    author_id = connection.scalar(text("INSERT INTO users (display_name) VALUES ('Owner') RETURNING id"))
    place_id = connection.scalar(text("""
        INSERT INTO places (name, district, place_type)
        VALUES ('Legacy cafe', 'Moda', 'Kafe') RETURNING id
    """))
    for day, score, body in (
        ("2026-01-02", 3, "Older"),
        ("2026-01-03", 4, "Same day, earlier row"),
        ("2026-01-03", 5, "Current"),
    ):
        visit_id = connection.scalar(text("""
            INSERT INTO visits (place_id, visited_on)
            VALUES (:place_id, :day) RETURNING id
        """), {"place_id": place_id, "day": day})
        connection.execute(text("""
            INSERT INTO reviews (visit_id, author_id, body)
            VALUES (:visit_id, :author_id, :body)
        """), {"visit_id": visit_id, "author_id": author_id, "body": body})
        connection.execute(
            text("INSERT INTO ratings (visit_id, score) VALUES (:visit_id, :score)"),
            {"visit_id": visit_id, "score": score},
        )
    connection.execute(
        text("INSERT INTO photos (place_id, storage_key) VALUES (:id, 'place-photo')"),
        {"id": place_id},
    )
    connection.execute(
        text("INSERT INTO photos (visit_id, storage_key) VALUES (:id, 'visit-photo')"),
        {"id": visit_id},
    )

    command.upgrade(config, "head")
    command.downgrade(config, "0001_initial_schema")
    assert connection.scalar(text("SELECT visit_id FROM photos WHERE storage_key = 'visit-photo'")) == visit_id
    assert connection.scalar(text("SELECT place_id FROM photos WHERE storage_key = 'visit-photo'")) is None
    command.upgrade(config, "head")
    assert connection.scalar(text("SELECT count(*) FROM reviews")) == 3

    public = f"/api/v1/places/{place_id}"
    admin = f"/api/v1/admin/places/{place_id}"
    assert db_api("GET", public).status_code == 404
    assert db_api("GET", "/api/v1/places").json()["items"] == []
    legacy = db_api("GET", admin, headers=admin_headers).json()
    assert legacy["city"] is None
    assert legacy["category"] == "Kafe"
    assert legacy["overall_rating"] == 5
    assert legacy["short_review"] == "Current"
    assert legacy["last_visit_date"] == "2026-01-03"
    assert [photo["url"] for photo in legacy["photos"]] == [None, None]

    response = db_api(
        "PATCH", admin, headers=admin_headers, json={"city": "İstanbul", "address": "Sahil Sokak"}
    )
    assert response.status_code == 200, response.text
    assert db_api("GET", public).json() == response.json()
    with pytest.raises(DBAPIError, match="Downgrade would discard place MVP data"):
        with connection.begin_nested():
            command.downgrade(config, "0001_initial_schema")
