import logging
import os
import re
from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal
from itertools import zip_longest
from math import fsum
from threading import BoundedSemaphore
from time import perf_counter

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.assistant.catalogue import (
    ALTERNATIVE_PREFIX, attribute_question, catalogue_name, match_public_venue, name_key, score_question,
)
from app.assistant.context import (
    SearchContext, comparison_names, follow_up_comparison_criteria, pending_preference, resolve_context,
    resolve_public_comparison, structured_comparison, structured_multi_search,
)
from app.assistant.generation import generate_plan, render_answer, review_quote
from app.assistant.intent import apply_search_intent, interpret
from app.assistant.preferences import (
    LABELS, PREFERENCE_TERMS, PRICE_COMPARISON, RANKING, SCORE_COMPARISON, TURKISH_SPELLING,
    mask_score_spans, score_intent, short_preference, validate_rating_thresholds,
)
from app.assistant.schemas import (
    MAX_ANSWER_LENGTH, MAX_SEEN_VENUES, MAX_SNIPPET_LENGTH, MAX_SOURCES, ActiveSearch, ChatRequest, ChatResult,
    ConversationState, HistoryTurn, NoEvidence, Retrieved, SourceCard,
)
from app.categories import TURKISH_LOWER, category_key
from app.models import Photo, Place
from app.photo_storage import is_managed, managed_photo_url
from app.place_queries import physical_venue_key, place_filter_conditions, public_fields
from app.places import public_router
from app.rag.embeddings import EmbeddingLoader, EmbeddingProvider, normalize_embedding
from app.rag.providers.llm.interface import GenerationLoader, GenerationSettings
from app.rag.repository import (
    PlaceEvidence, live_place_sources, metadata_place_sources, revalidate_place_sources, search_chunks,
    sibling_evaluation_ids,
)
from app.rag.service import embed_search_query
from app.schemas import PhotoUrl
from app.venue_scores import SCORE_DIMENSIONS, ScoreDimension


logger = logging.getLogger(__name__)
inference_slot = BoundedSemaphore(1)
photo_url = TypeAdapter(PhotoUrl)
DEFAULT_MAX_DISTANCE = 0.48
MIN_DISTANCE_GAP = 0.035
BOOKING = re.compile(r"\b(?:rezervasyon|ayirt\w*)\b")
MENU_PRICE = re.compile(
    r"\b(?:tl|lira|tutar\w*|hesap|menu\w*)\b.*\b(?:tl|lira|tutar\w*|hesap|fiyat\w*|menu\w*)\b"
    r"|\b(?:kac (?:tl|lira)|ne kadar oder\w*)\b"
)
REVIEW_MENTION = re.compile(r"\b(?:yorum|degerlendirme)\w*\b.*\b(?:bahsed\w*|soz edil\w*|gec\w*)\b")
QUOTE_REQUEST = re.compile(r"\b(?:yorum|degerlendirme)\w*\b.*\b(?:alinti\w*|aynen|aktar\w*)\b")
RANK_COUNT = re.compile(r"\b(?P<count>iki|uc|2|3)\s+(?:farkli\s+)?(?:mek[aâ]n|yer)\w*\b")
UNAVAILABLE_FACT = re.compile(
    r"\b(?:acilis|kapanis|calisma saatleri|saat kacta|alerjen\w*|icerik listesi|malzeme listesi)\b"
    r"|\b(?:acik|kapali)\s+(?:mi|olup|oldu\w*)\b"
)
REVIEW_REFERENCE = re.compile(r"\b(?:yorum\w*|degerlendirme\w*|yazil\w*)\b")
REVIEW_REQUEST = re.compile(
    r"\b(?:mekan|yer|yemek|yemegi|yiyebilirim|icebilecegim|oner\w*|ariyorum)\b"
)
REVIEW_FILLER = re.compile(
    r"\b(?:bir|bi|olan|mekan\w*|yer\w*|yemek\w*|yemegi|yiyebilirim|icebilecegim|oner\w*|ariyorum|"
    r"istiyorum|nerede|aksam|ogle|sabah|kahvalti|icin|var|mi|misin|misi[nz]|olur|bul\w*)\b"
)
SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+")
CLEANLINESS_CONTENT = r"\m(?:temiz|hijyen|kirli|pis\M)"
CLEANLINESS_MENTION = re.compile(CLEANLINESS_CONTENT.replace(r"\m", r"\b").replace(r"\M", r"\b"), re.IGNORECASE)
CARD_SOURCE_TYPES = {"short_review": "short_review", "body": "historical_review", "metadata": "venue_metadata"}
SCORE_PHRASES: dict[ScoreDimension, tuple[str, str]] = {
    "taste_score": ("lezzeti iyi", "lezzeti çok iyi"),
    "price_score": ("fiyatı uygun", "fiyatı çok uygun"),
    "atmosphere_score": ("ortamı iyi", "ortamı çok iyi"),
    "location_score": ("konumu iyi", "konumu çok iyi"),
}
CATEGORY_NOUNS = {
    "pizza": "pizzacı", "hamburger": "hamburgerci", "cafe": "kafe", "restoran": "restoran",
    "firin": "fırın", "pide": "pideci", "kebap": "kebapçı", "döner": "dönerci",
    "esnaf lokantasi": "esnaf lokantası",
}


class AssistantUnavailable(RuntimeError):
    pass


def _has_candidates(db: Session, context: SearchContext) -> bool:
    candidates = select(Place.id).where(*public_fields, *place_filter_conditions(**context.scope))
    return bool(db.scalar(select(candidates.exists())))


def _cover_photos(db: Session, place_ids: list[int]) -> dict[int, str]:
    photos = db.scalars(
        select(Photo).join(Place).where(Photo.place_id.in_(place_ids), *public_fields)
        .order_by(Photo.place_id, Photo.position, Photo.id)
    )
    covers = {}
    for photo in photos:
        if photo.place_id in covers:
            continue
        if is_managed(photo.storage_key):
            url = managed_photo_url(public_router.prefix, photo.place_id, photo.id)
        else:
            try:
                url = str(photo_url.validate_python(photo.url))
            except ValidationError:
                continue
        covers[photo.place_id] = url
    return covers


def _reason_excerpt(
    db: Session, provider: EmbeddingProvider, evidence: PlaceEvidence, query: Sequence[float],
    *, original_question: str | None,
) -> PlaceEvidence:
    try:
        if original_question is not None:
            db.rollback()
            query = embed_search_query(provider, original_question)
        query = normalize_embedding(query)
        chunks = search_chunks(
            db, query, model_id=provider.model_id, place_ids=[evidence.place_id], limit=None,
            max_content_length=MAX_SNIPPET_LENGTH,
        )
        if not chunks:
            return evidence
        excerpts = [(chunk, sentence) for chunk in chunks for sentence in SENTENCE_BREAK.split(chunk.content) if sentence]
        db.rollback()
        vectors = provider.embed_documents([sentence for _, sentence in excerpts])
        ranked = zip(excerpts, vectors, strict=True)
        (chunk, sentence), _ = max(
            ranked, key=lambda row: fsum(a * b for a, b in zip(query, normalize_embedding(row[1]), strict=True)),
        )
        return replace(chunk, content=sentence)
    except SQLAlchemyError:
        raise
    except Exception as exc:
        logger.warning("Assistant reason excerpt selection failed kind=%s", type(exc).__name__)
        return evidence


