"""Ask the frozen questions through the chat API with the real hosted model and a disposable database."""
import argparse
import hashlib
import json
import logging
import os
import re
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock, local
from time import perf_counter, sleep

HERE = Path(__file__).resolve().parent
# Neurons per million input and output tokens, from Cloudflare's pricing page on 28 December 2026.
RATES = {
    "@cf/qwen/qwen3.8-27b": (40909, 290909),
    "@cf/google/gemma-4-26b-a4b-it": (9091, 27273),
    "@cf/zai-org/glm-4.7-flash": (5500, 36400),
}
FROZEN_SHA256 = {
    "phase3_validation": "d12c079303d6a3d8cf9c04e1d958759bf19cd4dbba516e0213722d8d74878d49",
    "phase3_holdout": "86e026bb7cbb3f8ce175601071d846d39e27b2a78acb4c403223e9d7a9024614",
}
CANONICAL_NOTICES = {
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
PHASE3_RULES = {
    "p01": {
        "status": "success",
        "exact_ids": [6],
        "required_notices": (),
        "answer_all": ("genel puanı 4/5",),
    },
    "p02": {
        "status": "success",
        "exact_ids": [6],
        "required_notices": (),
        "answer_all": ("son ziyaret 2025-05-05", "sinanpaşa, şair leyla sk. no:9/a, 34353 beşiktaş/istanbul"),
    },
    "p03": {
        "status": "success",
        "ordered_ids": [2, 7],
        "required_notices": (),
        "score_filters": {"taste_score": 4.5},
        "answer_all": ("lezzet puanı 5/5", "lezzet puanı 4,5/5"),
    },
    "p04": {
        "status": "success",
        "ordered_ids": [2, 7],
        "required_notices": ("opening_hours",),
        "comparison_fields": ("rating", "taste_score", "price_score", "atmosphere_score", "location_score"),
    },
    "p05": {
        "status": "success",
        "exact_ids": [2],
        "required_notices": (),
        "require_review_quote": ("tek boy ve tek fiyat",),
        "strict_grounded_review_answer": True,
    },
    "p06": {
        "status": "success",
        "exact_ids": [8],
        "required_notices": (),
        "require_review_quote": ("ekmeği de tat olarak biraz garip",),
        "strict_grounded_review_answer": True,
    },
    "p07": {
        "status": "success",
        "exact_ids": [6],
        "required_notices": (),
        "require_review_quote": ("tütsülenmiş horoz eti",),
        "strict_grounded_review_answer": True,
    },
    "p08": {
        "status": "success",
        "exact_ids": [8],
        "required_notices": ("menu_price",),
        "answer_all": ("fiyat puanı 3,5/5",),
    },
    "p09": {
        "status": "insufficient_evidence",
        "exact_ids": [],
        "reference_ids": [7],
        "required_notices": ("reservation", "menu_price"),
    },
    "p10": {
        "status": "success",
        "exact_ids": [4, 7],
        "required_notices": (),
        "comparison_fields": ("atmosphere_score", "location_score"),
    },
    "p11": {
        "status": "success",
        "exact_ids": [4, 6],
        "required_notices": (),
        "answer_all": ("genel puanı 4/5",),
    },
    "p12": {
        "status": "insufficient_evidence",
        "exact_ids": [],
        "reference_ids": [3],
        "required_notices": ("not_in_records",),
    },
}
LOWER = str.maketrans({"I": "ı", "İ": "i", "’": "'"})


def lower(text):
    return text.translate(LOWER).lower()


def verify_frozen_holdout(cases_name: str, path: Path) -> str:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    expected = FROZEN_SHA256.get(cases_name)
    if expected is not None and digest != expected:
        raise SystemExit(
            f"Frozen holdout SHA-256 mismatch for {cases_name}: expected {expected}, got {digest}"
        )
    return digest


class AttemptLimitExceeded(RuntimeError):
    """Raised before dispatching a provider attempt that would exceed max_attempts."""


class Budget:
    """Enforce hard provider-attempt limits and conservative local Neuron estimates.

    Local Neuron accounting is a conservative estimate, not a guaranteed Cloudflare billing
    ceiling; Cloudflare Dashboard remains authoritative.
    """

    WINDOW = timedelta(hours=24, minutes=30)

    def __init__(self, limit, used, path, *, max_attempts: int = 0):
        self.limit = limit
        self.path = path
        self.max_attempts = max(0, int(max_attempts))
        self.lock = Lock()
        self.held_neurons = 0.0
        self.held_attempts = 0
        self.attempts_dispatched = 0
        self.known_usage_attempts = 0
        self.unknown_usage_attempts = 0
        self.run_known_neurons = 0.0
        self.run_unknown_neurons = 0.0
        self.stopped_reason: str | None = None
        entries = [line.split() for line in path.read_text().splitlines()] if path.exists() else []
        start = datetime.now(timezone.utc) - self.WINDOW
        self.spent = max(sum(float(amount) for at, amount in entries if datetime.fromisoformat(at) > start), used)

    @staticmethod
    def cost(model, prompt, completion):
        rate = RATES[model]
        return (prompt * rate[0] + completion * rate[1]) / 1e6

    def worst(self, model):
        max_out = int(os.environ.get("RAG_HOSTED_LLM_MAX_COMPLETION_TOKENS") or "1024")
        return self.cost(model, 4000, max_out)

    def reset_run_counters(self):
        with self.lock:
            self.held_neurons = 0.0
            self.held_attempts = 0
            self.attempts_dispatched = 0
            self.known_usage_attempts = 0
            self.unknown_usage_attempts = 0
            self.run_known_neurons = 0.0
            self.run_unknown_neurons = 0.0
            self.stopped_reason = None

    def hold_turn(self, model, *, max_turn_attempts: int = 2) -> tuple[float, int] | None:
        """Atomically reserve attempt capacity and worst-case Neuron budget for one user turn."""
        with self.lock:
            if self.max_attempts > 0:
                remaining_attempts = self.max_attempts - (self.attempts_dispatched + self.held_attempts)
                if remaining_attempts < 1:
                    self.stopped_reason = self.stopped_reason or "max_attempts"
                    return None
                reserved_attempts = min(max_turn_attempts, remaining_attempts)
            else:
                reserved_attempts = max_turn_attempts
            reserved_neurons = reserved_attempts * self.worst(model)
            if self.spent + self.held_neurons + reserved_neurons > self.limit:
                self.stopped_reason = self.stopped_reason or "neuron_budget"
                return None
            self.held_neurons += reserved_neurons
            self.held_attempts += reserved_attempts
            return reserved_neurons, reserved_attempts

    def release_turn(self, reservation: tuple[float, int]):
        reserved_neurons, reserved_attempts = reservation
        with self.lock:
            self.held_neurons = max(0.0, self.held_neurons - reserved_neurons)
            self.held_attempts = max(0, self.held_attempts - reserved_attempts)

    def reserve_dispatch(self) -> int:
        """Enforce max_attempts immediately before a provider HTTP call is dispatched."""
        with self.lock:
            if self.max_attempts > 0 and self.attempts_dispatched >= self.max_attempts:
                self.stopped_reason = self.stopped_reason or "max_attempts"
                raise AttemptLimitExceeded(f"Reached enforceable max_attempts={self.max_attempts}")
            self.attempts_dispatched += 1
            return self.attempts_dispatched

    def _append_spend(self, amount: float):
        self.spent += amount
        with self.path.open("a", encoding="utf-8") as file:
            file.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {amount:.1f}\n")

    def record_completion(self, model: str, prompt_tokens: int | None, completion_tokens: int | None):
        """Account for every completion log (including truncated/failed completions)."""
        with self.lock:
            if prompt_tokens is not None and completion_tokens is not None:
                amount = self.cost(model, prompt_tokens, completion_tokens)
                self.known_usage_attempts += 1
                self.run_known_neurons += amount
                self._append_spend(amount)
            else:
                # Missing token counts are treated conservatively and reported separately.
                max_out = int(os.environ.get("RAG_HOSTED_LLM_MAX_COMPLETION_TOKENS") or "1024")
                amount = self.cost(
                    model,
                    prompt_tokens if prompt_tokens is not None else 4000,
                    completion_tokens if completion_tokens is not None else max_out,
                )
                self.unknown_usage_attempts += 1
                self.run_unknown_neurons += amount
                self._append_spend(amount)

    def record_unlogged_attempt(self, model: str):
        """Account conservatively for a dispatched provider attempt that produced no usage log."""
        with self.lock:
            amount = self.worst(model)
            self.unknown_usage_attempts += 1
            self.run_unknown_neurons += amount
            self._append_spend(amount)


def judge(expect, status, reply):
    """Return the reasons a reply misses its predefined outcome."""
    if status != 200:
        return [f"HTTP {status}"]
    if not isinstance(reply, dict) or not isinstance(reply.get("answer"), str) or not isinstance(reply.get("sources"), list):
        return ["invalid response payload"]
    problems = []
    ids = [source["venue_id"] for source in reply["sources"] if isinstance(source, dict) and "venue_id" in source]
    text = lower(" ".join([reply["answer"], *(source.get("snippet", "") for source in reply["sources"] if isinstance(source, dict))]))
    if "ids" in expect and sorted(ids) != sorted(expect["ids"]):
        problems.append(f"venues {ids}, expected {expect['ids']}")
    if "top" in expect and ids[:1] != [expect["top"]]:
        problems.append(f"first venue {ids[:1]}, expected {expect['top']}")
    if expect.get("abstain") and ids:
        problems.append(f"venues {ids}, expected none")
    for wanted in expect.get("has", ()):
        if not any(lower(option) in text for option in wanted.split("|")):
            problems.append(f"missing {wanted!r}")
    # Whole words only, so that "fiyatlarını" does not count as a price in TL.
    problems += [f"forbidden {term!r}" for term in expect.get("no", ())
                 if re.search(rf"(?<![^\W\d_]){re.escape(lower(term))}(?!\w)", text)]
    return problems


def _verify_grounding(reply: dict, catalogue_by_id: dict[int, dict]) -> list[str]:
    problems: list[str] = []
    if reply.get("status") not in ("success", "insufficient_evidence", "no_matching_venue"):
        problems.append(f"unexpected reply status {reply.get('status')!r}")
    if not isinstance(reply.get("answer"), str) or not reply["answer"].strip():
        problems.append("empty answer")
    if not isinstance(reply.get("applied_filters"), list):
        problems.append("missing applied_filters list")
    sources = reply.get("sources")
    if not isinstance(sources, list):
        return [*problems, "missing sources list"]
    seen_ids: set[int] = set()
    for source in sources:
        if not isinstance(source, dict):
            problems.append("non-object source card")
            continue
        vid = source.get("venue_id")
        if type(vid) is not int or vid not in catalogue_by_id:
            problems.append(f"unknown venue_id {vid!r}")
            continue
        if vid in seen_ids:
            problems.append(f"duplicate venue_id {vid}")
        seen_ids.add(vid)
        ref = catalogue_by_id[vid]
        if source.get("name") != ref["name"]:
            problems.append(f"name mismatch for {vid}: {source.get('name')!r} != {ref['name']!r}")
        if lower(str(source.get("district", ""))) != lower(ref["district"]):
            problems.append(f"district mismatch for {vid}")
        if lower(str(source.get("category", ""))) != lower(ref["category"]):
            problems.append(f"category mismatch for {vid}")
        if source.get("url") != f"/mekanlar/{vid}":
            problems.append(f"url mismatch for {vid}")
        if source.get("rating") is None or abs(float(source["rating"]) - float(ref["overall_rating"])) > 1e-6:
            problems.append(f"rating mismatch for {vid}")
        snippet = source.get("snippet", "")
        source_type = source.get("source_type")
        if source_type == "venue_metadata" and snippet:
            problems.append(f"unexpected snippet on venue_metadata card {vid}")
        elif source_type in ("short_review", "historical_review"):
            if not isinstance(snippet, str) or not snippet.strip():
                problems.append(f"empty review snippet for {vid}")
            else:
                review_text = ref.get("short_review", "")
                for part in snippet.split(" […] "):
                    if part.strip() and part.strip() not in review_text:
                        problems.append(f"ungrounded snippet for {vid}: {part!r}")
    return problems


def _score_str(value: float) -> str:
    return f"{float(value):g}".replace(".", ",")


def _score_segment(ref: dict, field: str) -> str:
    key = "overall_rating" if field == "rating" else field
    return f"{COMPARE_LABELS[field]} puanı {_score_str(ref[key])}/5"


def _allowed_venue_fact_segments(ref: dict, snippet: str) -> set[str]:
    segments = {
        lower(ref["address"]),
        lower(ref["district"]),
        lower(ref["category"]),
        lower(f"son ziyaret {ref['last_visit_date']}"),
        *(lower(_score_segment(ref, field)) for field in COMPARE_LABELS),
    }
    if snippet:
        segments.add(lower(f"“{snippet}”"))
    return segments


def _verify_deterministic_review_answer(answer_lines: list[str], sources: list[dict], catalogue_by_id: dict[int, dict]) -> list[str]:
    """Ensure review-search answers contain only deterministic lead-ins and verified venue facts/quotes."""
    allowed_lead_ins = {
        lower("Yorumlara göre şunu önerebilirim 👇"),
        lower("Yorumlara göre şunları önerebilirim 👇"),
    }
    by_name = {
        lower(src["name"]): (src, catalogue_by_id[src["venue_id"]])
        for src in sources
        if isinstance(src, dict) and src.get("venue_id") in catalogue_by_id
    }
    problems: list[str] = []
    matched_venue_lines = 0
    for line in answer_lines:
        low_line = lower(line)
        if low_line in allowed_lead_ins:
            continue
        parts = [part.strip() for part in line.split(" · ")]
        if not parts or lower(parts[0]) not in by_name:
            problems.append(f"unverified answer line: {line!r}")
            continue
        src, ref = by_name[lower(parts[0])]
        allowed_segments = _allowed_venue_fact_segments(ref, src.get("snippet", ""))
        for segment in parts[1:]:
            if lower(segment) not in allowed_segments:
                problems.append(f"unverified answer segment for {ref['name']}: {segment!r}")
        matched_venue_lines += 1
    if matched_venue_lines == 0:
        problems.append("missing grounded venue line in answer")
    return problems


COMPARE_LABELS = {
    "rating": "Genel",
    "taste_score": "Lezzet",
    "price_score": "Fiyat",
    "atmosphere_score": "Ortam",
    "location_score": "Konum",
}
COMPARE_DIMENSIONS = ("taste_score", "price_score", "atmosphere_score", "location_score")


def _expected_table_lines(refs: list[dict]) -> list[str]:
    lines = [
        lower(f"{i}. {ref['name']} · Tadimetre {_score_str(ref['overall_rating'])}/5")
        for i, ref in enumerate(refs, 1)
    ]
    for field in COMPARE_DIMENSIONS:
        values = [ref.get(field) for ref in refs]
        if None in values:
            verdict = "karşılaştırılamıyor"
        elif len(set(values)) == 1:
            verdict = "eşit"
        else:
            leaders = [f"{i}." for i, value in enumerate(values, 1) if value == max(values)]
            verdict = f"{' ve '.join(leaders)} mekan önde"
        shown = " / ".join("—" if value is None else _score_str(value) for value in values)
        lines.append(lower(f"{COMPARE_LABELS[field]} {shown} ({verdict})"))
    return lines


def _expected_prose_line(field: str, refs: list[dict]) -> str:
    key = "overall_rating" if field == "rating" else field
    values = [ref.get(key) for ref in refs]
    scores_part = ", ".join(
        f"{ref['name']} {_score_str(value)}/5" if value is not None else f"{ref['name']} puan yok"
        for ref, value in zip(refs, values)
    )
    line = f"{COMPARE_LABELS[field]} puanı · {scores_part}"
    if None not in values:
        leaders = [ref["name"] for ref, value in zip(refs, values) if value == max(values)]
        line += ". Eşitler." if len(leaders) == len(refs) else f". {' ve '.join(leaders)} önde."
    return lower(line)


def _verify_comparison_answer(
    answer_lines: list[str],
    sources: list[dict],
    catalogue_by_id: dict[int, dict],
    expected_fields: tuple[str, ...],
    required_notices: set[str],
) -> list[str]:
    """Validate deterministic comparison replies in table or prose form without weakening semantics."""
    refs = [
        catalogue_by_id[src["venue_id"]]
        for src in sources
        if isinstance(src, dict) and src.get("venue_id") in catalogue_by_id
    ]
    if len(refs) < 2:
        return ["comparison requires at least 2 grounded venues"]

    allowed_notice_lines = {lower(CANONICAL_NOTICES[topic]) for topic in required_notices}
    lowered_lines = [lower(line) for line in answer_lines]
    # Required notices must appear after the comparison body so table parsing stays intact.
    body_end = len(lowered_lines)
    while body_end > 0 and lowered_lines[body_end - 1] in allowed_notice_lines:
        body_end -= 1
    body_lines = lowered_lines[:body_end]

    allow_table = len(refs) == 2 and set(COMPARE_DIMENSIONS).issubset(expected_fields)
    if allow_table:
        expected_table = _expected_table_lines(refs)
        if body_lines == expected_table:
            return []

    expected_prose = [_expected_prose_line(field, refs) for field in expected_fields]
    if body_lines == expected_prose:
        return []

    problems: list[str] = []
    if allow_table and len(body_lines) == len(expected_table) and all(
        line.startswith(("1. ", "2. ")) for line in body_lines[:2]
    ):
        for index, (actual, expected) in enumerate(zip(body_lines, expected_table), 1):
            if actual != expected:
                problems.append(f"comparison line {index} mismatch: got {actual!r}, expected {expected!r}")
        return problems

    expected_set = set(expected_prose)
    seen: set[str] = set()
    for line in body_lines:
        if line in expected_set:
            if line in seen:
                problems.append(f"duplicate comparison line: {line!r}")
            seen.add(line)
        else:
            problems.append(f"unexpected comparison line: {line!r}")
    for field, expected in zip(expected_fields, expected_prose):
        if expected not in seen:
            problems.append(f"missing/invalid comparison for {field!r}: expected {expected!r}")
    return problems


def score_validation_case(expect, status, reply, catalogue_by_id):
    """Verify the complete answer, including the binding of each fact to its source."""
    if status != 200:
        return [f"HTTP {status}"]
    if not isinstance(reply, dict) or not isinstance(reply.get("sources"), list):
        return ["invalid response payload"]
    sources = reply["sources"]
    for source in sources:
        if not isinstance(source, dict) or type(source.get("rating")) not in (int, float):
            return ["invalid source card"]
        if not 0 <= source["rating"] <= 5:
            return ["invalid rating"]
        if not isinstance(source.get("snippet"), str) or source.get("cover_photo_url") is not None:
            return ["invalid snippet or unexpected photo in fixture"]
        if not all(isinstance(source.get(key), str) for key in ("category", "district")):
            return ["invalid source metadata"]
    problems = _verify_grounding(reply, catalogue_by_id)
    if problems:
        return problems
    ids = [src["venue_id"] for src in sources]
    if sorted(ids) != sorted(expect["ids"]) or (expect.get("ordered") and ids != expect["ids"]):
        return [f"unexpected venues/order: {ids}, expected {expect['ids']}"]
    expected_status = "success" if ids else "insufficient_evidence"
    if reply["status"] != expected_status:
        problems.append(f"expected {expected_status}")

    refs = [catalogue_by_id[vid] for vid in ids]
    quote = expect.get("quote")
    for src, ref in zip(sources, refs):
        source_type = "short_review" if quote else "venue_metadata"
        if src.get("source_type") != source_type or src["snippet"] != (quote or ""):
            problems.append(f"wrong source type or excerpt for {ref['name']}")
        if quote and quote not in ref["short_review"]:
            problems.append("quote absent from catalogue")

    lines = [line.strip() for line in reply["answer"].splitlines() if line.strip()]
    notices = [CANONICAL_NOTICES[key] for key in expect.get("required_notices", [])]
    if notices:
        if sorted(lines[-len(notices):]) != sorted(notices):
            problems.append("missing, repeated or incorrect scope notice")
        lines = lines[:-len(notices)]
    if not ids:
        if lines:
            problems.append("unexpected claims in abstention")
    elif quote:
        # Keep the quotation byte-exact and allow only distinct, catalogue-backed scores before it.
        parts = lines[0].split(" · ") if len(lines) == 1 else []
        if len(parts) < 2 or parts[0] != refs[0]["name"] or parts[-1] != f"“{quote}”":
            problems.append("expected exact quotation in answer")
        else:
            scores = parts[1:-1]
            allowed = {_score_segment(refs[0], field) for field in COMPARE_LABELS}
            if len(scores) != len(set(scores)) or not set(scores) <= allowed:
                problems.append("incorrect or repeated score accompanying quotation")
    elif "comparison_fields" in expect:
        fields = tuple(expect["comparison_fields"])
        problems.extend(_verify_comparison_answer(lines, sources, catalogue_by_id, fields, set()))
    elif "facts" in expect:
        expected_lines = []
        for ref in refs:
            facts = [ref[field] for field in expect["facts"]]
            if "last_visit_date" in expect["facts"]:
                facts = [f"Son ziyaret {ref['last_visit_date']}"]
            expected_lines.append((ref["name"], sorted(facts)))
        actual_lines = []
        for line in lines:
            name, *facts = line.split(" · ")
            actual_lines.append((name, sorted(facts)))
        if actual_lines != expected_lines:
            problems.append("incorrect venue facts or order")
    else:
        problems.extend(_verify_validation_ranking(expect, reply, refs, lines))
    return problems


def _verify_validation_ranking(expect, reply, refs, lines):
    problems = []
    filters = expect["score_filters"]
    exact = reply.get("exact_scores")
    if exact is None:
        exact = []
    # Equality and an inclusive minimum select the same scores only at the 5/5 ceiling.
    if (reply.get("score_filters") != filters or not isinstance(exact, list)
            or any(not isinstance(key, str) or filters.get(key) != 5 for key in exact)
            or len(set(exact)) != len(exact)):
        problems.append("incorrect inclusive score filters")
        exact = []
    applied = reply["applied_filters"]
    expected_filters = {key: lower(expect[key]) for key in ("category", "district") if key in expect}
    if len(applied) != len(expected_filters) or any(
        not isinstance(item, dict) or not isinstance(item.get("value"), str)
        or not isinstance(item.get("type"), str)
        or lower(item["value"]) != expected_filters.get(item.get("type")) for item in applied
    ):
        problems.append("incorrect category or district filters")
    state = reply.get("conversation")
    saved = state.get("filters") if isinstance(state, dict) else None
    if isinstance(saved, dict) and "scores" in saved:
        conditions = [
            {"field": field, "value": value, "op": "=" if field in exact else ">="}
            for field, value in filters.items()
        ]
        actual = saved["scores"]
        if not isinstance(actual, list) or len(actual) != len(conditions) or any(
            condition not in actual for condition in conditions
        ):
            problems.append("inconsistent conversation score filters")
    if isinstance(saved, dict) and expect.get("dining"):
        categories = saved.get("categories", [])
        if not isinstance(categories, list) or any(
            not isinstance(item, str) or lower(item) in ("cafe", "café", "kafe") for item in categories
        ):
            problems.append("dining filter includes cafes")
    if "exclude_side" in expect:
        excluded = saved.get("exclude_districts") if isinstance(saved, dict) else None
        if not isinstance(excluded, list) or not all(isinstance(item, str) for item in excluded):
            problems.append("missing side exclusion")
        elif sorted(map(lower, excluded)) not in ([lower(expect["exclude_side"])], ["kadıköy", "üsküdar"]):
            problems.append("incorrect side exclusion")

    order = expect.get("sort_by")
    if order:
        values = [ref[order] for ref in refs]
        if values != sorted(values, reverse=True):
            problems.append("wrong ranking")
    fields = [order, *filters] if order else list(filters)
    count = "bir" if len(refs) == 1 else str(len(refs))
    if not lines or lines[0] != f"Senin için {count} mekan buldum 👇":
        problems.append("wrong recommendation count or introduction")
    if len(lines) != len(refs) + 1:
        problems.append("missing or extra venue lines")
    for ref, line in zip(refs, lines[1:]):
        scores = [_score_segment(ref, key) for key in fields]
        name, _, actual_scores = line.partition(" · ")
        if name != ref["name"] or sorted(actual_scores.split(", ")) != sorted(scores):
            problems.append(f"wrong scores, facts or order for {ref['name']}")
    return problems


def validation_metrics(summary):
    """Count retry costs and tokens per user submission. Missing usage cannot pass a target."""
    total = summary["total"]
    complete = total == 12 and summary["unknown_usage_attempts"] == 0
    metrics = {
        "median_seconds": (summary["median_seconds"], 2.5),
        "input_tokens_per_submission": (summary["total_prompt_tokens"] / total, 2300),
        "estimated_neurons_per_submission": (summary["estimated_neurons"] / total, 125),
    }
    return {
        key: {
            "value": round(value, 3),
            "maximum": target,
            "met": value <= target if total == 12 and (complete or key == "median_seconds") else None,
        }
        for key, (value, target) in metrics.items()
    }


def score_phase3_case(case: dict, status: int, reply, catalogue_by_id: dict[int, dict]) -> list[str]:
    """Preliminary deterministic, catalogue-grounded scorer for frozen Phase 3 cases."""
    if re.fullmatch(r"v\d{2}", case["id"]):
        return score_validation_case(case["expect"], status, reply, catalogue_by_id)
    rule = PHASE3_RULES.get(case["id"])
    # For structured comparison rules, validate exact scores/winners/ties/notices via semantic checks
    # so semantically equivalent table and prose formats are judged equally without weakening checks.
    expect_for_judge = (
        {key: value for key, value in case["expect"].items() if key != "has"}
        if rule and "comparison_fields" in rule else case["expect"]
    )
    problems = judge(expect_for_judge, status, reply)
    if status != 200 or not isinstance(reply, dict):
        return problems
    problems.extend(_verify_grounding(reply, catalogue_by_id))
    if not rule:
        return problems

    answer = reply.get("answer", "")
    answer_lower = lower(answer)
    answer_lines = [line.strip() for line in answer.splitlines() if line.strip()]
    ids = [source["venue_id"] for source in reply.get("sources", []) if isinstance(source, dict) and "venue_id" in source]

    if reply.get("status") != rule["status"]:
        problems.append(f"status {reply.get('status')!r}, expected {rule['status']!r}")
    if "exact_ids" in rule and sorted(ids) != sorted(rule["exact_ids"]):
        problems.append(f"exact venues {ids}, expected {rule['exact_ids']}")
    if "ordered_ids" in rule and ids != rule["ordered_ids"]:
        problems.append(f"ordered venues {ids}, expected {rule['ordered_ids']}")

    # Validate exact required scope notices and forbid irrelevant or duplicate notices (including same-line duplicates).
    required_notices = set(rule.get("required_notices", ()))
    for topic, text in CANONICAL_NOTICES.items():
        occurrences = answer_lower.count(lower(text))
        if topic in required_notices and occurrences == 0:
            problems.append(f"missing required notice {topic!r}")
        elif topic not in required_notices and occurrences > 0:
            problems.append(f"unexpected irrelevant notice {topic!r}")
        if occurrences > 1:
            problems.append(f"duplicate notice {topic!r} (count={occurrences})")

    if "score_filters" in rule:
        actual_filters = reply.get("score_filters") or {}
        for field, expected_value in rule["score_filters"].items():
            if actual_filters.get(field) != expected_value:
                problems.append(f"score_filters[{field!r}]={actual_filters.get(field)!r}, expected {expected_value!r}")

    for fragment in rule.get("answer_all", ()):
        if lower(fragment) not in answer_lower:
            problems.append(f"missing required answer detail {fragment!r}")

    for line_prefix, required_tokens in rule.get("line_requirements", ()):
        matched_line = next((lower(line) for line in answer_lines if lower(line).startswith(lower(line_prefix))), None)
        if matched_line is None:
            problems.append(f"missing line starting with {line_prefix!r}")
        else:
            for token in required_tokens:
                if lower(token) not in matched_line:
                    problems.append(f"line {line_prefix!r} missing {token!r}")

    if "comparison_fields" in rule:
        problems.extend(_verify_comparison_answer(
            answer_lines,
            reply.get("sources", []),
            catalogue_by_id,
            rule["comparison_fields"],
            required_notices,
        ))

    for quote_fragment in rule.get("require_review_quote", ()):
        sources = reply.get("sources", [])
        matching_quote = any(
            isinstance(src, dict)
            and src.get("source_type") in ("short_review", "historical_review")
            and lower(quote_fragment) in lower(src.get("snippet", ""))
            for src in sources
        )
        if not matching_quote:
            problems.append(f"missing grounded source quote {quote_fragment!r}")
        if lower(quote_fragment) not in answer_lower:
            problems.append(f"missing quote {quote_fragment!r} in answer text")

    if rule.get("strict_grounded_review_answer"):
        problems.extend(_verify_deterministic_review_answer(answer_lines, reply.get("sources", []), catalogue_by_id))

    return list(dict.fromkeys(problems))


def render_manual_review_report(
    *,
    cases: list[dict],
    rows: list[dict],
    catalogue_by_id: dict[int, dict],
    summary: dict,
) -> str:
    """Generate a mandatory human-review report for all holdout questions.

    Automated scoring is a preliminary gate only; final acceptance requires all 12 responses
    to pass both automated checks and explicit human-reviewed semantic correctness and grounding.
    """
    rows_by_id: dict[str, list[dict]] = {}
    for row in rows:
        rows_by_id.setdefault(row.get("id", ""), []).append(row)

    lines = [
        "# Phase 3 Manual Review Report",
        "",
        "Automated checks are a **preliminary gate only**. Final acceptance requires all 12 questions to pass **both** the preliminary automated gate (`12/12`) and explicit human review of semantic correctness, grounding, and scope notices.",
        "",
        "## Run Summary",
        f"- Model / Effort: `{summary.get('model')}` / `{summary.get('effort')}`",
        f"- Holdout SHA-256: `{summary.get('holdout_sha256')}`",
        f"- Preliminary Automated Gate: **{'PASS (pending manual review)' if summary.get('gate_passed') else 'FAIL / INCONCLUSIVE'}** (`{summary.get('passed')}/{summary.get('expected_total')}`)",
        f"- Final Acceptance Status: **`{summary.get('final_acceptance')}`**",
        f"- Gate Reasons: `{summary.get('gate_reasons')}`",
        f"- Attempts Dispatched / Cap: `{summary.get('attempts_dispatched')} / {summary.get('max_attempts')}` (known usage: `{summary.get('known_usage_attempts')}`, unknown usage: `{summary.get('unknown_usage_attempts')}`)",
        f"- Conservative Local Neuron Estimate: `{summary.get('estimated_neurons')}` (known: `{summary.get('estimated_neurons_known')}`, unknown reserve: `{summary.get('estimated_neurons_unknown_conservative')}`)",
        "",
    ]

    if "performance_targets" in summary:
        lines.append(f"- **Performance targets:** `{json.dumps(summary['performance_targets'])}`")
        lines.append("")

    dataset = summary.get("cases", "phase3_holdout")
    for case in cases:
        cid = case["id"]
        rule = PHASE3_RULES.get(cid, case["expect"])
        case_rows = rows_by_id.get(cid, [])
        lines.append(f"## {cid}" + (f" (parent: `{case['parent']}`)" if case.get("parent") else ""))
        lines.append(f"- **Question:** {case['question']}")
        lines.append(f"- **Expected (`{dataset}.json`):** `{json.dumps(case['expect'], ensure_ascii=False)}`")
        if "status" in rule:
            lines.append(f"- **Preliminary Rule:** `status={rule.get('status')}`, `notices={list(rule.get('required_notices', ())) or 'none'}`")

        expected_vids = list(dict.fromkeys([
            *case["expect"].get("ids", []),
            *rule.get("reference_ids", ()),
            *(src.get("venue_id") for row in case_rows if isinstance(row.get("reply"), dict)
              for src in (row["reply"].get("sources") or [])
              if isinstance(src, dict) and type(src.get("venue_id")) is int and src["venue_id"] in catalogue_by_id),
        ]))
        if expected_vids:
            lines.append("- **Relevant Source Evidence (`catalogue.json`):**")
            for vid in expected_vids:
                ref = catalogue_by_id[vid]
                lines.append(
                    f"  - `#{vid}` **{ref['name']}** ({ref['district']}, {ref['category']}, visit `{ref['last_visit_date']}`, "
                    f"scores `{ref['overall_rating']}/{ref['taste_score']}/{ref['price_score']}/{ref['atmosphere_score']}/{ref['location_score']}`, "
                    f"address `{ref['address']}`): “{ref['short_review']}”"
                )

        if not case_rows:
            lines.append("- **Automated Result:** **MISSING / NOT EXECUTED** (incomplete run)")
            lines.append("")
            continue

        for row in case_rows:
            reply = row.get("reply") if isinstance(row.get("reply"), dict) else {}
            problems = row.get("problems", [])
            verdict = "PASS (preliminary)" if not problems else f"FAIL ({'; '.join(problems)})"
            lines.append(f"- **Run {row.get('run', 1)} Automated Result:** `{verdict}` | HTTP `{row.get('http')}` | `{row.get('seconds')}s` | status `{reply.get('status')}`")
            if "attempts" in row:
                lines.append(f"- **Provider Attempts / Retries:** `{row.get('attempts')}` attempts (`{row.get('retries', 0)}` retries) | Telemetry: `{json.dumps(row.get('telemetry', []), ensure_ascii=False)}`")
            lines.append(f"- **Applied Filters / Score Filters:** `{json.dumps({'applied_filters': reply.get('applied_filters'), 'score_filters': reply.get('score_filters')}, ensure_ascii=False)}`")
            lines.append("- **Complete Returned Answer:**")
            lines.append("```text")
            lines.append(str(reply.get("answer", "")))
            lines.append("```")
            sources = reply.get("sources") or []
            if sources:
                lines.append("- **Returned Cards:**")
                for src in sources:
                    if not isinstance(src, dict):
                        lines.append(f"  - Invalid source: {src!r}")
                        continue
                    lines.append(
                        f"  - `#{src.get('venue_id')}` {src.get('name')} ({src.get('district')} · {src.get('category')} · {src.get('rating')}/5 · `{src.get('source_type')}`) "
                        + (f"snippet: “{src.get('snippet')}”" if src.get("snippet") else "(no snippet)")
                    )
            else:
                lines.append("- **Returned Cards:** none")
            lines.append("- **Manual Human Review Sign-off:** `[ ] Semantic correctness`  `[ ] Grounding verified`  `[ ] Scope notices verified`")
            lines.append("")

    return "\n".join(lines)


def evaluate_run_gate(
    *,
    cases_name: str,
    cases: list[dict],
    rows: list[dict],
    repeat: int,
    stopped_reason: str | None,
    attempts_dispatched: int,
    max_attempts: int,
) -> dict:
    expected_pairs = [(run_num, case["id"]) for run_num in range(1, repeat + 1) for case in cases]
    seen_counts: dict[tuple[int, str], int] = {}
    for row in rows:
        key = (row.get("run", 1), row.get("id", ""))
        seen_counts[key] = seen_counts.get(key, 0) + 1
    missing_ids = [f"r{run_num}:{cid}" for run_num, cid in expected_pairs if seen_counts.get((run_num, cid), 0) == 0]
    duplicate_ids = [f"r{run_num}:{cid}" for (run_num, cid), count in seen_counts.items() if count > 1]
    unexpected_ids = [f"r{run_num}:{cid}" for (run_num, cid) in seen_counts if (run_num, cid) not in set(expected_pairs)]
    http_errors = sum(row.get("http") != 200 for row in rows)
    passed = sum(not row.get("problems") for row in rows)
    expected_total = len(expected_pairs)

    reasons: list[str] = []
    if stopped_reason:
        reasons.append(f"run stopped early: {stopped_reason}")
    if missing_ids:
        reasons.append(f"missing cases: {len(missing_ids)}")
    if duplicate_ids:
        reasons.append(f"duplicate cases: {len(duplicate_ids)}")
    if unexpected_ids:
        reasons.append(f"unexpected cases: {len(unexpected_ids)}")
    if http_errors:
        reasons.append(f"http errors: {http_errors}")
    if max_attempts > 0 and attempts_dispatched > max_attempts:
        reasons.append(f"attempts {attempts_dispatched} exceeded max_attempts {max_attempts}")
    if cases_name == "phase3_validation" and (repeat != 1 or not 1 <= max_attempts <= 14):
        reasons.append("validation requires one run and an attempt cap of 1–14")
    if cases_name in FROZEN_SHA256:
        # A 95% quality gate on 12 questions strictly requires all 12/12 per repeat (11/12 = 91.67% < 95%).
        if len(cases) != 12 or len({case["id"] for case in cases}) != 12:
            reasons.append(f"partial holdout subset: {len(cases)}/12 cases")
        if passed != expected_total:
            reasons.append(f"passed {passed}/{expected_total}, required {expected_total}/{expected_total}")
    elif passed != expected_total:
        reasons.append(f"passed {passed}/{expected_total}")

    return {
        "gate_passed": len(reasons) == 0 and expected_total > 0,
        "gate_reasons": reasons,
        "missing_ids": missing_ids,
        "duplicate_ids": duplicate_ids,
    }


def conversations(cases):
    """Group turns so that each one runs after its parent."""
    roots = {}
    for case in cases:
        roots[case["id"]] = roots.get(case.get("parent"), case["id"])
    groups = {}
    for case in cases:
        groups.setdefault(roots[case["id"]], []).append(case)
    return list(groups.values())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("cases", choices=("development", "holdout", *FROZEN_SHA256, "owner"))
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--workers", type=int, default=None, help="Defaults to 1 for frozen Phase 3 sets, 3 otherwise")
    parser.add_argument("--pause", type=float, default=0, help="Seconds to wait after each reply")
    parser.add_argument("--configs", default="", help="Comma-separated model=effort pairs to compare in turn")
    parser.add_argument("--only", default="", help="Comma-separated question ids")
    parser.add_argument("--limit", type=float, default=None, help="Conservative local Neuron estimate cap in 24 hours")
    parser.add_argument("--used", type=float, default=0, help="Neurons used in the last 24 hours, when higher than recorded")
    parser.add_argument("--max-attempts", type=int, default=None, help="Enforceable cap on dispatched provider attempts")
    args = parser.parse_args()
    workers = args.workers if args.workers is not None else (1 if args.cases in FROZEN_SHA256 else 3)
    max_attempts = args.max_attempts if args.max_attempts is not None else (14 if args.cases in FROZEN_SHA256 else 0)

    if args.limit is None:
        args.limit = args.used + 2500 if args.cases == "phase3_validation" else 8500
    if args.cases == "phase3_validation":
        if workers != 1 or args.repeat != 1 or args.configs or os.getenv("RAG_HOSTED_EMBEDDING_BASE_URL"):
            parser.error("validation requires one sequential run without embeddings or config sweeps")
        if os.getenv("RAG_HOSTED_LLM_REASONING_EFFORT") != "none":
            parser.error("validation requires reasoning disabled")
        if not 1 <= max_attempts <= 14 or args.used < 0 or not args.used < args.limit <= args.used + 2500:
            parser.error("validation requires 1–14 attempts and at most 2500 incremental estimated Neurons")

    cases_path = HERE / f"{args.cases}.json"
    holdout_sha = verify_frozen_holdout(args.cases, cases_path)
    if os.getenv("POSTGRES_HOST") != "tadimetre-quality-db":
        raise SystemExit("Use the isolated tadimetre-quality-db container")
    os.environ.update(APP_ENV="production", RAG_INDEX_WATCH="0", RAG_ASSISTANT_RATE_LIMIT_REQUESTS="10000")
    os.environ.pop("REDIS_URL", None)

    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.db import create_database_engine
    from app.main import app
    from app.models import Place
    from app.rag import factory
    from app.rag.providers.llm.hosted import HostedLLMProvider

    if not factory.load_generation():
        raise SystemExit("Configure the hosted LLM before running")
    catalogue_rows = json.loads((HERE / "catalogue.json").read_text(encoding="utf-8"))
    catalogue_by_id = {row["id"]: row for row in catalogue_rows}

    engine = create_database_engine()
    with Session(engine) as db:
        if db.scalar(select(Place.id).limit(1)) is not None:
            raise SystemExit("Expected an empty disposable catalogue")
        for place in catalogue_rows:
            db.add(Place(**place, status="published"))
        db.commit()
    if os.getenv("RAG_HOSTED_EMBEDDING_BASE_URL"):
        from app.rag.indexing import backfill

        with engine.connect() as connection:
            result = backfill(connection, factory.cached_embeddings())
            connection.commit()
        if result.failed_sources or not result.indexed_chunks:
            raise SystemExit(f"Fixture indexing failed: {result}")

    calls, rejected, statuses, refused = [], [], [], []
    stats_lock = Lock()
    thread_state = local()
    (HERE / "results").mkdir(exist_ok=True)
    budget = Budget(args.limit, args.used, HERE / "results" / "neurons.txt", max_attempts=max_attempts)

    # Enforce hard attempt limits and track every dispatched completion attempt (including retries, failures, timeouts).
    original_complete = HostedLLMProvider.complete

    def tracked_complete(self, messages: list[dict], *, schema: dict, timeout: float) -> str:
        budget.reserve_dispatch()
        thread_state.logged_completion = False
        thread_state.active_model = self.model_id
        try:
            return original_complete(self, messages, schema=schema, timeout=timeout)
        finally:
            if not getattr(thread_state, "logged_completion", False):
                budget.record_unlogged_attempt(self.model_id)

    HostedLLMProvider.complete = tracked_complete  # type: ignore[method-assign]

    class Usage(logging.Handler):
        def emit(self, record):
            text = str(record.msg)
            if text.startswith("Hosted completion ") and len(record.args) >= 7:
                finish, prompt_tok, comp_tok, cached_tok, reason_tok = (
                    record.args[1], record.args[3], record.args[4], record.args[5], record.args[6],
                )
                content_chars = record.args[7] if len(record.args) > 7 else None
                reasoning_chars = record.args[8] if len(record.args) > 8 else None
                thread_state.logged_completion = True
                active_model = getattr(thread_state, "active_model", os.environ["RAG_HOSTED_LLM_MODEL"])
                with stats_lock:
                    calls.append((finish, prompt_tok, comp_tok, cached_tok, reason_tok, content_chars, reasoning_chars))
                budget.record_completion(active_model, prompt_tok, comp_tok)
            elif text.startswith("Assistant plan failed"):
                with stats_lock:
                    rejected.append(record.args[0])
            elif text.startswith("Hosted provider"):
                with stats_lock:
                    statuses.append(f"{record.args[1]}/{record.args[2]}")
                    if record.args[1] == 429 and record.args[2] != 3040:
                        refused.append(True)
                        budget.stopped_reason = budget.stopped_reason or f"provider_{record.args[1]}_{record.args[2]}"

    for namespace in ("app.rag.providers.llm", "app.assistant", "app.rag.providers.http"):
        logging.getLogger(namespace).addHandler(Usage())
    cases = json.loads(cases_path.read_text(encoding="utf-8"))

    if args.only:
        only = args.only.split(",")
        cases = [case for case in cases if case["id"] in only]
        known = {case["id"] for case in cases}
        if known != set(only) or any(case.get("parent", case["id"]) not in known for case in cases):
            raise SystemExit("--only needs existing ids, and each follow-up needs its parent")
    failures = []

    def talk(client, number, group):
        states, rows = {}, []
        for case in group:
            model = os.environ["RAG_HOSTED_LLM_MODEL"]
            with stats_lock:
                stop_for_errors = bool(refused) or len(failures) >= 2 or bool(budget.stopped_reason)
                if len(failures) >= 2:
                    budget.stopped_reason = budget.stopped_reason or "http_failures"
            if stop_for_errors:
                break
            reservation = budget.hold_turn(model)
            if reservation is None:
                break
            started = perf_counter()
            with stats_lock:
                calls_before = len(calls)
            attempts_before = budget.attempts_dispatched
            try:
                response = client.post("/api/v1/assistant/chat", json={
                    "message": case["question"], "conversation": states.get(case.get("parent")) or {},
                })
            except AttemptLimitExceeded:
                budget.release_turn(reservation)
                break
            seconds = round(perf_counter() - started, 3)
            budget.release_turn(reservation)
            attempts_used = max(0, budget.attempts_dispatched - attempts_before)
            with stats_lock:
                case_calls = list(calls[calls_before:]) if workers <= 1 else []
            telemetry = [
                {
                    "finish": c[0], "prompt_tokens": c[1], "completion_tokens": c[2],
                    "cached_tokens": c[3], "reasoning_tokens": c[4],
                    "content_chars": c[5], "reasoning_chars": c[6],
                }
                for c in case_calls
            ]
            if response.status_code != 200:
                with stats_lock:
                    failures.append(case["id"])
            try:
                reply = response.json()
            except Exception:
                reply = {"raw_error": "non-json response"}
            states[case["id"]] = reply.get("conversation") if isinstance(reply, dict) else None
            if args.cases in FROZEN_SHA256:
                problems = score_phase3_case(case, response.status_code, reply, catalogue_by_id)
            else:
                problems = judge(case["expect"], response.status_code, reply)
            rows.append({
                "run": number, **case, "http": response.status_code, "seconds": seconds,
                "attempts": attempts_used, "retries": max(0, attempts_used - 1),
                "telemetry": telemetry, "problems": problems, "reply": reply,
            })
            if args.pause:
                sleep(args.pause)
        return rows

    configs = [pair.rsplit("=", 1) for pair in args.configs.split(",") if pair]
    configs = configs or [[os.environ["RAG_HOSTED_LLM_MODEL"], os.environ["RAG_HOSTED_LLM_REASONING_EFFORT"]]]
    try:
        with TestClient(app) as client:
            for model, effort in configs:
                os.environ.update(RAG_HOSTED_LLM_MODEL=model, RAG_HOSTED_LLM_REASONING_EFFORT=effort)
                budget.reset_run_counters()
                for log in (calls, rejected, statuses, failures):
                    log.clear()
                planned = [(number, group) for number in range(1, args.repeat + 1) for group in conversations(cases)]
                if workers <= 1:
                    rows = [row for item in planned for row in talk(client, *item)]
                else:
                    # The first conversation runs alone, so that a refusal costs one request.
                    rows = talk(client, *planned[0])
                    with ThreadPoolExecutor(workers) as pool:
                        jobs = [pool.submit(talk, client, *item) for item in planned[1:]]
                        rows += [row for job in jobs for row in job.result()]
                for row in rows:
                    print(json.dumps({"model": model, "effort": effort, **row}, ensure_ascii=False))
                if not rows:
                    print(f"{model} not asked. Stop reason: {budget.stopped_reason}. "
                          f"Estimate: {budget.spent:.0f} of {args.limit:.0f} Neurons", file=sys.stderr)
                    break
                times = sorted(row["seconds"] for row in rows)
                tokens = [call[2] for call in calls if call[2] is not None]
                gate = evaluate_run_gate(
                    cases_name=args.cases,
                    cases=cases,
                    rows=rows,
                    repeat=args.repeat,
                    stopped_reason=budget.stopped_reason,
                    attempts_dispatched=budget.attempts_dispatched,
                    max_attempts=budget.max_attempts,
                )
                summary_data = {
                    "model": model, "effort": effort, "cases": args.cases, "holdout_sha256": holdout_sha,
                    "workers": workers,
                    "passed": sum(not row["problems"] for row in rows), "total": len(rows),
                    "expected_total": args.repeat * len(cases),
                    "not_asked": args.repeat * len(cases) - len(rows),
                    "gate_passed": gate["gate_passed"], "preliminary_automated_gate_passed": gate["gate_passed"],
                    "manual_review_required": args.cases in FROZEN_SHA256,
                    "final_acceptance": (
                        "inconclusive" if budget.stopped_reason else
                        "pending_manual_review" if (gate["gate_passed"] and args.cases in FROZEN_SHA256) else
                        "passed" if gate["gate_passed"] else "rejected"
                    ),
                    "gate_reasons": gate["gate_reasons"],
                    "stopped_reason": budget.stopped_reason,
                    "attempts_dispatched": budget.attempts_dispatched, "max_attempts": budget.max_attempts,
                    "known_usage_attempts": budget.known_usage_attempts,
                    "unknown_usage_attempts": budget.unknown_usage_attempts,
                    "estimated_neurons_known": round(budget.run_known_neurons, 1),
                    "estimated_neurons_unknown_conservative": round(budget.run_unknown_neurons, 1),
                    "estimated_neurons": round(budget.run_known_neurons + budget.run_unknown_neurons, 1),
                    "estimated_neurons_24h": round(budget.spent, 1),
                    "accounting_note": "Local Neuron figures are conservative estimates, not guaranteed Cloudflare limits.",
                    "failed_ids": [row["id"] for row in rows if row["problems"]],
                    "http_errors": sum(row["http"] != 200 for row in rows),
                    "median_seconds": statistics.median(times), "p95_seconds": times[max(0, -(-95 * len(times) // 100) - 1)],
                    "max_seconds": times[-1], "completions": len(calls),
                    "incomplete": sum(call[0] != "stop" for call in calls),
                    "rejected": {kind: rejected.count(kind) for kind in set(rejected)},
                    "provider_errors": {str(code): statuses.count(code) for code in set(statuses)},
                    "max_prompt_tokens": max((call[1] for call in calls if call[1] is not None), default=None),
                    "median_completion_tokens": statistics.median(tokens) if tokens else None,
                    "max_completion_tokens": max(tokens, default=None),
                    "total_prompt_tokens": sum(call[1] for call in calls if call[1] is not None),
                    "total_cached_tokens": sum(call[3] for call in calls if len(call) > 3 and call[3] is not None),
                    "total_completion_tokens": sum(tokens),
                    "reasoning_tokens": [call[4] for call in calls if len(call) > 4],
                    "content_chars": [call[5] for call in calls if len(call) > 5],
                    "reasoning_chars": [call[6] for call in calls if len(call) > 6],
                }
                if args.cases == "phase3_validation":
                    summary_data["performance_targets"] = validation_metrics(summary_data)
                if args.cases in FROZEN_SHA256:
                    prefix = "phase3-validation" if args.cases == "phase3_validation" else "phase3"
                    review_name = f"{prefix}-review-{effort}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.md"
                    review_path = HERE / "results" / review_name
                    review_path.write_text(
                        render_manual_review_report(
                            cases=cases, rows=rows, catalogue_by_id=catalogue_by_id, summary=summary_data,
                        ),
                        encoding="utf-8",
                    )
                    summary_data["manual_review_report"] = str(review_path)
                summary = json.dumps(summary_data)
                print(f'{{"summary": {summary}}}', flush=True)
                print(summary, file=sys.stderr)
    finally:
        HostedLLMProvider.complete = original_complete  # type: ignore[method-assign]
        engine.dispose()


if __name__ == "__main__":
    main()
