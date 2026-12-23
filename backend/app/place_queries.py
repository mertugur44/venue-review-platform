from collections.abc import Mapping, Sequence
from decimal import Decimal

from sqlalchemy import func

from app.models import Place
from app.venue_scores import ScoreDimension


# Ungrouped legacy evaluations have their own identity, separate from Venue IDs.
physical_venue_key = func.coalesce(Place.venue_id, -Place.id)


publication_fields = ("city", "address", "overall_rating", "last_visit_date")
public_fields = (
    Place.status == "published",
    *(getattr(Place, field).is_not(None) for field in publication_fields),
)


def place_filter_conditions(
    *, district: str | None, category: str | None, place_ids: Sequence[int] | None = None,
    min_rating: Decimal | None = None, score_filters: Mapping[ScoreDimension, float] | None = None,
    exact_scores: frozenset[ScoreDimension] = frozenset(),
    excluded_categories: Sequence[str] = (),
    excluded_districts: Sequence[str] = (),
    excluded_venue_keys: Sequence[int] = (),
):
    if district is not None:
        yield func.lower(Place.district) == func.lower(district)
    if category is not None:
        yield func.lower(Place.category) == func.lower(category)
    if place_ids is not None:
        yield Place.id.in_(place_ids)
    if excluded_districts:
        yield func.lower(Place.district).not_in(func.lower(label) for label in excluded_districts)
    if excluded_categories:
        yield func.lower(Place.category).not_in(func.lower(label) for label in excluded_categories)
    if excluded_venue_keys:
        yield physical_venue_key.not_in(excluded_venue_keys)
    if min_rating is not None:
        yield Place.overall_rating >= min_rating
    for dimension, score in (score_filters or {}).items():
        column = getattr(Place, dimension)
        value = Decimal(str(score))
        yield column == value if dimension in exact_scores else column >= value
