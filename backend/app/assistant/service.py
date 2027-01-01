"""Answer one chat turn: the model plans, the server filters, verifies and writes every fact."""
import logging
import ssl
from collections.abc import Sequence
from contextvars import ContextVar
from decimal import Decimal
from http.client import HTTPException
from threading import BoundedSemaphore, Event

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant import planner as assistant_planner
from app.assistant.catalogue import (
    Entry, istanbul_side_label, load_catalogue, matches, normalize_category, reviews_in_scope,
)
from app.assistant.planner import ClientDisconnected, Plan, build_messages, request_plan
from app.assistant.schemas import (
    MAX_ANSWER_LENGTH, MAX_SEEN_VENUES, MAX_SNIPPET_LENGTH, MAX_SOURCES, MAX_TURN_TEXT, MAX_TURNS, AppliedFilter,
    ChatRequest, ChatResult, ConversationState, ConversationTurn, Filters, HistoryTurn, NoEvidence, Retrieved,
    ScoreCondition, ScoreField, SourceCard,
)
from app.categories import category_key
from app.models import Photo, Place
from app.photo_storage import is_managed, managed_photo_url
from app.place_queries import public_fields
from app.places import public_router
from app.rag.embeddings import EmbeddingLoader
from app.rag.providers.http import OUT_OF_CAPACITY, ProviderError
from app.rag.providers.llm.interface import GenerationLoader
from app.schemas import PhotoUrl
from app.venue_scores import SCORE_DIMENSIONS, VALID_SCORES


logger = logging.getLogger(__name__)
# Each request waits on the provider in its own worker thread. Leave threads for the rest of the site.
model_slots = BoundedSemaphore(8)
current_deadline: ContextVar[float | None] = ContextVar("assistant_deadline", default=None)
current_disconnected: ContextVar[Event | None] = ContextVar("assistant_disconnected", default=None)
photo_url = TypeAdapter(PhotoUrl)
LABELS: dict[ScoreField, str] = {
    "rating": "Genel", "taste_score": "Lezzet", "price_score": "Fiyat", "atmosphere_score": "Ortam",
    "location_score": "Konum",
}
UNAVAILABLE = {
    "reservation": "Rezervasyon yapamıyorum ve masa uygunluğunu doğrulayamıyorum. Mekanla doğrudan iletişime geçebilirsin.",
    "menu_price": "Güncel menü fiyatlarını doğrulayamıyorum. Fiyat puanından tutar hesaplayamam.",
    "opening_hours": "Çalışma saatlerini yayınlanmış mekan verilerinden doğrulayamıyorum.",
    "not_in_records": "Bu bilgi yayınlanmış değerlendirmelerde yer almıyor, bu yüzden doğrulayamıyorum.",
    "out_of_scope": "Bu konuda yardımcı olamıyorum. Yalnızca Tadimetre'de yayınlanan mekanlar hakkında bilgi verebilirim.",
    "greeting": "Merhaba! Nasıl bir mekan aradığını yazarsan yayınlanmış değerlendirmelere göre öneride bulunabilirim.",
    "capabilities": (
        "Tadimetre'de yayınlanan mekanları ilçe, tür, puan veya yorumlara göre bulabilir, karşılaştırabilir "
        "ve yorumlarda ne yazdığını gösterebilirim."
    ),
}


TRANSIENT_RETRY_AFTER = 5
QUOTA_EXHAUSTED_MESSAGE = "Mekan Asistanı'nın günlük kullanım kotası doldu. Yarın tekrar deneyebilirsin."
RATE_LIMITED_MESSAGE = "Mekan Asistanı şu anda yoğun. Biraz sonra tekrar deneyebilirsin."
TIMEOUT_MESSAGE = "Mekan Asistanı yanıt vermekte gecikti. Biraz sonra tekrar deneyebilirsin."
TRUNCATED_ATTRIBUTES_NOTICE = (
    "Yanıt uzunluğu sınırı nedeniyle istenen tüm bilgiler metne sığmadı; "
    "kalan ayrıntılar için mekan kartlarına bakabilirsin."
)


