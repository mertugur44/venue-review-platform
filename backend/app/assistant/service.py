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

from app.assistant.catalogue import ALTERNATIVE_PREFIX, catalogue_question, excluding_shown_venue_ids, find_public_venue
from app.assistant.context import (
    SearchContext, comparison_names, follow_up_comparison_criteria, resolve_context, resolve_public_comparison,
    structured_comparison, structured_multi_search,
)
from app.assistant.generation import generate_plan, render_answer, review_quote
from app.assistant.preferences import LABELS, score_intent
from app.assistant.schemas import (
    MAX_ANSWER_LENGTH, MAX_SNIPPET_LENGTH, MAX_SOURCES, ChatRequest, ChatResult, HistoryTurn, NoEvidence, Retrieved, SourceCard,
)
from app.categories import TURKISH_LOWER, category_key
from app.models import Photo, Place
from app.photo_storage import is_managed, managed_photo_url
from app.place_queries import physical_venue_key, place_filter_conditions, public_fields
from app.places import public_router
from app.rag.embeddings import EmbeddingLoader, EmbeddingProvider, normalize_embedding
from app.rag.providers.llm.interface import GenerationLoader, GenerationSettings, NativeToolProvider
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
            return []
        # Check the runner-up even when it falls just outside the absolute cutoff.
        if len(hits) == 2 and hits[1].cosine_distance - hits[0].cosine_distance < MIN_DISTANCE_GAP:
            return []
        best = hits[0]
        if context.original_question:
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
        return _revalidate_evidence(db, [best], context) if context.original_question else [best]
    finally:
        inference_slot.release()


def _no_matching(context: SearchContext) -> NoEvidence:
    answer = "Bu filtrelerle eşleşen bir mekan bulamadım."
    if context.score_filters:
        criteria = [
            f"{LABELS[dimension].lower()} puanı "
            f"{'' if dimension in context.exact_scores else 'en az '}{minimum:g}".replace(".", ",")
            for dimension, minimum in context.score_filters.items()
        ]
        criteria.extend(f"{item.label.lower()} {item.value}" for item in context.applied_filters)
        answer = f"Şu ölçütlerin tümünü karşılayan bir mekan bulamadım ({', '.join(criteria)})."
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
    db: Session, context: SearchContext, *, browse_categories: bool = False, max_results: int = MAX_SOURCES,
) -> ChatResult | None:
    if not any((
        context.category, context.district, context.min_rating, context.score_filters,
    )):
        return None
    filters = {
        "applied_filters": context.applied_filters, "score_filters": context.score_filters or None,
        "exact_scores": sorted(context.exact_scores) or None,
    }
    grouped = context.confirmed_scores and not (context.category or context.query or context.place_ids)
    limit = 1 if context.query or (context.bare_category and not browse_categories) else max_results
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


def _comparison_answer(evidence: Sequence[PlaceEvidence], *, include_notes: bool) -> str:
    def score(value: Decimal) -> str:
        return format(value.normalize(), "f").replace(".", ",")

    lines = [
        f"{index}. {item.place_name} · Tadimetre {score(item.rating)}/5"
        for index, item in enumerate(evidence, start=1)
    ]
    for dimension in SCORE_DIMENSIONS:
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
    db: Session, question: str, context: SearchContext, settings: GenerationSettings, count: int,
    *, require_all: bool = True,
) -> ChatResult:
    if context.place_ids == []:
        return _no_matching(context)
    metadata = metadata_place_sources(db, **context.scope, limit=count, include_scores=SCORE_DIMENSIONS)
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


def _catalogue_reply(
    db: Session, ids: list[int], attribute: str | None, *, previous: HistoryTurn | None = None,
) -> ChatResult:
    scope = SearchContext("", None, None, ids).scope
    preferences = SearchContext(
        "", previous.filters.district if previous else None, previous.filters.category if previous else None, ids,
    )
    filters = {
        "applied_filters": preferences.applied_filters,
        "score_filters": previous.score_filters if previous else None,
        "exact_scores": previous.exact_scores if previous else None,
    }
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


