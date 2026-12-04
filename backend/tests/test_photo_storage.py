from io import BytesIO

import httpx
import pytest
from PIL import Image
from starlette.datastructures import Headers, UploadFile

from app import photo_storage


def upload() -> UploadFile:
    data = BytesIO()
    Image.new("RGB", (8, 8), "red").save(data, "PNG")
    content = data.getvalue()
    return UploadFile(BytesIO(content), size=len(content), filename="test.png", headers=Headers({"content-type": "image/png"}))


def configure(monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_test-only")
    monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "venue-photos")


def test_supabase_storage_upload_read_delete(monkeypatch):
    configure(monkeypatch)
    calls = []

    def fake_post(url, **kwargs):
        calls.append(("POST", url, kwargs))
        return httpx.Response(200)

    def fake_get(url, **kwargs):
        calls.append(("GET", url, kwargs))
        return httpx.Response(200, content=b"webp")

    def fake_delete(url, **kwargs):
        calls.append(("DELETE", url, kwargs))
        return httpx.Response(200)

    monkeypatch.setattr(photo_storage.httpx, "post", fake_post)
    monkeypatch.setattr(photo_storage.httpx, "get", fake_get)
    monkeypatch.setattr(photo_storage.httpx, "delete", fake_delete)

    storage = photo_storage.get_photo_storage()
    key = storage.save(upload())
    assert photo_storage.is_managed(key)
    assert calls[0][1] == f"https://example.supabase.co/storage/v1/object/venue-photos/{key}"
    assert calls[0][2]["headers"]["Authorization"] == "Bearer sb_secret_test-only"
    assert calls[0][2]["headers"]["apikey"] == "sb_secret_test-only"
    assert calls[0][2]["headers"]["Content-Type"] == "image/webp"

    response = storage.response(key)
    assert response.body == b"webp"
    assert calls[1][1] == f"https://example.supabase.co/storage/v1/object/authenticated/venue-photos/{key}"

    storage.delete(key)
    assert calls[2][1] == f"https://example.supabase.co/storage/v1/object/venue-photos/{key}"


def test_supabase_storage_rejects_bad_configuration(monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "http://not-https.example")
    monkeypatch.delenv("SUPABASE_SECRET_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    with pytest.raises(RuntimeError, match="not configured"):
        photo_storage.get_photo_storage()


def test_local_upload_collision_preserves_existing_photo(monkeypatch, tmp_path):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    photo_id = photo_storage.uuid4()
    monkeypatch.setattr(photo_storage, "uuid4", lambda: photo_id)
    storage = photo_storage.LocalPhotoStorage()
    key = storage.save(upload())
    original = storage.response(key).body

    with pytest.raises(FileExistsError):
        storage.save(upload())

    assert storage.response(key).body == original