def _with_support(primary: PlaceEvidence, reviews: Sequence[PlaceEvidence]) -> PlaceEvidence:
    seen = {" ".join(primary.content.translate(TURKISH_LOWER).casefold().split())}
    supporting = []
    for review in reviews:
        text = " ".join(review.content.translate(TURKISH_LOWER).casefold().split())
        if review.venue_key == primary.venue_key and text not in seen:
            supporting.append(review)
            seen.add(text)
            if len(supporting) == MAX_SOURCES - 1:
                break
    return replace(primary, supporting_reviews=tuple(supporting))


def _live_support(db: Session, primary: PlaceEvidence, context: SearchContext) -> PlaceEvidence:
    ids = sibling_evaluation_ids(db, primary)
    if not ids:
        return primary
    reviews = live_place_sources(
        db, **replace(context, place_ids=ids).scope, limit=MAX_SOURCES - 1,
        max_content_length=MAX_SNIPPET_LENGTH, allow_review_prefix=True, distinct_venues=False,
    )
    return _with_support(primary, reviews)


def _revalidate_evidence(
    db: Session, evidence: Sequence[PlaceEvidence], context: SearchContext,
) -> list[PlaceEvidence]:
    if not evidence:
        return []
    def key(item: PlaceEvidence):
        return item.venue_key, item.place_id, item.review_id, item.content

    snapshots = [review for item in evidence for review in (item, *item.supporting_reviews)]
    current = {
        key(item): item for item in revalidate_place_sources(
            db, snapshots, district=context.district, category=context.category,
            min_rating=context.min_rating, score_filters=context.score_filters, exact_scores=context.exact_scores,
            excluded_categories=context.excluded_categories, excluded_districts=context.excluded_districts,
            excluded_venue_keys=context.excluded_venue_keys,
        )
    }
    return [
        _with_support(primary, [current[key(review)] for review in item.supporting_reviews if key(review) in current])
        for item in evidence if (primary := current.get(key(item))) is not None
    ]


def _semantic_evidence(db: Session, loader: EmbeddingLoader, context: SearchContext) -> list[PlaceEvidence]:
    if not inference_slot.acquire(blocking=False):
        raise AssistantUnavailable("inference_busy")
    start = perf_counter()
    try:
        try:
            provider = loader()
            cutoff = float(os.getenv("RAG_ASSISTANT_MAX_DISTANCE", str(DEFAULT_MAX_DISTANCE)))
            if not 0 <= cutoff < 1:
                raise ValueError("The assistant distance cutoff must be in [0, 1)")
        except Exception as exc:
            raise AssistantUnavailable("embedding_setup") from exc
        try:
            query = embed_search_query(provider, context.query)
            hits = search_chunks(
                db, query, model_id=provider.model_id, **context.scope, limit=2,
                distinct_places=True, max_content_length=MAX_SNIPPET_LENGTH,
            )
        except Exception as exc:
            raise AssistantUnavailable("semantic_retrieval") from exc
        logger.info("Assistant semantic search model=%s candidates=%d ms=%.1f",
                    provider.model_id, len(hits), (perf_counter() - start) * 1000)
        if not hits or hits[0].cosine_distance > cutoff:
            logger.info("Assistant semantic search outcome=%s", "empty" if not hits else "distance")
            return []
        # Check the runner-up even when it falls just outside the absolute cutoff.
        if len(hits) == 2 and hits[1].cosine_distance - hits[0].cosine_distance < MIN_DISTANCE_GAP:
            logger.info("Assistant semantic search outcome=ambiguous")
            return []
        best = hits[0]
        if context.wants_reason:
            best = _reason_excerpt(
                db, provider, best, query,
                original_question=context.original_question if context.original_question != context.query else None,
            )
        ids = sibling_evaluation_ids(db, best)
        if ids:
            try:
                supporting = search_chunks(
                    db, query, model_id=provider.model_id, **replace(context, place_ids=ids).scope,
                    limit=None, max_distance=cutoff,
                    distinct_evaluations=True, max_content_length=MAX_SNIPPET_LENGTH,
                )
            except Exception as exc:
                raise AssistantUnavailable("semantic_retrieval") from exc
            best = _with_support(best, supporting)
        return _revalidate_evidence(db, [best], context) if context.wants_reason else [best]
    finally:
        inference_slot.release()


def _no_matching(context: SearchContext, *, alternative: bool = False) -> NoEvidence:
    criteria = [item.value for item in context.applied_filters]
    if context.min_rating is not None:
        criteria.append(f"genel puan en az {context.min_rating:g}".replace(".", ","))
    for dimension, minimum in context.score_filters.items():
        bound = "" if dimension in context.exact_scores else "en az "
        criteria.append(f"{LABELS[dimension].lower()} puanı {bound}{minimum:g}".replace(".", ","))
    for excluded in (context.excluded_districts, context.excluded_categories):
        if excluded:
            criteria.append(f"{', '.join(excluded)} hariç")
    if context.query:
        criteria.append(f"“{context.query}”")
    answer = "Bu ölçütlerle başka bir mekan kalmadı" if alternative else "Bu ölçütlere uygun bir mekan bulamadım"
    if criteria:
        details = " · ".join(criteria)
        if len(details) <= 900:
            answer += f" ({details})"
    answer += "."
    if context.district:
        answer += " İstersen başka ilçelerde de arayabilirim."
    elif context.score_filters or context.min_rating is not None:
        answer += " İstersen puan koşullarını değiştirebiliriz."
    elif context.category:
        answer += " İstersen başka bir kategoriye bakabiliriz."
    else:
        answer += " İstersen farklı bir ilçe veya kategori deneyebiliriz."
    return NoEvidence(
        status="no_matching_venue", answer=answer,
        applied_filters=context.applied_filters,
        score_filters=context.score_filters or None,
        exact_scores=sorted(context.exact_scores) or None,
    )


def _source_cards(db: Session, evidence: Sequence[PlaceEvidence]) -> list[SourceCard]:
    covers = _cover_photos(db, [item.place_id for item in evidence])
    return [
        SourceCard(
            venue_id=item.place_id, name=item.place_name, url=item.place_url, rating=float(item.rating),
            district=item.district, category=item.category, cover_photo_url=covers.get(item.place_id),
            source_type=CARD_SOURCE_TYPES[item.source_field], snippet=item.content,
        )
        for item in evidence
    ]


def _recommendation_answer(context: SearchContext, count: int, *, partial: bool = False) -> str:
    phrases = []
    for dimension, minimum in context.score_filters.items():
        threshold = f"{minimum:g}".replace(".", ",")
        if dimension in context.exact_scores:
            phrases.append(f"{LABELS[dimension].lower()} puanı {threshold}")
        elif minimum < 3:
            phrases.append(f"{LABELS[dimension].lower()} puanı en az {threshold}")
        else:
            standard, strong = SCORE_PHRASES[dimension]
            phrases.append(strong if minimum >= 4 else standard)

    description = ""
    if len(phrases) == 1:
        suffix = "" if not context.exact_scores and context.score_filters.get("price_score", 0) >= 3 else " olan"
        description = f"{phrases[0]}{suffix} "
    elif len(phrases) == 2:
        description = f"hem {phrases[0]} hem de {phrases[1]} olan "
    elif phrases:
        description = f"{', '.join(phrases[:-1])} ve {phrases[-1]} olan "

    noun = CATEGORY_NOUNS.get(category_key(context.category or ""), "yer")
    quantity = "bir" if count == 1 else "birkaç"
    ending = " ama aradığın diğer özellikleri doğrulayamadım." if partial else " 👇"
    return f"Senin için {description}{quantity} {noun} buldum{ending}"


