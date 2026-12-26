import re
from collections.abc import Iterator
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
RANKING = _pattern(
    r"\b(?:en\s+(?:iyi(?:\s+puanlı)?|yüksek\s+(?:genel\s+)?puan(?:lı|ı)?(?:\s+alan)?|çok\s+puan\s+alan)"
    r"|(?:genel\s+)?puanı\s+en\s+yüksek)\b"
)
PRICE_COMPARISON = _pattern(
    r"\b(?:biraz\s+)?daha\s+(?:ucuz|hesaplı|uygun\s+fiyatlı|ekonomik)(?:s?[ıiuü]|[ae])?\b"
)
STRONG = _pattern(r"\b(?:çok|gayet|oldukça)\b")
ADDITIVE = _pattern(r"\b(?:d[ae]\s+(?:çok\s+)?(?:iyi|güzel|uygun|kolay)|bir de|ayrıca|üstüne)\b")
COMFORT_PURPOSE_BEFORE = _pattern(r"\biçin\s*$")
COMFORT_PURPOSE_AFTER = _pattern(r"\s+(?:çalış\w*|otur\w*|erişim\w*|ulaş\w*)\b")
PREFERENCE_TERMS: dict[str, ScoreDimension] = {
    "lezzet": "taste_score", "tat": "taste_score", "fiyat": "price_score", "butce": "price_score",
    "ortam": "atmosphere_score", "ambiyans": "atmosphere_score", "konum": "location_score",
    "ulasim": "location_score",
}


SCORE_COMPARISON = _pattern(
    rf"\b(?:hangisi(?:nin)?|hangisinde)\s+(?P<dimension>{'|'.join(PREFERENCE_TERMS)})"
    r"(?:ı|i|u)?\s+puanı\s+(?:daha\s+)?(?:yüksek|iyi)\b"
)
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
TURKISH_NUMBERS.update(zip(
    ("yirmi", "otuz", "kirk", "elli", "altmis", "yetmis", "seksen", "doksan", "yuz"), range(20, 101, 10), strict=True,
))
NUMBER_WORD = "|".join(TURKISH_NUMBERS)
SCORE_NUMBER = rf"(?:[+-]?\d+(?:[.,]\d+)?|(?:eksi\s+)?(?:{NUMBER_WORD})(?:\s+buçuk)?)"
MINIMUM_SUFFIX = r"(?:\s*\+(?!\w)|\s+(?:ve\s+)?(?:üstü|üzeri)\b|\s+veya\s+(?:daha\s+)?yüksek\b)"
SCORE_BOUNDARY = r"(?!\w|[.,]\d|\s*[/％%]|\s+üzerinden\b|\s*(?:[-–—]|\b(?:ile|ila)\b)\s*\d)"
NUMERIC_PREFERENCE = _pattern(
    rf"\b(?P<dimension>lezzet|fiyat|ortam|konum)(?:ı|i|u)?\s+(?:puanı\s+)?(?:d[ae]\s+)?"
    rf"(?:(?:en\s+az|minimum)\s+(?P<prefixed>{SCORE_NUMBER}){SCORE_BOUNDARY}(?:\s+puan\b)?{MINIMUM_SUFFIX}?"
    rf"|(?P<suffixed>{SCORE_NUMBER})(?:['’](?:n?[ıiuü]n))?(?:\s+puan\b)?{MINIMUM_SUFFIX}"
    rf"|(?P<exact>{SCORE_NUMBER})(?:\s+puan\b)?\s+(?:olan(?:lar)?|olsun)\b)"
)
BARE_PRICE = _pattern(rf"fiyatı\s+({SCORE_NUMBER})(?:\s+puan)?")
BARE_MINIMUM = _pattern(rf"(?:en\s+az|minimum)\s+({SCORE_NUMBER})(?:\s+puan)?")
RATING_NAME = r"(?:genel\s+)?(?:puanı|derecelendirmesi)\b"
RATING_UNIT = r"(?:genel\s+)?puan(?:lı|lık|ın|ının|dan)?\b"
RATING_NUMBER = rf"({SCORE_NUMBER}){SCORE_BOUNDARY}"
HIGH_RATING = re.compile(r"\b(?:puanı|derecelendirmesi)\s+(?:çok\s+)?yüksek\b(?!\s+değil\w*)")
RATING_TERM = rf"(?:{RATING_UNIT}|puan(?:ı|ları|lama(?:sı)?)|derecelendirme(?:si)?)\b"
RATING_COMPARISON = r"(?:en\s+(?:az|fazla|çok)|minimum|maksimum|yaklaşık)\b"
RATING_TOKEN = _pattern(
    rf"(?P<label>\b{RATING_TERM})"
    r"|(?P<dimension>\b(?:lezzet|fiyat|ortam|konum)(?:ı|i|u)?\b)"
    r"|(?P<additive>\bbir\s+de\b)"
    rf"|(?P<number>(?<!\w)(?:{SCORE_NUMBER}|[.,]\d+)(?!\w|[.,]\d))"
    r"|(?P<scale>\büzerinden\b|/|[%％])"
    rf"|(?P<operator>{RATING_COMPARISON}|[<>=≤≥:+–—-]|\b(?:ile|ila|veya|yahut|ya\s+da)\b)"
    r"|(?P<qualifier>\b(?:arası\w*|civarı|üstü\w*|üzeri\w*|altı\w*|düşük|yüksek|fazla|iyi|kötü|"
    r"az|değil\w*|olma(?:yan\w*|sın|malı))\b)"
    r"|(?P<case>['’](?:[dt][ae]n|n?[ıiuü]n)\b)"
    r"|(?P<connector>\b(?:ve|ama|çok|olan\w*|olsun|da|de)\b)"
)