class AssistantUnavailable(RuntimeError):
    def __init__(self, reason: str, *, message: str | None = None, retry_after: int | None = None):
        super().__init__(reason)
        self.reason = reason
        self.message = message
        self.retry_after = retry_after


def _unavailable_for(exc: Exception) -> AssistantUnavailable:
    if isinstance(exc, TimeoutError):
        return AssistantUnavailable("provider_timeout", message=TIMEOUT_MESSAGE, retry_after=TRANSIENT_RETRY_AFTER)
    if isinstance(exc, ProviderError):
        retry_after = (
            exc.retry_after if exc.retry_after_directive is not None else TRANSIENT_RETRY_AFTER
        )
        if exc.daily_quota_exhausted:
            return AssistantUnavailable(
                "provider_daily_quota_exhausted", message=QUOTA_EXHAUSTED_MESSAGE, retry_after=exc.retry_after,
            )
        if exc.code == OUT_OF_CAPACITY:
            return AssistantUnavailable("provider_capacity", retry_after=retry_after)
        if exc.rate_limited:
            return AssistantUnavailable(
                "provider_rate_limited", message=RATE_LIMITED_MESSAGE, retry_after=retry_after,
            )
        if exc.retryable:
            return AssistantUnavailable("provider_5xx", retry_after=retry_after)
        return AssistantUnavailable("provider_rejected")
    if isinstance(exc, (ConnectionError, HTTPException, ssl.SSLError)):
        return AssistantUnavailable("transport_error", retry_after=TRANSIENT_RETRY_AFTER)
    return AssistantUnavailable("plan", retry_after=TRANSIENT_RETRY_AFTER)


def number(value: Decimal | float) -> str:
    return f"{float(value):g}".replace(".", ",")


def score_text(entry: Entry, field: ScoreField) -> str:
    value = entry.scores.get(field)
    return f"{LABELS[field]} puanı {f'{number(value)}/5' if value is not None else 'yok'}"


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


def _source_cards(db: Session, entries: Sequence[Entry], quotes: dict[int, tuple[str, str]]) -> list[SourceCard]:
    covers = _cover_photos(db, [entry.id for entry in entries])
    return [
        SourceCard(
            venue_id=entry.id, name=entry.name, url=f"/mekanlar/{entry.id}", rating=float(entry.rating),
            district=entry.district, category=entry.category, cover_photo_url=covers.get(entry.id),
            source_type=quotes[entry.id][0] if entry.id in quotes else "venue_metadata",
            snippet=quotes[entry.id][1] if entry.id in quotes else "",
        )
        for entry in entries
    ]


def _resolve_quotes(plan: Plan, planned: Sequence[Entry], live: dict[int, Entry]) -> tuple[dict[int, tuple[str, str]], bool]:
    """Resolve sentence numbers to published text and report whether any requested reference was invalid."""
    snapshot = {entry.id: entry.sentences for entry in planned}
    chosen: dict[int, list[int]] = {}
    has_invalid = False
    for reference in plan.evidence:
        venue, _, index = reference.partition(".")
        if not (venue.isascii() and venue.isdecimal() and index.isascii() and index.isdecimal()):
            has_invalid = True
            continue
        identifier, position = int(venue), int(index) - 1
        sentences = snapshot.get(identifier, ())
        entry = live.get(identifier)
        if entry and 0 <= position < len(sentences) and sentences[position] in entry.sentences:
            positions = chosen.setdefault(identifier, [])
            if position not in positions:
                positions.append(position)
        else:
            has_invalid = True
    quotes = {}
    for identifier, positions in chosen.items():
        sentences = snapshot[identifier]
        first = sentences[positions[0]]
        kept = [positions[0]]
        for position in positions[1:3]:
            text = _excerpt(sentences, sorted([*kept, position]))
            if sentences[position].source == first.source and len(text) <= MAX_SNIPPET_LENGTH:
                kept.append(position)
        quotes[identifier] = first.source[0], _excerpt(sentences, sorted(kept))
    return quotes, has_invalid


