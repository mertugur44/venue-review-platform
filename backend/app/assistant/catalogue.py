import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.preferences import TURKISH_SPELLING
from app.categories import category_key
from app.models import Place
from app.place_queries import physical_venue_key, public_fields
from app.venue_scores import ScoreDimension


def name_key(text: str) -> str:
    return " ".join(re.findall(r"\w+", category_key(text).translate(TURKISH_SPELLING)))


ATTRIBUTE_WORDS: dict[str, ScoreDimension | str] = {
    "fiyat": "price_score", "fiyati": "price_score", "butce": "price_score",
    "lezzet": "taste_score", "lezzeti": "taste_score", "tadi": "taste_score",
    "konum": "location_score", "konumu": "location_score", "nerede": "district",
    "ortam": "atmosphere_score", "ortami": "atmosphere_score", "ambiyans": "atmosphere_score",
    "temizlik": "cleanliness", "temiz mi": "cleanliness",
}
ATTRIBUTE_SUFFIX = re.compile(
    r"(?:(.+?) )?(" + "|".join(sorted(ATTRIBUTE_WORDS, key=len, reverse=True)) + r")(?: nasil| ne durumda)?"
)
LOOKUP_PREFIX = re.compile(r"^(?:mekan|yer) +")
LOOKUP_SUFFIX = re.compile(r" (?:hakkinda bilgi(?: ver)?|neresi|goster)$")
ALTERNATIVE_PREFIX = re.compile(r"^(?:başka|baska|farklı|farkli|alternatif)(?:\s+bir\b)?(?:[\s,]+|$)", re.IGNORECASE)


def catalogue_question(message: str) -> tuple[str, str | None]:
    key = name_key(re.sub(r"['’](?:n?[ıiuü]n|[ıiuü])\b", "", message, flags=re.IGNORECASE))
    if match := ATTRIBUTE_SUFFIX.fullmatch(key):
        return match[1] or "", ATTRIBUTE_WORDS[match[2]]
    return LOOKUP_SUFFIX.sub("", LOOKUP_PREFIX.sub("", key)), None


def _one_typo(left: str, right: str) -> bool:
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) != len(right):
        short, long = sorted((left, right), key=len)
        index = next((i for i, pair in enumerate(zip(short, long)) if pair[0] != pair[1]), len(short))
        return short == long[:index] + long[index + 1:]
    differences = [i for i, (a, b) in enumerate(zip(left, right, strict=True)) if a != b]
    if len(differences) == 1:
        return True
    if len(differences) != 2:
        return False
    first, second = differences
    return second == first + 1 and left[first:second + 1] == right[first:second + 1][::-1]


def find_public_venue(db: Session, name: str) -> list[int] | None:
    """Use a public physical identity only when the best matching tier is unambiguous."""
    terms = name.split()
    if not terms or len(terms) > 7 or len(name) < 3:
        return None
    matches: dict[int, dict[int, list[int]]] = {}
    for evaluation_id, title, venue_key in db.execute(
        select(Place.id, Place.name, physical_venue_key).where(*public_fields),
    ):
        key = name_key(title)
        words = key.split()
        if key == name:
            rank = 0
        elif len(name) >= 4 and (name in words or key.startswith(name + " ")):
            rank = 1
        elif len(terms) >= 2 and len(name) >= 8 and _one_typo(name, " ".join(words[:len(terms)])):
            rank = 2
        else:
            continue
        matches.setdefault(rank, {}).setdefault(venue_key, []).append(evaluation_id)
    if not matches:
        return None
    best = matches[min(matches)]
    return next(iter(best.values())) if len(best) == 1 else []


def excluding_shown_venue_ids(db: Session, shown_ids: set[int], scoped_ids: list[int] | None) -> list[int]:
    shown = select(physical_venue_key).where(*public_fields, Place.id.in_(shown_ids))
    candidates = select(Place.id).where(*public_fields, physical_venue_key.not_in(shown))
    if scoped_ids is not None:
        candidates = candidates.where(Place.id.in_(scoped_ids))
    return list(db.scalars(candidates))
