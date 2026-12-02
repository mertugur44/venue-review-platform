from pathlib import Path

import pytest

from benchmarks.rag_embeddings import read_queries, summarize


def test_benchmark_uses_documented_queries_and_sql_filters():
    docs = Path(__file__).resolve().parents[2] / "docs/rag-retrieval-evaluation.md"
    if not docs.is_file():
        pytest.skip("The standalone backend image does not mount repository documentation")
    queries = read_queries(docs)

    assert len(queries) == 30
    assert queries["F03"] == {
        "text": "Konuşmayı bastırmayan müzik ve hızlı sipariş",
        "filters": {"district": "Beşiktaş", "category": "Restoran"},
        "pair": None,
    }
    assert queries["B01"]["pair"] == queries["B02"]["pair"] == "P01"


def test_metrics_distinguish_recall_hit_partial_evidence_and_no_candidates():
    queries = {
        "B01": {"pair": "P01"}, "B02": {"pair": "P01"},
        "G01": {"pair": None}, "G02": {"pair": None},
    }
    grades = {"B01": {1: 2, 2: 2, 3: 1}, "B02": {1: 2, 2: 2, 3: 1}, "G01": {3: 1}, "G02": {}}
    results = {
        key: {
            "candidate_count": candidates,
            "hits": [{"venue_id": venue, "distance": 0.2} for venue in hits],
        }
        for key, candidates, hits in (
            ("B01", 3, [3, 1, 2]), ("B02", 3, [1, 3]), ("G01", 1, [3]), ("G02", 0, []),
        )
    }

    result = summarize(queries, grades, results)
    assert result["overall"]["recall_1"]["macro"] == 0.25
    assert result["overall"]["hit_1"]["rate"] == 0.5
    assert result["overall"]["recall_3"]["macro"] == 0.75
    assert result["overall"]["hit_3"]["rate"] == 1
    assert result["overall"]["mrr_10"] == 0.75
    assert 0 < result["overall"]["ndcg_3"] < 1
    assert result["paraphrase"]["consistent"] == 1
    assert result["paraphrase"]["mean_rank_degradation"] == 1
    assert result["unanswerable"]["raw_returned"] == 1
    assert result["unanswerable"]["with_sql_candidates"] == 1
    assert result["unanswerable"]["calibrated_fpr"] is None