def _quotes(plan: Plan, planned: Sequence[Entry], live: dict[int, Entry]) -> dict[int, tuple[str, str]]:
    """Resolve sentence numbers to published text. Unknown or since-edited sentences are dropped."""
    quotes, _ = _resolve_quotes(plan, planned, live)
    return quotes


def _excerpt(sentences, positions: list[int]) -> str:
    text = sentences[positions[0]].text
    for previous, current in zip(positions, positions[1:]):
        text += (" " if current == previous + 1 else " […] ") + sentences[current].text
    return text


def _distinct(entries: Sequence[Entry]) -> list[Entry]:
    """Keep the first evaluation of each physical venue."""
    return list({entry.venue_key: entry for entry in reversed(entries)}.values())[::-1]


def _order(entries: Sequence[Entry], plan: Plan) -> list[Entry]:
    fields = [plan.sort_by] if plan.sort_by else [
        item.field for item in plan.filters.scores if item.op in (">=", ">") and item.field != "rating"
    ]
    sign = 1 if plan.sort_by and plan.sort_order == "asc" else -1
    ranked = [entry for entry in entries if plan.sort_by is None or plan.sort_by in entry.scores]
    return sorted(ranked, key=lambda entry: (
        sign * sum(entry.scores.get(field, Decimal(0)) for field in fields), -entry.rating, entry.id,
    ))


def _describe(filters: Filters) -> str:
    parts = [" veya ".join(values) for values in (filters.districts, filters.categories) if values]
    if filters.address:
        parts.append(filters.address)
    words = {">=": "en az {}", ">": "{} üzeri", "=": "{}", "<=": "en fazla {}", "<": "{} altı"}
    parts += [f"{LABELS[s.field].lower()} puanı {words[s.op].format(number(s.value))}" for s in filters.scores]
    excluded = [*filters.exclude_districts, *filters.exclude_categories]
    if excluded:
        parts.append(f"{', '.join(excluded)} hariç")
    return " · ".join(parts)[:600]


def _reply_filters(filters: Filters, catalogue: Sequence[Entry]) -> dict:
    applied = []
    for kind, label, values in (
        ("district", "İlçe", filters.districts), ("category", "Kategori", filters.categories),
    ):
        if len(values) == 1:
            normalize = normalize_category if kind == "category" else category_key
            published = {normalize(getattr(entry, kind)): getattr(entry, kind) for entry in catalogue}
            resolved = published.get(normalize(values[0]))
            if resolved is None and kind == "district":
                resolved = istanbul_side_label(values[0])
            applied.append(AppliedFilter(type=kind, label=label, value=resolved or values[0]))
    scores = {
        item.field: item.value for item in filters.scores
        if item.field != "rating" and item.op in (">=", "=") and item.value in VALID_SCORES
    }
    exact = sorted({item.field for item in filters.scores if item.op == "=" and item.field in scores})
    return {"applied_filters": applied, "score_filters": scores or None, "exact_scores": exact or None}


def _join(lines: Sequence[str]) -> str:
    """Drop whole trailing lines rather than cutting a quotation or a score."""
    kept: list[str] = []
    for line in lines:
        if kept and len("\n".join([*kept, line])) > MAX_ANSWER_LENGTH:
            break
        kept.append(line)
    return "\n".join(kept)


def _legacy_state(state: ConversationState | None, history: Sequence[HistoryTurn]) -> ConversationState:
    if state is None:
        filters = Filters()
        if history:
            last = history[-1]
            exact = last.exact_scores or ()
            filters = Filters(
                districts=[last.filters.district] if last.filters.district else [],
                categories=[last.filters.category] if last.filters.category else [],
                scores=[ScoreCondition(field=key, op="=" if key in exact else ">=", value=value)
                        for key, value in (last.score_filters or {}).items()],
            )
        return ConversationState(
            turns=[ConversationTurn(user=t.user_message[:MAX_TURN_TEXT], venue_ids=t.venue_ids) for t in history],
            filters=filters,
            reference_ids=next((t.venue_ids for t in reversed(history) if t.venue_ids), []),
        )
    if state.search is not None and not state.turns:
        search = state.search
        scores = [ScoreCondition(field=key, op="=" if key in search.exact_scores else ">=", value=value)
                  for key, value in search.score_filters.items()]
        if search.min_rating is not None:
            scores.append(ScoreCondition(field="rating", op=">=", value=search.min_rating))
        return state.model_copy(update={"filters": Filters(
            districts=[search.district] if search.district else [],
            categories=[search.category] if search.category else [],
            exclude_districts=search.excluded_districts, exclude_categories=search.excluded_categories, scores=scores,
        )})
    return state


