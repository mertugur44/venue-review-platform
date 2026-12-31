import json
import re
import unicodedata
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation, localcontext
from hashlib import sha256
from typing import Annotated, Literal
from xml.etree import ElementTree

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import AwareDatetime, TypeAdapter, ValidationError
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException

from app.auth import AdminAreaAccess, require_admin, require_admin_area
from app.categories import canonical_category, category_options
from app.db import get_db
from app.deploy_hook import trigger_frontend_deploy
from app.models import Photo, Place, User, Venue
from app.photo_storage import PhotoStorage, get_photo_storage, is_managed, managed_photo_url, thumbnail_response
from app.place_queries import place_filter_conditions, public_fields, publication_fields
from app.schemas import (
    AdminPlaceResponse,
    CatalogueFilters,
    CataloguePage,
    EvaluationCreate,
    ExistingPhotoInput,
    GalleryItem,
    PhotoInput,
    PlaceCreate,
    PlaceFilters,
    PlacePage,
    PlacePatch,
    PlaceResponse,
    PublicPlaceListItem,
    PublicVenuePage,
    PublicVenueReviews,
    PublishedEvaluation,
    UploadedPhotoInput,
    VenueCandidate,
    VenueIdentityInput,
    VenueIdentityOutput,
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
    dependencies=[Depends(require_admin_area)],
    route_class=DecimalJSONRoute,
)

Database = Annotated[Session, Depends(get_db)]
PlaceId = Annotated[int, Path(gt=0, le=2_147_483_647)]
Filters = Annotated[PlaceFilters, Query()]
PlaceAccess = Annotated[AdminAreaAccess, Depends(require_admin_area)]
PlaceVersion = Annotated[AwareDatetime | None, Header(alias="X-Place-Version")]
MAX_EDITOR_BYTES = 48 * 1024**2
IDENTITY_FIELDS = tuple(VenueIdentityInput.model_fields)

def venue_visibility(public: bool, access: AdminAreaAccess | None):
    if public:
        return public_fields
    if access is not None and access.role == "editor":
        return (Place.created_by == access.account_id, Place.status.in_(("draft", "pending_review")))
    return ()


def find_place(
    db: Session, place_id: int, *, public: bool = False, lock: bool = False, access: AdminAreaAccess | None = None,
) -> Place:
    statement = (
        select(Place).options(selectinload(Place.photos)).where(Place.id == place_id, *venue_visibility(public, access))
    )
    if lock:
        statement = statement.with_for_update()
    place = db.scalar(statement)
    if place is None:
        raise HTTPException(status_code=404, detail="Place not found")
    return place


def lock_versioned_place(db: Session, place_id: int, access: AdminAreaAccess, version: AwareDatetime | None) -> Place:
    if version is None and access.method == "session":
        raise HTTPException(status_code=428, detail="Place version required. Reload before editing.")
    place = find_place(db, place_id, lock=True, access=access)
    if version is not None and place.updated_at != version:
        raise HTTPException(status_code=409, detail="Place changed since it was opened. Reload before editing.")
    return place


def editable_place(place_id: PlaceId, db: Database, access: PlaceAccess, version: PlaceVersion = None) -> Place:
    place = lock_versioned_place(db, place_id, access, version)
    if access.role == "editor" and place.status != "draft":
        raise HTTPException(status_code=409, detail="Submitted venues are read-only for editors")
    return place


def is_public_place(place: Place) -> bool:
    return place.status == "published" and all(getattr(place, field) is not None for field in publication_fields)


