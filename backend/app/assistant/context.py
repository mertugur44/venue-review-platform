import re
from dataclasses import dataclass, field, replace
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.preferences import TURKISH_SPELLING, score_intent, short_preference, standalone_minimum
from app.assistant.schemas import MAX_SOURCES, AppliedFilter, ChatRequest, FilterType, HistoryTurn
from app.categories import CATEGORY_ALIASES, category_key
from app.models import Place
from app.place_queries import physical_venue_key, place_filter_conditions, public_fields
from app.venue_scores import ScoreDimension


FILTERS: tuple[tuple[FilterType, str], ...] = (("district", "İlçe"), ("category", "Kategori"))
REFERENCE = re.compile(
    r"\b(?:bunlar(?:dan|ın|ı|a)?|onlar(?:dan|ın)?|bu (?:iki |üç )?(?:mekan|yer)(?:lar|ler)?(?:dan|den|ın|in)?"
    r"|(?:ilk|önceki|ikinci|üçüncü|son) (?:mekan|yer))\b"
)
CONTINUATION = re.compile(r"^(?:peki\b|ya (?:daha|bir de)\b)")
RECOMMENDATION_REASON = re.compile(
    r"(?:(?:burayı|orayı|bunu|bu (?:mekanı|yeri))\s+)?(?:neden|niye)\s+(?:önerdin|seçtin)"
)
NAMED_COMPARISON = re.compile(
    r"(?:peki\s+)?(.+?)\s+karşılaştır(?:ır mısın|abilir misin)?"
)
FIND_AND_COMPARE = re.compile(
    r"(.*?)\b(iki|üç|2|3)\s+(.+?)\s+bul(?:up| ve)\s+"
    r"(?:(?:onları|bunları|ikisini|üçünü)\s+)?karşılaştır(?:ır mısın|abilir misin)?"
)
FIND_MULTIPLE = re.compile(r"(iki|üç|2|3)\s+(.+?)\s+bul(?:abilir misin)?")
FOLLOW_UP_COMPARISON = re.compile(
    r"(?:peki[, ]*\s+)?(?:bunları|onları|(?:her )?ikisini|üçünü|bu (?:iki |üç )?(?:mekanı|yeri|mekanları|yerleri))"
    r"[\s,;:]+(?:(?P<before>.+?)\s+)?(?:de\s+)?karşılaştır(?:ır mısın|abilir misin)?"
    r"(?:[\s,;:]+(?P<after>.+))?"
)
FILTER_REMOVAL = r"(?:fark etmez|önemli değil|filtresini kaldır)"
CATEGORY_LIST_JOIN = re.compile(r"\s*(?:[,/]\s*|(?:ve|veya|ya da)\s+)+")
CATEGORY_EXCLUSION = re.compile(
    r"[\s,]+(?:(?:yemek|icmek)\s+)?"
    r"(?:istemiyorum|istemem|istemiyoruz|olmasin|olmasini istemiyorum|yemeyelim|icmeyelim|degil|haric|disinda|yerine)\b"
)
ACCUSATIVE_SUFFIX = re.compile(r"'[ıiuü]$")

MIN_RATING = re.compile(r"\ben az\s+([1-5](?:[.,]\d)?)\s+puan\b")
HIGH_RATING = re.compile(r"\b(?:puanı|derecelendirmesi)\s+(?:çok\s+)?yüksek\b(?!\s+değil\w*)")
EXPLICIT = re.compile(r"\b(ilçe|kategori)\s*[:=]\s*([^,;?!\n]*)")
FILLER = re.compile(
    r"\b(?:mekan(?:ları?|ı)?|yer(?:leri?|i)?|öner(?:i|ir misin)?|göster(?:ir misin)?|listele|"
    r"arıyorum|istiyorum|var mı|bulabilir misin|hangisi|hangileri|daha iyi|peki|bir|bi|ve|ile|ayrıca|olsun|olan|da|de)\b"
)
# These aliases describe a venue category, not a particular menu item.
CATEGORY_INTENT_ALIASES = CATEGORY_ALIASES | {
    "burger": "Hamburger", "cafe": "Cafe", "kahve": "Cafe", "kahveci": "Cafe",
}
CATEGORY_REQUEST_VERBS = {"yemek", "icmek", "yiyelim", "icelim"}
GENERIC_VENUE_TAIL = re.compile(
    r"\s+(?:(?:olan|bulunan|sunan)\s+)?bir\s+(?:yer|mek[aâ]n)(?:\s+(?:arıyorum|istiyorum|var mı))?$",
    re.IGNORECASE,
)