def _recommend(
    db: Session, plan: Plan, state: ConversationState, planned: Sequence[Entry], catalogue: Sequence[Entry],
    seen: set[int],
) -> ChatResult:
    filters = _reply_filters(plan.filters, catalogue)
    shown = set(state.reference_ids)
    eligible = [
        entry for entry in catalogue if matches(entry, plan.filters)
        and not (plan.exclude_shown and entry.venue_key in seen)
        and not (plan.only_shown and shown and entry.id not in shown)
    ]
    criteria = _describe(plan.filters)
    details = f" ({criteria})" if criteria else ""
    if not eligible:
        subject = "Bu ölçütlerle başka bir mekan kalmadı" if plan.exclude_shown else "Bu ölçütlere uygun bir mekan bulamadım"
        return NoEvidence(
            status="no_matching_venue", answer=f"{subject}{details}. İstersen koşulları değiştirebiliriz.", **filters,
        )
    quotes = {}
    if plan.review_based:
        quotes = _quotes(plan, planned, {entry.id: entry for entry in eligible})
        # Without a sentence behind it, a venue cannot be offered for something only a review can show.
        eligible = [entry for entry in eligible if entry.id in quotes]
        if not eligible:
            return NoEvidence(
                status="insufficient_evidence",
                answer=f"Yayınlanmış yorumlarda bunu doğrulayan bir mekan bulamadım{details}.", **filters,
            )
        if plan.sort_by is None:
            order = list(quotes)
            eligible.sort(key=lambda entry: order.index(entry.id))
        else:
            eligible = _order(eligible, plan)
    else:
        eligible = _order(eligible, plan)
    ranked = _distinct(eligible)
    if not ranked:
        return NoEvidence(
            status="insufficient_evidence", answer="Bu puan için yayınlanmış bir değerlendirme yok.", **filters,
        )
    limit = plan.limit or MAX_SOURCES
    chosen = ranked[:limit]
    if plan.sort_by and limit == 1:
        # A tie for first place has more than one correct answer.
        best = ranked[0].scores[plan.sort_by]
        chosen = [entry for entry in ranked if entry.scores[plan.sort_by] == best][:MAX_SOURCES]
    if quotes:
        lines = ["Yorumlara göre şunu önerebilirim 👇" if len(chosen) == 1 else "Yorumlara göre şunları önerebilirim 👇"]
        lines += [f"{entry.name} · “{quotes[entry.id][1]}”" for entry in chosen]
    else:
        total = len(ranked)
        lines = [
            "Senin için bir mekan buldum 👇" if len(chosen) == 1
            else f"Senin için {len(chosen)} mekan buldum 👇" if total == len(chosen)
            else f"Uygun {total} mekandan {len(chosen)} tanesi 👇"
        ]
        fields = list(dict.fromkeys([*([plan.sort_by] if plan.sort_by else []), *(s.field for s in plan.filters.scores)]))
        if fields:
            lines += [f"{entry.name} · " + ", ".join(score_text(entry, field) for field in fields) for entry in chosen]
    return Retrieved(status="success", answer=_join(lines), sources=_source_cards(db, chosen, quotes), **filters)