def _metadata_reply(
    db: Session, context: SearchContext, *, max_results: int = MAX_SOURCES, allow_unfiltered: bool = False,
) -> ChatResult | None:
    if not allow_unfiltered and not any((
        context.category, context.district, context.min_rating, context.score_filters,
        context.excluded_categories, context.excluded_districts,
    )):
        return None
    filters = {
        "applied_filters": context.applied_filters, "score_filters": context.score_filters or None,
        "exact_scores": sorted(context.exact_scores) or None,
    }
    grouped = context.confirmed_scores and not (context.category or context.query or context.place_ids)
    limit = 1 if context.query else max_results
    matches = metadata_place_sources(db, **context.scope, limit=limit, group_by_category=grouped)
    if not matches:
        return None
    if context.can_ask_for_preference and len(matches) > 1:
        return NoEvidence(
            status="insufficient_evidence",
            answer=(
                "Birkaç yer buldum. Biraz daha daraltalım mı? "
                "Lezzet, fiyat, ortam, konum, semt veya kategori söyleyebilirsin."
            ),
            **filters,
        )
    if context.wants_reason and context.score_filters:
        reasons = [
            f"{item.place_name} · " + ", ".join(f"{LABELS[key]} {score:g}/5" for key, score in item.scores.items())
            for item in matches
        ]
        answer = "Aradığın puan ölçütlerini karşılıyor.\n" + "\n".join(reasons)
        if context.query:
            answer += " Aradığın diğer özellikleri doğrulayamadım."
    elif context.wants_reason:
        reasons = [f"{item.place_name} · {item.category} · {item.district} · Tadimetre {item.rating:g}/5" for item in matches]
        answer = "Arama ölçütlerinle eşleşiyor.\n" + "\n".join(reasons)
        if context.query:
            answer += " Aradığın diğer özellikleri doğrulayamadım."
    else:
        answer = _recommendation_answer(context, len(matches), partial=bool(context.query))
    return Retrieved(status="retrieval_only", answer=answer, sources=_source_cards(db, matches), **filters)


def _load_generation(loader: GenerationLoader) -> GenerationSettings | None:
    try:
        return loader()
    except Exception as exc:
        logger.warning("Assistant generation unavailable kind=%s", type(exc).__name__)
        return None


def _comparison_sources(
    ids: list[int], metadata: Sequence[PlaceEvidence], reviews: Sequence[PlaceEvidence],
) -> list[PlaceEvidence]:
    by_id = {item.place_id: item for item in [*metadata, *reviews]}
    scores = {item.place_id: item.scores for item in metadata}
    return [replace(by_id[place_id], scores=scores[place_id]) for place_id in ids]


def _comparison_answer(
    evidence: Sequence[PlaceEvidence], *, include_notes: bool, scores_only: bool = False,
    dimensions: Sequence[ScoreDimension] = SCORE_DIMENSIONS,
) -> str:
    def score(value: Decimal) -> str:
        return format(value.normalize(), "f").replace(".", ",")

    lines = [
        f"{index}. {item.place_name} · Tadimetre {score(item.rating)}/5"
        for index, item in enumerate(evidence, start=1)
    ]
    for dimension in dimensions:
        values = [item.scores.get(dimension) for item in evidence]
        known = [value for value in values if value is not None]
        if len(known) != len(values):
            difference = "karşılaştırılamıyor"
        elif len(set(known)) == 1:
            difference = "eşit"
        else:
            highest = max(known)
            leaders = " ve ".join(f"{index}." for index, value in enumerate(values, start=1) if value == highest)
            difference = f"{leaders} mekan önde"
        displayed = " / ".join("—" if value is None else score(value) for value in values)
        lines.append(f"{LABELS[dimension]} {displayed} ({difference})")
    if scores_only:
        return "\n".join(lines)
    # Give each venue its first note before spending the remaining space on other reviewers.
    notes = [[review for review in (item, *item.supporting_reviews) if review.content] for item in evidence]
    for index, reviews in enumerate(notes, start=1):
        if not reviews:
            lines.append(f"{index}. mekan için doğrulanmış değerlendirme yok.")
    if include_notes:
        length = sum(len(line) + 1 for line in lines)
        for group in zip_longest(*notes):
            for index, review in enumerate(group, start=1):
                if review is None:
                    continue
                sentence = SENTENCE_BREAK.split(review.content.strip(), maxsplit=1)[0]
                line = f"{index}. not · {review_quote(review, sentence, max_length=64)}"
                if length + len(line) <= MAX_ANSWER_LENGTH:
                    lines.append(line)
                    length += len(line) + 1
    return "\n".join(lines)


def _compare_places(
    db: Session, question: str, context: SearchContext, settings: GenerationSettings | None, count: int,
    *, require_all: bool = True,
) -> ChatResult:
    if context.place_ids == []:
        return _no_matching(context)
    metadata = metadata_place_sources(db, **context.scope, limit=count, include_scores=SCORE_DIMENSIONS)
    if not metadata and context.place_ids is None:
        reply = _no_matching(context)
        return reply.model_copy(update={"answer": "Karşılaştırma için yeterli mekan yok. " + reply.answer})
    if not metadata or (require_all and context.place_ids is not None and len(metadata) < count):
        return _no_matching(context)
    ids = [item.place_id for item in metadata]
    if context.place_ids:
        ids.sort(key=context.place_ids.index)
    context = replace(context, place_ids=ids)
    reviews = live_place_sources(
        db, **context.scope, limit=MAX_SOURCES, max_content_length=MAX_SNIPPET_LENGTH, allow_review_prefix=True,
    )
    evidence = _comparison_sources(ids, metadata, reviews)
    if len(evidence) == 1:
        return Retrieved(
            status="retrieval_only",
            answer="Bu ölçütlerle yalnızca bir mekan bulabildim. Karşılaştırma için yeterli mekan yok.",
            sources=_source_cards(db, evidence), applied_filters=context.applied_filters,
            score_filters=context.score_filters or None, exact_scores=sorted(context.exact_scores) or None,
        )
    plan = None
    if settings is not None and reviews:
        evidence = [_live_support(db, item, context) for item in evidence]
        db.rollback()
        plan = generate_plan(settings, question, evidence, comparison=True)

    # Refresh public metadata even when a candidate never had a usable review.
    metadata = metadata_place_sources(db, **context.scope, limit=MAX_SOURCES, include_scores=SCORE_DIMENSIONS)
    if len(metadata) != len(ids):
        return _no_matching(context)
    current_reviews = _revalidate_evidence(db, reviews, context)
    support = [review for item in evidence for review in item.supporting_reviews]
    current_support = _revalidate_evidence(db, support, context)
    evidence = [
        _with_support(item, current_support) for item in _comparison_sources(ids, metadata, current_reviews)
    ]
    generated = plan is not None and len(current_reviews) == len(reviews) and len(current_support) == len(support)
    return Retrieved(
        status="success" if generated else "retrieval_only",
        answer=_comparison_answer(evidence, include_notes=generated),
        sources=_source_cards(db, evidence), applied_filters=context.applied_filters,
        score_filters=context.score_filters or None, exact_scores=sorted(context.exact_scores) or None,
    )


def _compare_reference_scores(
    db: Session, ids: list[int], dimension: ScoreDimension, preferences: SearchContext | None, *, monetary: bool = False,
) -> ChatResult:
    records = metadata_place_sources(
        db, **SearchContext("", None, None, ids).scope, limit=MAX_SOURCES, include_scores=[dimension],
    )
    filters = _reply_filters(preferences)
    if len(records) != len(ids) or any(dimension not in item.scores for item in records):
        return NoEvidence(status="insufficient_evidence", answer="Karşılaştırmak için yeterli puan bilgisi yok.", **filters)
    top = max(item.scores[dimension] for item in records)
    winners = [item for item in records if item.scores[dimension] == top]
    value = format(top, "g").replace(".", ",")
    label = LABELS[dimension]
    if len(winners) == len(records):
        answer = f"{label} puanları eşit ({value}/5)."
    else:
        names = ", ".join(item.place_name for item in winners)
        answer = f"{label} puanı en yüksek olan mekan {names} ({value}/5)."
    if monetary:
        return NoEvidence(
            status="insufficient_evidence",
            answer=f"Menü fiyatlarını karşılaştıramıyorum. {answer} Bu puan fiyat-performansı gösterir.",
            **filters,
        )
    return Retrieved(status="retrieval_only", answer=answer, sources=_source_cards(db, winners), **filters)