def _fold(value: str) -> str:
    return value.translate(str.maketrans("Iİ", "ıi")).lower()


class InvalidFilter(ValueError):
    pass


@dataclass(frozen=True)
class SearchContext:
    query: str
    district: str | None
    category: str | None
    place_ids: list[int] | None
    clarification: str | None = None
    wants_reason: bool = False
    original_question: str | None = None
    min_rating: Decimal | None = None
    score_filters: dict[ScoreDimension, float] = field(default_factory=dict)
    exact_scores: frozenset[ScoreDimension] = frozenset()
    confirmed_scores: bool = False
    explicit_scores: bool = False
    bare_category: bool = False

    @property
    def scope(self):
        return {"district": self.district, "category": self.category, "place_ids": self.place_ids,
                "min_rating": self.min_rating, "score_filters": self.score_filters, "exact_scores": self.exact_scores}

    @property
    def can_ask_for_preference(self) -> bool:
        return len(self.score_filters) == 1 and not (
            self.query or self.place_ids or self.confirmed_scores or self.explicit_scores
        )

    @property
    def applied_filters(self) -> list[AppliedFilter]:
        result = []
        for kind, label in FILTERS:
            value = getattr(self, kind)
            if value is not None:
                result.append(AppliedFilter(type=kind, label=label, value=value))
        return result


def _catalogue(db: Session, kind: FilterType) -> dict[str, str]:
    column = getattr(Place, kind)
    values = db.scalars(select(column).where(*public_fields).distinct().order_by(column))
    return {_fold(value): value for value in values if value.strip()}


def _pending_preference(
    db: Session, history: list[HistoryTurn], *, browse_categories: bool,
) -> SearchContext | None:
    last = history[-1]
    if last.venue_ids:
        return None
    prior = resolve_context(
        db, ChatRequest(message=last.user_message, history=history[:-1]), browse_categories=browse_categories,
    )
    # History carries filters and cards, so replay the same clarification rule against the live catalogue.
    prior = replace(
        prior, district=last.filters.district or prior.district, category=last.filters.category or prior.category,
        score_filters=last.score_filters if last.score_filters is not None else prior.score_filters,
        exact_scores=prior.exact_scores if last.exact_scores is None else frozenset(last.exact_scores),
    )
    if prior.clarification or not prior.can_ask_for_preference:
        return None
    candidates = db.scalars(select(physical_venue_key).where(
        *public_fields, *place_filter_conditions(**prior.scope),
    ).distinct().limit(2))
    return prior if len(candidates.all()) == 2 else None


def structured_comparison(message: str) -> tuple[str, int] | None:
    match = FIND_AND_COMPARE.fullmatch(_fold(message.rstrip(" .?!")))
    if not match:
        return None
    # A dining-intent phrase before the count does not supply a venue attribute.
    prefix = re.sub(r"\byemek\s+istiyorum(?=\s*(?:[,;.!?]|$))", "", match[1])
    criteria = f"{prefix.strip(' ,;.!?')} {match[3]}".strip()
    return criteria, (2 if match[2] in ("iki", "2") else 3)


def structured_multi_search(message: str) -> tuple[str, int] | None:
    if match := FIND_MULTIPLE.fullmatch(_fold(message.rstrip(" .?!"))):
        return match[2], (2 if match[1] in ("iki", "2") else 3)
    return None


def follow_up_comparison_criteria(message: str) -> str | None:
    match = FOLLOW_UP_COMPARISON.fullmatch(_fold(message.rstrip(" .?!")))
    if match is None:
        return None
    return ", ".join(part.strip(" ,;:") for part in match.groups() if part)


