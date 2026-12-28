from datetime import datetime

import pytest
from sqlalchemy import text

from test_account_auth import ADMIN, CSRF, PASSWORD, cookie, create_user, fixture_password_hash, login


pytestmark = pytest.mark.usefixtures("auth_state")


EDITORS = f"{ADMIN}/editors"
EDITOR = {"display_name": "  Editor Name  ", "email": "  Editor@Example.COM  ", "password": PASSWORD}


@pytest.fixture
def owner(db_api, postgres_connection):
    create_user(postgres_connection, "admin@example.com", role="admin")
    return {**cookie(login(db_api, "admin@example.com")), **CSRF}


def test_admin_creates_lists_and_provisions_login(db_api, postgres_connection, owner):
    author_id = postgres_connection.scalar(text("INSERT INTO users (display_name) VALUES ('Author') RETURNING id"))
    assert db_api("GET", EDITORS, headers=owner).json() == []
    created = db_api("POST", EDITORS, headers=owner, json=EDITOR)
    assert created.status_code == 201, created.text
    assert created.headers["cache-control"] == "no-store"
    account = created.json()
    assert set(account) == {"id", "display_name", "email", "role", "is_active", "created_at"}
    assert account["id"] != author_id
    assert account["display_name"] == "Editor Name"
    assert account["email"] == "editor@example.com"
    assert account["role"] == "editor" and account["is_active"] is True
    assert datetime.fromisoformat(account["created_at"]).tzinfo is not None

    stored_hash = postgres_connection.scalar(
        text("SELECT password_hash FROM users WHERE id = :id"), {"id": account["id"]},
    )
    assert stored_hash != PASSWORD
    assert PASSWORD not in created.text and stored_hash not in created.text
    editor = cookie(login(db_api, account["email"]))
    assert db_api("GET", f"{ADMIN}/session", headers=editor).status_code == 204
    listed = db_api("GET", EDITORS, headers=owner)
    assert listed.json() == [account]
    assert PASSWORD not in listed.text and stored_hash not in listed.text


def test_duplicate_email_is_rejected_across_roles_and_case(db_api, owner):
    assert db_api("POST", EDITORS, headers=owner, json=EDITOR).status_code == 201
    for email in ("editor@example.com", " ADMIN@example.com "):
        duplicate = db_api("POST", EDITORS, headers=owner, json={**EDITOR, "email": email})
        assert duplicate.status_code == 409
        assert PASSWORD not in duplicate.text
    assert len(db_api("GET", EDITORS, headers=owner).json()) == 1


def test_validation_hides_password_and_rejects_role_assignment(db_api, owner):
    for payload in (
        {**EDITOR, "role": "admin"},
        {**EDITOR, "email": "invalid-email"},
        {**EDITOR, "email": "editor@invalid"},
        {**EDITOR, "password": [PASSWORD]},
        {**EDITOR, "password": "ShortSecret"},
        {**EDITOR, "display_name": " "},
    ):
        response = db_api("POST", EDITORS, headers=owner, json=payload)
        assert response.status_code == 422, response.text
        assert PASSWORD not in response.text and "ShortSecret" not in response.text
    assert db_api("GET", EDITORS, headers=owner).json() == []


def test_editor_cannot_use_management_routes(db_api, postgres_connection):
    identifier = create_user(postgres_connection, "editor@example.com")
    headers = {**cookie(login(db_api, "editor@example.com")), **CSRF}
    for method, path, payload in (
        ("GET", EDITORS, None),
        ("POST", EDITORS, EDITOR),
        ("PATCH", f"{EDITORS}/{identifier}", {"is_active": False}),
        ("PATCH", f"{EDITORS}/{identifier}", {"is_active": True}),
        ("PATCH", f"{EDITORS}/{identifier}", {"role": "admin"}),
    ):
        denied = db_api(method, path, headers=headers, json=payload)
        assert denied.status_code == 403, denied.text
    assert db_api("GET", f"{ADMIN}/session", headers=headers).status_code == 204


def test_deactivation_revokes_all_old_sessions_even_after_reactivation(db_api, postgres_connection, owner):
    identifier = create_user(postgres_connection, "editor@example.com")
    first = cookie(login(db_api, "editor@example.com"))
    second = cookie(login(db_api, "editor@example.com"))
    path = f"{EDITORS}/{identifier}"
    disabled = db_api("PATCH", path, headers=owner, json={"is_active": False})
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["is_active"] is False
    assert db_api("GET", EDITORS, headers=owner).json() == [disabled.json()]
    assert db_api("GET", f"{ADMIN}/session", headers=first).status_code == 401
    assert login(db_api, "editor@example.com").status_code == 401

    enabled = db_api("PATCH", path, headers=owner, json={"is_active": True})
    assert enabled.status_code == 200, enabled.text
    assert enabled.json() == {**disabled.json(), "is_active": True}
    assert db_api("GET", f"{ADMIN}/session", headers=second).status_code == 401
    fresh = cookie(login(db_api, "editor@example.com"))
    assert db_api("GET", f"{ADMIN}/session", headers=fresh).status_code == 204
    assert db_api("PATCH", path, headers=owner, json={"is_active": True}).status_code == 200
    assert db_api("GET", f"{ADMIN}/session", headers=fresh).status_code == 204


def test_management_cannot_modify_admins_or_promote_editors(db_api, postgres_connection, owner):
    admin_id = postgres_connection.scalar(text("SELECT id FROM users WHERE role = 'admin'"))
    editor_id = create_user(postgres_connection, "editor@example.com")
    assert db_api("PATCH", f"{EDITORS}/{admin_id}", headers=owner, json={"is_active": False}).status_code == 404
    response = db_api("PATCH", f"{EDITORS}/{editor_id}", headers=owner, json={
        "is_active": False, "role": "admin", "password": PASSWORD,
    })
    assert response.status_code == 422 and PASSWORD not in response.text
    assert db_api("GET", EDITORS, headers=owner).json()[0]["is_active"] is True


def test_legacy_owner_and_bearer_can_manage_editors(db_api, monkeypatch, admin_headers):
    email = "owner@example.com"
    monkeypatch.setenv("ADMIN_USERNAME", email)
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", fixture_password_hash())
    headers = cookie(login(db_api, email))
    assert db_api("GET", EDITORS, headers=headers).status_code == 200
    assert db_api("GET", EDITORS).status_code == 401
    assert db_api("POST", EDITORS, headers=headers, json=EDITOR).status_code == 403
    collision = db_api("POST", EDITORS, headers={**headers, **CSRF}, json={**EDITOR, "email": "OWNER@example.com"})
    assert collision.status_code == 409
    assert db_api("POST", EDITORS, headers=admin_headers, json=EDITOR).status_code == 201
    assert len(db_api("GET", EDITORS, headers=headers).json()) == 1
