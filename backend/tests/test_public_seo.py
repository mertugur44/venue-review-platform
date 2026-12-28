import json
from io import BytesIO
from xml.etree import ElementTree

import pytest
from PIL import Image

from app.photo_storage import LocalPhotoStorage, _small_thumbnail
from test_multi_review import IDENTITY, REVIEW, candidates
from test_venue_workflow import MANAGE, PAYLOAD, PUBLIC, actor, change, create


def test_sitemap_tracks_each_public_evaluation(db_api, actor):
    _, admin = actor("admin", role="admin")
    _, editor = actor("first")
    first = create(db_api, admin, **IDENTITY)
    [venue] = candidates(db_api, editor)
    draft = db_api("POST", f"{MANAGE}/venues/{venue['venue_id']}/reviews", headers=editor, json=REVIEW).json()

    def urls():
        result = db_api("GET", f"{PUBLIC}/sitemap.xml")
        assert result.status_code == 200
        assert result.headers["content-type"].startswith("application/xml")
        assert result.headers["cache-control"] == "no-store"
        assert result.headers["x-robots-tag"] == "noindex"
        root = ElementTree.fromstring(result.content)
        return {url.findtext("{*}loc"): url.findtext("{*}lastmod") for url in root}

    home = "https://tadimetre.com/"
    one, two = (f"{home}mekanlar/{place['id']}" for place in (first, draft))
    assert urls().keys() == {home, one}
    assert db_api("GET", f"{PUBLIC}/{draft['id']}/page").status_code == 404
    edited = change(db_api, first, admin, payload={"short_review": "Güncel yorum"}).json()
    assert urls()[one] == edited["updated_at"].replace("Z", "+00:00")
    pending = change(db_api, draft, editor, action="submit").json()
    assert urls().keys() == {home, one}
    released = change(db_api, pending, admin, action="approve").json()
    assert urls().keys() == {home, one, two}
    page = db_api("GET", f"{PUBLIC}/{draft['id']}/page")
    assert page.status_code == 200
    assert page.json()["place"] == db_api("GET", f"{PUBLIC}/{draft['id']}").json()
    assert page.json()["reviews"] == db_api("GET", f"{PUBLIC}/{draft['id']}/reviews").json()["reviews"]
    assert page.headers["cache-control"] == "no-store"
    assert urls()[two].startswith(released["updated_at"][:10])
    assert db_api("DELETE", f"{MANAGE}/{first['id']}", headers=admin).status_code == 204
    assert urls().keys() == {home, two}


def test_catalogue_groups_before_city_and_score_filters(db_api, actor):
    _, admin = actor("admin", role="admin")
    _, editor = actor("first")
    first = create(db_api, admin, **IDENTITY, taste_score=4.5, atmosphere_score=4.5, price_score=4.5, location_score=4.5)
    [venue] = candidates(db_api, editor)
    draft = db_api("POST", f"{MANAGE}/venues/{venue['venue_id']}/reviews", headers=editor, json=REVIEW).json()
    pending = change(db_api, draft, editor, action="submit").json()
    change(db_api, pending, admin, action="approve")
    create(db_api, admin, name="Other", city="Ankara", district="Çankaya")
    response = db_api("GET", f"{PUBLIC}/catalogue?city=istanbul&min_taste_score=4")
    assert response.status_code == 200
    result = response.json()
    assert [item["id"] for item in result["items"]] == [first["id"]]
    assert [r["detail_path"] for r in result["items"][0]["reviews"]] == [
        f"/mekanlar/{first['id']}", f"/mekanlar/{draft['id']}",
    ]
    assert {row["city"] for row in result["options"]} == {"İstanbul", "Ankara"}
    assert result["items"][0]["reviews"][1]["short_review"] == REVIEW["short_review"]
    assert "reviews" not in db_api("GET", PUBLIC).json()["items"][0]
    assert db_api("GET", f"{PUBLIC}/catalogue?city=ANKARA").json()["items"][0]["reviews"] == []
    assert db_api("GET", f"{PUBLIC}/catalogue?city=istanbul&offset=1").json()["items"] == []
    assert db_api("GET", f"{PUBLIC}/catalogue?city=İSTANBUL").json()["items"][0]["id"] == first["id"]
    assert db_api("GET", f"{PUBLIC}/catalogue?min_taste_score=5").json()["items"] == []
    assert db_api("GET", f"{PUBLIC}/catalogue?q=İkinci").json()["items"][0]["id"] == draft["id"]


@pytest.fixture
def thumbnail_cache():
    _small_thumbnail.cache_clear()
    try:
        yield
    finally:
        _small_thumbnail.cache_clear()


def test_public_thumbnail_revalidates_visibility(db_api, actor, tmp_path, monkeypatch, thumbnail_cache):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    _, admin = actor("admin", role="admin")
    image = BytesIO()
    Image.new("RGB", (1200, 1600), "red").save(image, "PNG")
    result = db_api("POST", f"{MANAGE}/editor", headers=admin,
                    data={"place": json.dumps(PAYLOAD | {"photos": [{"upload_index": 0, "caption": "Taş fırında pizza"}]})},
                    files={"files": ("photo.png", image.getvalue(), "image/png")})
    assert result.status_code == 201, result.text
    place = result.json()
    path = f"{PUBLIC}/{place['id']}/photos/{place['photos'][0]['id']}"
    photo = place["photos"][0]
    assert photo["caption"] == "Taş fırında pizza"
    updated = change(db_api, place, admin, payload={"photos": [{"photo_id": photo["id"], "caption": "Pizza fırını"}]})
    assert updated.status_code == 200
    assert updated.json()["updated_at"] != place["updated_at"]
    assert db_api("GET", f"{PUBLIC}/{place['id']}").json()["photos"][0]["caption"] == "Pizza fırını"
    kept = change(db_api, updated.json(), admin, payload={"photos": [{"photo_id": photo["id"]}]})
    assert kept.json()["photos"][0]["caption"] == "Pizza fırını"
    thumb = db_api("GET", path + "?width=480")
    assert thumb.status_code == 200
    assert Image.open(BytesIO(thumb.content)).size == (480, 640)
    assert db_api("GET", path + "?width=42").status_code == 422
    for width in (320, 640, 720):
        variant = db_api("GET", path + f"?width={width}")
        assert variant.status_code == 200
        assert Image.open(BytesIO(variant.content)).width == width
    assert db_api("GET", path).headers["cache-control"] == "no-store"

    calls = []
    original_response = LocalPhotoStorage.response

    def record_read(storage, key):
        calls.append(key)
        return original_response(storage, key)

    monkeypatch.setattr(LocalPhotoStorage, "response", record_read)
    assert db_api("GET", path + "?width=480").content == thumb.content
    assert calls == []
    assert db_api("GET", path + "?width=800").status_code == 200
    assert len(calls) == 1
    cached = db_api("GET", path + "?width=800")
    assert cached.status_code == 200
    assert len(calls) == 1
    assert cached.headers["etag"] != thumb.headers["etag"]
    headers = {"If-None-Match": thumb.headers["etag"]}
    assert db_api("GET", path + "?width=480", headers=headers).status_code == 304
    assert db_api("GET", path + "?width=1200", headers=headers).status_code == 200
    assert change(db_api, kept.json(), admin, payload={"status": "draft"}).status_code == 200
    assert db_api("GET", path + "?width=480", headers=headers).status_code == 404
    assert db_api("GET", path + "?width=480").status_code == 404
    assert db_api("DELETE", f"{MANAGE}/{place['id']}", headers=admin).status_code == 204
    assert db_api("GET", path + "?width=480", headers=headers).status_code == 404
