import re
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.schemas import AppliedFilter, ChatRequest, FilterType
from app.categories import CATEGORY_ALIASES
from app.models import Place
from app.place_queries import public_fields


FILTERS: tuple[tuple[FilterType, str], ...] = (("district", "İlçe"), ("category", "Kategori"))
REFERENCE = re.compile(
    r"\b(?:bunlar(?:dan|ın|ı|a)?|onlar(?:dan|ın)?|bu (?:iki |üç )?(?:mekan|yer)(?:lar|ler)?(?:dan|den|ın|in)?"
    r"|(?:ilk|önceki|ikinci|üçüncü|son) (?:mekan|yer))\b"
)
CONTINUATION = re.compile(r"^(?:peki\b|ya (?:daha|bir de)\b)")
RECOMMENDATION_REASON = re.compile(
    r"(?:(?:burayı|orayı|bunu|bu (?:mekanı|yeri))\s+)?(?:neden|niye)\s+(?:önerdin|seçtin)"
)
MIN_RATING = re.compile(r"\ben az\s+([1-5](?:[.,]\d)?)\s+puan\b")
AFFORDABILITY = re.compile(r"\b(?:fiyat(?:ı|ları)?\s+(?:uygun|makul)|(?:uygun|düşük)\s+fiyatlı|ucuz|hesaplı)\b")
EXPLICIT = re.compile(r"\b(ilçe|kategori)\s*[:=]\s*([^,;?!\n]*)")
FILLER = re.compile(
    r"\b(?:mekan(?:ları?|ı)?|yer(?:leri?|i)?|öner(?:i|ir misin)?|göster(?:ir misin)?|listele|"
    r"arıyorum|istiyorum|var mı|bulabilir misin|hangisi|hangileri|daha iyi|peki|bir|bi|ve|ile)\b"
)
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
    affordability: bool = False

    @property
    def scope(self):
        return {"district": self.district, "category": self.category, "place_ids": self.place_ids,
                "min_rating": self.min_rating}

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


def resolve_context(db: Session, request: ChatRequest) -> SearchContext:
    normalized = _fold(request.message)
    rationale = bool(RECOMMENDATION_REASON.fullmatch(normalized.rstrip(" .?!")))
    reference = rationale or bool(REFERENCE.search(normalized))
    previous = request.history[-1] if request.history and (reference or CONTINUATION.match(normalized)) else None
    ids = previous.venue_ids if reference and previous else None
    if reference and not ids:
        return SearchContext("", None, None, ids, "Hangi mekanı kastettiğini belirtir misin?" if rationale else
                             "Hangi mekanları karşılaştırmak istediğini belirtir misin?")
    if rationale and previous:
        original = resolve_context(db, ChatRequest(message=previous.user_message, history=request.history[:-1]))
        return SearchContext(
            original.query,
            previous.filters.district or original.district,
            previous.filters.category or original.category,
            ids,
            original.clarification,
            wants_reason=True,
            original_question=original.original_question or previous.user_message,
            min_rating=original.min_rating,
            affordability=original.affordability,
        )

    spans = [match.span() for match in REFERENCE.finditer(normalized)]
    ratings = list(MIN_RATING.finditer(normalized))
    min_rating = max((Decimal(match[1].replace(',', '.')) for match in ratings), default=None)
    spans.extend(match.span() for match in ratings)
    explicit = {}
    for match in EXPLICIT.finditer(normalized):
        kind = "district" if match[1] == "ilçe" else "category"
        explicit.setdefault(kind, set()).add(match[2].strip())
        spans.append(match.span())
    # Named clauses have their own value parsing. Mask them before matching free text.
    masked = list(normalized)
    for start, end in spans:
        masked[start:end] = " " * (end - start)
    free_text = "".join(masked)
    values = {}
    stated_filter = False
    for kind, label in FILTERS:
        catalogue = _catalogue(db, kind)
        if kind == 'category':
            catalogue.update({alias: catalogue[_fold(canonical)] for alias, canonical in CATEGORY_ALIASES.items()
                              if _fold(canonical) in catalogue})
        remove = re.search(rf"\b{_fold(label)}\s+(?:fark etmez|önemli değil|filtresini kaldır)\b", free_text)
        if remove:
            spans.append(remove.span())
            values[kind] = None
            continue
        named = explicit.get(kind, set())
        if named - catalogue.keys():
            raise InvalidFilter(f"{label} filtresi için geçerli bir değer belirtir misin?")
        matches = {catalogue[name] for name in named}
        suffix = (
            r"(?:['’]?(?:[dt][ae](?:n|ki)?|y[ae]))?"
            if kind == "district" else r"(?:ler[i]?|lar[ı]?|[dt][ae](?:n|ki)?)?"
        )
        # Prefer the longest catalogue term at any given position.
        options = "|".join(re.escape(value) for value in sorted(catalogue, key=lambda v: (-len(v), v)))
        if options:
            for match in re.finditer(rf"(?<!\w)({options}){suffix}(?!\w)", free_text):
                matches.add(catalogue[match[1]])
                spans.append(match.span())
        if len(matches) > 1:
            return SearchContext("", None, None, ids, f"Hangi {_fold(label)} için arama yapmamı istersin?")
        stated_filter = stated_filter or bool(matches)
        prior_value = getattr(previous.filters, kind) if previous else None
        values[kind] = next(iter(matches)) if matches else (
            catalogue.get(_fold(prior_value), prior_value) if prior_value else None
        )

    message = list(request.message)
    for start, end in spans:
        message[start:end] = " " * (end - start)
    query = re.sub(r"\s+", " ", "".join(message)).strip(" ,;:.?!")
    residual = FILLER.sub("", REFERENCE.sub("", _fold(query)))
    if not re.search(r"\w", residual):
        if reference and not stated_filter:
            return SearchContext("", **values, place_ids=ids, clarification="Mekanları hangi açıdan karşılaştırayım?")
        if min_rating is not None or any(value is not None for value in values.values()):
            query = ""
    # Generic venue wording can dominate similarity without describing any requested feature.
    query = GENERIC_VENUE_TAIL.sub("", query).rstrip(" ,;:.?!")
    return SearchContext(query, **values, place_ids=ids, min_rating=min_rating,
                         affordability=bool(AFFORDABILITY.search(_fold(query))))
