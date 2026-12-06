import json
from collections.abc import AsyncIterator, Sequence
from datetime import timedelta
from decimal import Decimal, InvalidOperation, localcontext
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import AwareDatetime, TypeAdapter, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException

from app.auth import require_admin
from app.categories import canonical_category, category_options
from app.db import get_db
from app.models import Photo, Place
from app.photo_storage import PhotoStorage, get_photo_storage, is_managed, managed_photo_url
from app.place_queries import place_filter_conditions, public_fields, publication_fields
from app.schemas import (
    AdminPlaceResponse,
    ExistingPhotoInput,
    GalleryItem,
    PhotoInput,
    PlaceCreate,
    PlaceFilters,
    PlacePage,
    PlacePatch,
    PlaceResponse,
    UploadedPhotoInput,
)
from app.venue_scores import SCORE_DIMENSIONS, derive_rating


def decode_json(body: str | bytes):
    with localcontext() as context:
        # Exponents outside Decimal's limits become non-finite and fail validation.
        context.traps[InvalidOperation] = False
        return json.loads(body, parse_float=Decimal, parse_constant=Decimal)


class DecimalJSONRequest(Request):
    async def json(self):
        return decode_json(await self.body())


class DecimalJSONRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(DecimalJSONRequest(request.scope, request.receive))
            except RequestValidationError as exc:
                # Keep rejected decimals intact in FastAPI's JSON error response.
                errors = jsonable_encoder(exc.errors(), custom_encoder={Decimal: str})
                raise RequestValidationError(errors, body=exc.body) from exc

        return handle


public_router = APIRouter(prefix="/api/v1/places", tags=["places"])
admin_router = APIRouter(
    prefix="/api/v1/admin/places",
    tags=["admin places"],
    dependencies=[Depends(require_admin)],
    route_class=DecimalJSONRoute,
)

Database = Annotated[Session, Depends(get_db)]
PlaceId = Annotated[int, Path(gt=0, le=2_147_483_647)]
Filters = Annotated[PlaceFilters, Query()]
AdminAuth = Annotated[Literal["bearer", "session"], Depends(require_admin)]
PlaceVersion = Annotated[AwareDatetime | None, Header(alias="X-Place-Version")]
MAX_EDITOR_BYTES = 48 * 1024**2

def find_place(db: Session, place_id: int, *, public: bool = False, lock: bool = False) -> Place:
    statement = select(Place).options(selectinload(Place.photos)).where(Place.id == place_id)
    if public:
        statement = statement.where(*public_fields)
    if lock:
        statement = statement.with_for_update()
    place = db.scalar(statement)
    if place is None:
        raise HTTPException(status_code=404, detail="Place not found")
    return place


def editable_place(
    place_id: PlaceId, db: Database, auth: AdminAuth, version: PlaceVersion = None,
) -> Place:
    if version is None and auth == "session":
        raise HTTPException(status_code=428, detail="Place version required. Reload before editing.")
    place = find_place(db, place_id, lock=True)
    if version is not None and place.updated_at != version:
        raise HTTPException(status_code=409, detail="Place changed since it was opened. Reload before editing.")
    return place


def place_view(place: Place, *, public: bool):
    schema = PlaceResponse if public else AdminPlaceResponse
    view = schema.model_validate(place)
    prefix = public_router.prefix if public else admin_router.prefix
    for photo, output in zip(place.photos, view.photos, strict=True):
        if is_managed(photo.storage_key):
            output.url = managed_photo_url(prefix, place.id, photo.id)
    return view


def list_places(db: Session, filters: PlaceFilters, *, public: bool):
    statement = select(Place).options(selectinload(Place.photos))
    if public:
        statement = statement.where(*public_fields)
    if filters.q is not None:
        searchable = (
            Place.name, Place.city, Place.district, Place.address, Place.category, Place.short_review
        )
        statement = statement.where(
            or_(*(column.icontains(filters.q, autoescape=True) for column in searchable))
        )
    statement = statement.where(
        *place_filter_conditions(district=filters.district, category=filters.category)
    )
    statement = statement.order_by(Place.id).limit(filters.limit).offset(filters.offset)
    return {
        "items": [place_view(place, public=public) for place in db.scalars(statement)],
        "limit": filters.limit,
        "offset": filters.offset,
    }


