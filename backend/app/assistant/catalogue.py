"""The published catalogue as the assistant sees it: scores, addresses and numbered review sentences."""
import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from threading import Event
from time import perf_counter

from sqlalchemy import select, text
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
# Assistant-only aliases avoid mutating admin/editor custom category management in app.categories.
ASSISTANT_CATEGORY_ALIASES = {**CATEGORY_ALIASES, "burger": "Hamburger", "burgerci": "Hamburger"}
# Official Istanbul districts by side (folded ASCII keys) for deterministic assistant geography matching.
ISTANBUL_ASIAN_DISTRICTS = frozenset({
    "adalar", "atasehir", "beykoz", "cekmekoy", "kadikoy", "kartal", "maltepe",
    "pendik", "sancaktepe", "sultanbeyli", "sile", "tuzla", "umraniye", "uskudar",
})
ISTANBUL_EUROPEAN_DISTRICTS = frozenset({
    "arnavutkoy", "avcilar", "bagcilar", "bahcelievler", "bakirkoy", "basaksehir", "bayrampasa",
    "besiktas", "beylikduzu", "beyoglu", "buyukcekmece", "catalca", "esenler", "esenyurt",
    "eyup", "eyupsultan", "fatih", "gaziosmanpasa", "gungoren", "kagithane", "kucukcekmece",
    "sariyer", "silivri", "sultangazi", "sisli", "zeytinburnu",
})
ISTANBUL_SIDE_ALIASES: dict[str, tuple[str, frozenset[str]]] = {
    "anadolu yakasi": ("Anadolu Yakası", ISTANBUL_ASIAN_DISTRICTS),
    "asya yakasi": ("Anadolu Yakası", ISTANBUL_ASIAN_DISTRICTS),
    "istanbul anadolu yakasi": ("Anadolu Yakası", ISTANBUL_ASIAN_DISTRICTS),
    "istanbul asya yakasi": ("Anadolu Yakası", ISTANBUL_ASIAN_DISTRICTS),
    "avrupa yakasi": ("Avrupa Yakası", ISTANBUL_EUROPEAN_DISTRICTS),
    "istanbul avrupa yakasi": ("Avrupa Yakası", ISTANBUL_EUROPEAN_DISTRICTS),
}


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


def _apply_statement_timeout(db: Session, deadline: float | None, clock: Callable[[], float]) -> float | None:
    if deadline is None:
        return None
    remaining = deadline - clock()
    if remaining <= 0:
        raise TimeoutError("Assistant deadline exhausted before database query")
    bind = getattr(db, "bind", None)
    if bind is not None and getattr(getattr(bind, "dialect", None), "name", None) == "postgresql":
        db.execute(
            text("SELECT set_config('statement_timeout', :timeout, true)"),
            {"timeout": f"{max(1, int(remaining * 1000))}ms"},
        )
    return remaining


