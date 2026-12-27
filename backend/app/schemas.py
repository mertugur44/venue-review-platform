import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar, TypedDict

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    WithJsonSchema,
    field_validator,
    model_serializer,
    with_config,
)

from app.venue_scores import SCORE_DIMENSIONS, VALID_SCORES


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]*$")]
LocationName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00]*$")]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]*$")]
Category = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00]*$")]
ReviewText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]*$")]


def validate_score(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError("Rating must be a number")
    score = Decimal(value)
    if not score.is_finite():
        raise ValueError("Rating must be finite")
    # Decimal equality compares all digits regardless of the arithmetic context's precision.
    for valid_score in VALID_SCORES:
        if score == valid_score:
            return valid_score
    raise ValueError("Rating must be between 1 and 5 in steps of 0.5")


Score = Annotated[
    Decimal,
    BeforeValidator(validate_score),
    WithJsonSchema({"type": "number", "minimum": 1, "maximum": 5, "multipleOf": 0.5}),
]


def validate_visit_date(value: object) -> str:
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?", value)
        or value.startswith("0000")
    ):
        raise ValueError("Use YYYY, YYYY-MM or YYYY-MM-DD")
    if len(value) >= 7 and not 1 <= int(value[5:7]) <= 12:
        raise ValueError("Invalid month")
    if len(value) == 10:
        date.fromisoformat(value)
    return value


def photo_url_without_credentials(url: HttpUrl) -> HttpUrl:
    if url.username is not None or url.password is not None:
        raise ValueError("Photo URLs cannot contain credentials")
    return url


VisitDate = Annotated[str, BeforeValidator(validate_visit_date)]
PhotoUrl = Annotated[HttpUrl, AfterValidator(photo_url_without_credentials)]


class FocalPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    x: Annotated[int, Field(strict=True, ge=0, le=100)]
    y: Annotated[int, Field(strict=True, ge=0, le=100)]
    zoom: Annotated[int, Field(strict=True, ge=100, le=200)] | None = None

    @model_serializer(mode="wrap")
    def omit_default_zoom(self, serialize):
        data = serialize(self)
        if self.zoom is None:
            data.pop("zoom", None)
        return data


class GalleryPhotoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    focal_point: FocalPoint | None = None
    caption: ReviewText | None = None


class PhotoInput(GalleryPhotoInput):
    url: PhotoUrl


class ExistingPhotoInput(GalleryPhotoInput):
    photo_id: Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]


class UploadedPhotoInput(GalleryPhotoInput):
    upload_index: Annotated[int, Field(strict=True, ge=0, lt=30)]


GalleryItem = PhotoInput | ExistingPhotoInput | UploadedPhotoInput
GalleryInput = Annotated[list[GalleryItem], Field(max_length=30)]
PlaceWriteStatus = Literal["draft", "published"]
PlaceStatus = Literal["draft", "pending_review", "published"]


class VenueIdentityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    city: LocationName
    district: LocationName
    address: Address
    category: Category


class EvaluationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_rating: Score | None = None
    taste_score: Score | None = None
    price_score: Score | None = None
    atmosphere_score: Score | None = None
    location_score: Score | None = None
    short_review: ReviewText | None = None
    pros: ReviewText | None = None
    cons: ReviewText | None = None
    last_visit_date: VisitDate
    status: PlaceWriteStatus = "published"
    photos: GalleryInput = Field(default_factory=list)

    @field_validator("overall_rating", *SCORE_DIMENSIONS, mode="before")
    @classmethod
    def reject_explicit_null_scores(cls, value: object) -> object:
        if value is None:
            raise ValueError("Rating must be a number")
        return value


class PlaceCreate(VenueIdentityInput, EvaluationCreate):
    pass


@with_config(ConfigDict(extra="forbid"))
class PlacePatch(TypedDict, total=False):
    name: Name
    city: LocationName
    district: LocationName
    address: Address
    category: Category
    overall_rating: Score
    taste_score: Score
    price_score: Score
    atmosphere_score: Score
    location_score: Score
    short_review: ReviewText | None
    pros: ReviewText | None
    cons: ReviewText | None
    last_visit_date: VisitDate
    status: PlaceWriteStatus
    photos: GalleryInput


class PlaceFilters(BaseModel):
    q: Name | None = None
    district: LocationName | None = None
    category: Category | None = None
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=2_147_483_647)


class CatalogueFilters(PlaceFilters):
    city: LocationName | None = None
    min_taste_score: float | None = Field(None, ge=1, le=5)
    min_price_score: float | None = Field(None, ge=1, le=5)
    min_atmosphere_score: float | None = Field(None, ge=1, le=5)
    min_location_score: float | None = Field(None, ge=1, le=5)


class PhotoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str | None
    caption: str | None
    focal_point: FocalPoint | None


class VenueIdentityOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    city: str | None
    district: str
    address: str | None
    category: str


class VenueCandidate(VenueIdentityOutput):
    venue_id: int


class PlaceData(VenueIdentityOutput):
    model_config = ConfigDict(from_attributes=True)

    id: int
    overall_rating: float | None
    rating: float | None
    taste_score: float | None
    price_score: float | None
    atmosphere_score: float | None
    location_score: float | None
    short_review: str | None
    pros: str | None
    cons: str | None
    last_visit_date: str | None
    created_at: datetime
    updated_at: datetime
    photos: list[PhotoResponse]


class AdminPlaceResponse(PlaceData):
    status: PlaceStatus
    created_by: int | None
    updated_by: int | None
    created_by_display_name: str | None = None
    updated_by_display_name: str | None = None
    submitted_by: int | None
    submitted_at: datetime | None
    approved_by: int | None
    approved_at: datetime | None


class PlaceResponse(PlaceData):
    city: str
    address: str
    overall_rating: float
    rating: float
    last_visit_date: str


class PublicPlaceListItem(PlaceResponse):
    creator_label: str | None = None


class PublishedEvaluationPhoto(BaseModel):
    url: str | None
    caption: str | None
    focal_point: FocalPoint | None


class PublishedEvaluation(BaseModel):
    detail_path: str
    reviewer_label: str | None
    overall_rating: float
    taste_score: float | None
    price_score: float | None
    atmosphere_score: float | None
    location_score: float | None
    short_review: str | None
    pros: str | None
    cons: str | None
    last_visit_date: str
    photos: list[PublishedEvaluationPhoto]


class PublicVenuePage(BaseModel):
    place: PlaceResponse
    reviews: list[PublishedEvaluation]


class CatalogueItem(PublicPlaceListItem):
    reviews: list[PublishedEvaluation]


class CatalogueOption(BaseModel):
    city: str
    district: str
    category: str


class PublicVenueReviews(VenueIdentityOutput):
    reviews: list[PublishedEvaluation]


PlaceView = TypeVar("PlaceView", bound=PlaceData)


class PlacePage(BaseModel, Generic[PlaceView]):
    items: list[PlaceView]
    limit: int
    offset: int


class CataloguePage(PlacePage[CatalogueItem]):
    options: list[CatalogueOption]
