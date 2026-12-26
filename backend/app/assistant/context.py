import re
from dataclasses import dataclass, field, replace
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.catalogue import ALTERNATIVE_PREFIX, match_venue_names, name_key, public_venue_names, strip_name_case
from app.assistant.preferences import (
    HIGH_RATING, PREFERENCE_TERMS, TURKISH_SPELLING, mask_score_spans, overall_minimum, score_intent,
    short_preference, standalone_minimum,
)
from app.assistant.schemas import (
    MAX_SEARCH_TEXT, MAX_SOURCES, ActiveSearch, AppliedFilter, ChatRequest, FilterType, HistoryTurn,
)
from app.categories import CATEGORY_ALIASES, STANDARD_CATEGORIES, category_key
from app.models import Place
from app.place_queries import physical_venue_key, place_filter_conditions, public_fields
from app.venue_scores import ScoreDimension


FILTERS: tuple[tuple[FilterType, str], ...] = (("district", "İlçe"), ("category", "Kategori"))
REFERENCE = re.compile(
    r"\b(?:bunlar(?:dan|ın|ı|a)?|onlar(?:dan|ın)?|bu (?:iki |üç )?(?:mekan|yer)(?:lar|ler)?(?:dan|den|ın|in)?"
    r"|(?:ilk|önceki|ikinci|üçüncü|son) (?:mekan|yer))\b"
)
CONTINUATION = re.compile(r"^(?:peki\b|ya (?:daha|bir de)\b)")
COMPARATIVE_REFINEMENT = re.compile(
    r"^(?:(?:biraz|bir tık|çok)\s+)?daha\s+(?!(?:önce|sonra)\b)\w"
    r"|\bdaha\s+(?!(?:önce|sonra)\b)[^,.;?!]+?\s+(?:olsun|olmalı|tercih ederim)\b"
)
RECOMMENDATION_REASON = re.compile(
    r"(?:(?:burayı|orayı|bunu|bu (?:mekanı|yeri))\s+)?(?:neden|niye)\s+(?:önerdin|seçtin)"
)
NAMED_COMPARISON = re.compile(
    r"(?:peki\s+)?(.+?)\s+karşılaştır(?:ır mısın|abilir misin)?"
)
FIND_AND_COMPARE = re.compile(
    r"(.*?)\b(iki|üç|2|3)\s+(?:farklı\s+)?(.+?)\s+bul(?:up| ve)\s+"
    r"(?:(?:onları|bunları|ikisini|üçünü)\s+)?karşılaştır(?:ır mısın|abilir misin)?"
)
FIND_MULTIPLE = re.compile(r"(iki|üç|2|3)\s+(.+?)\s+bul(?:abilir misin)?")
FOLLOW_UP_COMPARISON = re.compile(
    r"(?:peki[, ]*\s+)?(?:bunları|onları|(?:her )?ikisini|üçünü|bu (?:iki |üç )?(?:mekanı|yeri|mekanları|yerleri))"
    r"[\s,;:]+(?:(?P<before>.+?)\s+)?(?:de\s+)?karşılaştır(?:ır mısın|abilir misin)?"
    r"(?:[\s,;:]+(?P<after>.+))?"
)
UNSUPPORTED_REVIEW_NEGATION = re.compile(
    r"\b(?:degil\w*|olmasin|olmaz|olmayan|istemiyorum|istemem|haric|disinda)\b"
)
FILTER_REMOVAL = (
    r"(?:fark\s+etmez|onemli\s+degil|(?:(?:filtresini|sinirini|kosulunu|kisitlamasini)\s+)?"
    r"(?:kaldir(?:alim|in|abilir misin)?|sil(?:elim|in)?|iptal et))"
)
FILTER_NAMES = {"district": r"ilce|semt", "category": r"kategori|tur"}
FILTER_LIST_JOIN = re.compile(r"\s*(?:[,/]\s*|(?:ve|veya|ya da)\s+)+")
FILTER_EXCLUSION = re.compile(
    r"[\s,]+(?:d[ae]\s+)?"
    r"(?:(?:ye(?:mek|meyi)|ic(?:mek|meyi)|git(?:mek|meyi)|otur(?:mak|mayi))\s+(?:d[ae]\s+)?)?"
    r"(?:istemiyorum|istemem|istemiyoruz|tercih etmiyorum|sevmiyorum|sevmem|"
    r"olmasin|olmasini istemiyorum|yemeyelim|icmeyelim|gitmeyelim|onermeyin|degil|haric|disinda|yerine)\b"
)

