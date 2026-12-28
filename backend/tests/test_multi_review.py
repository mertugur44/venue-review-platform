import json

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.attribute_legacy_evaluations import attribute_legacy_evaluations
from app.rag.indexing import backfill
from app.rag.service import semantic_search
from test_account_auth import create_user
from test_admin_panel import png
from test_rag_backfill import FakeProvider

from test_venue_workflow import MANAGE, PUBLIC, actor, change, create


IDENTITY = {
    "name": "Zula Burger", "city": "İstanbul", "district": "Kadıköy",
    "address": "Caferağa Mahallesi, Moda Cad. No: 5", "category": "Cafe",
}
REVIEW = {"overall_rating": 3.5, "last_visit_date": "2026-11-02", "short_review": "İkinci yorum."}


def candidates(api, headers, **fields):
    response = api("POST", f"{MANAGE}/venue-candidates", headers=headers, json=IDENTITY | fields)
    assert response.status_code == 200, response.text
    return response.json()


def test_candidate_normalization_and_branch_boundaries(db_api, actor):
    _, admin = actor("admin", role="admin")
    _, editor = actor("first")
    assert candidates(db_api, editor) == []
    create(db_api, admin, **IDENTITY)
    matches = candidates(db_api, editor, name=" ZULA   burger! ", city="ISTANBUL",
                         address="caferaga Mah.   moda cad, no 5")
    assert len(matches) == 1 and matches[0]["name"] == "Zula Burger"
    assert candidates(db_api, editor, address="Caferağa Mah Moda Cad No 6") == []
    assert candidates(db_api, editor, district="Üsküdar") == []
    assert db_api("POST", f"{MANAGE}/venue-candidates", json=IDENTITY).status_code == 401


def test_publish_two_independent_reviews(db_api, actor, postgres_connection):
    _, admin = actor("admin", role="admin")
    _, editor = actor("first")
    _, other = actor("second")
    original = create(db_api, admin, **IDENTITY, photos=[{"url": "https://example.com/a.png"}])
    [venue] = candidates(db_api, editor)
    attach = f"{MANAGE}/venues/{venue['venue_id']}/reviews"
    grouped = f"{PUBLIC}/{original['id']}/reviews"
    assert db_api("POST", attach, headers=editor, json=REVIEW | {"status": "published"}).status_code == 403
    assert db_api("POST", attach, headers=editor, json=REVIEW | {"name": "Elsewhere"}).status_code == 422
    draft_response = db_api("POST", attach, headers=editor, json=REVIEW | {
        "photos": [{"url": "https://example.com/b.png"}],
    })
    assert draft_response.status_code == 201, draft_response.text
    draft = draft_response.json()
    assert draft["status"] == "draft"
    assert db_api("POST", attach, headers=editor, json=REVIEW).status_code == 409
    assert db_api("POST", attach, headers=admin, json=REVIEW).status_code == 409
    with pytest.raises(IntegrityError, match="uq_places_venue_reviewer"):
        with postgres_connection.begin_nested():
            postgres_connection.execute(text("""
                INSERT INTO places (name, district, category, venue_id, reviewer_id)
                SELECT name, district, category, venue_id, reviewer_id FROM places WHERE id = :id
            """), {"id": draft["id"]})
    assert change(db_api, draft, other, payload={"short_review": "Not mine"}).status_code == 404
    assert change(db_api, draft, editor, payload={"address": "Another branch"}).status_code == 409
    assert db_api("GET", f"{PUBLIC}/{draft['id']}/reviews").status_code == 404
    assert len(db_api("GET", grouped).json()["reviews"]) == 1
    provider = FakeProvider()
    assert backfill(postgres_connection, provider).indexed_chunks == 1
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as db:
        assert [hit.place_id for hit in semantic_search(db, provider, "yorum")] == [original["id"]]
    pending = change(db_api, draft, editor, action="submit").json()
    assert change(db_api, pending, editor, payload={"short_review": "Blocked"}).status_code == 409
    assert change(db_api, pending, editor, action="approve").status_code == 403
    assert len(db_api("GET", grouped).json()["reviews"]) == 1
    returned = change(db_api, pending, admin, action="reject").json()
    assert returned["status"] == "draft" and returned["created_by"] == draft["created_by"]
    pending = change(db_api, returned, editor, action="submit").json()
    released = change(db_api, pending, admin, action="approve")
    assert released.status_code == 200, released.text
    result = db_api("GET", grouped).json()
    assert result == db_api("GET", f"{PUBLIC}/{draft['id']}/reviews").json()
    assert result["name"] == "Zula Burger"
    assert set(result) == {*IDENTITY, "reviews"}
    first, second = result["reviews"]
    assert [first["overall_rating"], second["overall_rating"]] == [4.5, 3.5]
    assert [review["detail_path"] for review in result["reviews"]] == [
        f"/mekanlar/{original['id']}", f"/mekanlar/{draft['id']}",
    ]
    assert second["short_review"] == REVIEW["short_review"]
    assert second["last_visit_date"] == REVIEW["last_visit_date"]
    assert first["reviewer_label"] and second["reviewer_label"]
    assert "@" not in first["reviewer_label"] + second["reviewer_label"]
    assert not {"id", "email", "reviewer_id", "created_by", "updated_by", "status", "approved_at"} & second.keys()
    assert [first["photos"][0]["url"], second["photos"][0]["url"]] == [
        "https://example.com/a.png", "https://example.com/b.png",
    ]
    items = db_api("GET", PUBLIC).json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == original["id"]
    assert db_api("GET", PUBLIC, params={"limit": 1, "offset": 1}).json()["items"] == []
    assert db_api("GET", f"{PUBLIC}/{draft['id']}").json()["short_review"] == REVIEW["short_review"]


