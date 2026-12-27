from io import BytesIO

import httpx
import pytest
from fastapi import HTTPException
from PIL import ExifTags, Image
from starlette.datastructures import Headers, UploadFile

from app import photo_storage


def upload(color="red") -> UploadFile:
    data = BytesIO()
    Image.new("RGB", (8, 8), color).save(data, "PNG")
    content = data.getvalue()
    return UploadFile(BytesIO(content), size=len(content), filename="test.png", headers=Headers({"content-type": "image/png"}))


def configure(monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_test-only")
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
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
    assert calls[0][2]["headers"]["x-upsert"] == "false"
    with Image.open(BytesIO(calls[0][2]["content"])) as image:
        assert image.format == "WEBP" and image.size == (8, 8)

    response = storage.response(key)
    assert response.body == b"webp"
    assert calls[1][1] == f"https://example.supabase.co/storage/v1/object/authenticated/venue-photos/{key}"

    storage.delete(key)
    assert calls[2][1] == f"https://example.supabase.co/storage/v1/object/venue-photos/{key}"


@pytest.mark.parametrize(("setting", "value"), [
    pytest.param("SUPABASE_URL", "http://example.supabase.co", id="http-url"),
    pytest.param("SUPABASE_SECRET_KEY", None, id="missing-key"),
    pytest.param("SUPABASE_STORAGE_BUCKET", "invalid/bucket", id="invalid-bucket"),
])
def test_supabase_storage_rejects_bad_configuration(monkeypatch, setting, value):
    configure(monkeypatch)
    if value is None:
        monkeypatch.delenv(setting)
    else:
        monkeypatch.setenv(setting, value)
    with pytest.raises(RuntimeError, match="^Supabase photo storage is not configured$"):
        photo_storage.get_photo_storage()


def test_local_upload_collision_preserves_existing_photo(monkeypatch, tmp_path):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    photo_id = photo_storage.uuid4()
    monkeypatch.setattr(photo_storage, "uuid4", lambda: photo_id)
    storage = photo_storage.LocalPhotoStorage()
    key = storage.save(upload())
    original = storage.response(key).body

    with pytest.raises(FileExistsError):
        storage.save(upload("blue"))

    assert storage.response(key).body == original


@pytest.mark.parametrize(("method", "status", "expected"), [
    ("get", 404, 404), ("get", 500, 503), ("get", None, 503),
    ("post", 409, 503), ("post", 500, 503), ("post", None, 503),
])
def test_supabase_failures_are_mapped_to_safe_http_errors(monkeypatch, method, status, expected):
    configure(monkeypatch)

    def fail(*args, **kwargs):
        if status is None:
            raise httpx.ReadTimeout("private upstream detail")
        return httpx.Response(status, content=b"private upstream detail")

    monkeypatch.setattr(httpx, method, fail)
    storage = photo_storage.get_photo_storage()
    with pytest.raises(HTTPException) as error:
        if method == "get":
            storage.response("admin-" + "a" * 32 + ".webp")
        else:
            storage.save(upload())
    assert error.value.status_code == expected
    assert error.value.detail == ("Photo not found" if expected == 404 else "Photo storage unavailable")


@pytest.mark.parametrize("status", [404, 500, None])
def test_supabase_delete_is_idempotent_and_logs_failures(monkeypatch, caplog, status):
    configure(monkeypatch)
    calls = []

    def delete(url, **kwargs):
        calls.append(url)
        if status is None:
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(status)

    monkeypatch.setattr(httpx, "delete", delete)
    storage = photo_storage.get_photo_storage()
    storage.delete("unmanaged")
    assert not calls
    storage.delete("admin-" + "a" * 32 + ".webp")
    assert len(calls) == 1
    assert ("delete failed" in caplog.text) == (status != 404)


def test_missing_managed_file_returns_404(monkeypatch, tmp_path):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    storage = photo_storage.LocalPhotoStorage()
    key = storage.save(upload())
    storage.delete(key)
    with pytest.raises(HTTPException) as error:
        storage.response(key)
    assert error.value.status_code == 404


def test_upload_limits_and_animated_images_are_rejected(monkeypatch, tmp_path):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    storage = photo_storage.LocalPhotoStorage()
    oversized = upload()
    oversized.size = photo_storage.MAX_PHOTO_BYTES + 1
    with pytest.raises(HTTPException) as error:
        storage.save(oversized)
    assert error.value.status_code == 413

    with monkeypatch.context() as limits:
        limits.setattr(photo_storage, "MAX_PHOTO_PIXELS", 63)
        with pytest.raises(HTTPException) as error:
            storage.save(upload())
        assert error.value.status_code == 413

    animated = BytesIO()
    Image.new("RGB", (8, 8), "red").save(
        animated, "WEBP", save_all=True, append_images=[Image.new("RGB", (8, 8), "blue")], duration=100,
    )
    with pytest.raises(HTTPException) as error:
        storage.save(UploadFile(BytesIO(animated.getvalue()), size=animated.tell()))
    assert error.value.status_code == 422
    assert not list(tmp_path.iterdir())


def test_upload_applies_orientation_and_strips_metadata(monkeypatch, tmp_path):
    monkeypatch.setenv("PHOTO_STORAGE_DIR", str(tmp_path))
    content = BytesIO()
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    exif[ExifTags.Base.Artist] = "Private"
    Image.new("RGB", (8, 16)).save(content, "JPEG", exif=exif)
    storage = photo_storage.LocalPhotoStorage()
    key = storage.save(UploadFile(BytesIO(content.getvalue()), size=content.tell()))
    with Image.open(BytesIO(storage.response(key).body)) as image:
        assert image.size == (16, 8)
        assert not image.getexif()
