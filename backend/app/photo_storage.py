import logging
import os
import re
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Protocol
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import HTTPException, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.datastructures import UploadFile


MAX_PHOTO_BYTES = 8 * 1024**2
MAX_PHOTO_PIXELS = 24_000_000
FORMATS = ("JPEG", "PNG", "WEBP")
MANAGED_KEY = re.compile(r"admin-[0-9a-f]{32}\.webp")
BUCKET = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}")
logger = logging.getLogger(__name__)


def is_managed(key: str | None) -> bool:
    return bool(key and MANAGED_KEY.fullmatch(key))


def managed_photo_url(prefix: str, place_id: int, photo_id: int) -> str:
    return f"{prefix}/{place_id}/photos/{photo_id}"


def _processed_webp(upload: UploadFile) -> bytes:
    if upload.size is None or upload.size > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="Each photo must be at most 8 MiB")
    try:
        with Image.open(upload.file, formats=FORMATS) as original:
            if max(original.size) > 12_000 or original.width * original.height > MAX_PHOTO_PIXELS:
                raise HTTPException(status_code=413, detail="Photo dimensions are too large")
            if getattr(original, "is_animated", False):
                raise HTTPException(status_code=422, detail="Animated photos are unsupported")
            mode = "RGBA" if original.has_transparency_data else "RGB"
            image = ImageOps.exif_transpose(original).convert(mode)
    except (UnidentifiedImageError, Image.DecompressionBombError, ValueError, OSError, SyntaxError) as exc:
        raise HTTPException(status_code=422, detail="Use a valid JPEG, PNG or WebP photo") from exc

    with image:
        image.info.clear()
        output = BytesIO()
        image.save(output, format="WEBP", quality=88)
        content = output.getvalue()
    if len(content) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="Processed photo exceeds 8 MiB")
    return content


class PhotoStorage(Protocol):
    def save(self, upload: UploadFile) -> str: ...
    def delete(self, key: str | None) -> None: ...
    def response(self, key: str | None) -> Response: ...


class LocalPhotoStorage:
    def __init__(self) -> None:
        self.root = Path(os.getenv("PHOTO_STORAGE_DIR", ".local-photos"))

    def save(self, upload: UploadFile) -> str:
        content = _processed_webp(upload)
        key = f"admin-{uuid4().hex}.webp"
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / key
        output = path.open("xb")
        try:
            with output:
                output.write(content)
        except Exception:
            self.delete(key)
            raise
        return key

    def delete(self, key: str | None) -> None:
        if key and is_managed(key):
            try:
                (self.root / key).unlink(missing_ok=True)
            except OSError:
                logger.exception("Could not remove managed photo %s", key)

    def response(self, key: str | None) -> Response:
        if not key or not is_managed(key):
            raise HTTPException(status_code=404, detail="Photo not found")
        try:
            content = (self.root / key).read_bytes()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Photo not found") from exc
        return _photo_response(content)


class SupabasePhotoStorage:
    def __init__(self) -> None:
        self.base_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
        self.service_key = (
            os.getenv("SUPABASE_SECRET_KEY", "").strip()
            or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        )
        self.bucket = os.getenv("SUPABASE_STORAGE_BUCKET", "venue-photos").strip()
        if not self.base_url.startswith("https://") or not self.service_key or not BUCKET.fullmatch(self.bucket):
            raise RuntimeError("Supabase photo storage is not configured")

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.service_key}",
            "apikey": self.service_key,
        }

    def _object_url(self, key: str, *, authenticated: bool = False) -> str:
        auth_path = "authenticated/" if authenticated else ""
        return (
            f"{self.base_url}/storage/v1/object/{auth_path}"
            f"{quote(self.bucket, safe='')}/{quote(key, safe='')}"
        )

    def save(self, upload: UploadFile) -> str:
        content = _processed_webp(upload)
        key = f"admin-{uuid4().hex}.webp"
        headers = {**self._headers, "Content-Type": "image/webp", "x-upsert": "false"}
        try:
            response = httpx.post(self._object_url(key), headers=headers, content=content, timeout=15)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=503, detail="Photo storage unavailable") from exc
        if response.status_code not in {200, 201}:
            logger.warning("Supabase photo upload failed status=%s", response.status_code)
            raise HTTPException(status_code=503, detail="Photo storage unavailable")
        return key

    def delete(self, key: str | None) -> None:
        if not key or not is_managed(key):
            return
        try:
            response = httpx.delete(self._object_url(key), headers=self._headers, timeout=15)
            if response.status_code not in {200, 204, 404}:
                logger.warning("Supabase photo delete failed status=%s", response.status_code)
        except httpx.HTTPError:
            logger.exception("Supabase photo delete failed")

    def response(self, key: str | None) -> Response:
        if not key or not is_managed(key):
            raise HTTPException(status_code=404, detail="Photo not found")
        try:
            response = httpx.get(
                self._object_url(key, authenticated=True),
                headers=self._headers,
                timeout=15,
            )
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=503, detail="Photo storage unavailable") from exc
        if response.status_code == 404:
            raise HTTPException(status_code=404, detail="Photo not found")
        if response.status_code != 200:
            logger.warning("Supabase photo download failed status=%s", response.status_code)
            raise HTTPException(status_code=503, detail="Photo storage unavailable")
        return _photo_response(response.content)


THUMBNAIL_MAX_HEIGHT_MULTIPLIER = 2


def _render_thumbnail_bytes(content: bytes, width: int) -> bytes:
    """Always decode, strip metadata, bound width/height, and re-encode a derivative WebP."""
    max_height = width * THUMBNAIL_MAX_HEIGHT_MULTIPLIER
    with Image.open(BytesIO(content)) as original:
        mode = "RGBA" if original.has_transparency_data else "RGB"
        image = ImageOps.exif_transpose(original).convert(mode)
    with image:
        image.info.clear()
        if image.width > width or image.height > max_height:
            image.thumbnail((width, max_height), Image.Resampling.LANCZOS)
        output = BytesIO()
        image.save(output, format="WEBP", quality=82)
        return output.getvalue()


def _thumbnail(key: str, width: int) -> bytes:
    content = get_photo_storage().response(key).body
    return _render_thumbnail_bytes(content, width)


# Each managed upload gets a new immutable key. Keep only small variants in memory.
_small_thumbnail = lru_cache(maxsize=12)(_thumbnail)


def thumbnail_response(key: str | None, width: int, validator: str | None) -> Response:
    # The caller checks publication on every request, including conditional requests.
    if not key or not is_managed(key):
        raise HTTPException(status_code=404, detail="Photo not found")
    etag = f'"{sha256(key.encode()).hexdigest()}-{width}-v2"'
    headers = {"ETag": etag, "Cache-Control": "public, no-cache, must-revalidate"}
    if validator == etag:
        return Response(status_code=304, headers=headers)
    content = _small_thumbnail(key, width) if width <= 800 else _thumbnail(key, width)
    return Response(content, media_type="image/webp", headers=headers)


def _photo_response(content: bytes) -> Response:
    return Response(
        content,
        media_type="image/webp",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


def get_photo_storage() -> PhotoStorage:
    backend = os.getenv("PHOTO_STORAGE_BACKEND", "local").strip().lower()
    if backend == "local":
        return LocalPhotoStorage()
    if backend == "supabase":
        return SupabasePhotoStorage()
    raise RuntimeError("Unsupported photo storage backend")