EXPLICIT = re.compile(r"\b(ilçe|kategori)\s*[:=]\s*([^,;?!\n]*)")
FILLER = re.compile(
    r"\b(?:mekan(?:ları?|ı)?|yer(?:leri?|i)?|öner(?:i|ir misin)?|göster(?:ir misin)?|listele|"
    r"arıyorum|istiyorum|var mı|bulabilir misin|hangisi|hangileri|daha iyi|peki|bir|bi|ve|ile|ayrıca|"
    r"olsun|olan|da|de|tane|önerin|alternatif)\b"
)
# These aliases describe a venue category, not a particular menu item.
CATEGORY_INTENT_ALIASES = CATEGORY_ALIASES | {
    "pizzacı": "Pizza", "burger": "Hamburger", "cafe": "Cafe", "kahve": "Cafe", "kahveci": "Cafe",
}
CATEGORY_REQUEST_VERBS = {"yemek", "icmek", "yiyelim", "icelim"}
GENERIC_VENUE_TAIL = re.compile(
    r"\s+(?:(?:olan|bulunan|sunan)\s+)?(?:bir\s+)?(?:yer|mek[aâ]n)"
    r"(?:\s+(?:arıyorum|istiyorum|var mı|öner(?:ir misin)?|bul(?:abilir misin)?))?$",
    re.IGNORECASE,
)


def _fold(value: str) -> str:
    return value.translate(str.maketrans("Iİ", "ıi")).lower()


def _filter_removal(text: str, terms: str) -> re.Match[str] | None:
    return re.search(rf"\b(?:{terms})(?:yi|i|u)?\s+{FILTER_REMOVAL}\b", text)


def category_family(value: str) -> str:
    return category_key(CATEGORY_INTENT_ALIASES.get(_fold(value), value)).translate(TURKISH_SPELLING)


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
    excluded_categories: tuple[str, ...] = ()
    excluded_districts: tuple[str, ...] = ()
    excluded_venue_keys: tuple[int, ...] = ()
    stated_constraints: frozenset[str] = frozenset()
    independent_query: bool = False
    fresh_search: bool = False

    @classmethod
    def from_search(cls, search: ActiveSearch) -> "SearchContext":
        return cls(
            search.query, search.district, search.category, None,
            min_rating=Decimal(str(search.min_rating)) if search.min_rating is not None else None,
            score_filters=search.score_filters, exact_scores=frozenset(search.exact_scores),
            excluded_categories=tuple(search.excluded_categories), excluded_districts=tuple(search.excluded_districts),
            confirmed_scores=search.confirmed_scores,
        )

    @property
    def scope(self):
        return {"district": self.district, "category": self.category, "place_ids": self.place_ids,
                "min_rating": self.min_rating, "score_filters": self.score_filters, "exact_scores": self.exact_scores,
                "excluded_categories": self.excluded_categories, "excluded_districts": self.excluded_districts,
                "excluded_venue_keys": self.excluded_venue_keys}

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


def pending_preference(
    db: Session, history: list[HistoryTurn],
) -> SearchContext | None:
    last = history[-1]
    if last.venue_ids:
        return None
    prior = resolve_context(
        db, ChatRequest(message=last.user_message, history=history[:-1]),
    )
    # History carries filters and cards, so replay the same clarification rule against the live catalogue.
    prior = replace(
        prior, district=last.filters.district or prior.district, category=last.filters.category or prior.category,
        score_filters=last.score_filters if last.score_filters is not None else prior.score_filters,
        exact_scores=prior.exact_scores if last.exact_scores is None else frozenset(last.exact_scores),
    )
    return _check_pending_preference(db, prior)


def _check_pending_preference(db: Session, prior: SearchContext) -> SearchContext | None:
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
    rows = public_venue_names(db)
    matches = []
    for name in names:
        match = match_venue_names(rows, name_key(name))
        if not match or match[0] != 0:
            match = match_venue_names(rows, name_key(strip_name_case(name)))
        matches.append(match)
    if not any(matches):
        return None
    ids = []
    keys = {place_id: key for place_id, _, key in rows}
    for match in matches:
        if not match or not match[1] or keys[match[1][0]] in {keys[p] for p in ids}:
            return []
        ids.append(match[1][0])
    return ids