def _score_reply(
    db: Session, ids: list[int], dimensions: list[ScoreDimension], preferences: SearchContext | None,
    *, compare: bool,
) -> ChatResult:
    if not ids or len(ids) > MAX_SOURCES:
        return _catalogue_reply(db, [], None, preferences=preferences)
    if len(dimensions) == 1:
        if compare and len(ids) >= 2:
            return _compare_reference_scores(db, ids, dimensions[0], preferences)
        if len(ids) == 1:
            return _catalogue_reply(db, ids, dimensions[0], preferences=preferences)
    records = metadata_place_sources(
        db, **SearchContext("", None, None, ids).scope, limit=MAX_SOURCES, include_scores=dimensions,
    )
    by_id = {item.place_id: item for item in records}
    if len(records) != len(ids):
        return _catalogue_reply(db, [], None, preferences=preferences)
    ordered = [by_id[i] for i in ids]
    return Retrieved(
        status="retrieval_only", answer=_comparison_answer(
            ordered, include_notes=False, scores_only=True, dimensions=dimensions,
        ), sources=_source_cards(db, ordered), **_reply_filters(preferences),
    )


def _catalogue_reply(
    db: Session, ids: list[int], attribute: str | None, *, preferences: SearchContext | None = None,
) -> ChatResult:
    scope = SearchContext("", None, None, ids).scope
    filters = _reply_filters(preferences)
    records = metadata_place_sources(db, **scope, limit=MAX_SOURCES, include_scores=SCORE_DIMENSIONS)
    if not records:
        return NoEvidence(
            status="insufficient_evidence", answer="Hangi mekanı kastettiğini biraz daha açık yazar mısın?",
            **filters,
        )
    if attribute == "cleanliness":
        evidence = live_place_sources(
            db, **scope, limit=MAX_SOURCES, max_content_length=MAX_SNIPPET_LENGTH,
            content_pattern=CLEANLINESS_CONTENT,
        )
        notes = []
        for item in evidence:
            if match := CLEANLINESS_MENTION.search(item.content):
                excerpt = item.content[max(0, match.start() - 35):]
                notes.append(f"{item.place_name} · {review_quote(item, excerpt, max_length=120)}")
        if notes:
            return Retrieved(
                status="retrieval_only", answer="\n".join(notes), sources=_source_cards(db, evidence), **filters,
            )
    elif attribute == "district":
        return Retrieved(
            status="retrieval_only", answer="\n".join(f"{item.place_name} · {item.district}" for item in records),
            sources=_source_cards(db, records), **filters,
        )
    elif attribute == "address":
        addresses = dict(db.execute(select(Place.id, Place.address).where(
            *public_fields, Place.id.in_([item.place_id for item in records]),
        )).all())
        records = [item for item in records if addresses.get(item.place_id)]
        if records:
            return Retrieved(
                status="retrieval_only", sources=_source_cards(db, records), **filters,
                answer="\n".join(f"{item.place_name} · {addresses[item.place_id]}" for item in records),
            )
    elif attribute == "rating":
        return Retrieved(
            status="retrieval_only", sources=_source_cards(db, records), **filters,
            answer="\n".join(
                f"{item.place_name} · Tadimetre {format(item.rating.normalize(), 'f').replace('.', ',')}/5" for item in records
            ),
        )
    elif attribute in SCORE_DIMENSIONS:
        scores = [item for item in records if attribute in item.scores]
        if scores:
            answer = "\n".join(
                f"{item.place_name} · {LABELS[attribute]} puanı {format(item.scores[attribute], 'g').replace('.', ',')}/5"
                for item in scores
            )
            return Retrieved(
                status="retrieval_only", answer=answer, sources=_source_cards(db, scores), **filters,
            )
    elif attribute is None:
        return Retrieved(
            status="retrieval_only", answer=f"Aradığın mekan {records[0].place_name} 👇",
            sources=_source_cards(db, records), **filters,
        )
    return NoEvidence(
        status="insufficient_evidence", answer="Bu konuda doğrulayabileceğim yeterli değerlendirme yok.", **filters,
    )


def _reply_filters(context: SearchContext | None) -> dict:
    return {
        "applied_filters": context.applied_filters if context else [],
        "score_filters": (context.score_filters or None) if context else None,
        "exact_scores": (sorted(context.exact_scores) or None) if context else None,
    }


def _conversation_reply(
    db: Session, state: ConversationState | None, reply: ChatResult, context: SearchContext | None = None,
    *, awaiting_preference: bool = False, keep_reference: bool = False,
) -> ChatResult:
    if state is None:
        return reply
    ids = [source.venue_id for source in reply.sources]
    keys = db.scalars(select(physical_venue_key).where(*public_fields, Place.id.in_(ids))) if ids else ()
    seen = list(dict.fromkeys([*state.seen_venue_keys, *keys]))
    search = state.search
    recommendation = state.last_recommendation
    if context is not None and not context.wants_reason:
        search = ActiveSearch(
            query=context.query, district=context.district, category=context.category,
            score_filters=context.score_filters, exact_scores=sorted(context.exact_scores),
            min_rating=float(context.min_rating) if context.min_rating is not None else None,
            excluded_categories=list(context.excluded_categories), excluded_districts=list(context.excluded_districts),
            confirmed_scores=context.confirmed_scores,
            awaiting_preference=awaiting_preference, venue_ids=ids,
        )
        if ids:
            recommendation = search
    return reply.model_copy(update={"conversation": ConversationState(
        search=search, recommendation=recommendation, reference_ids=ids or (state.reference_ids if context is None or keep_reference else []),
        seen_venue_keys=seen[:MAX_SEEN_VENUES],
        seen_limit_reached=state.seen_limit_reached or len(seen) > MAX_SEEN_VENUES,
    )})


def _informational_attribute(
    db: Session, message: str, reference_ids: list[int], search_history: list[HistoryTurn],
) -> tuple[list[int], str] | None:
    question = attribute_question(db, message, reference_ids)
    if (
        question and reference_ids and search_history and not message.endswith("?")
        and short_preference(message.translate(TURKISH_LOWER).lower())
        and pending_preference(db, search_history) is not None
    ):
        return None
    return question


def _category_comparison(db: Session, request: ChatRequest, spelling: str) -> ChatResult | None:
    # A category pair needs one eligible venue from each side, not the top two overall.
    pair = re.fullmatch(
        r"(.+?)(?:\s+(?:ile|ve)\s+|[yl]la\s+|yle\s+)(.+?)\s+"
        r"(?:(?:lezzet|fiyat|konum|ortam)\s+puan\w*\s+(?:acisindan|bakimindan|gore)\s+)?"
        r"karsilastir(?:ir misin|abilir misin)?(?:[,; ].*)?", spelling.rstrip(" .?!"),
    )
    if not pair:
        return None
    selected = []
    for side in pair.groups():
        side = re.sub(r"(?<=\w)y[iu]$", "", side)
        context = resolve_context(db, request.model_copy(update={"message": side}))
        if (not context.category or context.query or context.clarification
                or "category" not in context.stated_constraints):
            return None
        matches = metadata_place_sources(db, **context.scope, limit=1, include_scores=SCORE_DIMENSIONS)
        if not matches:
            return _no_matching(context)
        selected.extend(matches)
    if selected[0].venue_key == selected[1].venue_key:
        return None
    return Retrieved(
        status="retrieval_only", answer=_comparison_answer(selected, include_notes=False, scores_only=True),
        sources=_source_cards(db, selected), applied_filters=[],
    )