async def editor_form(request: Request) -> AsyncIterator[tuple[str, list[UploadFile]]]:
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "multipart/form-data":
        raise HTTPException(status_code=415, detail="Expected multipart form data")

    size = 0

    async def limited_receive():
        nonlocal size
        message = await request.receive()
        size += len(message.get("body", b""))
        if size > MAX_EDITOR_BYTES:
            # Use the multipart parser's error type so it closes partially written temporary files.
            raise MultiPartException("Photo request exceeds 48 MiB")
        return message

    bounded = Request(request.scope, limited_receive)
    try:
        form = await bounded.form(max_files=30, max_fields=1, max_part_size=64 * 1024)
    except StarletteHTTPException as exc:
        if size > MAX_EDITOR_BYTES:
            raise HTTPException(status_code=413, detail="Photo request exceeds 48 MiB") from exc
        raise
    try:
        payloads = form.getlist("place")
        files = form.getlist("files")
        if (
            len(payloads) != 1
            or not isinstance(payloads[0], str)
            or any(name not in {"place", "files"} for name in form)
            or any(not isinstance(file, UploadFile) for file in files)
        ):
            raise HTTPException(status_code=422, detail="Expected place data and photo files")
        yield payloads[0], files
    finally:
        await form.close()


EditorForm = Annotated[tuple[str, list[UploadFile]], Depends(editor_form)]
patch_adapter = TypeAdapter(PlacePatch)


def editor_payload(raw: str, validate):
    try:
        return validate(decode_json(raw))
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=exc.errors(include_input=False, include_context=False, include_url=False),
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid place data") from exc


def apply_gallery(
    place: Place,
    items: list[GalleryItem],
    files: Sequence[UploadFile],
    storage: PhotoStorage,
    written: list[str],
):
    previous = {photo.id: photo for photo in place.photos}
    kept = [item.photo_id for item in items if isinstance(item, ExistingPhotoInput)]
    uploads = [item.upload_index for item in items if isinstance(item, UploadedPhotoInput)]
    if len(set(kept)) != len(kept) or any(photo_id not in previous for photo_id in kept):
        raise HTTPException(status_code=422, detail="Invalid existing photo selection")
    if sorted(uploads) != list(range(len(files))):
        raise HTTPException(status_code=422, detail="Invalid uploaded photo selection")
    framing_changed = False
    for item in items:
        if isinstance(item, ExistingPhotoInput) and "focal_point" in item.model_fields_set:
            photo = previous[item.photo_id]
            point = item.focal_point
            if photo.focal_point != (point.model_dump() if point is not None else None):
                photo.focal_x = point.x if point is not None else None
                photo.focal_y = point.y if point is not None else None
                photo.focal_zoom = point.zoom if point is not None else None
                framing_changed = True

    if len(kept) == len(items) and kept == list(previous):
        return [] if framing_changed else None

    gallery = []
    for position, item in enumerate(items):
        if isinstance(item, ExistingPhotoInput):
            photo = previous.pop(item.photo_id)
        elif isinstance(item, PhotoInput):
            photo = Photo(url=str(item.url), caption=item.caption)
        else:
            key = storage.save(files[item.upload_index])
            written.append(key)
            photo = Photo(storage_key=key)
        if not isinstance(item, ExistingPhotoInput) and item.focal_point is not None:
            photo.focal_x, photo.focal_y = item.focal_point.x, item.focal_point.y
            photo.focal_zoom = item.focal_point.zoom
        photo.position = position
        gallery.append(photo)
    place.photos = gallery
    return [photo.storage_key for photo in previous.values()]


def apply_rating_fields(place: Place, fields: dict) -> None:
    values = {name: fields.get(name, getattr(place, name)) for name in SCORE_DIMENSIONS}
    scores = [score for score in values.values() if score is not None]
    if len(scores) == len(SCORE_DIMENSIONS):
        fields["overall_rating"] = derive_rating(scores)
    elif scores or (place.id is None and fields.get("overall_rating") is None):
        missing = [name for name, score in values.items() if score is None]
        raise HTTPException(status_code=422, detail=[
            {"loc": ["body", name], "msg": "All four score dimensions are required", "type": "missing"}
            for name in missing
        ])


