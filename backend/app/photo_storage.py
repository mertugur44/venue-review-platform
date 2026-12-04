import logging
import os
import re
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