def _mention_terms(text: str) -> set[str]:
    # Inflection and score vocabulary are used only to find a quote, never to infer sentiment.
    words = name_key(text).split()
    terms = set()
    for word in words:
        word = re.sub(r"(?:ndan|nden|dan|den|nin|nun)$", "", word)
        if re.fullmatch(r"(?:tat|tad[ıi]|lezzet)(?:i|li|ini|inden|siz|iydi|liydi)?", word):
            word = "lezzet"
        if len(word) >= 3:
            terms.add(word)
    return terms


def _mention_evidence(db: Session, context: SearchContext, terms: set[str]) -> list[PlaceEvidence]:
    if not terms:
        return []
    reviews = live_place_sources(db, **context.scope, limit=100, max_content_length=2000)
    matches = []
    for review in reviews:
        for sentence in SENTENCE_BREAK.split(review.content):
            if len(sentence) > MAX_SNIPPET_LENGTH:
                continue
            words = _mention_terms(sentence)
            if terms <= words:
                matches.append(replace(review, content=sentence))
                break
    return matches[:MAX_SOURCES]


def _review_mentions(db: Session, context: SearchContext, spelling: str) -> tuple[ChatResult, set[str]]:
    # A request to quote a mention requires text in the same published sentence.
    subject = re.split(r"\b(?:bahsed\w*|soz edil\w*|gec\w*)\b", spelling, maxsplit=1)[0]
    subject = re.split(r"\b(?:yorum|degerlendirme)\w*\b", subject)[-1]
    subject = re.sub(r"\b(?:ozellikle|ayrica|bile|hakkinda)\b", "", subject)
    terms = _mention_terms(REVIEW_FILLER.sub("", subject))
    evidence = _mention_evidence(db, context, terms)
    if not evidence:
        return NoEvidence(
            status="insufficient_evidence", answer="Yayınlanmış yorumlarda bu konuyu doğrulayan bir ifade bulamadım.",
            **_reply_filters(context),
        ), terms
    lines = []
    for item in evidence:
        line = f"{item.place_name} · “{item.content}”"
        if len("\n".join([*lines, line])) > MAX_ANSWER_LENGTH:
            break
        lines.append(line)
    return Retrieved(
        status="retrieval_only", answer="\n".join(lines),
        sources=_source_cards(db, evidence[:len(lines)]), **_reply_filters(context),
    ), terms


def _quote_recommendation(db: Session, state: ConversationState, preferences: SearchContext | None) -> ChatResult:
    if recommendation := state.last_recommendation:
        context = replace(SearchContext.from_search(recommendation), place_ids=recommendation.venue_ids)
        terms = _mention_terms(context.query)
        evidence = _mention_evidence(db, context, terms)
        if evidence:
            return Retrieved(
                status="retrieval_only", answer=render_answer(None, evidence, wants_reason=True),
                sources=_source_cards(db, evidence), **_reply_filters(preferences),
            )
    return NoEvidence(
        status="insufficient_evidence", answer="Bu öneriye dayanak olan bir yorum bulamadım.",
        **_reply_filters(preferences),
    )


