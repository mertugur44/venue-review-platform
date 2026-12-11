from decimal import Decimal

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
    assert legacy["status"] == "draft"
    assert legacy["category"] == "Kafe"
    assert legacy["overall_rating"] == 5
    assert legacy["short_review"] == "Current"
    assert legacy["last_visit_date"] == "2026-01-03"
    assert [photo["url"] for photo in legacy["photos"]] == [None, None]

    response = db_api(
        "PATCH", admin, headers=admin_headers,
        json={"city": "İstanbul", "address": "Sahil Sokak", "status": "published"},
    )
    assert response.status_code == 200, response.text
    private_fields = {
        "status", "created_by", "updated_by", "created_by_display_name", "updated_by_display_name",
        "submitted_by", "submitted_at", "approved_by", "approved_at",
    }
    assert db_api("GET", public).json() == {key: value for key, value in response.json().items() if key not in private_fields}
    with pytest.raises(DBAPIError, match="Downgrade would discard place MVP data"):
        with connection.begin_nested():
            command.downgrade(config, "0001_initial_schema")


def test_half_step_migration_preserves_ratings(postgres_connection):
    connection = postgres_connection
    config = Config("alembic.ini", attributes={"connection": connection})
    command.downgrade(config, "0002_place_mvp")

    rated_id = connection.scalar(text("""
        INSERT INTO places (name, district, category, overall_rating)
        VALUES ('Rated cafe', 'Moda', 'Kafe', 4) RETURNING id
    """))
    unrated_id = connection.scalar(text("""
        INSERT INTO places (name, district, category)
        VALUES ('Unrated cafe', 'Moda', 'Kafe') RETURNING id
    """))
    read_rating = text("SELECT overall_rating FROM places WHERE id = :id")
    command.upgrade(config, "head")
    rating = connection.scalar(read_rating, {"id": rated_id})
    assert isinstance(rating, Decimal)
    assert rating == Decimal("4")
    assert connection.scalar(read_rating, {"id": unrated_id}) is None

    update_rating = text("UPDATE places SET overall_rating = :rating WHERE id = :id")
    connection.execute(update_rating, {"rating": Decimal("3.5"), "id": rated_id})
    with pytest.raises(DBAPIError, match="Downgrade would discard fractional overall ratings"):
        with connection.begin_nested():
            command.downgrade(config, "0002_place_mvp")
    assert connection.scalar(read_rating, {"id": rated_id}) == Decimal("3.5")

    connection.execute(update_rating, {"rating": Decimal("4"), "id": rated_id})
    command.downgrade(config, "0002_place_mvp")
    rating = connection.scalar(read_rating, {"id": rated_id})
    assert isinstance(rating, int)
    assert rating == 4
    assert connection.scalar(read_rating, {"id": unrated_id}) is None


def test_admin_migration_preserves_public_status_and_photo_order(db_api, postgres_connection):
    connection = postgres_connection
    config = Config("alembic.ini", attributes={"connection": connection})
    command.downgrade(config, "0003_half_step_rating")
    place_id = connection.scalar(text("""
        INSERT INTO places (name, city, district, category, address, overall_rating, last_visit_date)
        VALUES ('Existing cafe', 'Istanbul', 'Moda', 'Kafe', 'Sahil Sokak', 3.5, '2026-11-01')
        RETURNING id
    """))
    urls = ["https://example.com/first.jpg", "https://example.com/second.jpg"]
    for url in urls:
        connection.execute(
            text("INSERT INTO photos (place_id, url) VALUES (:id, :url)"),
            {"id": place_id, "url": url},
        )

    command.upgrade(config, "head")
    response = db_api("GET", f"/api/v1/places/{place_id}")
    assert response.status_code == 200, response.text
    assert [photo["url"] for photo in response.json()["photos"]] == urls
    connection.execute(text("UPDATE places SET status = 'draft' WHERE id = :id"), {"id": place_id})
    with pytest.raises(DBAPIError, match="Downgrade would expose unpublished places"):
        with connection.begin_nested():
            command.downgrade(config, "0003_half_step_rating")


def test_admin_migration_rejects_downgrade_with_custom_photo_order(db_api, postgres_connection, admin_headers):
    config = Config("alembic.ini", attributes={"connection": postgres_connection})
    place_id = postgres_connection.scalar(text("""
        INSERT INTO places (name, district, category)
        VALUES ('Cafe', 'Moda', 'Kafe') RETURNING id
    """))
    path = f"/api/v1/admin/places/{place_id}"
    response = db_api("PATCH", path, headers=admin_headers, json={
        "photos": [{"url": "https://example.com/first.jpg"}, {"url": "https://example.com/second.jpg"}],
    })
    assert response.status_code == 200, response.text
    original = [photo["id"] for photo in response.json()["photos"]]

    def reorder(ids):
        response = db_api("PATCH", path, headers=admin_headers, json={
            "photos": [{"photo_id": photo_id} for photo_id in ids],
        })
        assert response.status_code == 200, response.text

    reorder(original[::-1])
    with pytest.raises(DBAPIError, match="Downgrade would discard custom photo order"):
        with postgres_connection.begin_nested():
            command.downgrade(config, "0003_half_step_rating")
    assert [photo["id"] for photo in db_api("GET", path, headers=admin_headers).json()["photos"]] == original[::-1]

    reorder(original)
    command.downgrade(config, "0003_half_step_rating")
    command.upgrade(config, "head")
    assert [photo["id"] for photo in db_api("GET", path, headers=admin_headers).json()["photos"]] == original