def _compare(db: Session, plan: Plan, entries: Sequence[Entry], filters: dict) -> ChatResult:
    fields: list[ScoreField] = [field for field in dict.fromkeys(plan.attributes) if field in LABELS]
    use_table = not fields or (len(entries) == 2 and set(SCORE_DIMENSIONS).issubset(fields))
    if not use_table:
        lines = []
        for field in fields:
            values = [entry.scores.get(field) for entry in entries]
            line = f"{LABELS[field]} puanı · " + ", ".join(
                f"{entry.name} {number(value) + '/5' if value is not None else 'puan yok'}"
                for entry, value in zip(entries, values)
            )
            if None not in values:
                leaders = [entry.name for entry, value in zip(entries, values) if value == max(values)]
                line += ". Eşitler." if len(leaders) == len(entries) else f". {' ve '.join(leaders)} önde."
            lines.append(line)
    else:
        # The widget turns exactly this layout into a table when there are two venues.
        lines = [f"{i}. {entry.name} · Tadimetre {number(entry.rating)}/5" for i, entry in enumerate(entries, 1)]
        for field in SCORE_DIMENSIONS:
            values = [entry.scores.get(field) for entry in entries]
            if None in values:
                verdict = "karşılaştırılamıyor"
            elif len(set(values)) == 1:
                verdict = "eşit"
            else:
                leaders = [f"{i}." for i, value in enumerate(values, 1) if value == max(values)]
                verdict = f"{' ve '.join(leaders)} mekan önde"
            shown = " / ".join("—" if value is None else number(value) for value in values)
            lines.append(f"{LABELS[field]} {shown} ({verdict})")
    return Retrieved(status="success", answer=_join(lines), sources=_source_cards(db, entries, {}), **filters)


def _answer_attribute_facts(entry: Entry, attributes: Sequence[str]) -> list[str]:
    facts = []
    for field in dict.fromkeys(attributes):
        if field in LABELS:
            facts.append(score_text(entry, field))
        else:
            facts.append({
                "address": entry.address, "district": entry.district, "category": entry.category,
                "visit_date": f"Son ziyaret {entry.visited}",
            }[field])
    return facts


def _answer(
    db: Session, plan: Plan, entries: Sequence[Entry], quotes: dict[int, tuple[str, str]], filters: dict,
    *, max_length: int = MAX_ANSWER_LENGTH,
) -> ChatResult:
    full_lines = []
    attr_lines = []
    for entry in entries:
        facts = _answer_attribute_facts(entry, plan.attributes)
        attr_line = " · ".join([entry.name, *facts]) if facts else f"Aradığın mekan {entry.name} 👇"
        attr_lines.append(attr_line)
        full_facts = [*facts, f"“{quotes[entry.id][1]}”"] if entry.id in quotes else facts
        full_lines.append(" · ".join([entry.name, *full_facts]) if full_facts else f"Aradığın mekan {entry.name} 👇")

    if len("\n".join(full_lines)) <= max_length:
        answer = "\n".join(full_lines)
    elif plan.attributes and len("\n".join(attr_lines)) <= max_length:
        # Keep every requested attribute (including addresses) intact; attach quotes only while fitting budget.
        fitted = list(attr_lines)
        for index, full_line in enumerate(full_lines):
            candidate = [*fitted[:index], full_line, *fitted[index + 1 :]]
            if len("\n".join(candidate)) <= max_length:
                fitted[index] = full_line
        answer = "\n".join(fitted)
    elif plan.attributes:
        # Not all requested attributes fit within max_length; keep what fits and explicitly acknowledge omission.
        inner_budget = max_length - len(TRUNCATED_ATTRIBUTES_NOTICE) - 1
        if inner_budget <= 0:
            answer = TRUNCATED_ATTRIBUTES_NOTICE[:max_length]
        else:
            kept: list[str] = []
            for line in attr_lines:
                candidate = "\n".join([*kept, line])
                if len(candidate) <= inner_budget:
                    kept.append(line)
                else:
                    break
            if not kept:
                first = attr_lines[0]
                kept.append((first[: inner_budget - 1].rstrip() + "…") if inner_budget >= 2 else first[:inner_budget])
            answer = "\n".join([*kept, TRUNCATED_ATTRIBUTES_NOTICE])
    else:
        kept = []
        for line in full_lines:
            if kept and len("\n".join([*kept, line])) > max_length:
                break
            kept.append(line)
        answer = "\n".join(kept)
    return Retrieved(status="success", answer=answer, sources=_source_cards(db, entries, quotes), **filters)


