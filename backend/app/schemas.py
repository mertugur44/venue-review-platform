import re
from datetime import date, datetime
from typing import Annotated, Generic, TypeVar, TypedDict

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    with_config,
)


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]*$")]
LocationName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00]*$")]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]*$")]
Category = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00]*$")]
ReviewText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]*$")]


def validate_score_step(value: float) -> float:
    # Pydantic's float multiple_of check allows a tolerance.
    if value % 0.5 != 0:
        raise ValueError("Rating must be a multiple of 0.5")
    return value


Score = Annotated[
    float,
    Field(strict=True, ge=1, le=5, multiple_of=0.5, allow_inf_nan=False),
    AfterValidator(validate_score_step),
]


def iso_date(value: object) -> object:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Use YYYY-MM-DD")
    return value


def photo_url_without_credentials(url: HttpUrl) -> HttpUrl:
    if url.username is not None or url.password is not None:
        raise ValueError("Photo URLs cannot contain credentials")
    return url


VisitDate = Annotated[date, BeforeValidator(iso_date)]
PhotoUrl = Annotated[HttpUrl, AfterValidator(photo_url_without_credentials)]


class PhotoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: PhotoUrl
    caption: ReviewText | None = None


GalleryInput = Annotated[list[PhotoInput], Field(max_length=30)]


class PlaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    city: LocationName
    district: LocationName
    address: Address
    category: Category
    overall_rating: Score
    short_review: ReviewText | None = None
    pros: ReviewText | None = None
    cons: ReviewText | None = None
    last_visit_date: VisitDate
    photos: GalleryInput = Field(default_factory=list)


@with_config(ConfigDict(extra="forbid"))
class PlacePatch(TypedDict, total=False):
    name: Name
    city: LocationName
    district: LocationName
    address: Address
    category: Category
    overall_rating: Score
    short_review: ReviewText | None
    pros: ReviewText | None
    cons: ReviewText | None
    last_visit_date: VisitDate
    photos: GalleryInput


class PlaceFilters(BaseModel):
    q: Name | None = None
    district: LocationName | None = None
    category: Category | None = None
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=2_147_483_647)


class PhotoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str | None
    caption: str | None


class AdminPlaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    city: str | None
    district: str
    address: str | None
    category: str
    overall_rating: float | None
    short_review: str | None
    pros: str | None
    cons: str | None
    last_visit_date: date | None
    created_at: datetime
    updated_at: datetime
    photos: list[PhotoResponse]


class PlaceResponse(AdminPlaceResponse):
    city: str
    address: str
    overall_rating: float
    last_visit_date: date


PlaceView = TypeVar("PlaceView", bound=AdminPlaceResponse)


class PlacePage(BaseModel, Generic[PlaceView]):
    items: list[PlaceView]
    limit: int
    offset: int