def test_editor_cannot_discover_or_reuse_another_private_venue(db_api, actor):
    _, first = actor("first")
    _, second = actor("second")
    create(db_api, first, **IDENTITY)
    [venue] = candidates(db_api, first)
    assert candidates(db_api, second) == []
    response = db_api("POST", f"{MANAGE}/venues/{venue['venue_id']}/reviews", headers=second, json=REVIEW)
    assert response.status_code == 404


def test_migration_preserves_identity_scores_audit_photos_and_chunks(db_api, postgres_connection):
    connection = postgres_connection
    config = Config("alembic.ini", attributes={"connection": connection})
    previous = "0011_place_review_workflow"
    command.downgrade(config, previous)
    mert = create_user(connection, "mert@example.com", role="admin")
    editor = create_user(connection, "editor@example.com", role="editor")
    create_user(connection, "inactive@example.com", role="admin", active=False)
    connection.execute(text("UPDATE users SET display_name = 'Mert' WHERE id = :id"), {"id": mert})
    ids = connection.execute(text("""
        INSERT INTO places (name, city, district, category, address, overall_rating, short_review,
                            last_visit_date, created_at, updated_at, created_by)
        VALUES ('Zula', 'İstanbul', 'Kadıköy', 'Cafe', 'Caferağa Mah. 5', 4.5, 'Yorum', '2026-10-24',
                '2026-10-25 10:00:00+00', '2026-10-26 10:00:00+00', NULL),
               ('Zula', 'İstanbul', 'Kadıköy', 'Cafe', 'Caferağa Mah. 5', 3.5, 'Diğer yorum', '2026-10-24',
                '2026-10-25 10:00:00+00', '2026-10-26 10:00:00+00', :editor)
        RETURNING id
    """), {"editor": editor}).scalars().all()
    legacy, owned = ids
    connection.execute(text("""
        INSERT INTO photos (place_id, url, position, focal_x, focal_y, focal_zoom)
        VALUES (:id, 'https://example.com/later.png', 1, NULL, NULL, NULL),
               (:id, 'https://example.com/first.png', 0, 23, 76, 145)
    """), {"id": legacy})
    provider = FakeProvider()
    assert backfill(connection, provider).indexed_chunks == 2
    chunk_ids = connection.execute(text("SELECT id, place_id FROM review_chunks ORDER BY id")).all()
    command.upgrade(config, "head")
    detail = db_api("GET", f"{PUBLIC}/{legacy}").json()
    assert detail["overall_rating"] == 4.5 and detail["short_review"] == "Yorum"
    assert detail["last_visit_date"] == "2026-10-24"
    assert detail["updated_at"] == "2026-10-26T10:00:00Z"
    assert [p["url"] for p in detail["photos"]] == [
        "https://example.com/first.png", "https://example.com/later.png",
    ]
    assert detail["photos"][0]["focal_point"] == {"x": 23, "y": 76, "zoom": 145}
    venue_rows = connection.execute(text("""
        SELECT p.id, p.reviewer_id, p.legacy_unattributed, v.id, v.updated_at = p.updated_at
        FROM places p JOIN venues v ON p.venue_id = v.id ORDER BY p.id
    """)).all()
    assert venue_rows == [(legacy, None, True, legacy, True), (owned, editor, False, owned, True)]
    assert connection.execute(text("SELECT id, place_id FROM review_chunks ORDER BY id")).all() == chunk_ids
    with Session(connection, join_transaction_mode="create_savepoint") as db:
        assert {hit.place_id for hit in semantic_search(db, provider, "yorum")} == set(ids)
    command.downgrade(config, previous)
    command.upgrade(config, "head")
    with Session(connection, join_transaction_mode="create_savepoint") as db, db.begin():
        for invalid in ("missing@example.com", "inactive@example.com", "editor@example.com"):
            with pytest.raises(ValueError, match="active admin"):
                attribute_legacy_evaluations(db, invalid)
        assert attribute_legacy_evaluations(db, " MERT@example.com ") == 1
        assert attribute_legacy_evaluations(db, "mert@example.com") == 0
    assert connection.execute(text("""
        SELECT created_by, reviewer_id FROM places WHERE id = :id
    """), {"id": legacy}).one() == (None, mert)
    assert db_api("GET", f"{PUBLIC}/{legacy}/reviews").json()["reviews"][0]["reviewer_label"] == "Mert"
    assert db_api("GET", f"{PUBLIC}/{legacy}").json() == detail
    with pytest.raises(DBAPIError, match="Downgrade would discard venue grouping or reviewer attribution"):
        with connection.begin_nested():
            command.downgrade(config, previous)


