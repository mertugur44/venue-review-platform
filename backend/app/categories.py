from unicodedata import normalize

from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Place
from app.schemas import Category


STANDARD_CATEGORIES = (
    "Cafe", "Fırın", "Hamburger", "Pizza", "Pide", "Tatlı", "Tavuk",
    "Kebap", "Döner", "Esnaf Lokantası", "Restoran",
)


def category_key(value: str) -> str:
    cleaned = " ".join(normalize("NFKC", value).split())
    return cleaned.casefold().replace("ı", "i").replace("\u0307", "")


STANDARD_BY_KEY = {category_key(name): name for name in STANDARD_CATEGORIES}
CATEGORY_ALIASES = {"hamburgerci": "Hamburger", "pideci": "Pide", "kafe": "Cafe", "café": "Cafe"}
CATEGORY_ADAPTER = TypeAdapter(Category)
CATEGORY_WRITE_LOCK = 0x43415445474F5259
TURKISH_LOWER = str.maketrans({"I": "ı", "İ": "i"})
TURKISH_UPPER = str.maketrans({"i": "İ", "ı": "I"})


def existing_categories(db: Session) -> dict[str, str]:
    statement = select(Place.category).group_by(Place.category).order_by(func.min(Place.id))
    categories = {}
    for name in db.scalars(statement):
        key = category_key(name)
        if key and key not in STANDARD_BY_KEY and key not in CATEGORY_ALIASES:
            categories.setdefault(key, name)
    return categories


def category_options(db: Session) -> list[str]:
    return [*STANDARD_CATEGORIES, *sorted(existing_categories(db).values(), key=category_key)]


def canonical_category(db: Session, value: str) -> str:
    key = category_key(value)
    standard = STANDARD_BY_KEY.get(key) or CATEGORY_ALIASES.get(key)
    if standard is not None:
        return standard

    # Serialize competing custom labels without adding a new table or rewriting legacy rows.
    db.execute(select(func.pg_advisory_xact_lock(CATEGORY_WRITE_LOCK)))
    existing = existing_categories(db).get(key)
    if existing is not None:
        return existing

    cleaned = " ".join(normalize("NFKC", value).split()).translate(TURKISH_LOWER).lower()
    label = " ".join(word[:1].translate(TURKISH_UPPER).upper() + word[1:] for word in cleaned.split())
    return CATEGORY_ADAPTER.validate_python(label)