def _rating_groups(text: str) -> Iterator[list[re.Match[str]]]:
    group = []
    end = 0
    for token in RATING_TOKEN.finditer(text.translate(TURKISH_SPELLING)):
        gap = text[end:token.start()]
        continuation = not gap.strip() or (gap.strip() == "," and token.lastgroup == "operator")
        # A following quantity belongs to another expression unless an operator joins it.
        if token.lastgroup == "number" and group:
            previous = group[-1]
            if previous.lastgroup == "qualifier" or previous[0].startswith(("olan", "olsun")):
                continuation = False
            elif previous.lastgroup in {"number", "label"} and token[0] != "alti":
                if not (previous.lastgroup == "number" and token[0].startswith("-")):
                    continuation &= not any(item.lastgroup == "number" for item in group)
        if group and not continuation:
            yield group
            group = []
        group.append(token)
        end = token.end()
    if group:
        yield group


def _overall_threshold(prefix: str, suffix: str) -> re.Pattern[str]:
    return _pattern(
        rf"\b{RATING_NAME}\s+(?:{prefix})\s+{RATING_NUMBER}(?:\s+{RATING_UNIT})?"
        rf"|\b(?:{prefix})\s+{RATING_NUMBER}\s+{RATING_UNIT}"
        rf"|\b{RATING_NAME}\s+{RATING_NUMBER}{suffix}"
        rf"|(?<!\w){RATING_NUMBER}\s+{RATING_UNIT}{suffix}"
        rf"|(?<!\w){RATING_NUMBER}{suffix}\s+{RATING_UNIT}"
    )


OVERALL_MINIMUM = _overall_threshold(r"en\s+az|minimum", MINIMUM_SUFFIX)
class InvalidScoreFilter(ValueError):
    pass


def _parse_score(token: str) -> Decimal:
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
    return score


def _validate_dimension_score(score: Decimal) -> None:
    if score not in VALID_SCORES:
        raise InvalidScoreFilter("Puanı 1 ile 5 arasında 0,5 adımlarla belirtir misin? Örneğin 3,5 veya 4.")


def _numeric_score(token: str) -> float:
    score = _parse_score(token)
    _validate_dimension_score(score)
    return float(score)


def mask_score_spans(text: str, spans: list[tuple[int, int]]) -> str:
    # Dimension scores can also contain an overall-rating phrase.
    masked = list(text)
    for start, end in spans:
        masked[start:end] = " " * (end - start)
    return "".join(masked)


