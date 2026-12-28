import json

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.rag.indexing import backfill
from app.rag.service import semantic_search
from test_account_auth import CSRF, cookie, create_user, login
from test_admin_panel import configure_login, login_as_admin, png
from test_rag_backfill import FakeProvider


MANAGE = "/api/v1/admin/places"
PUBLIC = "/api/v1/places"
PAYLOAD = {
    "name": "Review Cafe", "city": "İstanbul", "district": "Moda", "category": "Cafe",
    "address": "Test street", "last_visit_date": "2026-11-01", "overall_rating": 4.5,
    "short_review": "Sessiz köşe.",
}


@pytest.fixture
def actor(db_api, postgres_connection, auth_state):
    def sign_in(name, *, role="editor"):
        email = f"{name}@example.com"
        user_id = create_user(postgres_connection, email, role=role)
        return user_id, {**cookie(login(db_api, email)), **CSRF}

    return sign_in


def create(api, headers, **fields):
    response = api("POST", MANAGE, json=PAYLOAD | fields, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def path(place):
    return f"{MANAGE}/{place['id']}"


def change(api, place, headers, *, action=None, payload=None):
    headers = {**headers, "X-Place-Version": place["updated_at"]}
    if action:
        return api("POST", f"{path(place)}/{action}", headers=headers)
    return api("PATCH", path(place), headers=headers, json=payload)


def test_admin_reads_creator_and_updater_display_names(db_api, actor, postgres_connection):
    admin_id, admin = actor("admin", role="admin")
    reviewer_id = create_user(postgres_connection, "first@example.com")
    updater_id = create_user(postgres_connection, "second@example.com")
    for user_id, name in ((admin_id, " Mert "), (reviewer_id, "Reviewer"), (updater_id, "Editor")):
        postgres_connection.execute(
            text("UPDATE users SET display_name = :name WHERE id = :id"), {"id": user_id, "name": name},
        )
    postgres_connection.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": updater_id})
    place = create(db_api, admin)
    postgres_connection.execute(
        text("UPDATE places SET reviewer_id = :reviewer, updated_by = :updater WHERE id = :id"),
        {"reviewer": reviewer_id, "updater": updater_id, "id": place["id"]},
    )

    listing = db_api("GET", MANAGE, headers=admin)
    detail = db_api("GET", path(place), headers=admin)
    assert listing.status_code == detail.status_code == 200
    for record in (listing.json()["items"][0], detail.json()):
        assert record["created_by"] == admin_id
        assert record["updated_by"] == updater_id
        assert record["created_by_display_name"] == "Mert"
        assert record["updated_by_display_name"] == "Editor"
        assert not {"email", "password_hash", "session_version"} & record.keys()

    public = db_api("GET", PUBLIC).json()["items"][0]
    assert public["creator_label"] == "Reviewer"
    assert not {"created_by_display_name", "updated_by_display_name"} & public.keys()


def test_admin_audit_names_are_null_when_blank_or_unavailable(db_api, actor, postgres_connection):
    editor_id, editor = actor("first")
    _, admin = actor("admin", role="admin")
    place = create(db_api, editor)
    postgres_connection.execute(text("UPDATE users SET display_name = '   ' WHERE id = :id"), {"id": editor_id})
    postgres_connection.execute(text("UPDATE places SET updated_by = NULL WHERE id = :id"), {"id": place["id"]})

    record = db_api("GET", path(place), headers=admin).json()
    assert record["created_by"] == editor_id
    assert record["created_by_display_name"] is None
    assert record["updated_by"] is None
    assert record["updated_by_display_name"] is None


def test_editor_ownership_and_audit_scope(db_api, actor):
    editor_id, editor = actor("first")
    _, other = actor("second")
    admin_id, admin = actor("admin", role="admin")
    place = create(db_api, editor)
    other_place = create(db_api, other)
    assert place["status"] == "draft"
    assert place["created_by"] == place["updated_by"] == editor_id
    current = db_api("GET", MANAGE, headers=editor).json()
    assert [row["id"] for row in current["items"]] == [place["id"]]
    assert db_api("GET", path(place), headers=editor).json() == place
    assert db_api("GET", path(other_place), headers=editor).status_code == 404
    assert change(db_api, other_place, editor, payload={"name": "Attempt"}).status_code == 404
    assert change(db_api, other_place, editor, action="submit").status_code == 404
    assert db_api("GET", f"{PUBLIC}/{place['id']}").status_code == 404

    edited = change(db_api, place, editor, payload={"name": "Updated by editor"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["updated_by"] == editor_id
    changed = change(db_api, edited.json(), admin, payload={"name": "Updated by admin"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["created_by"] == editor_id
    assert changed.json()["updated_by"] == admin_id
    editor_record = db_api("GET", path(place), headers=editor).json()
    assert editor_record.get("created_by_display_name") is None
    assert editor_record.get("updated_by_display_name") is None


def test_submission_approval_rejection_and_public_boundary(db_api, actor, postgres_connection):
    editor_id, editor = actor("first")
    admin_id, admin = actor("admin", role="admin")
    place = create(db_api, editor)
    assert change(db_api, place, editor, payload={"status": "published"}).status_code == 403
    assert change(db_api, place, admin, payload={"status": "published"}).status_code == 409
    submitted = change(db_api, place, editor, action="submit")
    assert submitted.status_code == 200, submitted.text
    pending = submitted.json()
    assert pending["status"] == "pending_review"
    assert pending["submitted_by"] == pending["updated_by"] == editor_id
    assert pending["submitted_at"] and pending["approved_at"] is None
    assert db_api("GET", path(pending), headers=editor).json() == pending
    _, other = actor("second")
    assert db_api("GET", path(pending), headers=other).status_code == 404
    assert db_api("GET", MANAGE, headers=admin).json()["items"] == [
        pending | {"created_by_display_name": "Test account", "updated_by_display_name": "Test account"},
    ]
    assert db_api("GET", PUBLIC).json()["items"] == []
    assert change(db_api, pending, editor, payload={"name": "Blocked"}).status_code == 409
    assert change(db_api, pending, editor, action="approve").status_code == 403
    assert change(db_api, pending, editor, action="reject").status_code == 403
    assert change(db_api, pending, admin, payload={"status": "published"}).status_code == 409

    rejected = change(db_api, pending, admin, action="reject")
    assert rejected.status_code == 200, rejected.text
    draft = rejected.json()
    assert draft["status"] == "draft" and draft["updated_by"] == admin_id
    assert draft["created_by"] == editor_id and draft["approved_at"] is None
    pending = change(db_api, draft, editor, action="submit").json()
    assert change(db_api, submitted.json(), admin, action="approve").status_code == 409
    approved = change(db_api, pending, admin, action="approve")
    assert approved.status_code == 200, approved.text
    released = approved.json()
    assert released["status"] == "published"
    assert released["approved_by"] == released["updated_by"] == admin_id
    assert released["approved_at"] and released["created_by"] == editor_id
    assert db_api("GET", path(released), headers=editor).status_code == 404
    public = db_api("GET", f"{PUBLIC}/{place['id']}")
    assert public.status_code == 200
    assert not {"status", "created_by", "updated_by", "submitted_by", "approved_by"} & public.json().keys()

    rename = text("UPDATE users SET display_name = :name WHERE id = :id")
    postgres_connection.execute(rename, {"id": editor_id, "name": "Buğra"})
    postgres_connection.execute(rename, {"id": admin_id, "name": "Mert"})
    listed = db_api("GET", PUBLIC).json()["items"]
    assert listed == [public.json() | {"creator_label": "Buğra"}]
    postgres_connection.execute(rename, {"id": editor_id, "name": "first@example.com"})
    assert db_api("GET", PUBLIC).json()["items"] == [public.json() | {"creator_label": None}]


def test_payload_cannot_set_audit_or_status_and_inactive_editor_stays_blocked(db_api, postgres_connection, actor):
    editor_id, editor = actor("first")
    admin_id = create_user(postgres_connection, "admin@example.com", role="admin")
    assert db_api("POST", MANAGE, headers=editor, json=PAYLOAD | {"status": "published"}).status_code == 403
    for payload in ({"created_by": admin_id}, {"updated_by": admin_id}, {"approved_by": admin_id}, {"status": "pending_review"}):
        assert db_api("POST", MANAGE, headers=editor, json=PAYLOAD | payload).status_code == 422
    place = create(db_api, editor)
    assert change(db_api, place, editor, payload={"created_by": admin_id}).status_code == 422
    assert db_api("DELETE", path(place), headers=editor).status_code == 403
    postgres_connection.execute(text("UPDATE users SET is_active=false WHERE id=:id"), {"id": editor_id})
    assert db_api("GET", MANAGE, headers=editor).status_code == 401
    assert change(db_api, place, editor, action="submit").status_code == 401


def test_multipart_and_managed_photos_follow_owner_and_public_scope(db_api, actor, tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    _, editor = actor("first")
    _, other = actor("second")
    _, admin = actor("admin", role="admin")
    response = db_api("POST", f"{MANAGE}/editor", headers=editor, files=[
        ("place", (None, json.dumps(PAYLOAD | {"photos": [{"upload_index": 0}]}))),
        ("files", ("cover.png", png("blue"), "image/png")),
    ])
    assert response.status_code == 201, response.text
    place = response.json()
    photo, = place["photos"]
    public_photo = f"{PUBLIC}/{place['id']}/photos/{photo['id']}"
    assert db_api("GET", photo["url"], headers=editor).status_code == 200
    assert db_api("GET", photo["url"], headers=other).status_code == 404
    assert db_api("GET", public_photo).status_code == 404
    pending = change(db_api, place, editor, action="submit").json()
    assert db_api("GET", photo["url"], headers=editor).status_code == 200
    assert db_api("GET", public_photo).status_code == 404
    assert change(db_api, pending, admin, action="approve").status_code == 200
    assert db_api("GET", public_photo).status_code == 200


def test_only_published_venues_are_indexed_and_retrieved(db_api, postgres_connection, actor):
    _, editor = actor("first")
    _, admin = actor("admin", role="admin")
    draft = create(db_api, editor)
    pending = change(db_api, create(db_api, editor), editor, action="submit").json()
    provider = FakeProvider()
    assert backfill(postgres_connection, provider).indexed_chunks == 0
    assert change(db_api, pending, admin, action="approve").status_code == 200
    assert backfill(postgres_connection, provider).indexed_chunks == 1
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as db:
        hits = semantic_search(db, provider, "sessiz")
    assert [hit.place_id for hit in hits] == [pending["id"]]
    assert db_api("GET", f"{PUBLIC}/{draft['id']}").status_code == 404


def test_legacy_owner_and_bearer_keep_direct_publication(db_api, configure_login, admin_headers):
    _, cookie_headers = login_as_admin(db_api)
    for headers in ({**cookie_headers, **CSRF}, admin_headers):
        created = create(db_api, headers)
        assert created["status"] == "published"
        assert created["created_by"] is None and created["updated_by"] is None
        draft = change(db_api, created, headers, payload={"status": "draft"})
        assert draft.status_code == 200, draft.text
        assert change(db_api, draft.json(), headers, payload={"status": "published"}).status_code == 200


def test_workflow_migration_preserves_existing_status_and_guards_downgrade(db_api, postgres_connection):
    db = postgres_connection
    config = Config("alembic.ini", attributes={"connection": db})
    previous = "0010_user_session_version"
    command.downgrade(config, previous)
    venue_id = db.scalar(text("""
        INSERT INTO places (name, city, district, category, address, overall_rating, last_visit_date, status)
        VALUES ('Existing cafe', 'Istanbul', 'Moda', 'Cafe', 'Test street', 4, '2026-11-01', 'published')
        RETURNING id
    """))
    command.upgrade(config, "head")
    row = db.execute(text("SELECT status, created_by, updated_by FROM places WHERE id=:id"), {"id": venue_id}).one()
    assert tuple(row) == ("published", None, None)
    assert db_api("GET", f"{PUBLIC}/{venue_id}").status_code == 200
    command.downgrade(config, previous)
    command.upgrade(config, "head")
    db.execute(text("UPDATE places SET status='pending_review' WHERE id=:id"), {"id": venue_id})
    with pytest.raises(DBAPIError, match="Downgrade would discard venue workflow data"):
        with db.begin_nested():
            command.downgrade(config, previous)