def respond(
    db: Session, request: ChatRequest, loader: EmbeddingLoader, generation_loader: GenerationLoader,
) -> ChatResult:
    workflow = structured_comparison(request.message)
    follow_up = follow_up_comparison_criteria(request.message)
    names = comparison_names(request.message) if workflow is None and follow_up is None else []
    comparison_requested = bool(names or workflow or follow_up is not None)
    comparison_settings = _load_generation(generation_loader) if comparison_requested else None
    if comparison_settings is not None and isinstance(comparison_settings.provider, NativeToolProvider):
        if follow_up is not None:
            ids = request.history[-1].venue_ids if request.history else []
            if len(ids) < 2:
                return NoEvidence(
                    status="insufficient_evidence", answer="Karşılaştırmak istediğin mekanları belirtir misin?",
                    applied_filters=[],
                )
            context = resolve_context(db, request, browse_categories=True, comparison_criteria=follow_up)
            if context.clarification or context.query:
                return NoEvidence(
                    status="insufficient_evidence",
                    answer=context.clarification or "Bu ölçütü doğrulamak için yeterli değerlendirme bulamadım.",
                    applied_filters=context.applied_filters,
                    score_filters=context.score_filters or None,
                    exact_scores=sorted(context.exact_scores) or None,
                )
            keys = dict(db.execute(select(Place.id, physical_venue_key).where(
                *public_fields, Place.id.in_(ids),
            )).all())
            if len(keys) != len(ids):
                return _no_matching(context)
            distinct = {}
            for evaluation_id in ids:
                distinct.setdefault(keys[evaluation_id], evaluation_id)
            ids = list(distinct.values())
            return _compare_places(
                db, request.message, replace(context, place_ids=ids), comparison_settings, len(ids), require_all=False,
            )
        if names and (ids := resolve_public_comparison(db, names)) is not None:
            return _compare_places(db, request.message, SearchContext("", None, None, ids), comparison_settings, len(ids))
        if workflow:
            criteria, count = workflow
            comparison = resolve_context(db, request.model_copy(update={"message": criteria}), browse_categories=True)
            if not (comparison.query or comparison.clarification) and any((
                comparison.district, comparison.category, comparison.score_filters, comparison.min_rating,
            )):
                return _compare_places(db, request.message, comparison, comparison_settings, count)
    browse_categories = os.getenv("RAG_MODE", "local").strip() == "production"
    if browse_categories and (multi := structured_multi_search(request.message)):
        criteria, count = multi
        context = resolve_context(db, request.model_copy(update={"message": criteria}), browse_categories=True)
        if not (context.query or context.clarification) and context.category:
            return _metadata_reply(db, context, browse_categories=True, max_results=count) or _no_matching(context)
    alternative = ALTERNATIVE_PREFIX.match(request.message)
    if alternative and score_intent(request.message.lower()).confirmed:
        alternative = None
    if alternative:
        criteria = request.message[alternative.end():].strip(" .?!")
        context = resolve_context(
            db, request.model_copy(update={"message": f"peki {criteria}".strip()}), browse_categories=True,
        )
        shown_ids = {identifier for turn in request.history for identifier in turn.venue_ids}
        if shown_ids:
            context = replace(context, place_ids=excluding_shown_venue_ids(db, shown_ids, context.place_ids))
    else:
        context = resolve_context(db, request, browse_categories=browse_categories)
        if not comparison_requested and not context.clarification:
            name, attribute = catalogue_question(request.message)
            if attribute and not name and request.history and request.history[-1].venue_ids:
                previous = request.history[-1]
                return _catalogue_reply(db, previous.venue_ids, attribute, previous=previous)
            if name and context.query and not (attribute and score_intent(request.message.lower()).confirmed):
                ids = find_public_venue(db, name)
                if ids is not None or attribute:
                    return _catalogue_reply(db, ids or [], attribute)
    if context.clarification:
        return NoEvidence(
            status="insufficient_evidence", answer=context.clarification, applied_filters=context.applied_filters,
            score_filters=context.score_filters or None, exact_scores=sorted(context.exact_scores) or None,
        )
    if not _has_candidates(db, context):
        return _no_matching(context)
    if (context.score_filters or context.bare_category or (alternative and context.category)) and not context.query:
        return _metadata_reply(db, context, browse_categories=browse_categories) or _no_matching(context)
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
        settings = comparison_settings if comparison_requested else _load_generation(generation_loader)
        if settings is not None:
            # Do not hold the retrieval transaction open during generation.
            db.rollback()
            plan = generate_plan(settings, request.message, evidence)
            evidence = _revalidate_evidence(db, evidence, context)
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