def validate_rating_thresholds(text: str) -> bool:
    """Validate every operand, then require the supported parser to consume the constraint."""
    unresolved = False
    groups = []
    for group in _rating_groups(text):
        kinds = {token.lastgroup for token in group}
        operators = kinds & {"operator", "qualifier", "scale"}
        if ("label" in kinds and (operators or "number" in kinds)) or (
            "dimension" in kinds and "number" in kinds and operators
        ) or any(token[0] == "uzerinden" for token in group):
            groups.append(group)
    # Scale operands must be kept together so an alternate scale is never read as a five-point score.
    scale_spans = []
    for group in groups:
        dimension = any(token.lastgroup == "dimension" for token in group)
        numbers = {}
        for index, token in enumerate(group):
            if token.lastgroup == "number":
                # The same word means a number in "puanı altı" and a bound in "dört ve altı".
                if token[0] == "alti" and (
                    index - 1 in numbers or (index - 2 in numbers and group[index - 1][0] == "ve")
                ):
                    continue
                value = _parse_score(token[0])
                # A hyphen joining two values is a range delimiter, even with a space before it.
                numbers[index] = abs(value) if index - 1 in numbers and token[0].startswith("-") else value

        scaled = set()
        declared_scales = set()
        for index, token in enumerate(group):
            if token.lastgroup != "scale":
                continue
            unresolved = True
            scale_spans.append((group[0].start(), group[-1].end()))
            if token[0] in {"%", "％"}:
                neighbors = numbers.keys() & {index - 1, index + 1}
                scaled.update(neighbors)
                for neighbor in neighbors:
                    _validate_rating_range(numbers[neighbor], Decimal(100))
                continue

            left = max((pos for pos in numbers if pos < index), default=None)
            right = min((pos for pos in numbers if pos > index), default=None)
            scaled.update(pos for pos in (left, right) if pos is not None)
            if left is not None and right is not None:
                first, second = numbers[left], numbers[right]
                score, scale = (second, first) if token[0] == "uzerinden" else (first, second)
                _validate_rating_range(score, scale)
                declared_scales.add(scale)
        for index, value in numbers.items():
            if index in scaled:
                continue
            if len(declared_scales) == 1:
                _validate_rating_range(value, next(iter(declared_scales)))
            elif dimension:
                _validate_dimension_score(value)
            else:
                _validate_rating_range(value)

    unscaled = mask_score_spans(text, scale_spans)
    intent = score_intent(unscaled)
    overall_text = mask_score_spans(unscaled, intent.spans)
    _, minimum_spans = overall_minimum(overall_text)
    if standalone_minimum(text) is not None:
        return unresolved
    consumed = intent.spans + minimum_spans + [match.span() for match in HIGH_RATING.finditer(overall_text)]
    return unresolved or any(
        token.lastgroup not in {"connector", "additive"}
        and not any(start <= token.start() and token.end() <= end for start, end in consumed)
        for group in groups
        for token in group
    )


def _validate_rating_range(score: Decimal, scale: Decimal = Decimal(5)) -> None:
    if not 1 <= score <= scale:
        if scale == 5:
            raise InvalidScoreFilter("Genel puanı 1 ile 5 arasında belirtir misin? Örneğin 4 veya 4,5.")
        raise InvalidScoreFilter("Puanı belirttiğin ölçeğin geçerli aralığında belirtir misin?")


def _checked_ratings(pattern: re.Pattern[str], text: str) -> list[tuple[Decimal, tuple[int, int]]]:
    ratings = []
    for match in pattern.finditer(text.translate(TURKISH_SPELLING)):
        score = _parse_score(next(group for group in match.groups() if group is not None))
        _validate_rating_range(score)
        ratings.append((score, match.span()))
    return ratings


def overall_minimum(text: str) -> tuple[Decimal | None, list[tuple[int, int]]]:
    ratings = _checked_ratings(OVERALL_MINIMUM, text)
    return max((score for score, _ in ratings), default=None), [span for _, span in ratings]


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