def respond(
    db: Session, request: ChatRequest, loader: EmbeddingLoader, generation_loader: GenerationLoader,
) -> ChatResult:
    state = request.conversation
    name = name_key(request.message)
    full_name_match = match_public_venue(db, name)
    exact_name = full_name_match is not None and full_name_match[0] == 0
    normalized = request.message.translate(TURKISH_LOWER).lower()
    spelling = normalized.translate(TURKISH_SPELLING)
    ranking = RANKING.search(spelling)
    rating_text = mask_score_spans(normalized, [ranking.span()]) if ranking else normalized
    unparsed_rating = not exact_name and validate_rating_thresholds(rating_text)
    search_snapshot = None
    preferences = None
    if state is not None:
        request = request.model_copy(update={"history": []})
        reference_ids = state.reference_ids
        question = None if exact_name else attribute_question(db, request.message, reference_ids)
        if state.search is not None:
            preferences = SearchContext.from_search(state.search)
            if (
                state.search.awaiting_preference and not request.message.endswith("?")
                and short_preference(request.message.translate(TURKISH_LOWER).lower())
            ):
                question = None
    else:
        search_history = []
        reference_ids = []
        for turn in request.history:
            if _informational_attribute(db, turn.user_message, reference_ids, search_history) is None:
                search_history.append(turn)
                reference_ids = turn.venue_ids
            elif turn.venue_ids:
                reference_ids = turn.venue_ids
        previous = search_history[-1] if search_history else (request.history[-1] if request.history else None)
        if previous:
            preferences = SearchContext(
                "", previous.filters.district, previous.filters.category, None,
                score_filters=previous.score_filters or {}, exact_scores=frozenset(previous.exact_scores or ()),
            )
        question = None if exact_name else _informational_attribute(db, request.message, reference_ids, search_history)
        search_snapshot = previous if not search_history else None
        request = request.model_copy(update={"history": search_history})

    if exact_name:
        return _conversation_reply(db, state, _catalogue_reply(db, full_name_match[1], None, preferences=preferences))
    booking = BOOKING.search(spelling)
    if booking or MENU_PRICE.search(spelling):
        answer = (
            "Rezervasyon yapamıyorum ve masa uygunluğunu doğrulayamıyorum. Mekanla doğrudan iletişime geçebilirsin."
            if booking else
            "Güncel menü fiyatlarını doğrulayamıyorum. Fiyat puanından TL tutarı hesaplayamam."
        )
        return _conversation_reply(db, state, NoEvidence(
            status="insufficient_evidence", answer=answer, **_reply_filters(preferences),
        ))
    if unparsed_rating:
        return _conversation_reply(db, state, NoEvidence(
            status="insufficient_evidence",
            answer="Puan ölçütünü belirtir misin? Örneğin genel puanı en az 4 veya lezzet puanı en az 4.",
            **_reply_filters(preferences),
        ))
    if UNAVAILABLE_FACT.search(spelling):
        return _conversation_reply(db, state, NoEvidence(
            status="insufficient_evidence", answer="Bu bilgiyi yayınlanmış mekan verilerinden doğrulayamıyorum.",
            **_reply_filters(preferences),
        ))
    if state is not None and QUOTE_REQUEST.search(spelling):
        reply = _quote_recommendation(db, state, preferences)
        return _conversation_reply(db, state, reply)
    if (state is not None and not ranking and "puan" in spelling and not re.search(r"\d", spelling)
            and not score_intent(normalized).minimums):
        if scores := score_question(db, request.message, reference_ids):
            reply = _score_reply(db, *scores, preferences, compare=bool(re.search(r"\bhangisi\w*\b", spelling)))
            return _conversation_reply(db, state, reply)
    comparison = SCORE_COMPARISON.search(spelling)
    if comparison and len(reference_ids) < 2:
        return _conversation_reply(db, state, NoEvidence(
            status="insufficient_evidence", answer="Karşılaştırmak istediğin iki mekanı belirtir misin?",
            **_reply_filters(preferences),
        ))
    if len(reference_ids) >= 2:
        if comparison:
            dimension = PREFERENCE_TERMS[comparison["dimension"]]
            reply = _compare_reference_scores(db, reference_ids, dimension, preferences)
            return _conversation_reply(db, state, reply)
        if re.search(r"\bhangisi\b", spelling) and PRICE_COMPARISON.search(spelling):
            reply = _compare_reference_scores(db, reference_ids, "price_score", preferences, monetary=True)
            return _conversation_reply(db, state, reply)
    if ranking:
        question = None
    if question is not None and (state is None or question[0] or question[1] == "address"):
        ids, attribute = question
        return _conversation_reply(db, state, _catalogue_reply(db, ids, attribute, preferences=preferences))

    workflow = structured_comparison(request.message)
    follow_up = follow_up_comparison_criteria(request.message)
    names = comparison_names(request.message) if workflow is None and follow_up is None else []
    comparison_requested = bool(names or workflow or follow_up is not None)
    comparison_settings = _load_generation(generation_loader) if comparison_requested else None
    if comparison_requested:
        if follow_up is not None:
            ids = reference_ids
            if len(ids) < 2:
                return _conversation_reply(db, state, NoEvidence(
                    status="insufficient_evidence", answer="Karşılaştırmak istediğin mekanları belirtir misin?",
                    applied_filters=[],
                ))
            context = resolve_context(
                db, request, comparison_criteria=follow_up, reference_ids=ids, search_snapshot=search_snapshot,
            )
            if context.clarification or context.query:
                return _conversation_reply(db, state, NoEvidence(
                    status="insufficient_evidence",
                    answer=context.clarification or "Bu ölçütü doğrulamak için yeterli değerlendirme bulamadım.",
                    **_reply_filters(context),
                ))
            keys = dict(db.execute(select(Place.id, physical_venue_key).where(
                *public_fields, Place.id.in_(ids),
            )).all())
            if len(keys) != len(ids):
                return _conversation_reply(db, state, _no_matching(context))
            distinct = {}
            for evaluation_id in ids:
                distinct.setdefault(keys[evaluation_id], evaluation_id)
            ids = list(distinct.values())
            reply = _compare_places(
                db, request.message, replace(context, place_ids=ids), comparison_settings, len(ids), require_all=False,
            )
            return _conversation_reply(db, state, reply)
        if names and (ids := resolve_public_comparison(db, names)) is not None:
            reply = _compare_places(db, request.message, SearchContext("", None, None, ids), comparison_settings, len(ids))
            return _conversation_reply(db, state, reply)
        if workflow:
            criteria, count = workflow
            comparison = resolve_context(
                db, request.model_copy(update={"message": criteria}), search_snapshot=search_snapshot,
            )
            if not (comparison.query or comparison.clarification) and any((
                comparison.district, comparison.category, comparison.score_filters, comparison.min_rating,
            )):
                reply = _compare_places(db, request.message, comparison, comparison_settings, count)
                return _conversation_reply(db, state, reply, comparison)
    if workflow is None and follow_up is None and (pair := _category_comparison(db, request, spelling)):
        return _conversation_reply(db, state, pair)
    if multi := structured_multi_search(request.message):
        criteria, count = multi
        context = resolve_context(
            db, request.model_copy(update={"message": criteria}), search_snapshot=search_snapshot,
        )
        if not (context.query or context.clarification) and context.category:
            reply = _metadata_reply(db, context, max_results=count) or _no_matching(context)
            return _conversation_reply(db, state, reply, context, awaiting_preference=reply.status == "insufficient_evidence")
    alternative_prefix = ALTERNATIVE_PREFIX.match(request.message)
    alternative = bool(alternative_prefix and not score_intent(request.message.lower()).confirmed)
    match = None
    price_comparison = PRICE_COMPARISON.search(spelling) if not comparison_requested else None
    alternative = alternative or price_comparison is not None
    if not (alternative or comparison_requested):
        subject = catalogue_name(request.message)
        match = full_name_match if subject == name else match_public_venue(db, subject)
    if match is not None and match[0] == 0:
        return _conversation_reply(db, state, _catalogue_reply(db, match[1], None, preferences=preferences))

    criteria = request
    count = None
    if ranking:
        text = mask_score_spans(request.message, [ranking.span()])
        if number := RANK_COUNT.search(spelling):
            count = 2 if number["count"] in ("iki", "2") else 3
            text = mask_score_spans(text, [number.span()])
            text = re.sub(
                r"\b(?:tadimetre(?:['’]de)?|sırayla|sırasıyla|listele|göster(?:ir misin)?|sırala)\b",
                "", text, flags=re.IGNORECASE,
            )
        text = re.sub(r"\b(?:nerede|mek[aâ]n(?:lar)?|yer(?:ler)?)\b", "", text, flags=re.IGNORECASE)
        criteria = request.model_copy(update={"message": text.strip(" .?!")})
    if price_comparison:
        start, end = price_comparison.span()
        criteria = request.model_copy(update={"message": (request.message[:start] + request.message[end:]).strip(" .?!")})
    context = resolve_context(
        db, criteria, reference_ids=reference_ids, search_snapshot=search_snapshot, continuing_search=alternative,
    )
    if ranking and not (context.query or context.clarification or alternative or comparison_requested):
        matches = metadata_place_sources(db, **context.scope, limit=MAX_SOURCES, rank_overall=True)
        if not matches:
            return _conversation_reply(db, state, _no_matching(context), context)
        if count:
            lines = [f"{i}. {item.place_name} · {format(item.rating, 'g').replace('.', ',')}/5"
                     for i, item in enumerate(matches[:count], 1)]
            reply = Retrieved(
                status="retrieval_only", sources=_source_cards(db, matches[:count]),
                answer="\n".join(lines), **_reply_filters(context),
            )
            return _conversation_reply(db, state, reply, context)
        winners = [item for item in matches if item.rating == matches[0].rating]
        rating = format(matches[0].rating, "g").replace(".", ",")
        reply = Retrieved(
            status="retrieval_only", sources=_source_cards(db, winners),
            answer=f"En yüksek Tadimetre puanı {rating}/5. " + ", ".join(item.place_name for item in winners),
            **_reply_filters(context),
        )
        return _conversation_reply(db, state, reply, context)
    if match is not None and context.query and not context.clarification:
        return _conversation_reply(db, state, _catalogue_reply(db, match[1], None, preferences=preferences))

    if state is not None and REVIEW_MENTION.search(spelling) and not context.clarification:
        reply, terms = _review_mentions(db, context, spelling)
        if reply.sources:
            context = replace(context, query=" ".join(sorted(terms)))
        return _conversation_reply(db, state, reply, context if reply.sources else None)

    interpreted = False
    unresolved_query = context.query and (preferences is None or context.query != preferences.query)
    # A self-contained evidence request can use its original wording. Keep ambiguous
    # follow-ups, unresolved locations and unsupported facts out of the vector path.
    review_attempted = False
    attempted_query = None
    explicit_review = bool(REVIEW_REFERENCE.search(spelling))
    if (state is not None and unresolved_query and not context.clarification and not question
            and not (context.wants_reason or comparison_requested or alternative or context.independent_query)
            and (REVIEW_REQUEST.search(spelling) or explicit_review)
            and not re.search(r"\b\w+['’][dt][ae](?:n|ki)?\b", context.query)):
        attempted_query = (context.query, context.scope)
        if explicit_review:
            if quote := _review_fallback(db, context, spelling, allow_metadata=False):
                return _conversation_reply(db, state, quote, context if quote.sources else None)
        reply, review_attempted = _retrieve_review(db, context, loader)
        if reply:
            return _conversation_reply(db, state, reply, context)
    if state is not None and not (context.wants_reason or comparison_requested) and (
        question is not None or unresolved_query or context.clarification
    ):
        clarification = "Hangi mekanı veya hangi ölçütü istediğini biraz daha açık belirtir misin?"
        try:
            settings = generation_loader()
        except Exception as exc:
            logger.warning("Assistant intent unavailable kind=%s", type(exc).__name__)
            settings = None
            clarification_needed = True
        else:
            clarification_needed = False

        active_search = None if context.fresh_search else state.search
        result = interpret(db, settings, request.message, active_search, bool(reference_ids)) if settings else None
        if result is not None:
            plan, categories = result
            if plan.action in {"lookup", "fact"} and not context.stated_constraints:
                if plan.venue:
                    subject = match_public_venue(db, catalogue_name(plan.venue))
                    ids = subject[1] if subject else []
                else:
                    ids = reference_ids
                reply = _catalogue_reply(db, ids, plan.attribute if plan.action == "fact" else None, preferences=preferences)
                return _conversation_reply(db, state, reply)
            if plan.action == "explain" and (recommendation := state.last_recommendation):
                if not context.stated_constraints:
                    context = replace(
                        SearchContext.from_search(recommendation), wants_reason=True, place_ids=recommendation.venue_ids,
                    )
                    alternative = False
                    interpreted = True
            elif plan.action in {"search", "alternative"}:
                prior = None if context.fresh_search else preferences
                if (updated := apply_search_intent(plan, context, prior, categories)) is not None:
                    alternative = alternative or plan.action == "alternative"
                    scoped_ids = context.place_ids
                    if plan.shown_only and not alternative:
                        scoped_ids = [i for i in reference_ids if scoped_ids is None or i in scoped_ids]
                    context = replace(updated, place_ids=scoped_ids)
                    interpreted = True
            if plan.action == "unmatched":
                return _conversation_reply(db, state, NoEvidence(
                    status="no_matching_venue",
                    answer="Bu istekle eşleşen yayınlanmış bir mekan bulamadım. İstersen farklı bir ilçe veya kategori deneyebiliriz.",
                    applied_filters=[],
                ))
            if not interpreted and plan.action != "clarify":
                return _conversation_reply(db, state, NoEvidence(
                    status="insufficient_evidence",
                    answer="Bu bilgiyi yayınlanmış mekan verilerinden doğrulayamıyorum."
                    if plan.action == "unsupported" else clarification,
                    **_reply_filters(preferences),
                ))
            if not interpreted and len(name.split()) == 1:
                clarification = "Bu arama için doğrulanmış bir eşleşme bulamadım. Mekan adı veya kategori belirtebilirsin."
        if not interpreted and (settings is not None or clarification_needed):
            if not (state.search or reference_ids or question or alternative or comparison_requested
                    or (attempted_query and explicit_review)):
                if fallback := _review_fallback(db, context, spelling, allow_metadata=not review_attempted):
                    return _conversation_reply(db, state, fallback, context if fallback.sources else None)
            if review_attempted or (unresolved_query and explicit_review):
                clarification = "Bu ölçütü güvenle doğrulayan bir değerlendirme bulamadım."
            return _conversation_reply(db, state, NoEvidence(
                status="insufficient_evidence", answer=context.clarification or clarification, **_reply_filters(preferences),
            ))
    if question is not None and not interpreted:
        return _conversation_reply(db, state, _catalogue_reply(db, *question, preferences=preferences))

    if alternative:
        if state is not None and state.seen_limit_reached:
            return _conversation_reply(db, state, NoEvidence(
                status="insufficient_evidence", answer="Daha fazla tekrar etmeyen öneri için yeni bir sohbet başlatabilirsin.",
                **_reply_filters(preferences),
            ))
        if state is not None:
            shown_keys = state.seen_venue_keys
        else:
            shown_ids = {identifier for turn in request.history for identifier in turn.venue_ids}
            shown_keys = list(db.scalars(select(physical_venue_key).where(Place.id.in_(shown_ids)))) if shown_ids else []
        context = replace(context, excluded_venue_keys=tuple(shown_keys))
        if state is not None and state.search is None and not any((
            context.query, context.category, context.district, context.min_rating, context.score_filters,
            context.excluded_categories, context.excluded_districts,
        )):
            categories = set(db.scalars(select(Place.category).where(
                *public_fields, Place.id.in_(reference_ids),
            ))) if reference_ids else set()
            if len(categories) == 1:
                context = replace(context, category=categories.pop())
            else:
                return _conversation_reply(db, state, NoEvidence(
                    status="insufficient_evidence", answer="Hangi tür mekana alternatif bakayım?",
                    applied_filters=[],
                ))
    if interpreted and not (alternative or context.wants_reason or any((
        context.query, context.category, context.district, context.min_rating, context.score_filters,
        context.excluded_categories, context.excluded_districts,
    ))):
        return _conversation_reply(db, state, NoEvidence(
            status="insufficient_evidence", answer="Nasıl bir mekan aradığını biraz daha açık belirtir misin?",
            **_reply_filters(preferences),
        ))
    if context.clarification:
        reply = NoEvidence(status="insufficient_evidence", answer=context.clarification, **_reply_filters(context))
        return _conversation_reply(db, state, reply, context if context.excluded_categories or context.excluded_districts else None)
    if price_comparison:
        reply = _price_alternative(db, context, reference_ids, loader)
        if reply.sources:
            context = replace(context, score_filters=reply.score_filters or {}, exact_scores=frozenset(reply.exact_scores or ()))
        return _conversation_reply(db, state, reply, context if reply.sources else None)
    if not _has_candidates(db, context):
        reply = _no_matching(context, alternative=alternative)
        return _conversation_reply(db, state, reply, context, keep_reference=bool(alternative))
    structured = context.score_filters or context.bare_category or alternative or (
        state is not None and (
            context.district or context.category or context.min_rating or context.excluded_categories or context.excluded_districts
        )
    )
    if structured and not context.query:
        reply = _metadata_reply(db, context, allow_unfiltered=bool(alternative)) or _no_matching(
            context, alternative=alternative,
        )
        return _conversation_reply(db, state, reply, context, awaiting_preference=reply.status == "insufficient_evidence")
    if attempted_query == (context.query, context.scope):
        # A plan that repeats the same query and scope cannot improve a rejected hit.
        reply = NoEvidence(
            status="insufficient_evidence", answer="Bu ölçütü güvenle doğrulayan bir değerlendirme bulamadım.",
            **_reply_filters(context),
        )
        return _conversation_reply(db, state, reply)
    reply = _grounded_reply(db, request.message, context, loader, None if interpreted else generation_loader)
    return _conversation_reply(db, state, reply, context, keep_reference=bool(alternative))


