from sqlalchemy import func

from app.models import Place


publication_fields = ("city", "address", "overall_rating", "last_visit_date")
public_fields = (
    Place.status == "published",
    *(getattr(Place, field).is_not(None) for field in publication_fields),
)


def place_filter_conditions(*, district: str | None, category: str | None):
    if district is not None:
        yield func.lower(Place.district) == func.lower(district)
    if category is not None:
        yield func.lower(Place.category) == func.lower(category)