def save_place(
    db: Session, place: Place, fields: dict, gallery: list[GalleryItem] | None,
    files: Sequence[UploadFile] = (),
):
    storage = get_photo_storage()
    written: list[str] = []
    removed: list[str | None] | None = None
    try:
        apply_rating_fields(place, fields)
        if "category" in fields and fields["category"] != place.category:
            try:
                fields["category"] = canonical_category(db, fields["category"])
            except ValidationError as exc:
                raise HTTPException(status_code=422, detail=[
                    {"loc": ["body", "category"], "msg": "Invalid category", "type": "value_error"},
                ]) from exc
        for field, value in fields.items():
            setattr(place, field, value)
        if fields.get("status") == "published" and any(
            getattr(place, field) is None for field in publication_fields
        ):
            raise HTTPException(status_code=422, detail="Complete all required fields to publish")
        if gallery is not None:
            removed = apply_gallery(place, gallery, files, storage, written)
        elif files:
            raise HTTPException(status_code=422, detail="Missing gallery")
        if place.id is None:
            db.add(place)
        elif removed is not None or db.is_modified(place, include_collections=False):
            place.updated_at = func.greatest(func.clock_timestamp(), place.updated_at + timedelta(microseconds=1))
            db.flush()
            db.refresh(place, attribute_names=["updated_at"])
        db.commit()
    except Exception:
        for key in written:
            storage.delete(key)
        raise
    for key in removed or ():
        storage.delete(key)
    return place_view(place, public=False)


@public_router.get("", response_model=PlacePage[PlaceResponse])
def public_list(db: Database, filters: Filters):
    return list_places(db, filters, public=True)


@public_router.get("/{place_id}", response_model=PlaceResponse)
def public_detail(place_id: PlaceId, db: Database):
    return place_view(find_place(db, place_id, public=True), public=True)


def photo_response(db: Session, place_id: int, photo_id: int, *, public: bool) -> Response:
    statement = (
        select(Photo.storage_key)
        .join(Place, Photo.place_id == Place.id)
        .where(Place.id == place_id, Photo.id == photo_id)
    )
    if public:
        statement = statement.where(*public_fields)
    return get_photo_storage().response(db.scalar(statement))


@public_router.get("/{place_id}/photos/{photo_id}")
def public_photo(place_id: PlaceId, photo_id: PlaceId, db: Database):
    return photo_response(db, place_id, photo_id, public=True)


@admin_router.get("", response_model=PlacePage[AdminPlaceResponse])
def admin_list(db: Database, filters: Filters):
    return list_places(db, filters, public=False)


@admin_router.get("/categories", response_model=list[str])
def admin_categories(db: Database):
    return category_options(db)


@admin_router.get("/{place_id}", response_model=AdminPlaceResponse)
def admin_detail(place_id: PlaceId, db: Database):
    return place_view(find_place(db, place_id), public=False)


@admin_router.get("/{place_id}/photos/{photo_id}")
def admin_photo(place_id: PlaceId, photo_id: PlaceId, db: Database):
    return photo_response(db, place_id, photo_id, public=False)


@admin_router.post("", status_code=201, response_model=AdminPlaceResponse)
def create_place(body: PlaceCreate, db: Database):
    return save_place(db, Place(), body.model_dump(exclude={"photos"}), body.photos)


@admin_router.patch("/{place_id}", response_model=AdminPlaceResponse)
def update_place(body: PlacePatch, db: Database, place: Annotated[Place, Depends(editable_place)]):
    photos = body.pop("photos", None)
    return save_place(db, place, body, photos)


@admin_router.post("/editor", status_code=201, response_model=AdminPlaceResponse)
def create_place_with_uploads(form: EditorForm, db: Database):
    raw, files = form
    body = editor_payload(raw, PlaceCreate.model_validate)
    return save_place(db, Place(), body.model_dump(exclude={"photos"}), body.photos, files)


@admin_router.patch("/{place_id}/editor", response_model=AdminPlaceResponse)
def update_place_with_uploads(form: EditorForm, db: Database, place: Annotated[Place, Depends(editable_place)]):
    raw, files = form
    body = editor_payload(raw, patch_adapter.validate_python)
    photos = body.pop("photos", None)
    return save_place(db, place, body, photos, files)


@admin_router.delete("/{place_id}", status_code=204)
def delete_place(place_id: PlaceId, db: Database) -> Response:
    place = find_place(db, place_id, lock=True)
    keys = [photo.storage_key for photo in place.photos]
    storage = get_photo_storage()
    db.delete(place)
    db.commit()
    for key in keys:
        storage.delete(key)
    return Response(status_code=204)
