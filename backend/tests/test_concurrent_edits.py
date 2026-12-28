from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import delete, event, select, text
from sqlalchemy.orm import Session

from app.db import get_db
from app.main import app
from app.models import Place, User, Venue
from test_account_auth import CSRF, cookie, create_user, login
from test_multi_review import REVIEW, candidates
from test_venue_workflow import MANAGE, PUBLIC, change, create


@pytest.fixture
def committed_place(postgres_engine, request_api, auth_state, admin_headers, monkeypatch):
    # The savepoint fixture shares a connection. Contending requests need real commits.
    def independent_session():
        with Session(postgres_engine, expire_on_commit=False) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, independent_session)
    name = f"Concurrent {uuid4().hex}"
    email = f"{uuid4().hex}@example.com"
    try:
        with postgres_engine.begin() as connection:
            create_user(connection, email)
        place = create(request_api, admin_headers, name=name)
        yield place, email
    finally:
        with postgres_engine.begin() as connection:
            owned = select(Venue.id).where(Venue.name == name)
            connection.execute(delete(Place).where(Place.venue_id.in_(owned)))
            connection.execute(delete(Venue).where(Venue.name == name))
            connection.execute(delete(User).where(User.email == email))


def compete(engine, request):
    # Synchronize immediately before the row lock, with two distinct DB connections.
    ready = Barrier(2, timeout=10)
    connections = set()

    def before_lock(connection, cursor, statement, parameters, context, executemany):
        if "FOR UPDATE" in statement:
            connections.add(connection.connection.driver_connection.info.backend_pid)
            ready.wait()

    event.listen(engine, "before_cursor_execute", before_lock)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(request, ("First edit", "Second edit")))
    finally:
        event.remove(engine, "before_cursor_execute", before_lock)
    assert len(connections) == 2
    return responses


def test_concurrent_edits_persist_only_the_winning_version(
    committed_place, postgres_engine, request_api, admin_headers,
):
    place, _ = committed_place
    responses = compete(postgres_engine, lambda review: change(
        request_api, place, admin_headers, payload={"short_review": review},
    ))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    assert winner["updated_at"] != place["updated_at"]
    saved = request_api("GET", f"{PUBLIC}/{place['id']}").json()
    assert saved["short_review"] == winner["short_review"]
    assert saved["updated_at"] == winner["updated_at"]


def test_concurrent_review_submissions_create_only_one_evaluation(
    committed_place, postgres_engine, request_api,
):
    place, email = committed_place
    editor = {**cookie(login(request_api, email)), **CSRF}
    identity = {field: place[field] for field in ("name", "district", "address", "city", "category")}
    [venue] = candidates(request_api, editor, **identity)
    path = f"{MANAGE}/venues/{venue['venue_id']}/reviews"
    responses = compete(postgres_engine, lambda review: request_api(
        "POST", path, headers=editor, json={**REVIEW, "short_review": review},
    ))
    assert sorted(response.status_code for response in responses) == [201, 409]
    winner = next(response.json() for response in responses if response.status_code == 201)
    assert winner["status"] == "draft"
    with postgres_engine.connect() as connection:
        rows = connection.execute(text(
            "SELECT id, short_review FROM places WHERE venue_id = :id AND reviewer_id IS NOT NULL"
        ), {"id": venue["venue_id"]}).all()
    assert rows == [(winner["id"], winner["short_review"])]
    assert request_api("GET", f"{PUBLIC}/{winner['id']}").status_code == 404