def test_downgrade_refuses_to_drop_shared_venue(db_api, actor, postgres_connection):
    _, admin = actor("admin", role="admin")
    _, editor = actor("first")
    create(db_api, admin, **IDENTITY)
    [venue] = candidates(db_api, editor)
    attach = f"{MANAGE}/venues/{venue['venue_id']}/reviews"
    assert db_api("POST", attach, headers=editor, json=REVIEW).status_code == 201
    config = Config("alembic.ini", attributes={"connection": postgres_connection})
    with pytest.raises(DBAPIError, match="Downgrade would discard venue grouping or reviewer attribution"):
        with postgres_connection.begin_nested():
            command.downgrade(config, "0011_place_review_workflow")


def test_managed_upload_belongs_to_the_attached_review(db_api, actor, tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    _, admin = actor("admin", role="admin")
    _, editor = actor("first")
    original = create(db_api, admin, **IDENTITY)
    [venue] = candidates(db_api, editor)
    attach = f"{MANAGE}/venues/{venue['venue_id']}/reviews/editor"
    response = db_api("POST", attach, headers=editor, files=[
        ("place", (None, json.dumps(REVIEW | {"photos": [{"upload_index": 0}]}))),
        ("files", ("cover.png", png("blue"), "image/png")),
    ])
    assert response.status_code == 201, response.text
    draft = response.json()
    photo = draft["photos"][0]
    public_photo = f"{PUBLIC}/{draft['id']}/photos/{photo['id']}"
    assert db_api("GET", public_photo).status_code == 404
    assert db_api("GET", photo["url"], headers=editor).status_code == 200
    pending = change(db_api, draft, editor, action="submit").json()
    assert change(db_api, pending, admin, action="approve").status_code == 200
    first, second = db_api("GET", f"{PUBLIC}/{original['id']}/reviews").json()["reviews"]
    assert first["photos"] == []
    assert second["photos"] == [{"url": public_photo, "caption": None, "focal_point": None}]
    assert db_api("GET", public_photo).headers["content-type"] == "image/webp"
    assert db_api("GET", f"{PUBLIC}/{original['id']}/photos/{photo['id']}").status_code == 404
