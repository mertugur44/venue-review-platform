import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.preferences import PREFERENCE_CONFIRMATION, PREFERENCE_TERMS, TURKISH_SPELLING
from app.categories import TURKISH_LOWER, category_key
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
    "adresini": "address", "adres": "address", "adresleri": "address", "adreslerini": "address",
    "adresi": "address", "adresi ne": "address",
    "puani": "rating", "genel puani": "rating", "tadimetre puani": "rating",
}
ATTRIBUTE_SUFFIX = re.compile(
    r"(?:^| )(?P<term>" + "|".join(sorted(ATTRIBUTE_WORDS, key=len, reverse=True))
    + r")(?: d[ae])?(?: (?P<question>nasil|ne durumda|ne kadar|kac|nedir|"
    r"(?:uygun|makul|iyi|guzel|yuksek|dusuk|pahali|ucuz|basarili) m[ui]|(?:yaz|paylas|ver|goster)(?:abilir|ebilir|ir|ur) misin))?$"
)
ATTRIBUTE_CONNECTIVE = re.compile(r"^(?:(?:peki|ya|bir de|ayrica) )+")
ATTRIBUTE_REFERENCE = re.compile(
    r"(?:bu |o )?(?:onerdiklerin|gosterdiklerin)(?:in)?|"
    r"(?:bu|su|o)(?:nun|nlar|nlarin)?|(?:bur|sur|or)(?:asi|anin)|"
    r"(?:bu|su|o) (?:(?:iki|uc) )?(?:mek[aâ]n|yer)(?:in|i|l[ae]r(?:in|i)?)?"
)
LOOKUP_PREFIX = re.compile(r"^(?:mekan|yer) +")
LOOKUP_SUFFIX = re.compile(r" (?:hakkinda bilgi(?: ver)?|neresi|goster)$")
ALTERNATIVE_PREFIX = re.compile(
    r"^(?:(?:peki|ya|bir de|ayrıca|ayrica|aynı (?:şart|koşul|ölçüt|kriter)l[ae]r(?:l[ae]|d[ae]))[\s,]+)*"
    r"(?:başka|baska|farklı|farkli|diğer|diger|alternatif|daha fazla|(?:daha önce )?(?:göstermediğin|önermediğin))"
    r"(?:\s+bir\b)?(?:[\s,]+|$)", re.IGNORECASE,
)


NAME_CASE_SUFFIX = re.compile(r"['’](?:[yn]?[aeıiuü]|n?[ıiuü]n|n?[dt][ae](?:n|ki)?)\b", re.IGNORECASE)


def strip_name_case(text: str) -> str:
    return NAME_CASE_SUFFIX.sub("", text)


def _question_key(message: str) -> str:
    return name_key(strip_name_case(message))


def attribute_question(
    db: Session, message: str, reference_ids: list[int],
) -> tuple[list[int], str] | None:
    key = _question_key(message)
    text = ATTRIBUTE_CONNECTIVE.sub("", key)
    text = re.sub(r"\btam (?=adres)", "", text)
    match = ATTRIBUTE_SUFFIX.search(text)
    if not match:
        return None
    subject = text[:match.start()]
    term, question = match.groups()
    explicit = question or term in {"nerede", "temiz mi", "adresi ne"} or message.endswith("?")
    if not subject or ATTRIBUTE_REFERENCE.fullmatch(subject):
        if subject or explicit or reference_ids:
            return reference_ids, ATTRIBUTE_WORDS[term]
        return None
    if PREFERENCE_CONFIRMATION.fullmatch(message.translate(TURKISH_LOWER).lower().rstrip(" .?!").translate(TURKISH_SPELLING)):
        return None
    ids = find_public_venue(db, subject)
    if explicit or ids is not None:
        return ids or [], ATTRIBUTE_WORDS[term]
    return None


def score_question(db: Session, message: str, reference_ids: list[int]) -> tuple[list[int], list[ScoreDimension]] | None:
    """Resolve named subjects independently of the word order of a score question."""
    text = _question_key(message)
    if not re.search(r"\bpuan\w*\b", text) or not (
        message.rstrip().endswith("?") or re.search(r"\b(?:hangisi\w*|kac|nedir|karsilastir\w*)\b", text)
    ):
        return None
    dimensions = list(dict.fromkeys(
        dimension for term, dimension in PREFERENCE_TERMS.items()
        if re.search(rf"\b{term}(?:i|u)?\b", text)
    ))
    if not dimensions:
        return None
    rows = public_venue_names(db)
    matches = {}
    for identifier, title, key in rows:
        name = name_key(title)
        if match := re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text):
            matches.setdefault(match.span(), {})[key] = identifier
    subjects = []
    end = 0
    for (start, stop), venues in sorted(matches.items(), key=lambda item: (item[0][0], -item[0][1])):
        if start < end:
            continue
        if len(venues) != 1:
            return [], dimensions
        subjects.extend(venues.values())
        end = stop
    if subjects:
        return list(dict.fromkeys(subjects)), dimensions
    if re.search(r"\bhangisi\w*\b", text):
        return (reference_ids if len(reference_ids) > 1 else []), dimensions
    if re.search(rf"\b(?:{ATTRIBUTE_REFERENCE.pattern})\b", text):
        return reference_ids, dimensions
    return None


def catalogue_name(message: str) -> str:
    return LOOKUP_SUFFIX.sub("", LOOKUP_PREFIX.sub("", _question_key(message)))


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
    match = match_public_venue(db, name)
    return match[1] if match else None


def public_venue_names(db: Session):
    return db.execute(
        select(Place.id, Place.name, physical_venue_key).where(*public_fields).order_by(Place.id)
    ).all()


def match_public_venue(db: Session, name: str) -> tuple[int, list[int]] | None:
    return match_venue_names(public_venue_names(db), name)


def match_venue_names(rows, name: str) -> tuple[int, list[int]] | None:
    """Return the best match tier and its evaluations, or an empty list on ambiguity."""
    terms = name.split()
    if not terms:
        return None
    allow_partial = len(terms) <= 7 and len(name) >= 3
    matches: dict[int, dict[int, list[int]]] = {}
    for evaluation_id, title, venue_key in rows:
        key = name_key(title)
        if key == name:
            rank = 0
        elif not allow_partial:
            continue
        elif f" {name} " in f" {key} ":
            rank = 1
        elif len(terms) >= 2 and len(name) >= 8 and _one_typo(name, " ".join(key.split()[:len(terms)])):
            rank = 2
        else:
            continue
        matches.setdefault(rank, {}).setdefault(venue_key, []).append(evaluation_id)
    if not matches:
        return None
    rank = min(matches)
    best = matches[rank]
    return rank, next(iter(best.values())) if len(best) == 1 else []
