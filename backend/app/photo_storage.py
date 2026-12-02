import logging
import os
import re
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.datastructures import UploadFile


MAX_PHOTO_BYTES = 8 * 1024**2
MAX_PHOTO_PIXELS = 24_000_000
FORMATS = ("JPEG", "PNG", "WEBP")
MANAGED_KEY = re.compile(r"admin-[0-9a-f]{32}\.webp")
logger = logging.getLogger(__name__)


def is_managed(key: str | None) -> bool:
    return bool(key and MANAGED_KEY.fullmatch(key))


def managed_photo_url(prefix: str, place_id: int, photo_id: int) -> str:
    return f"{prefix}/{place_id}/photos/{photo_id}"


class LocalPhotoStorage:
    def __init__(self) -> None:
        self.root = Path(os.getenv("PHOTO_STORAGE_DIR", ".local-photos"))

    def save(self, upload: UploadFile) -> str:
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

        key = f"admin-{uuid4().hex}.webp"
        with image:
            image.info.clear()
            self.root.mkdir(parents=True, exist_ok=True)
            output = (self.root / key).open("xb")
            try:
                with output:
                    image.save(output, format="WEBP", quality=88)
                    if output.tell() > MAX_PHOTO_BYTES:
                        raise HTTPException(status_code=413, detail="Processed photo exceeds 8 MiB")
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
        return Response(
            content, media_type="image/webp",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )
