import re
from dataclasses import dataclass
from decimal import Decimal

from app.venue_scores import ScoreDimension, VALID_SCORES


LABELS: dict[ScoreDimension, str] = {
    "taste_score": "Lezzet", "price_score": "Fiyat", "atmosphere_score": "Ortam", "location_score": "Konum",
}
TURKISH_SPELLING = str.maketrans("ışğüöç", "isguoc")


def _pattern(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern.translate(TURKISH_SPELLING))


FAVORABLE = r"iyi|güzel|başarılı|yüksek"
# Capture da/de only between a recognized score term and its qualifier.
QUALIFIER_PREFIX = r"(?:\s*(?P<additive>d[ae]))?\s+(?:çok\s+)?"
# Recognize positive preferences independently of the catalogue and keep other terms for semantic search.
TERMS: dict[ScoreDimension, str] = {
    "taste_score": rf"lezzetli|(?:lezzet(?:i)?|tadı|yemekleri|yemeği){QUALIFIER_PREFIX}(?:{FAVORABLE})",
    "price_score": (
        rf"(?:fiyatı|fiyatları){QUALIFIER_PREFIX}(?:uygun|makul|iyi|güzel)|(?:uygun|düşük)\s+fiyatlı|"
        r"ucuz|hesaplı|bütçe dostu|fiyat[\s-]+performans(?:ı)?\s+(?:çok\s+)?iyi|"
        r"(?:çok\s+)?pahalı\s+olmasın"
    ),
    "atmosphere_score": (
        rf"temiz|rahat|ferah|(?:ortamı|mekanı|mekânı|ambiyansı){QUALIFIER_PREFIX}(?:{FAVORABLE})"
    ),
    "location_score": (
        rf"merkezi|kolay ulaşılır|(?:konumu|lokasyonu){QUALIFIER_PREFIX}(?:{FAVORABLE})|"
        r"ulaşımı\s+(?:çok\s+)?kolay|erişimi\s+(?:çok\s+)?rahat"
    ),
}
POSITIVE = {
    dimension: _pattern(
        rf"(?<!\w)(?:çok\s+|gayet\s+|oldukça\s+)?(?:{term})(?!\w)"
        r"(?!\s+(?:değil\w*|olma(?:yan|sın|malı)|istemiyorum)\b)"
    )
    for dimension, term in TERMS.items()
}
STRONG = _pattern(r"\b(?:çok|gayet|oldukça)\b")
ADDITIVE = _pattern(r"\b(?:d[ae]\s+(?:çok\s+)?(?:iyi|güzel|uygun|kolay)|bir de|ayrıca|üstüne)\b")
COMFORT_PURPOSE_BEFORE = _pattern(r"\biçin\s*$")
COMFORT_PURPOSE_AFTER = _pattern(r"\s+(?:çalış\w*|otur\w*|erişim\w*|ulaş\w*)\b")
PREFERENCE_TERMS: dict[str, ScoreDimension] = {
    "lezzet": "taste_score", "tat": "taste_score", "fiyat": "price_score", "butce": "price_score",
    "ortam": "atmosphere_score", "ambiyans": "atmosphere_score", "konum": "location_score",
    "ulasim": "location_score",
}


PREFERENCE_NAME = rf"({'|'.join(PREFERENCE_TERMS)})(?:ı|i|u)?"
PREFERENCE_CONFIRMATION = _pattern(
    rf"(?:sadece|yalnız(?:ca)?)\s+{PREFERENCE_NAME}(?:\s+önemli)?"
    rf"|{PREFERENCE_NAME}\s+(?:yeter|dışında\s+fark\s+etmez)"
    rf"|(?:başka\s+(?:kriter|öncelik|tercih)(?:im)?\s+yok|fark\s+etmez)(?:\s*[,;]\s*{PREFERENCE_NAME})?"
    r"|fark\s+etmez\s*[,;]?\s+uygun\s+olsun"
)


SHORT_PREFERENCE = _pattern(
    r"(lezzet|fiyat|ortam|konum)(?:ı|i|u)?(?:\s+(?:da|de)\s+önemli)?"
)


TURKISH_NUMBERS = {
    word.translate(TURKISH_SPELLING): value
    for value, word in enumerate(("sıfır", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz", "on"))
}
NUMBER_WORD = "|".join(TURKISH_NUMBERS)
SCORE_NUMBER = rf"(?:[+-]?\d+(?:[.,]\d+)?|(?:eksi\s+)?(?:{NUMBER_WORD})(?:\s+buçuk)?)"
MINIMUM_SUFFIX = r"(?:\s*\+(?!\w)|\s+(?:ve\s+)?(?:üstü|üzeri)\b)"
NUMERIC_PREFERENCE = _pattern(
    rf"\b(?P<dimension>lezzet|fiyat|ortam|konum)(?:ı|i|u)?\s+(?:puanı\s+)?(?:d[ae]\s+)?"
    rf"(?:(?:en\s+az|minimum)\s+(?P<prefixed>{SCORE_NUMBER})(?!\w|[.,]\d)(?:\s+puan\b)?{MINIMUM_SUFFIX}?"
    rf"|(?P<suffixed>{SCORE_NUMBER})(?:['’](?:n?[ıiuü]n))?(?:\s+puan\b)?{MINIMUM_SUFFIX}"
    rf"|(?P<exact>{SCORE_NUMBER})(?:\s+puan\b)?\s+olan(?:lar)?\b)"
)
BARE_PRICE = _pattern(rf"fiyatı\s+({SCORE_NUMBER})(?:\s+puan)?")
BARE_MINIMUM = _pattern(rf"(?:en\s+az|minimum)\s+({SCORE_NUMBER})(?:\s+puan)?")


class InvalidScoreFilter(ValueError):
    pass


def _numeric_score(token: str) -> float:
    words = token.split()
    negative = words[0] == "eksi"
    if negative:
        words = words[1:]
    if words[0] in TURKISH_NUMBERS:
        score = Decimal(TURKISH_NUMBERS[words[0]])
        if len(words) > 1:
            score += Decimal("0.5")
        if negative:
            score = -score
    else:
        score = Decimal(token.replace(",", "."))
    if score not in VALID_SCORES:
        raise InvalidScoreFilter("Puanı 1 ile 5 arasında 0,5 adımlarla belirtir misin? Örneğin 3,5 veya 4.")
    return float(score)


def standalone_minimum(text: str) -> float | None:
    match = BARE_MINIMUM.fullmatch(text.translate(TURKISH_SPELLING).rstrip(" .?!"))
    return _numeric_score(match[1]) if match else None


def short_preference(text: str) -> ScoreDimension | None:
    spelling = text.translate(TURKISH_SPELLING)
    match = SHORT_PREFERENCE.fullmatch(" ".join(spelling.strip(" .?!").split()))
    return PREFERENCE_TERMS[match[1]] if match else None


@dataclass(frozen=True)
class PreferenceIntent:
    minimums: dict[ScoreDimension, float]
    explicit: bool
    exact: frozenset[ScoreDimension]
    spans: list[tuple[int, int]]
    additive: bool
    confirmed: bool
    only: ScoreDimension | None

    def confirms(self, minimums: dict[ScoreDimension, float]) -> bool:
        return self.confirmed and len(minimums) == 1 and (self.only is None or self.only in minimums)


def score_intent(text: str) -> PreferenceIntent:
    # Single-character substitutions preserve the spans used to mask the original text.
    text = text.translate(TURKISH_SPELLING)
    minimums = {}
    spans = []
    additive = bool(ADDITIVE.search(text))
    matches = [(dimension, match) for dimension, pattern in POSITIVE.items() for match in pattern.finditer(text)]
    matches.sort(key=lambda item: (item[1].start(), -len(item[1][0])))
    for dimension, match in matches:
        if spans and match.start() < spans[-1][1]:
            continue
        # Keep use-specific comfort in the semantic query.
        if dimension == "atmosphere_score" and (
            COMFORT_PURPOSE_BEFORE.search(text[:match.start()])
            or COMFORT_PURPOSE_AFTER.match(text, match.end())
        ):
            continue
        # "Çok pahalı olmasın" allows a moderate price.
        strong = STRONG.search(match[0]) and not match[0].endswith("pahali olmasin")
        minimums[dimension] = max(minimums.get(dimension, 0), 4 if strong else 3)
        spans.append(match.span())
        additive = additive or match["additive"] is not None
    explicit: dict[ScoreDimension, float] = {}
    exact = set()
    for match in NUMERIC_PREFERENCE.finditer(text):
        dimension = PREFERENCE_TERMS[match["dimension"]]
        score = _numeric_score(match["prefixed"] or match["suffixed"] or match["exact"])
        if match["exact"]:
            explicit[dimension] = score
            exact.add(dimension)
        elif dimension not in exact:
            explicit[dimension] = max(explicit.get(dimension, 0), score)
        spans.append(match.span())
    shorthand_price = BARE_PRICE.fullmatch(text.rstrip(" .?!"))
    if shorthand_price:
        explicit["price_score"] = _numeric_score(shorthand_price[1])
        exact.add("price_score")
        spans.append(shorthand_price.span())
    confirmation = PREFERENCE_CONFIRMATION.fullmatch(text.strip(" .?!"))
    name = next((group for group in confirmation.groups() if group), None) if confirmation else None
    return PreferenceIntent(
        minimums | explicit, bool(explicit), frozenset(exact), spans, additive,
        confirmation is not None, PREFERENCE_TERMS[name] if name else None,
    )