def load_catalogue(
    db: Session,
    *,
    deadline: float | None = None,
    clock: Callable[[], float] = perf_counter,
) -> list[Entry]:
    _apply_statement_timeout(db, deadline, clock)
    places = db.execute(select(Place, physical_venue_key).where(*public_fields).order_by(Place.id)).all()
    if deadline is not None and deadline - clock() <= 0:
        raise TimeoutError("Assistant deadline exhausted during catalogue query")
    history: dict[int, list[tuple[int, str]]] = {}
    for place_id, review_id, body in db.execute(
        select(Visit.place_id, Review.id, Review.body).join(Review).join(Place, Place.id == Visit.place_id)
        .where(*public_fields).order_by(Review.id.desc())
    ):
        history.setdefault(place_id, []).append((review_id, body))
    if deadline is not None and deadline - clock() <= 0:
        raise TimeoutError("Assistant deadline exhausted after catalogue query")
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
    db: Session,
    catalogue: Sequence[Entry],
    question: str,
    keep: set[int],
    loader: EmbeddingLoader,
    *,
    deadline: float | None = None,
    clock: Callable[[], float] = perf_counter,
    disconnected: Event | None = None,
    check_cancelled: Callable[[str], None] | None = None,
) -> set[int]:
    """Choose whose review text to send. Scores and metadata are always sent in full."""
    if sum(len(s.text) for entry in catalogue for s in entry.sentences) <= MAX_REVIEW_CHARACTERS:
        return {entry.id for entry in catalogue}
    words = f" {fold(question)}"
    wanted = [e.id for e in catalogue if e.id in keep or f" {fold(e.name)}" in words]

    def _guard(stage: str) -> float | None:
        if check_cancelled is not None:
            check_cancelled(stage)
        remaining = (deadline - clock()) if deadline is not None else None
        if remaining is not None and remaining <= 0:
            raise TimeoutError(f"Assistant deadline exhausted at {stage}")
        return remaining

    _guard("before_embedding_loader")
    if disconnected is None or not disconnected.is_set():
        try:
            provider = loader()
            remaining = _guard("after_embedding_loader")
            if remaining is not None:
                kwargs = {"limit": 100, "timeout": remaining}
                # Forward deadline and cancel checks only when semantic_search accepts them (supports test stubs).
                if semantic_search.__module__ == "app.rag.service":
                    kwargs.update(deadline=deadline, clock=clock, check_cancelled=check_cancelled)
                hits = semantic_search(db, provider, question, **kwargs)
            else:
                hits = semantic_search(db, provider, question, limit=100)
            wanted += [hit.place_id for hit in hits]
        except Exception as exc:
            if type(exc).__name__ == "ClientDisconnected":
                raise
            if deadline is not None and deadline - clock() <= 0:
                raise TimeoutError("Assistant deadline exhausted during review shortlist") from exc
            logger.warning("Assistant review shortlist unavailable kind=%s", type(exc).__name__)
    _guard("after_review_shortlist")
    wanted += [e.id for e in sorted(catalogue, key=lambda e: -e.rating)]
    sizes = {entry.id: sum(len(s.text) for s in entry.sentences) for entry in catalogue}
    selected: set[int] = set()
    remaining_chars = MAX_REVIEW_CHARACTERS
    for identifier in dict.fromkeys(wanted):
        if sizes[identifier] <= remaining_chars:
            selected.add(identifier)
            remaining_chars -= sizes[identifier]
    return selected


def _compare(actual: Decimal | None, op: str, value: float) -> bool:
    if actual is None:
        return False
    expected = Decimal(str(value))
    return {
        ">=": actual >= expected, ">": actual > expected, "=": actual == expected,
        "<=": actual <= expected, "<": actual < expected,
    }[op]


def normalize_category(value: str) -> str:
    key = category_key(value)
    return category_key(ASSISTANT_CATEGORY_ALIASES.get(key, key))


def istanbul_side_label(value: str) -> str | None:
    side = ISTANBUL_SIDE_ALIASES.get(fold(value))
    return side[0] if side is not None else None


def _matches_location(entry: Entry, value: str) -> bool:
    places = {category_key(entry.district), category_key(entry.city)}
    if category_key(value) in places:
        return True
    side = ISTANBUL_SIDE_ALIASES.get(fold(value))
    return side is not None and fold(entry.city) == "istanbul" and fold(entry.district) in side[1]


def matches(entry: Entry, filters: Filters) -> bool:
    category = normalize_category(entry.category)
    return (
        (not filters.districts or any(_matches_location(entry, value) for value in filters.districts))
        and not any(_matches_location(entry, value) for value in filters.exclude_districts)
        and (not filters.categories or category in map(normalize_category, filters.categories))
        and category not in map(normalize_category, filters.exclude_categories)
        and (not filters.address or f" {fold(filters.address)} " in f" {fold(entry.address)} ")
        and all(_compare(entry.scores.get(item.field), item.op, item.value) for item in filters.scores)
    )