def comparison_names(message: str) -> list[str]:
    match = NAMED_COMPARISON.fullmatch(_fold(message.rstrip(" .?!")))
    if not match:
        return []
    names = re.split(r"\s+ile\s+", match[1])
    if len(names) == 1:
        names = re.split(r"\s+ve\s+", match[1])
    return [category_key(name.strip(' "“”').replace("’", "'")) for name in names] if 2 <= len(names) <= MAX_SOURCES else []


def resolve_public_comparison(db: Session, names: list[str]) -> list[int] | None:
    keys = set(names) | {ACCUSATIVE_SUFFIX.sub("", name) for name in names}
    matches: dict[str, dict[int, int]] = {}
    for place_id, name, venue_key in db.execute(
        select(Place.id, Place.name, physical_venue_key).where(*public_fields).order_by(Place.id),
    ):
        key = category_key(name.replace("’", "'"))
        if key in keys:
            matches.setdefault(key, {}).setdefault(venue_key, place_id)
    if not matches:
        return None
    resolved = {}
    for name in names:
        candidates = matches.get(name) or matches.get(ACCUSATIVE_SUFFIX.sub("", name), {})
        if len(candidates) != 1 or resolved.keys() & candidates.keys():
            return []
        resolved.update(candidates)
    return list(resolved.values())


