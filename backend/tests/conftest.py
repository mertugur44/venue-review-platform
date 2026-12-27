import asyncio
import os

import httpx
import pytest
from sqlalchemy.orm import Session

from app import auth
from app.db import create_database_engine, get_db
from app.main import app


@pytest.fixture
def auth_state(monkeypatch):
    for env in ("ADMIN_USERNAME", "ADMIN_PASSWORD_HASH", "ADMIN_API_TOKEN"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setattr(auth, "sessions", {})
    monkeypatch.setattr(auth, "login_failures", auth.deque())


@pytest.fixture
def admin_headers(monkeypatch):
    token = "test-only-" + "a" * 32
    monkeypatch.setenv("ADMIN_API_TOKEN", token)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def request_api():
    def request(method, path, *, peer="127.0.0.1", **kwargs):
        async def send():
            transport = httpx.ASGITransport(app=app, client=(peer, 12345))
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                return await client.request(method, path, **kwargs)

        return asyncio.run(send())

    return request


@pytest.fixture(scope="session")
def postgres_engine():
    if os.getenv("RUN_POSTGRES_TESTS") != "1":
        pytest.skip("Set RUN_POSTGRES_TESTS=1 with a migrated PostgreSQL test database")
    engine = create_database_engine()
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def postgres_connection(postgres_engine):
    with postgres_engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def db_api(request_api, postgres_connection, monkeypatch):
    def test_session():
        with Session(
            postgres_connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        ) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, test_session)
    return request_api