def _append_notices(reply: ChatResult, notices: Sequence[str]) -> ChatResult:
    extra = [notice for notice in dict.fromkeys(notices) if notice not in reply.answer]
    if not extra:
        return reply
    notice_block = _join(extra)
    combined = f"{reply.answer}\n{notice_block}"
    if len(combined) <= MAX_ANSWER_LENGTH:
        return reply.model_copy(update={"answer": combined})
    # Reserve space for all required scope notices so long supported answers never silently drop them.
    available = MAX_ANSWER_LENGTH - len(notice_block) - 1
    if available <= 0:
        return reply.model_copy(update={"answer": notice_block})
    kept_body: list[str] = []
    for line in reply.answer.splitlines():
        candidate = "\n".join([*kept_body, line])
        if len(candidate) <= available:
            kept_body.append(line)
        else:
            break
    if not kept_body:
        first = reply.answer.splitlines()[0]
        trimmed = (first[: available - 1].rstrip() + "…") if available >= 2 else first[:available]
        kept_body.append(trimmed)
    return reply.model_copy(update={"answer": "\n".join([*kept_body, notice_block])})


def _reply(
    db: Session, plan: Plan, state: ConversationState, planned: Sequence[Entry], catalogue: Sequence[Entry],
    seen: set[int],
) -> ChatResult:
    extra_topics = plan.resolved_unavailable_topics()
    extra_notices = [UNAVAILABLE[topic] for topic in extra_topics]
    if plan.action == "recommend":
        return _append_notices(_recommend(db, plan, state, planned, catalogue, seen), extra_notices)
    filters = _reply_filters(state.filters, catalogue)
    if plan.action == "unavailable":
        return NoEvidence(
            status="insufficient_evidence", answer=_join(extra_notices), **filters,
        )
    live = {entry.id: entry for entry in catalogue}
    quotes, has_invalid_evidence = _resolve_quotes(plan, planned, live) if plan.action == "answer" else ({}, False)
    # The quoted sentence may belong to another evaluation of the venue the plan names.
    quoted = {live[identifier].venue_key: live[identifier] for identifier in quotes}
    named = [
        live[i] if i in quotes else quoted.get(live[i].venue_key, live[i])
        for i in dict.fromkeys(plan.venue_ids or quotes) if i in live
    ]
    entries = _distinct(named)[:MAX_SOURCES]
    if plan.action == "compare" and len(entries) >= 2:
        return _append_notices(_compare(db, plan, entries, filters), extra_notices)
    if plan.action == "answer" and entries:
        missing_requested_evidence = bool(plan.evidence) and (not quotes or has_invalid_evidence)
        answer_notices = (
            list(dict.fromkeys([UNAVAILABLE["not_in_records"], *extra_notices]))
            if missing_requested_evidence else extra_notices
        )
        if missing_requested_evidence and not quotes and not plan.attributes:
            return NoEvidence(status="insufficient_evidence", answer=_join(answer_notices), **filters)
        if not plan.attributes and not quotes and extra_notices:
            return NoEvidence(status="insufficient_evidence", answer=_join(extra_notices), **filters)
        reserved = (len(_join(answer_notices)) + 1) if answer_notices else 0
        body_budget = max(1, MAX_ANSWER_LENGTH - reserved)
        return _append_notices(_answer(db, plan, entries, quotes, filters, max_length=body_budget), answer_notices)
    question = "Karşılaştırmak istediğin mekanları" if plan.action == "compare" else "Hangi mekanı kastettiğini"
    fallback = NoEvidence(status="insufficient_evidence", answer=f"{question} yazar mısın?", **filters)
    return _append_notices(fallback, extra_notices) if extra_notices else fallback