def page_one_snapshot_fingerprint(db: Session) -> str:
    """Deterministic SHA-256 of the minimum page-1 public metadata embedded in static HTML."""
    page = public_catalogue(db, CatalogueFilters(limit=13, offset=0))
    normalized_items = []
    for item in page["items"]:
        normalized_items.append({
            "id": item["id"],
            "name": item["name"],
            "city": item["city"],
            "district": item["district"],
            "category": item["category"],
            "overall_rating": item["overall_rating"],
            "last_visit_date": item["last_visit_date"],
            "creator_label": item["creator_label"],
            "photos": [
                {"id": photo["id"], "url": photo["url"], "focal_point": photo["focal_point"]}
                for photo in item["photos"][:1]
            ],
            "reviews": [
                {
                    "detail_path": review.detail_path,
                    "reviewer_label": review.reviewer_label,
                    "overall_rating": review.overall_rating,
                    "last_visit_date": review.last_visit_date,
                    "photos": [
                        {"url": photo.url, "focal_point": photo.focal_point.model_dump() if photo.focal_point else None}
                        for photo in review.photos[:1]
                    ],
                }
                for review in item["reviews"]
            ],
        })
    normalized_options = [dict(row) for row in page["options"]]
    payload = json.dumps(
        {"items": normalized_items, "options": normalized_options},
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def place_view(place: Place, *, public: bool):
    schema = PlaceResponse if public else AdminPlaceResponse
    view = schema.model_validate(place)
    prefix = public_router.prefix if public else admin_router.prefix
    for photo, output in zip(place.photos, view.photos, strict=True):
        if is_managed(photo.storage_key):
            output.url = managed_photo_url(prefix, place.id, photo.id)
    return view


def admin_place_views(db: Session, places: Sequence[Place], *, include_names: bool):
    views = [place_view(place, public=False) for place in places]
    if not include_names:
        return views

    account_ids = {
        account_id
        for place in places
        for account_id in (place.created_by, place.updated_by)
        if account_id is not None
    }
    if account_ids:
        names = {
            account_id: display_name.strip() or None
            for account_id, display_name in db.execute(
                select(User.id, User.display_name).where(User.id.in_(account_ids))
            )
        }
        for view in views:
            view.created_by_display_name = names.get(view.created_by)
            view.updated_by_display_name = names.get(view.updated_by)
    return views


def public_reviewer_label(display_name: str | None) -> str | None:
    label = display_name.strip() if display_name else ""
    return label if label and "@" not in label else None


def with_reviewer(statement):
    return statement.outerjoin(User, func.coalesce(Place.reviewer_id, Place.created_by) == User.id).add_columns(
        User.display_name
    )


def representatives(statement):
    return statement.with_only_columns(func.min(Place.id)).group_by(
        Place.venue_id, case((Place.venue_id.is_(None), Place.id)),
    )


def list_places(db: Session, filters: PlaceFilters, *, public: bool, access: AdminAreaAccess | None = None):
    statement = select(Place).options(selectinload(Place.photos)).where(*venue_visibility(public, access))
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
    if public:
        statement = select(Place).options(selectinload(Place.photos)).where(Place.id.in_(representatives(statement)))
        if isinstance(filters, CatalogueFilters):
            # Match the existing client-side Unicode folding after selecting representatives.
            if filters.city:
                folded = filters.city.lower().replace("\u0307", "")
                statement = statement.where(
                    func.replace(func.lower(func.replace(Place.city, "İ", "i")), "\u0307", "") == folded
                )
            for dimension in SCORE_DIMENSIONS:
                minimum = getattr(filters, f"min_{dimension}")
                if minimum is not None:
                    statement = statement.where(getattr(Place, dimension) >= minimum)
    statement = statement.order_by(Place.id).limit(filters.limit).offset(filters.offset)
    if public:
        rows = db.execute(with_reviewer(statement)).all()
        items = [
            {
                **place_view(place, public=True).model_dump(),
                "creator_label": public_reviewer_label(display_name),
            }
            for place, display_name in rows
        ]
        if isinstance(filters, CatalogueFilters):
            attach_public_reviews(db, rows, items)
    else:
        items = admin_place_views(
            db, db.scalars(statement).all(), include_names=access is not None and access.role == "admin",
        )
    return {
        "items": items,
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
    metadata_changed = False
    for item in items:
        if not isinstance(item, ExistingPhotoInput):
            continue
        photo = previous[item.photo_id]
        if "caption" in item.model_fields_set and item.caption != photo.caption:
            photo.caption = item.caption
            metadata_changed = True
        if "focal_point" in item.model_fields_set:
            point = item.focal_point
            if photo.focal_point != (point.model_dump() if point is not None else None):
                photo.focal_x = point.x if point is not None else None
                photo.focal_y = point.y if point is not None else None
                photo.focal_zoom = point.zoom if point is not None else None
                metadata_changed = True

    if len(kept) == len(items) and kept == list(previous):
        return [] if metadata_changed else None

    gallery = []
    for position, item in enumerate(items):
        if isinstance(item, ExistingPhotoInput):
            photo = previous.pop(item.photo_id)
        elif isinstance(item, PhotoInput):
            photo = Photo(url=str(item.url), caption=item.caption)
        else:
            key = storage.save(files[item.upload_index])
            written.append(key)
            photo = Photo(storage_key=key, caption=item.caption)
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


def validate_publication(place: Place) -> None:
    if any(getattr(place, field) is None for field in publication_fields):
        raise HTTPException(status_code=422, detail="Complete all required fields to publish")


def mark_updated(db: Session, place: Place, access: AdminAreaAccess) -> None:
    place.updated_by = access.account_id
    place.updated_at = func.greatest(func.clock_timestamp(), place.updated_at + timedelta(microseconds=1))
    db.flush()
    db.refresh(place, attribute_names=["updated_at"])


def update_venue_identity(db: Session, place: Place, fields: dict) -> None:
    changes = {
        key: fields[key] for key in IDENTITY_FIELDS
        if key in fields and getattr(place, key) != fields[key]
    }
    if not changes or place.venue_id is None:
        return
    venue = db.get(Venue, place.venue_id, with_for_update=True)
    sibling = select(Place.id).where(Place.venue_id == venue.id, Place.id != place.id).exists()
    if db.scalar(select(sibling)):
        raise HTTPException(status_code=409, detail="Shared venue identity cannot be changed through an evaluation")
    for field, value in changes.items():
        setattr(venue, field, value)


def save_place(
    db: Session, place: Place, fields: dict, gallery: list[GalleryItem] | None,
    files: Sequence[UploadFile] = (), *, access: AdminAreaAccess,
):
    status = fields.get("status")
    if access.role == "editor" and status not in (None, "draft"):
        raise HTTPException(status_code=403, detail="Editors cannot publish venues")
    if place.status == "pending_review" and status is not None:
        raise HTTPException(status_code=409, detail="Use the review actions to change submission status")
    if place.requires_review and status == "published" and place.status != "published":
        raise HTTPException(status_code=409, detail="Editor venues require approval before publishing")

    was_public = place.id is not None and is_public_place(place)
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
        update_venue_identity(db, place, fields)
        for field, value in fields.items():
            setattr(place, field, value)
        if status == "published":
            validate_publication(place)
        elif status == "draft":
            place.approved_by = None
            place.approved_at = None
        if gallery is not None:
            removed = apply_gallery(place, gallery, files, storage, written)
        elif files:
            raise HTTPException(status_code=422, detail="Missing gallery")
        if place.id is None:
            if place.venue is None:
                place.venue = Venue(**{key: fields[key] for key in IDENTITY_FIELDS})
            db.add(place)
        elif removed is not None or db.is_modified(place, include_collections=False):
            mark_updated(db, place, access)
        db.commit()
    except Exception as exc:
        for key in written:
            storage.delete(key)
        if isinstance(exc, IntegrityError):
            diagnostics = getattr(exc.orig, "diag", None)
            if getattr(diagnostics, "constraint_name", None) == "uq_places_venue_reviewer":
                raise HTTPException(status_code=409, detail="You already reviewed this venue") from exc
        raise
    for key in removed or ():
        storage.delete(key)
    if was_public or is_public_place(place):
        trigger_frontend_deploy(page_one_snapshot_fingerprint(db), "place_saved")
    return place_view(place, public=False)


def create_evaluation(
    db: Session, body: EvaluationCreate, access: AdminAreaAccess,
    files: Sequence[UploadFile] = (), *, venue: Venue | None = None,
):
    editor = access.role == "editor"
    fields = body.model_dump(exclude={"photos"})
    if editor and "status" not in body.model_fields_set:
        fields["status"] = "draft"
    place = Place(
        venue=venue, reviewer_id=access.account_id, created_by=access.account_id,
        updated_by=access.account_id, requires_review=editor,
    )
    if venue is not None:
        for key in IDENTITY_FIELDS:
            setattr(place, key, getattr(venue, key))
    return save_place(db, place, fields, body.photos, files, access=access)


def selectable_venues(access: AdminAreaAccess):
    links = select(Place.id).where(Place.venue_id == Venue.id)
    if access.role == "editor":
        links = links.where(or_(
            # A venue is selectable via a public review or the editor's own moderation queue.
            and_(*public_fields), and_(*venue_visibility(False, access)),
        ))
    return select(Venue).where(links.exists())


def normalized_identity(value: str | None) -> tuple[str, ...]:
    folded = unicodedata.normalize("NFKD", (value or "").casefold().replace("ı", "i"))
    return tuple(re.findall(r"[^\W_]+", "".join(c for c in folded if not unicodedata.combining(c))))


def venue_key(venue: Venue | VenueIdentityInput):
    address = tuple(
        "mah" if part == "mahallesi" else part for part in normalized_identity(venue.address)
    )
    return (*(normalized_identity(getattr(venue, field)) for field in ("name", "city", "district")), address)


def attach_evaluation(
    db: Session, venue_id: int, body: EvaluationCreate, access: AdminAreaAccess,
    files: Sequence[UploadFile] = (),
):
    if access.account_id is None:
        raise HTTPException(status_code=403, detail="A user account is required to review an existing venue")
    venue = db.scalar(selectable_venues(access).where(Venue.id == venue_id).with_for_update())
    if venue is None:
        raise HTTPException(status_code=404, detail="Venue not found")
    if db.scalar(select(Place.id).where(Place.venue_id == venue.id, Place.reviewer_id == access.account_id)):
        raise HTTPException(status_code=409, detail="You already reviewed this venue")
    return create_evaluation(db, body, access, files, venue=venue)


def transition_review(
    db: Session, place_id: int, access: AdminAreaAccess, version: AwareDatetime | None,
    destination: Literal["pending_review", "published", "draft"],
):
    place = lock_versioned_place(db, place_id, access, version)
    was_public = is_public_place(place)
    expected = "draft" if destination == "pending_review" else "pending_review"
    if place.status != expected:
        raise HTTPException(status_code=409, detail="Venue is not in the required review state")
    if destination == "pending_review":
        place.requires_review = True
        place.submitted_at = datetime.now(UTC)
        place.submitted_by = access.account_id
    elif destination == "published":
        validate_publication(place)
        place.approved_at = datetime.now(UTC)
        place.approved_by = access.account_id
    place.status = destination
    mark_updated(db, place, access)
    db.commit()
    if was_public or is_public_place(place):
        trigger_frontend_deploy(page_one_snapshot_fingerprint(db), f"review_{destination}")
    return place_view(place, public=False)


@public_router.get("", response_model=PlacePage[PublicPlaceListItem])
def public_list(db: Database, filters: Filters):
    return list_places(db, filters, public=True)


def public_evaluation(place: Place, display_name: str | None):
    return PublishedEvaluation.model_validate({
        **place_view(place, public=True).model_dump(),
        "detail_path": f"/mekanlar/{place.id}",
        "reviewer_label": public_reviewer_label(display_name),
    })


def attach_public_reviews(db: Session, rows, items):
    venue_ids = {place.venue_id for place, _ in rows if place.venue_id is not None}
    groups = {venue_id: [] for venue_id in venue_ids}
    if groups:
        siblings = select(Place).options(selectinload(Place.photos)).where(
            *public_fields, Place.venue_id.in_(venue_ids),
        ).order_by(Place.id)
        for place, name in db.execute(with_reviewer(siblings)):
            groups[place.venue_id].append(public_evaluation(place, name))
    for (place, _), item in zip(rows, items, strict=True):
        # Single-review cards already have all their public fields on the representative.
        reviews = groups.get(place.venue_id, [])
        item["reviews"] = reviews if len(reviews) > 1 else []


@public_router.get("/catalogue", response_model=CataloguePage)
def public_catalogue(db: Database, filters: Annotated[CatalogueFilters, Query()]):
    result = list_places(db, filters, public=True)
    ids = representatives(select(Place).where(*public_fields))
    options = select(Place.city, Place.district, Place.category).where(Place.id.in_(ids)).distinct()
    result["options"] = db.execute(options.order_by(*options.selected_columns)).mappings().all()
    return result


@public_router.get("/sitemap.xml", response_class=Response)
def public_sitemap(db: Database):
    root = ElementTree.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    origin = "https://tadimetre.com"
    ElementTree.SubElement(ElementTree.SubElement(root, "url"), "loc").text = origin + "/"
    entries = select(Place.id, Place.updated_at).where(*public_fields).order_by(Place.id)
    for place_id, updated_at in db.execute(entries):
        url = ElementTree.SubElement(root, "url")
        ElementTree.SubElement(url, "loc").text = f"{origin}/mekanlar/{place_id}"
        ElementTree.SubElement(url, "lastmod").text = updated_at.astimezone(UTC).isoformat()
    return Response(ElementTree.tostring(root, encoding="utf-8", xml_declaration=True), media_type="application/xml")


def public_review_rows(place_id: int, db: Session):
    # Scope the anchor and reviews in the same statement so an unpublished ID cannot reveal siblings.
    anchor = select(Place.venue_id).where(Place.id == place_id, *public_fields).scalar_subquery()
    reviewers = select(Place).options(selectinload(Place.photos)).where(
        *public_fields, or_(Place.id == place_id, Place.venue_id == anchor),
    ).order_by(Place.id)
    rows = db.execute(with_reviewer(reviewers)).all()
    if not rows:
        raise HTTPException(status_code=404, detail="Place not found")
    return rows


@public_router.get("/{place_id}/page", response_model=PublicVenuePage)
def public_venue_page(place_id: PlaceId, db: Database):
    rows = public_review_rows(place_id, db)
    place = next(place for place, _ in rows if place.id == place_id)
    return {
        "place": place_view(place, public=True),
        "reviews": [public_evaluation(review, name) for review, name in rows],
    }


@public_router.get("/{place_id}/reviews", response_model=PublicVenueReviews)
def public_reviews(place_id: PlaceId, db: Database):
    rows = public_review_rows(place_id, db)
    return {
        **VenueIdentityOutput.model_validate(rows[0][0]).model_dump(),
        "reviews": [public_evaluation(place, name) for place, name in rows],
    }


@public_router.get("/{place_id}", response_model=PlaceResponse)
def public_detail(place_id: PlaceId, db: Database):
    return place_view(find_place(db, place_id, public=True), public=True)


def photo_response(
    db: Session, place_id: int, photo_id: int, *, public: bool, access: AdminAreaAccess | None = None,
) -> Response:
    statement = (
        select(Photo.storage_key)
        .join(Place, Photo.place_id == Place.id)
        .where(Place.id == place_id, Photo.id == photo_id, *venue_visibility(public, access))
    )
    return get_photo_storage().response(db.scalar(statement))


@public_router.get("/{place_id}/photos/{photo_id}")
def public_photo(
    place_id: PlaceId, photo_id: PlaceId, db: Database, request: Request,
    width: int | None = None,
):
    if width is not None and width not in (320, 480, 640, 720, 800, 1200):
        raise HTTPException(status_code=422, detail="Unsupported thumbnail width")
    if width is None:
        return photo_response(db, place_id, photo_id, public=True)
    key = db.scalar(select(Photo.storage_key).join(Place, Photo.place_id == Place.id).where(
        Place.id == place_id, Photo.id == photo_id, *public_fields,
    ))
    return thumbnail_response(key, width, request.headers.get("if-none-match"))


@admin_router.get("", response_model=PlacePage[AdminPlaceResponse])
def admin_list(db: Database, filters: Filters, access: PlaceAccess):
    return list_places(db, filters, public=False, access=access)


@admin_router.get("/categories", response_model=list[str], dependencies=[Depends(require_admin)])
def admin_categories(db: Database):
    return category_options(db)


@admin_router.get("/{place_id}", response_model=AdminPlaceResponse)
def admin_detail(place_id: PlaceId, db: Database, access: PlaceAccess):
    place = find_place(db, place_id, access=access)
    return admin_place_views(db, [place], include_names=access.role == "admin")[0]


@admin_router.get("/{place_id}/photos/{photo_id}")
def admin_photo(place_id: PlaceId, photo_id: PlaceId, db: Database, access: PlaceAccess):
    return photo_response(db, place_id, photo_id, public=False, access=access)


@admin_router.post("/venue-candidates", response_model=list[VenueCandidate])
def venue_candidates(body: VenueIdentityInput, db: Database, access: PlaceAccess):
    key = venue_key(body)
    category = normalized_identity(body.category)
    matches = [venue for venue in db.scalars(selectable_venues(access)) if venue_key(venue) == key]
    matches.sort(key=lambda venue: (normalized_identity(venue.category) != category, venue.id))
    return [
        VenueCandidate(venue_id=venue.id, **VenueIdentityOutput.model_validate(venue).model_dump())
        for venue in matches
    ]


@admin_router.post("/venues/{venue_id}/reviews", status_code=201, response_model=AdminPlaceResponse)
def create_venue_review(venue_id: PlaceId, body: EvaluationCreate, db: Database, access: PlaceAccess):
    return attach_evaluation(db, venue_id, body, access)


@admin_router.post("/venues/{venue_id}/reviews/editor", status_code=201, response_model=AdminPlaceResponse)
def upload_venue_review(venue_id: PlaceId, form: EditorForm, db: Database, access: PlaceAccess):
    raw, files = form
    return attach_evaluation(db, venue_id, editor_payload(raw, EvaluationCreate.model_validate), access, files)


@admin_router.post("", status_code=201, response_model=AdminPlaceResponse)
def create_place(body: PlaceCreate, db: Database, access: PlaceAccess):
    return create_evaluation(db, body, access)


@admin_router.patch("/{place_id}", response_model=AdminPlaceResponse)
def update_place(body: PlacePatch, db: Database, access: PlaceAccess, place: Annotated[Place, Depends(editable_place)]):
    photos = body.pop("photos", None)
    return save_place(db, place, body, photos, access=access)


@admin_router.post("/editor", status_code=201, response_model=AdminPlaceResponse)
def create_place_with_uploads(form: EditorForm, db: Database, access: PlaceAccess):
    raw, files = form
    return create_evaluation(db, editor_payload(raw, PlaceCreate.model_validate), access, files)


@admin_router.patch("/{place_id}/editor", response_model=AdminPlaceResponse)
def update_place_with_uploads(
    form: EditorForm, db: Database, access: PlaceAccess, place: Annotated[Place, Depends(editable_place)],
):
    raw, files = form
    body = editor_payload(raw, patch_adapter.validate_python)
    photos = body.pop("photos", None)
    return save_place(db, place, body, photos, files, access=access)


@admin_router.post("/{place_id}/submit", response_model=AdminPlaceResponse)
def submit_place(place_id: PlaceId, db: Database, access: PlaceAccess, version: PlaceVersion = None):
    if access.role != "editor":
        raise HTTPException(status_code=403, detail="Editor access required")
    return transition_review(db, place_id, access, version, "pending_review")


@admin_router.post("/{place_id}/approve", response_model=AdminPlaceResponse, dependencies=[Depends(require_admin)])
def approve_place(place_id: PlaceId, db: Database, access: PlaceAccess, version: PlaceVersion = None):
    return transition_review(db, place_id, access, version, "published")


@admin_router.post("/{place_id}/reject", response_model=AdminPlaceResponse, dependencies=[Depends(require_admin)])
def reject_place(place_id: PlaceId, db: Database, access: PlaceAccess, version: PlaceVersion = None):
    return transition_review(db, place_id, access, version, "draft")


@admin_router.delete("/{place_id}", status_code=204, dependencies=[Depends(require_admin)])
def delete_place(place_id: PlaceId, db: Database) -> Response:
    place = find_place(db, place_id, lock=True)
    was_public = is_public_place(place)
    keys = [photo.storage_key for photo in place.photos]
    storage = get_photo_storage()
    db.delete(place)
    db.commit()
    for key in keys:
        storage.delete(key)
    if was_public:
        trigger_frontend_deploy(page_one_snapshot_fingerprint(db), "place_deleted")
    return Response(status_code=204)
