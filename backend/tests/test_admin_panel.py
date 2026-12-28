import json
from datetime import datetime
from functools import cache
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import event
from sqlalchemy.exc import OperationalError

from app import auth, places


ADMIN = "/api/v1/admin"
MANAGE = f"{ADMIN}/places"
PUBLIC = "/api/v1/places"
REQUEST_HEADER = {"X-Admin-Request": "1"}
TEST_LOGIN = {"username": "fixture-admin", "password": "pytest-only-password"}
PLACE = {
    "name": "Galeri Kafe",
    "city": "İstanbul",
    "district": "Moda",
    "category": "Kafe",
    "address": "Sahil Sokak 12",
    "last_visit_date": "2026-10-01",
    "overall_rating": 3.5,
    "status": "draft",
}


@pytest.fixture
def configure_login(monkeypatch, auth_state):
    monkeypatch.setenv("ADMIN_USERNAME", TEST_LOGIN["username"])
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", owner_hash())
    monkeypatch.delenv("ADMIN_COOKIE_SECURE", raising=False)


@cache
def owner_hash():
    return auth.hash_password(TEST_LOGIN["password"])


def login_as_admin(request_api):
    response = request_api("POST", f"{ADMIN}/login", headers=REQUEST_HEADER, json=TEST_LOGIN)
    assert response.status_code == 204, response.text
    token = response.cookies[auth.COOKIE]
    return response, {"Cookie": f"{auth.COOKIE}={token}"}


def png(color):
    image = BytesIO()
    Image.new("RGB", (16, 16), color).save(image, "PNG")
    return image.getvalue()


def test_login_session_csrf_and_logout(request_api, configure_login):
    assert request_api("GET", f"{ADMIN}/session").status_code == 401
    assert request_api("POST", f"{ADMIN}/login", json=TEST_LOGIN).status_code == 403
    bad = request_api(
        "POST", f"{ADMIN}/login", headers=REQUEST_HEADER,
        json={**TEST_LOGIN, "password": "incorrect-password"},
    )
    assert bad.status_code == 401
    assert "incorrect-password" not in bad.text
    invalid = request_api(
        "POST", f"{ADMIN}/login", headers=REQUEST_HEADER, json={**TEST_LOGIN, "username": []},
    )
    assert invalid.status_code == 422
    assert TEST_LOGIN["password"] not in invalid.text

    response, cookie = login_as_admin(request_api)
    set_cookie = response.headers["set-cookie"].lower()
    for attribute in ("httponly", "samesite=strict", "secure", "path=/api/v1/admin", "max-age=28800"):
        assert attribute in set_cookie
    assert response.headers["cache-control"] == "no-store"
    assert request_api("GET", f"{ADMIN}/session", headers=cookie).status_code == 204
    assert request_api("DELETE", f"{MANAGE}/1", headers=cookie).status_code == 403
    assert request_api("POST", f"{ADMIN}/logout", headers=cookie).status_code == 403

    response = request_api("POST", f"{ADMIN}/logout", headers={**cookie, **REQUEST_HEADER})
    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert request_api("GET", f"{ADMIN}/session", headers=cookie).status_code == 401
    assert request_api("GET", MANAGE, headers=cookie).status_code == 401


def test_login_throttle(request_api, configure_login, monkeypatch):
    now = 100.0
    monkeypatch.setattr(auth, "monotonic", lambda: now)
    monkeypatch.setattr(auth, "MAX_LOGIN_FAILURES", 2)
    for _ in range(2):
        result = request_api(
            "POST", f"{ADMIN}/login", headers=REQUEST_HEADER,
            json={**TEST_LOGIN, "username": "wrong-user"},
        )
        assert result.status_code == 401
    blocked = request_api("POST", f"{ADMIN}/login", headers=REQUEST_HEADER, json=TEST_LOGIN)
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    now += auth.LOGIN_WINDOW
    login_as_admin(request_api)


