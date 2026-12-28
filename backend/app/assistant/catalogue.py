"""The published catalogue as the assistant sees it: scores, addresses and numbered review sentences."""
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.schemas import Filters, ScoreField
from app.categories import CATEGORY_ALIASES, category_key
from app.models import Place, Review, Visit
from app.place_queries import physical_venue_key, public_fields
from app.rag.embeddings import EmbeddingLoader
from app.rag.repository import MAX_SNIPPET_LENGTH
from app.rag.service import semantic_search
from app.venue_scores import SCORE_DIMENSIONS


logger = logging.getLogger(__name__)
# Review text beyond this budget is limited to the passages closest to the question.
MAX_REVIEW_CHARACTERS = 60_000
SENTENCE = re.compile(r"\S.*?(?:[.!?…]+(?=\s|$)|$)", re.MULTILINE)
ASCII = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def fold(text: str) -> str:
    return " ".join(re.findall(r"\w+", category_key(text).translate(ASCII)))


@dataclass(frozen=True, slots=True)
class Sentence:
    source: tuple[str, int]
    text: str


@dataclass(frozen=True, slots=True)
class Entry:
    """One published evaluation. Evaluations of the same physical venue share a venue_key."""

    id: int
    venue_key: int
    name: str
    city: str
    district: str
    category: str
    address: str
    visited: str
    scores: dict[ScoreField, Decimal]
    sentences: tuple[Sentence, ...]

    @property
    def rating(self) -> Decimal:
        return self.scores["rating"]


def split_sentences(text: str) -> list[str]:
    result = []
    for match in SENTENCE.finditer(text):
        sentence = match[0].strip()
        while len(sentence) > MAX_SNIPPET_LENGTH:
            cut = sentence.rfind(" ", 1, MAX_SNIPPET_LENGTH)
            cut = cut if cut > 0 else MAX_SNIPPET_LENGTH
            result.append(sentence[:cut].rstrip())
            sentence = sentence[cut:].lstrip()
        if sentence:
            result.append(sentence)
    return result


def load_catalogue(db: Session) -> list[Entry]:
    places = db.execute(select(Place, physical_venue_key).where(*public_fields).order_by(Place.id)).all()
    history: dict[int, list[tuple[int, str]]] = {}
    for place_id, review_id, body in db.execute(
        select(Visit.place_id, Review.id, Review.body).join(Review).join(Place, Place.id == Visit.place_id)
        .where(*public_fields).order_by(Review.id.desc())
    ):
        history.setdefault(place_id, []).append((review_id, body))
    entries = []
    for place, venue_key in places:
        reviews = [(("short_review", place.id), place.short_review or "")]
        reviews += [(("historical_review", review_id), body) for review_id, body in history.get(place.id, ())]
        scores: dict[ScoreField, Decimal] = {"rating": place.overall_rating}
        scores |= {key: value for key in SCORE_DIMENSIONS if (value := getattr(place, key)) is not None}
        entries.append(Entry(
            place.id, venue_key, place.name, place.city, place.district, place.category, place.address,
            place.last_visit_date, scores,
            tuple(Sentence(source, text) for source, body in reviews for text in split_sentences(body)),
        ))
    return entries


def reviews_in_scope(
    db: Session, catalogue: Sequence[Entry], question: str, keep: set[int], loader: EmbeddingLoader,
) -> set[int]:
    """Choose whose review text to send. Scores and metadata are always sent in full."""
    if sum(len(s.text) for entry in catalogue for s in entry.sentences) <= MAX_REVIEW_CHARACTERS:
        return {entry.id for entry in catalogue}
    words = f" {fold(question)}"
    wanted = [e.id for e in catalogue if e.id in keep or f" {fold(e.name)}" in words]
    try:
        wanted += [hit.place_id for hit in semantic_search(db, loader(), question, limit=100)]
    except Exception as exc:
        logger.warning("Assistant review shortlist unavailable kind=%s", type(exc).__name__)
    wanted += [e.id for e in sorted(catalogue, key=lambda e: -e.rating)]
    sizes = {entry.id: sum(len(s.text) for s in entry.sentences) for entry in catalogue}
    selected: set[int] = set()
    remaining = MAX_REVIEW_CHARACTERS
    for identifier in dict.fromkeys(wanted):
        if sizes[identifier] <= remaining:
            selected.add(identifier)
            remaining -= sizes[identifier]
    return selected


def _compare(actual: Decimal | None, op: str, value: float) -> bool:
    if actual is None:
        return False
    expected = Decimal(str(value))
    return {
        ">=": actual >= expected, ">": actual > expected, "=": actual == expected,
        "<=": actual <= expected, "<": actual < expected,
    }[op]


def _category(value: str) -> str:
    key = category_key(value)
    return category_key(CATEGORY_ALIASES.get(key, key))


def matches(entry: Entry, filters: Filters) -> bool:
    places = {category_key(entry.district), category_key(entry.city)}
    category = _category(entry.category)
    return (
        (not filters.districts or any(category_key(value) in places for value in filters.districts))
        and not any(category_key(value) in places for value in filters.exclude_districts)
        and (not filters.categories or category in map(_category, filters.categories))
        and category not in map(_category, filters.exclude_categories)
        and (not filters.address or f" {fold(filters.address)} " in f" {fold(entry.address)} ")
        and all(_compare(entry.scores.get(item.field), item.op, item.value) for item in filters.scores)
    )
