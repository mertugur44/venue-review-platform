from functools import cache

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session
from starlette.requests import Request

from app import auth
from app.models import User


ADMIN = "/api/v1/admin"
CSRF = {"X-Admin-Request": "1"}
PASSWORD = "test-only-account-password"
PREVIOUS_REVISION = "0008_photo_focal_zoom"


pytestmark = pytest.mark.usefixtures("auth_state")


@cache
def fixture_password_hash():
    # Share only the immutable seed hash. Every login still verifies the password.
    return auth.hash_password(PASSWORD)


def create_user(connection, email, *, role="editor", active=True):
    with Session(connection, join_transaction_mode="create_savepoint") as db:
        account = User(
            display_name="Test account", email=email, password_hash=fixture_password_hash(),
            role=role, is_active=active,
        )
        db.add(account)
        db.flush()
        identifier = account.id
        db.commit()
    return identifier


def login(api, username, password=PASSWORD):
    return api("POST", f"{ADMIN}/login", json={"username": username, "password": password}, headers=CSRF)


def cookie(response):
    assert response.status_code == 204, response.text
    return {"Cookie": f"{auth.COOKIE}={response.cookies[auth.COOKIE]}"}


def test_session_expires_at_the_deadline(db_api, postgres_connection, monkeypatch):
    create_user(postgres_connection, "account@example.com")
    now = 100.0
    monkeypatch.setattr(auth, "monotonic", lambda: now)
    headers = cookie(login(db_api, "account@example.com"))
    now += auth.SESSION_SECONDS - 1
    assert db_api("GET", f"{ADMIN}/session", headers=headers).status_code == 204
    now += 1
    assert db_api("GET", f"{ADMIN}/session", headers=headers).status_code == 401
    assert db_api("GET", f"{ADMIN}/places", headers=headers).status_code == 401
    now -= 1
    assert db_api("GET", f"{ADMIN}/session", headers=headers).status_code == 401


def test_relogin_rotates_the_presented_cookie(db_api, postgres_connection):
    email = "account@example.com"
    create_user(postgres_connection, email)
    old = cookie(login(db_api, email))
    new = cookie(db_api(
        "POST", f"{ADMIN}/login", headers={**old, **CSRF}, json={"username": email, "password": PASSWORD},
    ))
    assert new != old
    assert db_api("GET", f"{ADMIN}/session", headers=old).status_code == 401
    assert db_api("GET", f"{ADMIN}/session", headers=new).status_code == 204


@pytest.mark.parametrize(("role", "status"), [("admin", 200), ("editor", 403)])
def test_account_session_resolves_identity_and_role(db_api, postgres_connection, role, status):
    user_id = create_user(postgres_connection, "account@example.com", role=role)
    headers = cookie(login(db_api, "Account@Example.COM"))
    assert db_api("GET", f"{ADMIN}/session", headers=headers).status_code == 204
    assert db_api("GET", f"{ADMIN}/places", headers=headers).status_code == 200
    assert db_api("GET", f"{ADMIN}/editors", headers=headers).status_code == status

    request = Request({"type": "http", "headers": [(b"cookie", headers["Cookie"].encode())]})
    with Session(postgres_connection, join_transaction_mode="create_savepoint") as db:
        identity = auth.authenticated_session(request, db)
        assert (identity.id, identity.role, identity.display_name) == (user_id, role, "Test account")


def test_invalid_and_inactive_credentials_get_same_response(db_api, postgres_connection):
    create_user(postgres_connection, "active@example.com")
    create_user(postgres_connection, "inactive@example.com", active=False)
    for email, password in (
        ("active@example.com", "wrong-password"),
        ("missing@example.com", PASSWORD),
        ("inactive@example.com", PASSWORD),
    ):
        response = login(db_api, email, password)
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid admin credentials"}
        assert auth.COOKIE not in response.cookies


def test_deactivated_account_loses_access_on_next_request(db_api, postgres_connection):
    identifier = create_user(postgres_connection, "admin@example.com", role="admin")
    headers = cookie(login(db_api, "admin@example.com"))
    postgres_connection.execute(
        text("UPDATE users SET is_active = false WHERE id = :id"), {"id": identifier},
    )
    assert db_api("GET", f"{ADMIN}/places", headers=headers).status_code == 401
    assert db_api("GET", f"{ADMIN}/session", headers=headers).status_code == 401

    postgres_connection.execute(
        text("UPDATE users SET is_active = true WHERE id = :id"), {"id": identifier},
    )
    assert db_api("GET", f"{ADMIN}/session", headers=headers).status_code == 401


def test_database_email_takes_precedence_over_existing_environment_identity(db_api, postgres_connection, monkeypatch):
    email = "owner@example.com"
    monkeypatch.setenv("ADMIN_USERNAME", email)
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", fixture_password_hash())
    headers = cookie(login(db_api, email))
    assert db_api("GET", f"{ADMIN}/places", headers=headers).status_code == 200

    create_user(postgres_connection, email, active=False)
    assert db_api("GET", f"{ADMIN}/places", headers=headers).status_code == 401
    assert login(db_api, email).status_code == 401


def test_account_migration_preserves_legacy_authors_and_guards_downgrade(postgres_connection):
    db = postgres_connection
    config = Config("alembic.ini", attributes={"connection": db})
    command.downgrade(config, PREVIOUS_REVISION)
    author = db.scalar(text("INSERT INTO users (display_name) VALUES ('Legacy author') RETURNING id"))
    command.upgrade(config, "head")
    legacy = db.execute(text("""
        SELECT display_name, email, password_hash, role, is_active, created_at FROM users WHERE id = :id
    """), {"id": author}).one()
    assert tuple(legacy)[:5] == ("Legacy author", None, None, None, False)
    assert legacy.created_at is not None
    command.downgrade(config, PREVIOUS_REVISION)
    assert db.scalar(text("SELECT display_name FROM users WHERE id = :id"), {"id": author}) == "Legacy author"

    command.upgrade(config, "head")
    create_user(db, "editor@example.com")
    with pytest.raises(IntegrityError, match="uq_users_email"):
        with db.begin_nested():
            create_user(db, "editor@example.com")
    with pytest.raises(DBAPIError, match="Downgrade would discard user accounts"):
        with db.begin_nested():
            command.downgrade(config, PREVIOUS_REVISION)