def _next_state(
    state: ConversationState, request: ChatRequest, plan: Plan, reply: ChatResult, catalogue: Sequence[Entry],
) -> ConversationState:
    ids = [source.venue_id for source in reply.sources]
    keys = {entry.id: entry.venue_key for entry in catalogue}
    seen = list(dict.fromkeys([*state.seen_venue_keys, *(keys[identifier] for identifier in ids)]))
    turn = ConversationTurn(user=request.message[:MAX_TURN_TEXT], action=plan.action, venue_ids=ids)
    return ConversationState(
        turns=[*state.turns, turn][-MAX_TURNS:],
        filters=plan.filters if plan.action == "recommend" else state.filters,
        reference_ids=ids or state.reference_ids,
        # Keep the most recent venues when a very long conversation reaches the limit.
        seen_venue_keys=seen[-MAX_SEEN_VENUES:],
    )


def _check_budget(deadline: float, stage: str, disconnected: Event | None) -> None:
    if disconnected is not None and disconnected.is_set():
        raise ClientDisconnected(stage)
    if assistant_planner.perf_counter() >= deadline:
        raise TimeoutError(f"Assistant deadline exhausted at {stage}")


def respond(
    db: Session,
    request: ChatRequest,
    loader: EmbeddingLoader,
    generation_loader: GenerationLoader,
    *,
    deadline: float | None = None,
    disconnected: Event | None = None,
) -> ChatResult:
    clock = assistant_planner.perf_counter
    started = clock()
    active_deadline = deadline if deadline is not None else current_deadline.get()
    active_disconnected = disconnected if disconnected is not None else current_disconnected.get()
    state = _legacy_state(request.conversation, request.history)
    try:
        settings = generation_loader()
    except Exception as exc:
        raise AssistantUnavailable("generation_setup") from exc
    if settings is None:
        raise AssistantUnavailable("generation_not_configured")
    effective_deadline = (
        min(active_deadline, started + settings.timeout)
        if active_deadline is not None else started + settings.timeout
    )
    def _cancel_guard(stage: str) -> None:
        if active_disconnected is not None and active_disconnected.is_set():
            raise ClientDisconnected(stage)

    try:
        _check_budget(effective_deadline, "before_catalogue", active_disconnected)
        planned = load_catalogue(db, deadline=effective_deadline, clock=clock)
        _check_budget(effective_deadline, "before_reviews", active_disconnected)
        reviews = reviews_in_scope(
            db, planned, request.message, set(state.reference_ids), loader,
            deadline=effective_deadline, clock=clock, disconnected=active_disconnected,
            check_cancelled=_cancel_guard,
        )
        # Do not hold a transaction open while waiting for the provider.
        db.rollback()
        _check_budget(effective_deadline, "before_plan", active_disconnected)
    except ClientDisconnected:
        raise
    except TimeoutError as exc:
        raise _unavailable_for(exc) from exc

    if not model_slots.acquire(blocking=False):
        raise AssistantUnavailable("model_busy", retry_after=TRANSIENT_RETRY_AFTER)
    try:
        plan = request_plan(
            settings,
            build_messages(planned, reviews, state, request.message),
            deadline=effective_deadline,
            disconnected=active_disconnected,
        )
    except ClientDisconnected:
        raise
    except Exception as exc:
        raise _unavailable_for(exc) from exc
    finally:
        model_slots.release()

    # Publication, scores and review text may have changed in the meantime.
    try:
        _check_budget(effective_deadline, "before_reload", active_disconnected)
        catalogue = load_catalogue(db, deadline=effective_deadline, clock=clock)
        keys = {entry.id: entry.venue_key for entry in catalogue}
        seen = {*state.seen_venue_keys, *(keys[i] for turn in state.turns for i in turn.venue_ids if i in keys)}
        reply = _reply(db, plan, state, planned, catalogue, seen)
        _check_budget(effective_deadline, "after_reply", active_disconnected)
    except ClientDisconnected:
        raise
    except TimeoutError as exc:
        raise _unavailable_for(exc) from exc

    logger.info(
        "Assistant reply action=%s status=%s sources=%d catalogue=%d ms=%.1f",
        plan.action, reply.status, len(reply.sources), len(catalogue), (clock() - started) * 1000,
    )
    if request.conversation is None:
        return reply
    return reply.model_copy(update={"conversation": _next_state(state, request, plan, reply, catalogue)})
