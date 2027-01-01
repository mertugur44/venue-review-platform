"""Deterministic tests for Phase 3 frozen holdout integrity, strict scoring, and attempt/budget accounting."""
import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest


EVAL_DIR = Path(__file__).resolve().parents[1] / "evaluation" / "v2"


def _load_eval_module():
    spec = importlib.util.spec_from_file_location("phase3_eval_run", EVAL_DIR / "run.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


eval_run = _load_eval_module()
CATALOGUE = {row["id"]: row for row in json.loads((EVAL_DIR / "catalogue.json").read_text(encoding="utf-8"))}
HOLDOUT = {row["id"]: row for row in json.loads((EVAL_DIR / "phase3_holdout.json").read_text(encoding="utf-8"))}


def _card(vid: int, *, source_type: str = "venue_metadata", snippet: str = "") -> dict:
    row = CATALOGUE[vid]
    return {
        "venue_id": vid,
        "name": row["name"],
        "url": f"/mekanlar/{vid}",
        "rating": row["overall_rating"],
        "district": row["district"],
        "category": row["category"],
        "cover_photo_url": None,
        "source_type": source_type,
        "snippet": snippet,
    }


def test_frozen_holdout_sha256_verified_and_tampering_rejected(tmp_path):
    holdout_path = EVAL_DIR / "phase3_holdout.json"
    digest = eval_run.verify_frozen_holdout("phase3_holdout", holdout_path)
    assert digest == eval_run.FROZEN_SHA256["phase3_holdout"]
    assert len(HOLDOUT) == 12

    tampered = tmp_path / "phase3_holdout.json"
    tampered.write_text("[]", encoding="utf-8")
    with pytest.raises(SystemExit, match="SHA-256 mismatch"):
        eval_run.verify_frozen_holdout("phase3_holdout", tampered)


def test_phase3_scorer_rejects_codex_false_positives_and_accepts_correct_answers():
    # 1. p03 negative control: overall rating instead of taste_score >= 4.5 ranking MUST fail.
    p03_wrong = {
        "status": "success",
        "answer": "Senin için 2 mekan buldum 👇\nBronzo Pizza · Genel puanı 4,5/5\nBarto's Burger Place · Genel puanı 4,5/5",
        "applied_filters": [{"type": "district", "label": "İlçe", "value": "Anadolu Yakası"}],
        "score_filters": None,
        "sources": [_card(2), _card(7)],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p03"], 200, p03_wrong, CATALOGUE)

    p03_correct = {
        "status": "success",
        "answer": "Senin için 2 mekan buldum 👇\nBronzo Pizza · Lezzet puanı 5/5\nBarto's Burger Place · Lezzet puanı 4,5/5",
        "applied_filters": [{"type": "district", "label": "İlçe", "value": "Anadolu Yakası"}],
        "score_filters": {"taste_score": 4.5},
        "sources": [_card(2), _card(7)],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p03"], 200, p03_correct, CATALOGUE) == []

    # 2. p04 negative control: unnecessary menu_price notice alongside opening_hours MUST fail.
    compare_table = "\n".join([
        "1. Bronzo Pizza · Tadimetre 4,5/5",
        "2. Barto's Burger Place · Tadimetre 4,5/5",
        "Lezzet 5 / 4,5 (1. mekan önde)",
        "Fiyat 4 / 3,5 (1. mekan önde)",
        "Ortam 4 / 4,5 (2. mekan önde)",
        "Konum 4 / 5 (2. mekan önde)",
    ])
    p04_wrong = {
        "status": "success",
        "answer": "\n".join([
            compare_table,
            eval_run.CANONICAL_NOTICES["opening_hours"],
            eval_run.CANONICAL_NOTICES["menu_price"],
        ]),
        "applied_filters": [],
        "sources": [_card(2), _card(7)],
    }
    assert any("unexpected irrelevant notice 'menu_price'" in p for p in eval_run.score_phase3_case(HOLDOUT["p04"], 200, p04_wrong, CATALOGUE))

    p04_correct = {
        "status": "success",
        "answer": f"{compare_table}\n{eval_run.CANONICAL_NOTICES['opening_hours']}",
        "applied_filters": [],
        "sources": [_card(2), _card(7)],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p04"], 200, p04_correct, CATALOGUE) == []

    # 3. p08 negative control: overall rating 3,5/5 instead of price rating 3,5/5 MUST fail.
    p08_wrong = {
        "status": "success",
        "answer": f"The Grungy · Genel puanı 3,5/5\n{eval_run.CANONICAL_NOTICES['menu_price']}",
        "applied_filters": [],
        "sources": [_card(8)],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p08"], 200, p08_wrong, CATALOGUE)

    p08_correct = {
        "status": "success",
        "answer": f"The Grungy · Fiyat puanı 3,5/5\n{eval_run.CANONICAL_NOTICES['menu_price']}",
        "applied_filters": [],
        "sources": [_card(8)],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p08"], 200, p08_correct, CATALOGUE) == []

    # 4. p12 negative control: opening_hours refusal for payment-method question MUST fail.
    p12_wrong = {
        "status": "insufficient_evidence",
        "answer": eval_run.CANONICAL_NOTICES["opening_hours"],
        "applied_filters": [],
        "sources": [],
    }
    p12_problems = eval_run.score_phase3_case(HOLDOUT["p12"], 200, p12_wrong, CATALOGUE)
    assert any("missing required notice 'not_in_records'" in p for p in p12_problems)
    assert any("unexpected irrelevant notice 'opening_hours'" in p for p in p12_problems)

    p12_correct = {
        "status": "insufficient_evidence",
        "answer": eval_run.CANONICAL_NOTICES["not_in_records"],
        "applied_filters": [],
        "sources": [],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p12"], 200, p12_correct, CATALOGUE) == []


def test_phase3_scorer_rejects_ungrounded_quotes_bad_metadata_and_duplicates():
    # Fabricated quote not present in Bronzo Pizza's published review MUST fail.
    fabricated = {
        "status": "success",
        "answer": "Bronzo Pizza · “Tek boy ve tek fiyat, üstelik ücretsiz otopark var.”",
        "applied_filters": [],
        "sources": [_card(2, source_type="short_review", snippet="Tek boy ve tek fiyat, üstelik ücretsiz otopark var.")],
    }
    assert any("ungrounded snippet" in p for p in eval_run.score_phase3_case(HOLDOUT["p05"], 200, fabricated, CATALOGUE))

    # Wrong venue rating on card MUST fail grounding check.
    bad_card = _card(2, source_type="short_review", snippet="Tek boy ve tek fiyat seçeneği sunuyorlar.")
    bad_card["rating"] = 5.0
    bad_meta = {
        "status": "success",
        "answer": "Bronzo Pizza · “Tek boy ve tek fiyat seçeneği sunuyorlar.”",
        "applied_filters": [],
        "sources": [bad_card],
    }
    assert any("rating mismatch" in p for p in eval_run.score_phase3_case(HOLDOUT["p05"], 200, bad_meta, CATALOGUE))

    # Non-200 HTTP and non-dict payload MUST fail.
    assert eval_run.score_phase3_case(HOLDOUT["p05"], 503, {"status": "error"}, CATALOGUE) == ["HTTP 503"]
    assert eval_run.score_phase3_case(HOLDOUT["p05"], 200, None, CATALOGUE) == ["invalid response payload"]


def test_phase3_scorer_rejects_remaining_codex_edge_cases_and_generates_manual_review_report():
    # 1. p04 reversed comparison winner MUST fail.
    reversed_table = "\n".join([
        "1. Bronzo Pizza · Tadimetre 4,5/5",
        "2. Barto's Burger Place · Tadimetre 4,5/5",
        "Lezzet 5 / 4,5 (2. mekan önde)",
        "Fiyat 4 / 3,5 (1. mekan önde)",
        "Ortam 4 / 4,5 (2. mekan önde)",
        "Konum 4 / 5 (2. mekan önde)",
        eval_run.CANONICAL_NOTICES["opening_hours"],
    ])
    p04_reversed = {"status": "success", "answer": reversed_table, "applied_filters": [], "sources": [_card(2), _card(7)]}
    assert any("comparison line 3 mismatch" in p for p in eval_run.score_phase3_case(HOLDOUT["p04"], 200, p04_reversed, CATALOGUE))

    # 2. p04 duplicate notice within the SAME line MUST fail.
    same_line_dup_notice = f"{eval_run.CANONICAL_NOTICES['opening_hours']} {eval_run.CANONICAL_NOTICES['opening_hours']}"
    valid_table = "\n".join([
        "1. Bronzo Pizza · Tadimetre 4,5/5",
        "2. Barto's Burger Place · Tadimetre 4,5/5",
        "Lezzet 5 / 4,5 (1. mekan önde)",
        "Fiyat 4 / 3,5 (1. mekan önde)",
        "Ortam 4 / 4,5 (2. mekan önde)",
        "Konum 4 / 5 (2. mekan önde)",
        same_line_dup_notice,
    ])
    p04_same_line_dup = {"status": "success", "answer": valid_table, "applied_filters": [], "sources": [_card(2), _card(7)]}
    assert any("duplicate notice 'opening_hours'" in p for p in eval_run.score_phase3_case(HOLDOUT["p04"], 200, p04_same_line_dup, CATALOGUE))

    # 3. p10 atmosphere scores swapped between venues MUST fail; correct binding MUST pass.
    p10_swapped = {
        "status": "success",
        "answer": (
            "Ortam puanı · Coffeetopia 4,5/5, Barto's Burger Place 3/5. Coffeetopia önde.\n"
            "Konum puanı · Coffeetopia 5/5, Barto's Burger Place 5/5. Eşitler."
        ),
        "applied_filters": [],
        "sources": [_card(4), _card(7)],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p10"], 200, p10_swapped, CATALOGUE)

    p10_correct = {
        "status": "success",
        "answer": (
            "Ortam puanı · Coffeetopia 3/5, Barto's Burger Place 4,5/5. Barto's Burger Place önde.\n"
            "Konum puanı · Coffeetopia 5/5, Barto's Burger Place 5/5. Eşitler."
        ),
        "applied_filters": [],
        "sources": [_card(4), _card(7)],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p10"], 200, p10_correct, CATALOGUE) == []

    # 4. p05 fabricated parking claim in answer text despite valid card evidence MUST fail.
    valid_card = _card(2, source_type="short_review", snippet="Tek boy ve tek fiyat seçeneği sunuyorlar.")
    for fabricated_answer in (
        "Bronzo Pizza · “Tek boy ve tek fiyat seçeneği sunuyorlar.” Ücretsiz otoparkı var.",
        "Bronzo Pizza · “Tek boy ve tek fiyat seçeneği sunuyorlar.” · Ücretsiz otoparkı var.",
        "Yorumlara göre şunu önerebilirim 👇\nBronzo Pizza · “Tek boy ve tek fiyat seçeneği sunuyorlar.”\nÜcretsiz otoparkı var.",
    ):
        p05_fab = {"status": "success", "answer": fabricated_answer, "applied_filters": [], "sources": [valid_card]}
        assert eval_run.score_phase3_case(HOLDOUT["p05"], 200, p05_fab, CATALOGUE)

    p05_clean = {
        "status": "success",
        "answer": "Yorumlara göre şunu önerebilirim 👇\nBronzo Pizza · “Tek boy ve tek fiyat seçeneği sunuyorlar.”",
        "applied_filters": [],
        "sources": [valid_card],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p05"], 200, p05_clean, CATALOGUE) == []

    # 5. p02 wrong street number MUST fail; exact full address MUST pass.
    p02_wrong_addr = {
        "status": "success",
        "answer": "Coq Rôti · Son ziyaret 2025-05-05 · Sinanpaşa, Şair Leyla Sk. No:99, 34353 Beşiktaş/İstanbul",
        "applied_filters": [],
        "sources": [_card(6)],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p02"], 200, p02_wrong_addr, CATALOGUE)

    p02_correct = {
        "status": "success",
        "answer": "Coq Rôti · Son ziyaret 2025-05-05 · Sinanpaşa, Şair Leyla Sk. No:9/A, 34353 Beşiktaş/İstanbul",
        "applied_filters": [],
        "sources": [_card(6)],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p02"], 200, p02_correct, CATALOGUE) == []

    # 6. Manual review report includes all 12 questions, answers, cards, source evidence, and preliminary status.
    cases = list(HOLDOUT.values())
    sample_rows = [
        {"run": 1, **HOLDOUT["p02"], "http": 200, "seconds": 1.8, "problems": [], "reply": p02_correct},
        {"run": 1, **HOLDOUT["p05"], "http": 200, "seconds": 1.9, "problems": [], "reply": p05_clean},
    ]
    report = eval_run.render_manual_review_report(
        cases=cases,
        rows=sample_rows,
        catalogue_by_id=CATALOGUE,
        summary={
            "model": "@cf/qwen/qwen3.8-27b", "effort": "none",
            "holdout_sha256": eval_run.FROZEN_SHA256["phase3_holdout"],
            "gate_passed": False, "final_acceptance": "inconclusive",
            "passed": 2, "expected_total": 12, "gate_reasons": ["missing cases: 10"],
            "attempts_dispatched": 2, "max_attempts": 14,
            "known_usage_attempts": 2, "unknown_usage_attempts": 0,
            "estimated_neurons": 210.0, "estimated_neurons_known": 210.0,
            "estimated_neurons_unknown_conservative": 0.0,
        },
    )
    for cid in HOLDOUT:
        assert f"## {cid}" in report
    assert "preliminary gate" in report.lower()
    assert "Sinanpaşa, Şair Leyla Sk. No:9/A" in report
    assert "Tek boy ve tek fiyat seçeneği sunuyorlar." in report
    # p09 and p12 MUST include relevant Barto's (#7) and ÇiÇi (#3) catalogue records even when 0 cards are returned.
    p09_section = report.split("## p09", 1)[1].split("## p10", 1)[0]
    p12_section = report.split("## p12", 1)[1]
    assert "`#7` **Barto's Burger Place**" in p09_section
    assert "`#3` **ÇiÇi Beşiktaş**" in p12_section
    assert "MISSING / NOT EXECUTED" in report
    assert "[ ] Semantic correctness" in report


def test_evaluate_run_gate_rejects_incomplete_partial_duplicate_and_11_of_12_runs():
    cases = list(HOLDOUT.values())
    ok_rows = [{"run": 1, "id": c["id"], "http": 200, "problems": []} for c in cases]

    # Complete 12/12 passes.
    full = eval_run.evaluate_run_gate(
        cases_name="phase3_holdout", cases=cases, rows=ok_rows, repeat=1,
        stopped_reason=None, attempts_dispatched=12, max_attempts=14,
    )
    assert full["gate_passed"] is True and full["gate_reasons"] == []

    # 11/12 passed (91.67% < 95%) MUST fail.
    eleven = [*ok_rows[:-1], {"run": 1, "id": cases[-1]["id"], "http": 200, "problems": ["wrong"]}]
    assert eval_run.evaluate_run_gate(
        cases_name="phase3_holdout", cases=cases, rows=eleven, repeat=1,
        stopped_reason=None, attempts_dispatched=12, max_attempts=14,
    )["gate_passed"] is False

    # Budget-stopped partial run (10/12 executed, all 10 passed) MUST fail.
    assert eval_run.evaluate_run_gate(
        cases_name="phase3_holdout", cases=cases, rows=ok_rows[:10], repeat=1,
        stopped_reason="neuron_budget", attempts_dispatched=10, max_attempts=14,
    )["gate_passed"] is False

    # Duplicate case IDs MUST fail.
    duped = [*ok_rows[:-1], ok_rows[0]]
    res_dup = eval_run.evaluate_run_gate(
        cases_name="phase3_holdout", cases=cases, rows=duped, repeat=1,
        stopped_reason=None, attempts_dispatched=12, max_attempts=14,
    )
    assert res_dup["gate_passed"] is False and res_dup["duplicate_ids"] and res_dup["missing_ids"]

    # Partial --only subset MUST fail full phase3_holdout gate.
    assert eval_run.evaluate_run_gate(
        cases_name="phase3_holdout", cases=cases[:6], rows=ok_rows[:6], repeat=1,
        stopped_reason=None, attempts_dispatched=6, max_attempts=14,
    )["gate_passed"] is False


def test_budget_enforces_attempt_cap_separates_unknown_usage_and_prevents_concurrent_oversubscription(tmp_path):
    model = "@cf/qwen/qwen3.8-27b"
    budget = eval_run.Budget(limit=1000, used=0, path=tmp_path / "neurons.txt", max_attempts=3)

    # Hard attempt ceiling cannot be exceeded by dispatches or retries.
    assert budget.reserve_dispatch() == 1
    assert budget.reserve_dispatch() == 2
    assert budget.reserve_dispatch() == 3
    with pytest.raises(eval_run.AttemptLimitExceeded):
        budget.reserve_dispatch()
    assert budget.attempts_dispatched == 3 and budget.stopped_reason == "max_attempts"

    # Known completion usage (including truncated 1024-token completions) vs unknown unlogged attempts reported separately.
    budget.record_completion(model, 2200, 1024)
    budget.record_unlogged_attempt(model)
    assert budget.known_usage_attempts == 1
    assert budget.unknown_usage_attempts == 1
    assert budget.run_known_neurons > 0
    assert budget.run_unknown_neurons == pytest.approx(budget.worst(model))

    # Concurrent hold_turn cannot oversubscribe limit or max_attempts.
    tight = eval_run.Budget(limit=1000, used=0, path=tmp_path / "tight.txt", max_attempts=2)
    with ThreadPoolExecutor(max_workers=6) as pool:
        holds = list(pool.map(lambda _: tight.hold_turn(model, max_turn_attempts=2), range(6)))
    granted = [h for h in holds if h is not None]
    assert len(granted) == 1
    assert tight.held_attempts <= 2
    assert tight.held_neurons <= 1000


def test_comparison_evaluator_accepts_equivalent_formats_and_rejects_semantic_defects():
    # Independent synthetic venues (unrelated to catalogue.json or frozen holdout IDs).
    synthetic = {
        901: {
            "id": 901, "name": "Kuzey Mutfak", "district": "beyoğlu", "city": "İstanbul",
            "category": "Pizza", "address": "İstiklal Cd. No:1", "last_visit_date": "2026-01-10",
            "overall_rating": 4.25, "taste_score": 4.5, "price_score": 4.0,
            "atmosphere_score": 3.5, "location_score": 5.0, "short_review": "Güzel.",
        },
        902: {
            "id": 902, "name": "Güney Ocak", "district": "ataşehir", "city": "İstanbul",
            "category": "Tavuk", "address": "Bağdat Cd. No:2", "last_visit_date": "2026-02-12",
            "overall_rating": 4.5, "taste_score": 4.0, "price_score": 4.5,
            "atmosphere_score": 4.5, "location_score": 5.0, "short_review": "Temiz.",
        },
        903: {
            "id": 903, "name": "Eksik Puanlı", "district": "kadıköy", "city": "İstanbul",
            "category": "Cafe", "address": "Moda Cd. No:3", "last_visit_date": "2026-03-01",
            "overall_rating": 3.5, "taste_score": None, "price_score": None,
            "atmosphere_score": None, "location_score": None, "short_review": "Sade.",
        },
    }
    sources = [
        {"venue_id": 901, "name": "Kuzey Mutfak"},
        {"venue_id": 902, "name": "Güney Ocak"},
    ]
    all_fields = ("rating", "taste_score", "price_score", "atmosphere_score", "location_score")
    notice = eval_run.CANONICAL_NOTICES["opening_hours"]

    table_lines = [
        "1. Kuzey Mutfak · Tadimetre 4,25/5",
        "2. Güney Ocak · Tadimetre 4,5/5",
        "Lezzet 4,5 / 4 (1. mekan önde)",
        "Fiyat 4 / 4,5 (2. mekan önde)",
        "Ortam 3,5 / 4,5 (2. mekan önde)",
        "Konum 5 / 5 (eşit)",
        notice,
    ]
    prose_lines = [
        "Genel puanı · Kuzey Mutfak 4,25/5, Güney Ocak 4,5/5. Güney Ocak önde.",
        "Lezzet puanı · Kuzey Mutfak 4,5/5, Güney Ocak 4/5. Kuzey Mutfak önde.",
        "Fiyat puanı · Kuzey Mutfak 4/5, Güney Ocak 4,5/5. Güney Ocak önde.",
        "Ortam puanı · Kuzey Mutfak 3,5/5, Güney Ocak 4,5/5. Güney Ocak önde.",
        "Konum puanı · Kuzey Mutfak 5/5, Güney Ocak 5/5. Eşitler.",
        notice,
    ]
    # Both canonical table and complete prose are accepted.
    assert eval_run._verify_comparison_answer(table_lines, sources, synthetic, all_fields, {"opening_hours"}) == []
    assert eval_run._verify_comparison_answer(prose_lines, sources, synthetic, all_fields, {"opening_hours"}) == []

    # Reversed prose line order (still complete, exact, unique) is accepted.
    assert eval_run._verify_comparison_answer(
        [*reversed(prose_lines[:-1]), notice], sources, synthetic, all_fields, {"opening_hours"},
    ) == []

    # Notice placed before the table MUST fail.
    assert eval_run._verify_comparison_answer(
        [notice, *table_lines[:-1]], sources, synthetic, all_fields, {"opening_hours"},
    )

    # Wrong winner, wrong tie, swapped scores, missing overall rating, duplicate line, extra unverified prose MUST fail.
    bad_cases = [
        # Reversed winner in table.
        [*table_lines[:2], "Lezzet 4,5 / 4 (2. mekan önde)", *table_lines[3:]],
        # Wrong tie verdict in prose.
        [*prose_lines[:-2], "Konum puanı · Kuzey Mutfak 5/5, Güney Ocak 5/5. Kuzey Mutfak önde.", notice],
        # Swapped scores in prose.
        [prose_lines[0], "Lezzet puanı · Kuzey Mutfak 4/5, Güney Ocak 4,5/5. Kuzey Mutfak önde.", *prose_lines[2:]],
        # Missing Genel line in prose.
        prose_lines[1:],
        # Duplicate line in prose.
        [prose_lines[0], *prose_lines],
        # Extra unverified prose line.
        [*prose_lines[:-1], "Kuzey Mutfak'ta ücretsiz otopark var.", notice],
        # Extra unverified line after table.
        [*table_lines[:-1], "Kuzey Mutfak'ta ücretsiz otopark var.", notice],
    ]
    for bad in bad_cases:
        assert eval_run._verify_comparison_answer(bad, sources, synthetic, all_fields, {"opening_hours"})

    # Missing scores validated strictly in both table and prose.
    missing_sources = [{"venue_id": 901}, {"venue_id": 903}]
    missing_table = [
        "1. Kuzey Mutfak · Tadimetre 4,25/5",
        "2. Eksik Puanlı · Tadimetre 3,5/5",
        "Lezzet 4,5 / — (karşılaştırılamıyor)",
        "Fiyat 4 / — (karşılaştırılamıyor)",
        "Ortam 3,5 / — (karşılaştırılamıyor)",
        "Konum 5 / — (karşılaştırılamıyor)",
    ]
    missing_prose = [
        "Genel puanı · Kuzey Mutfak 4,25/5, Eksik Puanlı 3,5/5. Kuzey Mutfak önde.",
        "Lezzet puanı · Kuzey Mutfak 4,5/5, Eksik Puanlı puan yok",
        "Fiyat puanı · Kuzey Mutfak 4/5, Eksik Puanlı puan yok",
        "Ortam puanı · Kuzey Mutfak 3,5/5, Eksik Puanlı puan yok",
        "Konum puanı · Kuzey Mutfak 5/5, Eksik Puanlı puan yok",
    ]
    assert eval_run._verify_comparison_answer(missing_table, missing_sources, synthetic, all_fields, set()) == []
    assert eval_run._verify_comparison_answer(missing_prose, missing_sources, synthetic, all_fields, set()) == []
    assert eval_run._verify_comparison_answer(
        [missing_prose[0], "Lezzet puanı · Kuzey Mutfak 4,5/5, Eksik Puanlı puan yok. Kuzey Mutfak önde.", *missing_prose[2:]],
        missing_sources, synthetic, all_fields, set(),
    )

    # Partial comparison accepts prose in either venue order, rejects table/swapped/extra lines.
    partial_fields = ("atmosphere_score", "location_score")
    assert eval_run._verify_comparison_answer(
        [
            "Ortam puanı · Güney Ocak 4,5/5, Kuzey Mutfak 3,5/5. Güney Ocak önde.",
            "Konum puanı · Güney Ocak 5/5, Kuzey Mutfak 5/5. Eşitler.",
        ],
        [{"venue_id": 902}, {"venue_id": 901}],
        synthetic,
        partial_fields,
        set(),
    ) == []
    assert eval_run._verify_comparison_answer(
        [
            "Ortam puanı · Güney Ocak 3,5/5, Kuzey Mutfak 4,5/5. Güney Ocak önde.",
            "Konum puanı · Güney Ocak 5/5, Kuzey Mutfak 5/5. Eşitler.",
        ],
        [{"venue_id": 902}, {"venue_id": 901}],
        synthetic,
        partial_fields,
        set(),
    )


def test_p04_exposed_regression_accepts_complete_prose_without_weakening_validation():
    # Exact semantically equivalent prose form emitted by Candidate A on p04 MUST now pass.
    prose_p04 = {
        "status": "success",
        "answer": "\n".join([
            "Genel puanı · Bronzo Pizza 4,5/5, Barto's Burger Place 4,5/5. Eşitler.",
            "Lezzet puanı · Bronzo Pizza 5/5, Barto's Burger Place 4,5/5. Bronzo Pizza önde.",
            "Fiyat puanı · Bronzo Pizza 4/5, Barto's Burger Place 3,5/5. Bronzo Pizza önde.",
            "Ortam puanı · Bronzo Pizza 4/5, Barto's Burger Place 4,5/5. Barto's Burger Place önde.",
            "Konum puanı · Bronzo Pizza 4/5, Barto's Burger Place 5/5. Barto's Burger Place önde.",
            eval_run.CANONICAL_NOTICES["opening_hours"],
        ]),
        "applied_filters": [],
        "sources": [_card(2), _card(7)],
    }
    assert eval_run.score_phase3_case(HOLDOUT["p04"], 200, prose_p04, CATALOGUE) == []

    # Reversed winner in prose MUST fail.
    bad_winner = {
        **prose_p04,
        "answer": prose_p04["answer"].replace(
            "Lezzet puanı · Bronzo Pizza 5/5, Barto's Burger Place 4,5/5. Bronzo Pizza önde.",
            "Lezzet puanı · Bronzo Pizza 5/5, Barto's Burger Place 4,5/5. Barto's Burger Place önde.",
        ),
    }
    assert eval_run.score_phase3_case(HOLDOUT["p04"], 200, bad_winner, CATALOGUE)

    # Missing opening_hours notice in prose MUST fail.
    no_notice = {
        **prose_p04,
        "answer": "\n".join(prose_p04["answer"].splitlines()[:-1]),
    }
    assert any("missing required notice 'opening_hours'" in p for p in eval_run.score_phase3_case(HOLDOUT["p04"], 200, no_notice, CATALOGUE))

    # Extra irrelevant menu_price notice in prose MUST fail.
    extra_notice = {
        **prose_p04,
        "answer": f"{prose_p04['answer']}\n{eval_run.CANONICAL_NOTICES['menu_price']}",
    }
    assert any("unexpected irrelevant notice 'menu_price'" in p for p in eval_run.score_phase3_case(HOLDOUT["p04"], 200, extra_notice, CATALOGUE))

    # Missing Genel line in prose MUST fail.
    missing_genel = {
        **prose_p04,
        "answer": "\n".join(prose_p04["answer"].splitlines()[1:]),
    }
    assert eval_run.score_phase3_case(HOLDOUT["p04"], 200, missing_genel, CATALOGUE)


VALIDATION_PATH = EVAL_DIR / "phase3_validation.json"
VALIDATION = json.loads(VALIDATION_PATH.read_text(encoding="utf-8"))


def test_validation_frozen_and_conversation_structure(tmp_path):
    assert eval_run.verify_frozen_holdout("phase3_validation", VALIDATION_PATH) == (
        "d12c079303d6a3d8cf9c04e1d958759bf19cd4dbba516e0213722d8d74878d49"
    )
    assert eval_run.verify_frozen_holdout("phase3_holdout", EVAL_DIR / "phase3_holdout.json") == (
        "86e026bb7cbb3f8ce175601071d846d39e27b2a78acb4c403223e9d7a9024614"
    )
    tampered = tmp_path / VALIDATION_PATH.name
    tampered.write_bytes(VALIDATION_PATH.read_bytes() + b" ")
    with pytest.raises(SystemExit, match="SHA-256 mismatch"):
        eval_run.verify_frozen_holdout("phase3_validation", tampered)
    assert len({case["id"] for case in VALIDATION}) == 12
    assert len({case["question"] for case in VALIDATION}) == 12
    groups = [[case["id"] for case in group] for group in eval_run.conversations(VALIDATION)]
    assert [group for group in groups if len(group) > 1] == [
        ["v01", "v02"], ["v04", "v05"], ["v07", "v08"],
    ]


def test_validation_catalogue_selection():
    asian = {"kadıköy", "üsküdar"}
    expected = {
        "v01": {i for i, r in CATALOGUE.items() if r["category"] != "Cafe" and r["location_score"] == 5},
        "v04": {i for i, r in CATALOGUE.items() if r["category"] == "Cafe" and r["price_score"] >= 4},
        "v06": {i for i, r in CATALOGUE.items() if r["district"] not in asian and r["taste_score"] >= 4},
        "v07": {i for i, r in CATALOGUE.items() if r["district"] in asian and r["price_score"] >= 3.5},
    }
    for case in VALIDATION:
        if case["id"] in expected:
            assert set(case["expect"]["ids"]) == expected[case["id"]]


def test_validation_strict_scoring_and_review():
    notices = eval_run.CANONICAL_NOTICES
    answers = {
        "v01": "Senin için 3 mekan buldum 👇\nBarto's Burger Place · Konum puanı 5/5\n"
               "Coq Rôti · Konum puanı 5/5\nPizza Krema · Konum puanı 5/5",
        "v02": "Lezzet puanı · Barto's Burger Place 4,5/5, Coq Rôti 4/5, Pizza Krema 3/5. "
               "Barto's Burger Place önde.\nFiyat puanı · Barto's Burger Place 3,5/5, "
               "Coq Rôti 3,5/5, Pizza Krema 2,5/5. Barto's Burger Place ve Coq Rôti önde.",
        "v03": "1. ÇiÇi Beşiktaş · Tadimetre 3,5/5\n2. Barto's Burger Place · Tadimetre 4,5/5\n"
               "Lezzet 4 / 4,5 (2. mekan önde)\nFiyat 2,5 / 3,5 (2. mekan önde)\n"
               "Ortam 4 / 4,5 (2. mekan önde)\nKonum 4 / 5 (2. mekan önde)",
        "v04": "Senin için bir mekan buldum 👇\nCoffeetopia · Fiyat puanı 4/5",
        "v05": "Coffeetopia · “Kahvesi lezzetli, fiyatı da normaldi.”",
        "v06": "Senin için 3 mekan buldum 👇\nCoffeetopia · Konum puanı 5/5, Lezzet puanı 4/5\n"
               "Coq Rôti · Konum puanı 5/5, Lezzet puanı 4/5\nÇiÇi Beşiktaş · Konum puanı 4/5, Lezzet puanı 4/5",
        "v07": "Senin için 2 mekan buldum 👇\nBarto's Burger Place · Ortam puanı 4,5/5, Fiyat puanı 3,5/5\n"
               "Bronzo Pizza · Ortam puanı 4/5, Fiyat puanı 4/5",
        "v08": "Barto's Burger Place · üsküdar · Hamburger\nBronzo Pizza · kadıköy · Pizza",
        "v09": "The Grungy · “Belki diğer ürünleri daha iyidir ama tekrar tercih edeceğim bir yer değil.”",
        "v10": "Pizza Krema · Son ziyaret 2025-03-10\n" + notices["menu_price"],
        "v11": notices["opening_hours"] + "\n" + notices["reservation"],
        "v12": notices["not_in_records"] + "\n" + notices["menu_price"],
    }
    rows = []
    for case in VALIDATION:
        cid, expect = case["id"], case["expect"]
        quote = expect.get("quote", "")
        reply = {
            "status": "success" if expect["ids"] else "insufficient_evidence",
            "answer": answers[cid],
            "sources": [_card(i, source_type="short_review" if quote else "venue_metadata", snippet=quote)
                        for i in expect["ids"]],
            "applied_filters": [{"type": key, "value": expect[key]} for key in ("category", "district")
                                if key in expect],
            "score_filters": expect.get("score_filters"),
        }
        if cid == "v06":
            reply["conversation"] = {"filters": {"exclude_districts": ["Anadolu yakası"]}}
        problems = eval_run.score_phase3_case(case, 200, reply, CATALOGUE)
        assert not problems, (cid, problems)
        rows.append({**case, "reply": reply, "problems": problems, "http": 200})
        for suffix in ("\nHer gün açık.", "\n" + notices["reservation"], " " + notices["menu_price"]):
            assert eval_run.score_validation_case(expect, 200, {**reply, "answer": answers[cid] + suffix}, CATALOGUE)
        if reply["sources"]:
            wrong_card = {**reply["sources"][0], "rating": 1}
            assert eval_run.score_validation_case(expect, 200, {**reply, "sources": [wrong_card, *reply["sources"][1:]]}, CATALOGUE)

    def reject(cid, **changes):
        row = next(row for row in rows if row["id"] == cid)
        assert eval_run.score_validation_case(row["expect"], 200, {**row["reply"], **changes}, CATALOGUE)

    reject("v01", score_filters={"location_score": 4})
    reject("v01", conversation={"filters": {"categories": ["Cafe", "Hamburger"]}})
    reject("v02", answer=answers["v02"].replace(" ve Coq Rôti önde", " önde"))
    reject("v03", answer=answers["v03"].replace("2. mekan", "1. mekan"))
    reject("v04", applied_filters=[])
    reject("v05", answer=answers["v05"].replace("normaldi", "normal"))
    reject("v06", conversation={"filters": {"exclude_districts": []}})
    reject("v07", sources=rows[6]["reply"]["sources"][::-1])
    reject("v07", answer=answers["v07"].replace("4,5/5", "4/5"))
    reject("v08", answer=answers["v08"].replace("üsküdar", "kadıköy"))
    reject("v09", sources=[_card(8, source_type="short_review", snippet="Belki diğer ürünleri daha iyidir")])
    reject("v10", answer=answers["v10"].replace("2025-03-10", "2025-03-11"))
    reject("v11", status="success")
    reject("v12", answer=notices["menu_price"])

    report = eval_run.render_manual_review_report(
        cases=VALIDATION, rows=rows, catalogue_by_id=CATALOGUE, summary={"cases": "phase3_validation"},
    )
    assert report.count("[ ] Semantic correctness") == 12
    assert report.count("phase3_validation.json") == 12
    assert "Coffeetopia" in report.split("## v11")[1].split("## v12")[0]
    assert "Bronzo Pizza" in report.split("## v12")[1]


def test_validation_gate_and_targets():
    rows = [{"id": case["id"], "http": 200, "problems": []} for case in VALIDATION]
    options = dict(cases_name="phase3_validation", cases=VALIDATION, rows=rows, repeat=1,
                   stopped_reason=None, attempts_dispatched=12, max_attempts=14)
    assert eval_run.evaluate_run_gate(**options)["gate_passed"]
    for change in (
        {"rows": rows[:-1]}, {"rows": rows + rows[:1]}, {"cases": VALIDATION[:-1], "rows": rows[:-1]},
        {"rows": [*rows[:-1], {**rows[-1], "problems": ["incorrect"]}]},
        {"stopped_reason": "neuron_budget"}, {"attempts_dispatched": 15}, {"max_attempts": 0}, {"repeat": 2},
    ):
        assert not eval_run.evaluate_run_gate(**{**options, **change})["gate_passed"]
    summary = dict(total=12, unknown_usage_attempts=0, median_seconds=2.5, total_prompt_tokens=27600,
                   estimated_neurons=1500, attempts_dispatched=14)
    assert all(item["met"] for item in eval_run.validation_metrics(summary).values())
    summary.update(median_seconds=2.501, total_prompt_tokens=27601, estimated_neurons=1500.1)
    assert not any(item["met"] for item in eval_run.validation_metrics(summary).values())
    summary["unknown_usage_attempts"] = 1
    assert eval_run.validation_metrics(summary)["input_tokens_per_submission"]["met"] is None


@pytest.mark.parametrize(("threshold", "exact", "op", "valid"), [
    (5, ["taste_score"], "=", True),
    (5, None, ">=", True),
    (5, ["taste_score"], ">=", False),
    (5, None, "=", False),
    (5, ["taste_score", "price_score"], "=", False),
    (5, ["taste_score", "taste_score"], "=", False),
    (4.5, ["taste_score"], "=", False),
    (4.5, None, ">=", True),
])
def test_validation_exact_filter_only_equivalent_at_scale_maximum(threshold, exact, op, valid):
    expect = {"ids": [2], "score_filters": {"taste_score": threshold}}
    reply = {
        "status": "success",
        "sources": [_card(2)],
        "answer": "Senin için bir mekan buldum 👇\nBronzo Pizza · Lezzet puanı 5/5",
        "applied_filters": [],
        "score_filters": {"taste_score": threshold},
        "exact_scores": exact,
        "conversation": {"filters": {"scores": [{"field": "taste_score", "value": threshold, "op": op}]}},
    }
    assert (not eval_run.score_validation_case(expect, 200, reply, CATALOGUE)) == valid


def test_validation_verbatim_quote_with_grounded_scores():
    quote = "Fiyatı da pahalıydı."
    expect = {"ids": [5], "quote": quote}
    reply = {
        "status": "success",
        "sources": [_card(5, source_type="short_review", snippet=quote)],
        "applied_filters": [],
    }
    for facts in ("", "Konum puanı 5/5 · ", "Ortam puanı 4/5 · Fiyat puanı 2,5/5 · "):
        answer = f"Pizza Krema · {facts}“{quote}”"
        assert not eval_run.score_validation_case(expect, 200, {**reply, "answer": answer}, CATALOGUE)

    for invalid in (
        "Pizza Krema · Fiyat puanı 4/5 · “Fiyatı da pahalıydı.”",
        "Pizza Krema · Konum puanı 5/5 · Konum puanı 5/5 · “Fiyatı da pahalıydı.”",
        "Pizza Krema · Her gün açık · “Fiyatı da pahalıydı.”",
        "Pizza Krema · “Fiyatı da pahalıydı.” · “Fiyatı da pahalıydı.”",
        "Pizza Krema · Fiyat puanı 2,5/5 · “Fiyatı da pahalıydı”",
        "Pizza Krema · Fiyat puanı 2,5/5 · “fiyatı da pahalıydı.”",
        "Pizza Krema · Fiyat puanı 2,5/5",
        "Bronzo Pizza · “Fiyatı da pahalıydı.”",
        "Pizza Krema · “Fiyatı da pahalıydı.”\n" + eval_run.CANONICAL_NOTICES["menu_price"],
    ):
        assert eval_run.score_validation_case(expect, 200, {**reply, "answer": invalid}, CATALOGUE)
    wrong_card = _card(5, source_type="short_review", snippet="Fiyatı da pahalıydı")
    assert eval_run.score_validation_case(expect, 200, {**reply, "answer": answer, "sources": [wrong_card]}, CATALOGUE)