def _price_alternative(
    db: Session, context: SearchContext, reference_ids: list[int], loader: EmbeddingLoader,
) -> ChatResult:
    # A price score measures value for money. It cannot establish a lower bill.
    baseline = db.scalars(select(Place.price_score).where(*public_fields, Place.id.in_(reference_ids))).all()
    if not baseline or len(baseline) != len(reference_ids) or None in baseline:
        return NoEvidence(
            status="insufficient_evidence",
            answer="Menü fiyatlarını karşılaştıramıyorum. Karşılaştırma için önce fiyat puanı olan bir mekan seçebilirsin.",
            **_reply_filters(context),
        )
    threshold = max(float(max(baseline)) + 0.5, context.score_filters.get("price_score", 0))
    scope = replace(
        context, score_filters={**context.score_filters, "price_score": threshold},
        exact_scores=context.exact_scores - {"price_score"}, explicit_scores=True,
    )
    if threshold <= 5 and _has_candidates(db, scope):
        evidence = []
        if scope.query:
            db.rollback()
            evidence = _semantic_evidence(db, loader, scope)
            if not evidence:
                return NoEvidence(
                    status="insufficient_evidence",
                    answer="Fiyat puanı daha yüksek seçeneklerde aradığın özelliği doğrulayan bir yorum bulamadım.",
                    **_reply_filters(context),
                )
            scope = replace(scope, place_ids=[item.place_id for item in evidence])
        matches = metadata_place_sources(db, **scope.scope, limit=MAX_SOURCES)
        if matches:
            lines = [
                f"{item.place_name} · {format(item.scores['price_score'], 'g').replace('.', ',')}/5"
                for item in matches
            ]
            return Retrieved(
                status="retrieval_only", sources=_source_cards(db, evidence or matches),
                answer="Menü fiyatlarını karşılaştıramıyorum. Fiyat puanı daha yüksek olan mekanlar:\n" + "\n".join(lines),
                **_reply_filters(scope),
            )
    return NoEvidence(
        status="no_matching_venue",
        answer="Menü fiyatlarını karşılaştıramıyorum. Bu ölçütlerle fiyat puanı daha yüksek başka bir mekan bulamadım.",
        **_reply_filters(context),
    )