def test_editor_workflow(db_api, configure_login, tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    _, cookie = login_as_admin(db_api)
    headers = {**cookie, **REQUEST_HEADER}
    selection = [{"upload_index": 0}, {"upload_index": 1}]
    data = {"place": json.dumps({**PLACE, "photos": selection})}
    red = ("files", ("red.png", png("red"), "image/png"))
    blue = ("files", ("blue.png", png("blue"), "image/png"))
    invalid_image = ("files", ("bad.png", b"not a photo", "image/png"))

    assert db_api("POST", f"{MANAGE}/editor", data=data, files=[red, blue]).status_code == 401
    assert db_api("POST", f"{MANAGE}/editor", data=data, files=[red, blue], headers=cookie).status_code == 403
    response = db_api("POST", f"{MANAGE}/editor", headers=headers, data=data, files=[red, invalid_image])
    assert response.status_code == 422, response.text
    assert list(tmp_path.iterdir()) == []

    with monkeypatch.context() as patch:
        patch.setattr(places, "MAX_EDITOR_BYTES", 128)
        assert db_api("POST", f"{MANAGE}/editor", headers=headers, data=data, files=[red, blue]).status_code == 413

    response = db_api("POST", f"{MANAGE}/editor", headers=headers, data=data, files=[red, blue])
    assert response.status_code == 201, response.text
    place = response.json()
    place_id = place["id"]
    path = f"{MANAGE}/{place_id}"
    public_path = f"{PUBLIC}/{place_id}"
    first, second = place["photos"]
    assert len(list(tmp_path.iterdir())) == 2
    assert place["status"] == "draft"
    assert place["overall_rating"] == 3.5
    assert place["created_at"] == place["updated_at"]
    assert db_api("GET", public_path).status_code == 404
    assert db_api("GET", PUBLIC).json()["items"] == []
    assert db_api("GET", path).status_code == 401
    assert db_api("GET", path, headers=cookie).json() == place
    assert db_api("GET", MANAGE, headers=cookie).json()["items"] == [place]
    assert db_api("GET", first["url"]).status_code == 401
    assert db_api("GET", f"{public_path}/photos/{first['id']}").status_code == 404
    draft_image = db_api("GET", first["url"], headers=cookie)
    assert draft_image.headers["content-type"] == "image/webp"
    assert draft_image.headers["cache-control"] == "no-store"

    response = db_api("PATCH", path, headers={**headers, "X-Place-Version": place["updated_at"]}, json={
        "photos": [{"photo_id": second["id"]}, {"photo_id": first["id"]}],
        "status": "published",
        "last_visit_date": "2026-11-29",
        "overall_rating": 4.5,
    })
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["created_at"] == place["created_at"]
    assert datetime.fromisoformat(updated["updated_at"]) > datetime.fromisoformat(place["updated_at"])
    assert updated["last_visit_date"] == "2026-11-29"
    assert updated["overall_rating"] == 4.5
    assert updated["photos"] == [second, first]
    updated_headers = {**headers, "X-Place-Version": updated["updated_at"]}
    same = db_api("PATCH", path, headers=updated_headers, json={
        "photos": [{"photo_id": second["id"]}, {"photo_id": first["id"]}],
        "last_visit_date": "2026-11-29",
        "overall_rating": 4.5,
    })
    assert same.json() == updated
    public_result = db_api("GET", PUBLIC).json()["items"][0]
    assert public_result == db_api("GET", public_path).json() | {"creator_label": None}
    assert [photo["id"] for photo in public_result["photos"]] == [second["id"], first["id"]]
    cover = db_api("GET", public_result["photos"][0]["url"])
    with Image.open(BytesIO(cover.content)) as image:
        assert image.getpixel((0, 0))[2] > 230

    replaced = db_api("PATCH", f"{path}/editor", headers=updated_headers, data={
        "place": json.dumps({"photos": [{"photo_id": first["id"]}, {"upload_index": 0}]})
    }, files=[red])
    assert replaced.status_code == 200
    assert db_api("GET", second["url"], headers=cookie).status_code == 404
    assert len(list(tmp_path.iterdir())) == 2

    current_headers = {**headers, "X-Place-Version": replaced.json()["updated_at"]}
    assert db_api("PATCH", path, headers=current_headers, json={"status": "draft"}).status_code == 200
    assert db_api("GET", public_path).status_code == 404
    assert db_api("GET", f"{public_path}/photos/{first['id']}").status_code == 404
    assert db_api("DELETE", path, headers=headers).status_code == 204
    assert db_api("GET", path, headers=cookie).status_code == 404
    assert list(tmp_path.iterdir()) == []


def test_stale_editor_cannot_republish_a_place(db_api, configure_login, tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    _, cookie = login_as_admin(db_api)
    headers = {**cookie, **REQUEST_HEADER}
    published = db_api("POST", MANAGE, headers=headers, json={**PLACE, "status": "published"})
    assert published.status_code == 201, published.text
    path = f"{MANAGE}/{published.json()['id']}"
    public_path = f"{PUBLIC}/{published.json()['id']}"
    snapshot = db_api("GET", path, headers=cookie).json()
    stale_headers = {**headers, "X-Place-Version": snapshot["updated_at"]}
    assert db_api("GET", public_path).status_code == 200

    unpublished = db_api("PATCH", path, headers=stale_headers, json={"status": "draft"})
    assert unpublished.status_code == 200, unpublished.text
    draft = unpublished.json()
    assert draft["updated_at"] != snapshot["updated_at"]

    stale = {"status": snapshot["status"], "short_review": "Stale review"}
    assert db_api("PATCH", path, headers=headers, json=stale).status_code == 428
    assert db_api("PATCH", path, headers=stale_headers, json=stale).status_code == 409
    with_photo = {**stale, "photos": [{"upload_index": 0}]}
    files = [("files", ("red.png", png("red"), "image/png"))]
    assert db_api("PATCH", f"{path}/editor", headers=stale_headers, data={
        "place": json.dumps(with_photo),
    }, files=files).status_code == 409
    assert not list(tmp_path.iterdir())
    assert db_api("GET", path, headers=cookie).json() == draft
    assert db_api("GET", public_path).status_code == 404

    fresh_headers = {**headers, "X-Place-Version": draft["updated_at"]}
    fresh = db_api("PATCH", path, headers=fresh_headers, json={"short_review": "Fresh review"})
    assert fresh.status_code == 200, fresh.text
    assert fresh.json()["short_review"] == "Fresh review"
    assert fresh.json()["status"] == "draft"



@pytest.mark.parametrize("unexpected_field", ["attachment", "place"])
def test_editor_rejects_unexpected_file_parts(db_api, admin_headers, tmp_path, monkeypatch, unexpected_field):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    response = db_api(
        "POST", f"{MANAGE}/editor", headers=admin_headers,
        files=[
            (unexpected_field, ("extra.png", png("blue"), "image/png")),
            ("place", (None, json.dumps({**PLACE, "photos": [{"upload_index": 0}]}))),
            ("files", ("cover.png", png("red"), "image/png")),
        ],
    )
    assert response.status_code == 422, response.text
    assert db_api("GET", MANAGE, headers=admin_headers).json()["items"] == []
    assert list(tmp_path.iterdir()) == []


def test_delete_checks_storage_before_removing_place(db_api, admin_headers, tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    created = db_api(
        "POST", f"{MANAGE}/editor", headers=admin_headers,
        data={"place": json.dumps({**PLACE, "photos": [{"upload_index": 0}]})},
        files=[("files", ("cover.png", png("red"), "image/png"))],
    )
    assert created.status_code == 201, created.text
    place = created.json()
    path = f"{MANAGE}/{place['id']}"
    with monkeypatch.context() as configuration:
        configuration.setenv("PHOTO_STORAGE_BACKEND", "invalid")
        with pytest.raises(RuntimeError, match="Unsupported photo storage backend"):
            db_api("DELETE", path, headers=admin_headers)

    assert db_api("GET", path, headers=admin_headers).json() == place
    assert db_api("GET", place["photos"][0]["url"], headers=admin_headers).status_code == 200


def test_failed_photo_insert_rolls_back_upload_and_place(
    db_api, postgres_connection, admin_headers, tmp_path, monkeypatch,
):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))

    def fail_insert(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO photos"):
            assert len(list(tmp_path.iterdir())) == 1
            raise OperationalError(statement, parameters, RuntimeError("simulated write failure"))

    event.listen(postgres_connection, "before_cursor_execute", fail_insert)
    try:
        with pytest.raises(OperationalError, match="simulated write failure"):
            db_api(
                "POST", f"{MANAGE}/editor", headers=admin_headers,
                data={"place": json.dumps({**PLACE, "photos": [{"upload_index": 0}]})},
                files=[("files", ("cover.png", png("red"), "image/png"))],
            )
    finally:
        event.remove(postgres_connection, "before_cursor_execute", fail_insert)
    assert not list(tmp_path.iterdir())
    assert db_api("GET", MANAGE, headers=admin_headers).json()["items"] == []