def resolve_context(
    db: Session, request: ChatRequest, *, browse_categories: bool = False, comparison_criteria: str | None = None,
) -> SearchContext:
    comparing = comparison_criteria is not None
    message_text = comparison_criteria if comparing else request.message
    normalized = _fold(message_text)
    rationale = not comparing and bool(RECOMMENDATION_REASON.fullmatch(normalized.rstrip(" .?!")))
    reference = rationale or bool(REFERENCE.search(normalized))
    intent = score_intent(normalized)
    last_turn = request.history[-1] if request.history else None
    if intent.confirmed and last_turn:
        pending = _pending_preference(db, request.history, browse_categories=browse_categories)
        if pending is not None and intent.confirms(pending.score_filters):
            return replace(pending, confirmed_scores=True)

    continuation = comparing or reference or CONTINUATION.match(normalized) or intent.additive
    previous = last_turn if continuation else None
    ids = previous.venue_ids if (reference or comparing) and previous else None
    if reference and not ids:
        return SearchContext("", None, None, ids, "Hangi mekanı kastettiğini belirtir misin?" if rationale else
                             "Hangi mekanları karşılaştırmak istediğini belirtir misin?")
    if rationale and previous:
        original = resolve_context(
            db, ChatRequest(message=previous.user_message, history=request.history[:-1]), browse_categories=browse_categories,
        )
        score_filters = previous.score_filters if previous.score_filters is not None else original.score_filters
        confirmed = score_intent(_fold(previous.user_message)).confirms(score_filters)
        return SearchContext(
            "" if confirmed else original.query or (previous.user_message if original.bare_category else ""),
            previous.filters.district or original.district,
            previous.filters.category or original.category,
            ids,
            original.clarification,
            wants_reason=True,
            original_question=original.original_question or previous.user_message,
            min_rating=original.min_rating,
            score_filters=score_filters,
            exact_scores=original.exact_scores if previous.exact_scores is None else frozenset(previous.exact_scores),
        )

    spans = [match.span() for match in REFERENCE.finditer(normalized)]
    # Explicit dimension scores can also contain phrases such as "en az 4 puan".
    score_masked = list(normalized)
    for start, end in intent.spans:
        score_masked[start:end] = " " * (end - start)
    score_free_text = "".join(score_masked)
    ratings = list(MIN_RATING.finditer(score_free_text))
    min_rating = max((Decimal(match[1].replace(',', '.')) for match in ratings), default=None)
    spans.extend(match.span() for match in ratings)
    if high := HIGH_RATING.search(normalized):
        min_rating = max(min_rating or Decimal(4), Decimal(4))
        spans.append(high.span())
    explicit = {}
    for match in EXPLICIT.finditer(score_free_text):
        kind = "district" if match[1] == "ilçe" else "category"
        explicit.setdefault(kind, set()).add(match[2].strip())
        spans.append(match.span())
    # Mask both named filters and score phrases before looking for catalogue terms.
    masked = list(score_free_text)
    for start, end in spans:
        masked[start:end] = " " * (end - start)
    free_text = "".join(masked)
    spans.extend(intent.spans)
    values = {}
    stated_filters = set()
    bare_category = False
    removed_filters = set()
    excluded_categories = set()
    for kind, label in FILTERS:
        catalogue = _catalogue(db, kind)
        if kind == 'category':
            aliases = CATEGORY_INTENT_ALIASES | ({"pizzacı": "Pizza"} if browse_categories else {})
            for alias, canonical in aliases.items():
                canonical_key = _fold(canonical)
                actual = catalogue.get(canonical_key)
                if canonical_key == "cafe":
                    actual = actual or catalogue.get("kafe")
                if actual is not None:
                    catalogue.setdefault(alias, actual)
            for spelling, actual in list(catalogue.items()):
                catalogue.setdefault(spelling.translate(TURKISH_SPELLING), actual)
            bare_category = normalized.strip(" .?!") in catalogue
        remove = re.search(rf"\b{_fold(label)}\s+{FILTER_REMOVAL}\b", free_text)
        if remove:
            spans.append(remove.span())
            values[kind] = None
            removed_filters.add(kind)
            continue
        named = explicit.get(kind, set())
        if named - catalogue.keys():
            raise InvalidFilter(f"{label} filtresi için geçerli bir değer belirtir misin?")
        matches = {catalogue[name] for name in named}
        suffix = (
            r"(?:['’]?(?:[dt][ae](?:n|ki)?|y[ae]))?"
            if kind == "district" else r"(?:ler[i]?|lar[ı]?|[dt][ae](?:n|ki)?|y?[ıiuü])?"
        )
        # Prefer the longest catalogue term at any given position.
        options = "|".join(re.escape(value) for value in sorted(catalogue, key=lambda v: (-len(v), v)))
        if options:
            coordinated_categories = set()
            previous_end = 0
            for match in re.finditer(rf"(?<!\w)({options}){suffix}(?!\w)", free_text):
                value = catalogue[match[1]]
                if kind == "category" and not CATEGORY_LIST_JOIN.fullmatch(free_text[previous_end:match.start()]):
                    coordinated_categories.clear()
                previous_end = match.end()
                exclusion = (
                    CATEGORY_EXCLUSION.match(free_text[match.end():].translate(TURKISH_SPELLING))
                    if kind == "category" else None
                )
                if exclusion:
                    excluded_categories.update(coordinated_categories | {value})
                    coordinated_categories.clear()
                    spans.append((match.start(), match.end() + exclusion.end()))
                else:
                    matches.add(value)
                    if kind == "category":
                        coordinated_categories.add(value)
                    spans.append(match.span())
        if kind == "category":
            matches -= excluded_categories
            if excluded_categories and not matches:
                removed_filters.add(kind)
        if len(matches) > 1:
            return SearchContext("", None, None, ids, f"Hangi {_fold(label)} için arama yapmamı istersin?")
        if matches:
            stated_filters.add(kind)
        prior_value = getattr(previous.filters, kind) if previous and kind not in removed_filters else None
        values[kind] = next(iter(matches)) if matches else (
            catalogue.get(_fold(prior_value), prior_value) if prior_value else None
        )

    remove_price = re.search(rf"\bfiyatı?\s+{FILTER_REMOVAL}\b", free_text)
    if remove_price:
        spans.append(remove_price.span())

    message = list(message_text)
    for start, end in spans:
        message[start:end] = " " * (end - start)
    query = re.sub(r"\s+", " ", "".join(message)).strip(" ,;:.?!")
    if intent.minimums:
        query = re.sub(r"^(?:ve|ile)\s+|\s+(?:ve|ile)$", "", query, flags=re.IGNORECASE)
    residual = FILLER.sub("", REFERENCE.sub("", _fold(query)))
    if excluded_categories:
        residual = re.sub(r"\b(?:ama|veya|ya da)\b", "", residual)
    if browse_categories and "category" in stated_filters:
        verb = residual.strip(" ,;:.?!").translate(TURKISH_SPELLING)
        if verb in CATEGORY_REQUEST_VERBS:
            residual = ""
    structured_only = not re.search(r"\w", residual)

    # Structured changes carry preferences forward even when the last search had no results.
    category_switch = (
        ((structured_only and "category" in stated_filters) or bool(excluded_categories))
        and not (reference or comparing) and last_turn is not None
    )
    if previous is None and (category_switch or (structured_only and (remove_price or removed_filters))):
        previous = last_turn

    score_filters = intent.minimums.copy()
    exact_scores = intent.exact
    bare_minimum = standalone_minimum(normalized)
    explicit_scores = intent.explicit or bare_minimum is not None or category_switch
    prior = None
    if previous:
        prior = resolve_context(
            db, ChatRequest(message=previous.user_message, history=request.history[:-1]), browse_categories=browse_categories,
            comparison_criteria=follow_up_comparison_criteria(previous.user_message) if comparing else None,
        )
        score_filters = (previous.score_filters if previous.score_filters is not None else prior.score_filters) | score_filters
        prior_exact = prior.exact_scores if previous.exact_scores is None else frozenset(previous.exact_scores)
        exact_scores |= prior_exact - intent.minimums.keys()
        if min_rating is None:
            min_rating = prior.min_rating
        for kind, _ in FILTERS:
            if values[kind] is None and kind not in removed_filters:
                values[kind] = getattr(previous.filters, kind) or getattr(prior, kind)
    if remove_price:
        score_filters.pop("price_score", None)
        exact_scores -= {"price_score"}
    short = short_preference(normalized)
    if not previous and last_turn and (short or intent.explicit or bare_minimum is not None or (structured_only and bool(stated_filters) != bool(score_filters))):
        if pending := _pending_preference(db, request.history, browse_categories=browse_categories):
            score_filters = pending.score_filters | score_filters
            if bare_minimum is not None:
                score_filters[next(iter(pending.score_filters))] = bare_minimum
                structured_only = True
                bare_minimum = None
            if short:
                score_filters.setdefault(short, 3)
                structured_only = True
            min_rating = min_rating or pending.min_rating
            for kind, _ in FILTERS:
                if values[kind] is None and kind not in removed_filters:
                    values[kind] = getattr(pending, kind)
    if excluded_categories and "category" not in stated_filters:
        return SearchContext(
            "", values["district"], None, ids, "Başka hangi tür mekan arıyorsun?",
            score_filters=score_filters, exact_scores=exact_scores,
        )
    if bare_minimum is not None:
        min_rating = Decimal(str(bare_minimum))
        structured_only = True
    if structured_only:
        if reference and not comparing and not (stated_filters or intent.explicit):
            return SearchContext("", **values, place_ids=ids, clarification="Mekanları hangi açıdan karşılaştırayım?")
        if comparing or score_filters or min_rating is not None or any(value is not None for value in values.values()):
            query = ""
    # Generic venue wording can dominate similarity without describing any requested feature.
    query = GENERIC_VENUE_TAIL.sub("", query).rstrip(" ,;:.?!")
    if not (comparing or category_switch) and prior and prior.score_filters and prior.query:
        query = " ve ".join(dict.fromkeys(filter(None, (prior.query, query))))
    category_only = browse_categories and values["category"] is not None and not (
        query or values["district"] or ids or min_rating
    )
    return SearchContext(
        query, **values, place_ids=ids, min_rating=min_rating, score_filters=score_filters,
        exact_scores=exact_scores,
        explicit_scores=explicit_scores,
        bare_category=(
            bare_category or category_only or (structured_only and bool(excluded_categories or remove_price)
                                               and "category" in stated_filters)
        ) and not score_filters,
    )
