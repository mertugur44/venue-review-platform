import json
from decimal import Decimal, InvalidOperation, localcontext
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth import require_admin
from app.db import get_db
from app.models import Photo, Place
from app.schemas import (
    AdminPlaceResponse,
    PhotoInput,
    PlaceCreate,
    PlaceFilters,
    PlacePage,
    PlacePatch,
    PlaceResponse,
)


class DecimalJSONRequest(Request):
    async def json(self):
        body = await self.body()
        with localcontext() as context:
            # Exponents outside Decimal's limits become non-finite and fail validation.
            context.traps[InvalidOperation] = False
            return json.loads(body, parse_float=Decimal, parse_constant=Decimal)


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

public_fields = (
    Place.city.is_not(None),
    Place.address.is_not(None),
    Place.overall_rating.is_not(None),
    Place.last_visit_date.is_not(None),
)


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
    if filters.district is not None:
        statement = statement.where(func.lower(Place.district) == func.lower(filters.district))
    if filters.category is not None:
        statement = statement.where(func.lower(Place.category) == func.lower(filters.category))
    statement = statement.order_by(Place.id).limit(filters.limit).offset(filters.offset)
    return {
        "items": list(db.scalars(statement)),
        "limit": filters.limit,
        "offset": filters.offset,
    }


def make_gallery(photos: list[PhotoInput]) -> list[Photo]:
    return [Photo(url=str(photo.url), caption=photo.caption) for photo in photos]


@public_router.get("", response_model=PlacePage[PlaceResponse])
def public_list(db: Database, filters: Filters):
    return list_places(db, filters, public=True)


@public_router.get("/{place_id}", response_model=PlaceResponse)
def public_detail(place_id: PlaceId, db: Database):
    return find_place(db, place_id, public=True)


@admin_router.get("", response_model=PlacePage[AdminPlaceResponse])
def admin_list(db: Database, filters: Filters):
    return list_places(db, filters, public=False)


@admin_router.get("/{place_id}", response_model=AdminPlaceResponse)
def admin_detail(place_id: PlaceId, db: Database):
    return find_place(db, place_id)


@admin_router.post("", status_code=201, response_model=PlaceResponse)
def create_place(body: PlaceCreate, db: Database):
    place = Place(**body.model_dump(exclude={"photos"}), photos=make_gallery(body.photos))
    db.add(place)
    db.commit()
    return place


@admin_router.patch("/{place_id}", response_model=AdminPlaceResponse)
def update_place(place_id: PlaceId, body: PlacePatch, db: Database):
    place = find_place(db, place_id, lock=True)
    if body:
        if "photos" in body:
            place.photos = make_gallery(body["photos"])
        for field, value in body.items():
            if field != "photos":
                setattr(place, field, value)
        place.updated_at = func.clock_timestamp()
        db.flush()
        db.refresh(place, attribute_names=["updated_at"])
    db.commit()
    return place


@admin_router.delete("/{place_id}", status_code=204)
def delete_place(place_id: PlaceId, db: Database) -> Response:
    db.delete(find_place(db, place_id, lock=True))
    db.commit()
    return Response(status_code=204)