def _retrieve_review(db: Session, context: SearchContext, loader: EmbeddingLoader) -> tuple[ChatResult | None, bool]:
    """Return the reply and whether a vector search completed (including an abstention)."""
    if not _has_candidates(db, context):
        return _no_matching(context), False
    db.rollback()
    try:
        evidence = _semantic_evidence(db, loader, context)
    except AssistantUnavailable as exc:
        if isinstance(exc.__cause__, SQLAlchemyError):
            raise
        logger.info("Assistant review lookup unavailable kind=%s", type(exc.__cause__ or exc).__name__)
        return None, False
    if not evidence:
        return None, True
    item = evidence[0]
    # Similarity retrieves a passage. It cannot establish that a requested property holds.
    return Retrieved(
        status="retrieval_only", sources=_source_cards(db, [item]),
        answer=f"{item.place_name} için yayınlanan yorumda şu ifade geçiyor. “{item.content}” "
               "Aradığın koşulların tamamını doğrulayamıyorum.",
        **_reply_filters(context),
    ), True


def _review_fallback(
    db: Session, context: SearchContext, spelling: str, *, allow_metadata: bool = True,
) -> ChatResult | None:
    # A timeout is not permission to infer an attribute. Require literal evidence in a public review.
    if not context.query or context.clarification:
        return None
    if not (REVIEW_REQUEST.search(spelling) or REVIEW_REFERENCE.search(spelling)):
        return None
    # An unresolved proper name with a locative ending must never become a nationwide search.
    if location := re.search(r"\b(\w+)['’][dt][ae](?:n|ki)?\b", context.query, re.IGNORECASE):
        name = name_key(location[1])
        cities = db.scalars(select(Place.city).where(*public_fields).distinct())
        if any(name_key(city) == name for city in cities) or match_public_venue(db, name):
            return None
        return NoEvidence(
            status="no_matching_venue", answer=f"“{location[1]}” için yayınlanmış bir mekan bulamadım.",
            **_reply_filters(context),
        )

    def keywords(text: str) -> set[str]:
        words = re.findall(r"\w{3,}", REVIEW_FILLER.sub("", name_key(text)))
        return {
            re.sub(r"(?<=\w{5})(?:y(?:di|du)|l[iu]|[iu]yla|s[iu]n(?:[iu]|daki|deki)|[dt][ae]|[ae])$", "", word)
            for word in words
        }

    terms = keywords(context.query)
    # Short words can carry meaning as part of an exact phrase. Never match them alone.
    words = name_key(context.query).split()
    phrases = {
        f"{first} {second}" for first, second in zip(words, words[1:])
        if len(first) >= 2 and len(second) >= 3 and not REVIEW_FILLER.fullmatch(first)
        and not REVIEW_FILLER.fullmatch(second)
    }
    if not terms:
        return None
    reviews = live_place_sources(db, **context.scope, limit=100, max_content_length=2000)
    evidence = []
    for review in reviews:
        best = None
        best_score = 0
        for sentence in SENTENCE_BREAK.split(review.content):
            text = name_key(sentence)
            if len(sentence) > MAX_SNIPPET_LENGTH or re.search(r"\b(?:degil\w*|yok\w*|olma\w*|hic)\b", text):
                continue
            overlap = terms & keywords(sentence)
            phrase = any(f" {pair} " in f" {text} " for pair in phrases)
            # A partial match can only support a quotation, never an inferred claim.
            # Prefer the most specific passage and require a unique venue below.
            if overlap != terms and not phrase and not (
                (len(terms) == 2 or REVIEW_REFERENCE.search(spelling))
                and any(len(word) >= 5 for word in overlap)
            ):
                continue
            score = sum(len(word) for word in overlap)
            if score > best_score:
                best = replace(review, content=sentence)
                best_score = score
        if best:
            evidence.append(best)
    if (allow_metadata and not evidence and "category" in context.stated_constraints
            and not REVIEW_REFERENCE.search(spelling)):
        # Offer only the verified category and disclose the missing review evidence.
        return _metadata_reply(db, context)
    if len(evidence) != 1:
        return None
    item = evidence[0]
    return Retrieved(
        status="retrieval_only", sources=_source_cards(db, evidence),
        answer=f"{item.place_name} için yorumda şu ifade geçiyor. “{item.content}” Diğer koşulları doğrulayamıyorum.",
        **_reply_filters(context),
    )


def _grounded_reply(
    db: Session, question: str, context: SearchContext, loader: EmbeddingLoader, generation_loader: GenerationLoader | None,
) -> ChatResult:
    if context.query:
        # Release the catalogue read transaction before loading a model or running inference.
        db.rollback()
        evidence = _semantic_evidence(db, loader, context)
    else:
        evidence = live_place_sources(
            db, **context.scope, limit=MAX_SOURCES, max_content_length=MAX_SNIPPET_LENGTH,
        )
    plan = None
    if evidence:
        if not context.query:
            evidence = [_live_support(db, item, context) for item in evidence]
        settings = _load_generation(generation_loader) if generation_loader else None
        if settings is not None:
            # Do not hold the retrieval transaction open during generation.
            db.rollback()
            plan = generate_plan(settings, question, evidence)
            evidence = _revalidate_evidence(db, evidence, context)
    if not evidence and context.query and not context.wants_reason and context.stated_constraints:
        if fallback := _review_fallback(db, context, name_key(question)):
            return fallback
    if not evidence:
        if not _has_candidates(db, context):
            return _no_matching(context)
        metadata = _metadata_reply(db, context)
        if metadata is not None:
            return metadata
        return NoEvidence(
            status="insufficient_evidence",
            answer="Sorun için yeterli değerlendirme bulamadım.",
            applied_filters=context.applied_filters,
            score_filters=context.score_filters or None,
            exact_scores=sorted(context.exact_scores) or None,
        )
    answer = None
    if plan is not None:
        selected = [item for item in evidence if item.place_id in plan.venue_ids]
        if len(selected) == len(plan.venue_ids):
            answer = render_answer(plan, selected, wants_reason=context.wants_reason)
            if answer is not None:
                evidence = selected
    return Retrieved(
        status="success" if answer else "retrieval_only",
        answer=answer or render_answer(None, evidence, wants_reason=context.wants_reason)
        or _recommendation_answer(context, len(evidence)),
        applied_filters=context.applied_filters,
        score_filters=context.score_filters or None,
        exact_scores=sorted(context.exact_scores) or None,
        sources=_source_cards(db, evidence),
    )