def _address_scope(db: Session, context: SearchContext) -> SearchContext:
    # Public addresses may carry a neighbourhood below district level. Keep the
    # original query in conversation state and resolve its scope on every turn.
    location = re.search(
        r"\b(\w+)\s+(?:civar|cevre|taraf|yakin|mahalle)\w*\b",
        _fold(context.query).translate(TURKISH_SPELLING),
    )
    if not location:
        return context
    term = location[1]
    rows = db.execute(select(Place.id, Place.address).where(*public_fields, *place_filter_conditions(**context.scope)))
    ids = [identifier for identifier, address in rows if term in name_key(address or "").split()]
    if not ids:
        return replace(
            context, clarification="Bu konumu yayınlanmış adreslerden doğrulayamıyorum.",
            stated_constraints=context.stated_constraints | {"district"},
        )
    return replace(context, place_ids=ids)


def resolve_context(
    db: Session, request: ChatRequest, *, comparison_criteria: str | None = None,
    reference_ids: list[int] | None = None, search_snapshot: HistoryTurn | None = None,
    continuing_search: bool = False,
) -> SearchContext:
    comparing = comparison_criteria is not None
    message_text = comparison_criteria if comparing else request.message
    if continuing_search and (prefix := ALTERNATIVE_PREFIX.match(message_text)):
        message_text = message_text[prefix.end():].strip(" .?!")
    normalized = _fold(message_text)
    rationale = not comparing and bool(RECOMMENDATION_REASON.fullmatch(normalized.rstrip(" .?!")))
    reference = rationale or bool(REFERENCE.search(normalized))
    intent = score_intent(normalized)
    saved = request.conversation.search if request.conversation else None
    active = SearchContext.from_search(saved) if saved else None
    last_turn = request.history[-1] if request.history else search_snapshot

    def pending() -> SearchContext | None:
        if saved and saved.awaiting_preference and active:
            return _check_pending_preference(db, active)
        if request.history:
            return pending_preference(db, request.history)
        return None

    if intent.confirmed:
        if (preference := pending()) is not None and intent.confirms(preference.score_filters):
            return replace(preference, confirmed_scores=True)

    if rationale and request.conversation and (recommendation := request.conversation.last_recommendation):
        return replace(SearchContext.from_search(recommendation), place_ids=recommendation.venue_ids, wants_reason=True)

    continuation = (
        continuing_search or comparing or reference or intent.additive
        or CONTINUATION.match(normalized) or COMPARATIVE_REFINEMENT.search(normalized)
    )
    previous = last_turn if continuation else None
    ids = previous.venue_ids if (reference or comparing) and previous and request.history else None
    if (reference or comparing) and not rationale and reference_ids is not None:
        ids = reference_ids
    if reference and not ids:
        return SearchContext("", None, None, ids, "Hangi mekanı kastettiğini belirtir misin?" if rationale else
                             "Hangi mekanları karşılaştırmak istediğini belirtir misin?")
    if rationale and request.history and previous:
        original = resolve_context(
            db, ChatRequest(message=previous.user_message, history=request.history[:-1]),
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
    score_free_text = mask_score_spans(normalized, intent.spans)
    min_rating, rating_spans = overall_minimum(score_free_text)
    spans.extend(rating_spans)
    if high := HIGH_RATING.search(normalized):
        min_rating = max(min_rating or Decimal(4), Decimal(4))
        spans.append(high.span())
    stated_rating = min_rating is not None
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
    other_filters = set()
    spelling = free_text.translate(TURKISH_SPELLING)
    fresh_exclusions = {kind: set() for kind, _ in FILTERS}
    exclusions = {
        "category": set(active.excluded_categories) if active else set(),
        "district": set(active.excluded_districts) if active else set(),
    }
    for kind, label in FILTERS:
        catalogue = _catalogue(db, kind)
        published = set(catalogue.values())
        if kind == 'category':
            # A known category with no published venues is an empty filter, not free text.
            if request.conversation is not None:
                for category in STANDARD_CATEGORIES:
                    if category != "Cafe" or "kafe" not in catalogue:
                        catalogue.setdefault(_fold(category), category)
            for alias, canonical in CATEGORY_INTENT_ALIASES.items():
                canonical_key = _fold(canonical)
                actual = catalogue.get(canonical_key)
                if canonical_key == "cafe":
                    actual = actual or catalogue.get("kafe")
                if actual is not None:
                    catalogue.setdefault(alias, actual)
            # Turkish vendor nouns can be derived from a published category or its alias.
            for stem, actual in list(catalogue.items()):
                for suffix in ("ci", "cu", "çi", "çu"):
                    if stem.endswith(suffix) and len(stem) > 4:
                        catalogue.setdefault(stem[:-2], actual)
                    catalogue.setdefault(stem + suffix, actual)
            for alias, actual in list(catalogue.items()):
                catalogue.setdefault(alias.translate(TURKISH_SPELLING), actual)
            bare_category = normalized.replace("ı", "i").strip(" .?!") in catalogue
        filter_text = free_text.replace("ı", "i") if kind == "category" else free_text
        terms = FILTER_NAMES[kind]
        axis = rf"(?:{terms})(?:ler)?(?:[dt]e|e)?\b"
        remove = _filter_removal(spelling, terms) or re.search(rf"\b(?:tum|butun|her)\s+{axis}", spelling)
        other = re.match(axis, spelling) if continuing_search else None
        if remove or other:
            spans.append((remove or other).span())
            removed_filters.add(kind)
            if remove:
                exclusions[kind].clear()
            else:
                other_filters.add(kind)
        named = explicit.get(kind, set())
        if kind == "category":
            named = {value.replace("ı", "i") for value in named}
        if named - catalogue.keys() or any(catalogue[key] not in published for key in named):
            raise InvalidFilter(f"{label} filtresi için geçerli bir değer belirtir misin?")
        matches = {catalogue[name] for name in named}
        suffix = (
            r"(?:['’]?(?:[dt][ae](?:n|ki)?|y?[aeıiuü]))?"
            if kind == "district" else r"(?:ler[i]?|lar[ı]?|[dt][ae](?:n|ki)?|y?[aeıiuü]|y[iu])?"
        )
        # Prefer the longest catalogue term at any given position.
        options = "|".join(re.escape(value) for value in sorted(catalogue, key=lambda v: (-len(v), v)))
        if options:
            coordinated = set()
            previous_end = 0
            for match in re.finditer(rf"(?<!\w)({options}){suffix}(?!\w)", filter_text):
                value = catalogue[match[1]]
                if not FILTER_LIST_JOIN.fullmatch(free_text[previous_end:match.start()]):
                    coordinated.clear()
                previous_end = match.end()
                exclusion = FILTER_EXCLUSION.match(free_text[match.end():].translate(TURKISH_SPELLING))
                if exclusion:
                    fresh_exclusions[kind].update(coordinated | {value})
                    coordinated.clear()
                    spans.append((match.start(), match.end() + exclusion.end()))
                else:
                    matches.add(value)
                    coordinated.add(value)
                    spans.append(match.span())
        if kind == "category":
            fresh_exclusions[kind].intersection_update(published)
        family = category_family if kind == "category" else _fold
        excluded_keys = {family(value) for value in fresh_exclusions[kind]}
        matches = {value for value in matches if family(value) not in excluded_keys}
        allowed_keys = {family(value) for value in matches}
        exclusions[kind] = {value for value in exclusions[kind] if family(value) not in allowed_keys}
        fresh_exclusions[kind] = {value for value in catalogue.values() if family(value) in excluded_keys}
        exclusions[kind].update(fresh_exclusions[kind])
        if fresh_exclusions[kind] and not matches and (
            not active or getattr(active, kind) in exclusions[kind]
        ):
            removed_filters.add(kind)
        if len(matches) > 1:
            return SearchContext(
                "", None, None, ids, f"Hangi {_fold(label)} için arama yapmamı istersin?",
                stated_constraints=frozenset({kind}),
            )
        if matches:
            stated_filters.add(kind)
        prior_value = getattr(previous.filters, kind) if previous and kind not in removed_filters else None
        values[kind] = next(iter(matches)) if matches else (
            catalogue.get(_fold(prior_value), prior_value) if prior_value else None
        )

    removed_scores = set()
    for term, dimension in PREFERENCE_TERMS.items():
        if removal := _filter_removal(spelling, rf"{term}(?:i|u)?(?:\s+puani)?"):
            spans.append(removal.span())
            removed_scores.add(dimension)
    remove_rating = _filter_removal(spelling, r"(?:genel\s+)?puan")
    if remove_rating:
        spans.append(remove_rating.span())

    message = list(message_text)
    for start, end in spans:
        message[start:end] = " " * (end - start)
    query = re.sub(r"\s+", " ", "".join(message)).strip(" ,;:.?!")
    if intent.minimums:
        query = re.sub(r"^(?:ve|ile)\s+|\s+(?:ve|ile)$", "", query, flags=re.IGNORECASE)
    negative_filters = any(fresh_exclusions.values())
    if negative_filters:
        query = re.sub(r"\b(?:ama|veya|ya da)\b", " ", query, flags=re.IGNORECASE).strip()
    residual = FILLER.sub("", REFERENCE.sub("", _fold(query)))
    if stated_filters or intent.explicit or stated_rating:
        # Only discard conversational framing around a recognised catalogue request.
        residual = re.sub(
            r"\b(?:öner\w*|göster\w*|bul\w*|yiyelim|içelim|alternatif\w*|neler|"
            r"nereden başlayalım|(?:sabah|öğle|akşam) (?:arasında|vakti)|"
            r"(?:bana|ona|bize|onlara)|(?:arkadaş\w*|ailem|misafir\w*) (?:ilk kez )?"
            r"\w+['’]?[ay]?[ae] geliyor)\b", "", residual,
        )
    if removed_filters:
        residual = re.sub(r"\b(?:bak(?:alım|abilir misin)?|ara(?:yalım)?)\b", "", residual)
    if "category" in stated_filters:
        verb = residual.strip(" ,;:.?!").translate(TURKISH_SPELLING)
        if verb in CATEGORY_REQUEST_VERBS:
            residual = ""
    structured_only = not re.search(r"\w", residual)

    # Structured changes carry preferences forward even when the last search had no results.
    category_switch = (
        ((structured_only and "category" in stated_filters) or negative_filters)
        and not (reference or comparing) and (last_turn is not None or active is not None)
    )
    bare_minimum = standalone_minimum(normalized)
    stated_constraints = stated_filters | removed_filters | intent.minimums.keys()
    if stated_rating or remove_rating or bare_minimum is not None:
        stated_constraints.add("min_rating")
    stated_constraints.update(removed_scores)
    filter_edit = bool(removed_scores or remove_rating or removed_filters)
    structured_update = structured_only and (intent.explicit or filter_edit or stated_filters)
    if previous is None and (category_switch or structured_update):
        previous = last_turn

    # A self-contained request for a general venue starts a new search.
    # References, refinements and explicit filter edits still inherit their scope.
    independent_query = bool(active and not (continuation or structured_only or stated_constraints or negative_filters))
    fresh_search = independent_query and bool(GENERIC_VENUE_TAIL.search(query))
    if fresh_search:
        active = None
        exclusions = {kind: set() for kind, _ in FILTERS}
    score_filters = intent.minimums.copy()
    exact_scores = intent.exact
    explicit_scores = intent.explicit or bare_minimum is not None or category_switch or continuing_search or filter_edit
    prior = active
    if prior:
        score_filters = prior.score_filters | score_filters
        exact_scores |= prior.exact_scores - intent.minimums.keys()
        if min_rating is None:
            min_rating = prior.min_rating
        for kind, _ in FILTERS:
            if values[kind] is None and kind not in removed_filters:
                values[kind] = getattr(prior, kind)
    elif previous:
        prior = resolve_context(
            db, ChatRequest(message=previous.user_message, history=request.history[:-1]),
            comparison_criteria=follow_up_comparison_criteria(previous.user_message) if comparing else None,
            continuing_search=bool(ALTERNATIVE_PREFIX.match(previous.user_message)),
        ) if request.history else SearchContext("", None, None, None)
        score_filters = (previous.score_filters if previous.score_filters is not None else prior.score_filters) | score_filters
        prior_exact = prior.exact_scores if previous.exact_scores is None else frozenset(previous.exact_scores)
        exact_scores |= prior_exact - intent.minimums.keys()
        if min_rating is None:
            min_rating = prior.min_rating
        for kind, _ in FILTERS:
            if values[kind] is None and kind not in removed_filters:
                values[kind] = getattr(previous.filters, kind) or getattr(prior, kind)
    # "Other" excludes the current scope, even after an empty turn with no new cards.
    for kind in other_filters:
        current = getattr(previous.filters, kind) if previous else None
        if not current and prior:
            current = getattr(prior, kind)
        if current:
            exclusions[kind].add(current)
        elif reference_ids:
            exclusions[kind].update(db.scalars(select(getattr(Place, kind)).where(
                *public_fields, Place.id.in_(reference_ids),
            )))
        if not exclusions[kind]:
            label = dict(FILTERS)[kind].lower()
            return SearchContext("", None, None, None, f"Hangi {label} dışında arayayım?")
    short = short_preference(normalized)
    if not previous and not filter_edit and (
        short or intent.explicit or bare_minimum is not None or (structured_only and bool(stated_filters) != bool(score_filters))
    ):
        if preference := pending():
            score_filters = preference.score_filters | score_filters
            if bare_minimum is not None:
                dimension = next(iter(preference.score_filters))
                score_filters[dimension] = bare_minimum
                stated_constraints.add(dimension)
                structured_only = True
                bare_minimum = None
            if short:
                score_filters.setdefault(short, 3)
                structured_only = True
            min_rating = min_rating or preference.min_rating
            for kind, _ in FILTERS:
                if values[kind] is None and kind not in removed_filters:
                    values[kind] = getattr(preference, kind)
    for dimension in removed_scores:
        score_filters.pop(dimension, None)
    exact_scores -= removed_scores
    if remove_rating:
        min_rating = None
    excluded_categories = tuple(sorted(exclusions["category"]))
    excluded_districts = tuple(sorted(exclusions["district"]))
    if len(excluded_categories) > 32 or len(excluded_districts) > 32:
        raise InvalidFilter("Daha az ilçe veya kategori hariç tutarak tekrar dener misin?")
    if fresh_exclusions["category"] and "category" not in stated_filters and structured_only and not (
        request.conversation and (values["category"] or min_rating or score_filters or prior and prior.query)
    ):
        return SearchContext(
            "", values["district"], None, ids, "Başka hangi tür mekan arıyorsun?",
            min_rating=min_rating, score_filters=score_filters, exact_scores=exact_scores,
            excluded_categories=excluded_categories, excluded_districts=excluded_districts,
            stated_constraints=frozenset(stated_constraints),
        )
    if bare_minimum is not None:
        min_rating = Decimal(str(bare_minimum))
        structured_only = True
    if structured_only:
        if reference and not comparing and not (stated_filters or intent.explicit):
            return SearchContext("", **values, place_ids=ids, clarification="Mekanları hangi açıdan karşılaştırayım?")
        if (comparing or prior or score_filters or min_rating is not None or negative_filters
                or continuing_search or any(value is not None for value in values.values())):
            query = ""
    # Generic venue wording can dominate similarity without describing any requested feature.
    query = GENERIC_VENUE_TAIL.sub("", query).rstrip(" ,;:.?!")
    if not comparing and prior and prior.query and (active is not None or (not category_switch and prior.score_filters)):
        query = " ve ".join(dict.fromkeys(filter(None, (prior.query, query))))
    if request.conversation is not None and UNSUPPORTED_REVIEW_NEGATION.search(_fold(query).translate(TURKISH_SPELLING)):
        return SearchContext(
            "", **values, place_ids=ids, clarification="Bu koşulu yorumlardan güvenle doğrulayamıyorum. "
            "Mekanda hangi özelliği görmek istediğini söyleyebilir misin?",
            stated_constraints=frozenset(stated_constraints),
            excluded_categories=excluded_categories, excluded_districts=excluded_districts,
        )
    for kind, _ in FILTERS:
        if values[kind] in exclusions[kind]:
            values[kind] = None
    category_only = values["category"] is not None and not (
        query or values["district"] or ids or min_rating
    )
    if len(query) > MAX_SEARCH_TEXT:
        raise InvalidFilter("Arama ölçütlerini biraz kısaltıp tekrar dener misin?")
    context = SearchContext(
        query, **values, place_ids=ids, min_rating=min_rating, score_filters=score_filters,
        exact_scores=exact_scores, excluded_categories=excluded_categories, excluded_districts=excluded_districts,
        stated_constraints=frozenset(stated_constraints),
        confirmed_scores=bool(active and active.confirmed_scores and not intent.minimums),
        explicit_scores=explicit_scores, independent_query=independent_query, fresh_search=fresh_search,
        bare_category=(
            bare_category or category_only or (structured_only and bool(negative_filters or removed_scores)
                                               and "category" in stated_filters)
        ) and not score_filters,
    )
    if request.conversation is not None and context.query:
        return _address_scope(db, context)
    return context
