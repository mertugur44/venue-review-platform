"""Offline embedding comparison against an isolated PostgreSQL snapshot."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import random
import re
from statistics import mean, median, quantiles
import subprocess
import sys
from threading import Event, Thread
from time import perf_counter

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db import create_database_engine
from app.models import Place, Review, ReviewChunk, User, Visit
from app.place_queries import place_filter_conditions, public_fields
from app.rag.indexing import _split
from app.rag.providers.embeddings.local import LocalModernBERTEmbeddingProvider
from app.rag.repository import search_chunks, store_chunk_embedding


MODELS = {
    "ytu-ce-cosmos/modernbert-tr-embed": (None, None),
    "ibm-granite/granite-embedding-97m-multilingual-r2": ("", ""),
    "intfloat/multilingual-e5-base": ("query: ", "passage: "),
    "microsoft/harrier-oss-v1-270m": (
        "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery: ",
        "",
    ),
}
REVISIONS = {
    "ytu-ce-cosmos/modernbert-tr-embed": "855820e0079102805908d60d32cd9fd59c970b80",
    "ibm-granite/granite-embedding-97m-multilingual-r2": "835ad14087e140460703cf0fae09f97d469d65c2",
    "intfloat/multilingual-e5-base": "d128750597153bb5987e10b1c3493a34e5a4502a",
    "microsoft/harrier-oss-v1-270m": "31de22b673913c7d658c0f03f792d77c2dcf8ebd",
}
TOKEN_LIMIT = 128
SEED = 5060


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def read_queries(path):
    queries = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not re.match(r"\| [A-G]\d{2} \|", line):
            continue
        query_id, original, structured, feature, _ = map(str.strip, line.split("|")[1:-1])
        district = re.search(r"İlçe `([^`]+)`", structured)
        category = re.search(r"[Kk]ategori `([^`]+)`", structured)
        pair = re.search(r"\bP\d{2}\b", feature)
        queries[query_id] = {
            "text": structured.partition("**Embed** ")[2] or original,
            "filters": {
                "district": district[1] if district else None,
                "category": category[1] if category else None,
            },
            "pair": pair[0] if pair else None,
        }
    if len(queries) != 30:
        raise ValueError(f"Expected the 30 evaluation queries, found {len(queries)}")
    return queries


def summarize(queries, grades, results):
    answerable = {key for key, values in grades.items() if 2 in values.values()}
    scores = {}
    for key, result in results.items():
        ranked = [hit["venue_id"] for hit in result["hits"]]
        judgments = grades[key]
        relevant = {venue for venue, grade in judgments.items() if grade == 2}
        if not relevant:
            continue
        rank = next((i for i, venue in enumerate(ranked, 1) if venue in relevant), None)
        gains = [judgments.get(venue, 0) for venue in ranked]
        ideal = sorted(judgments.values(), reverse=True)
        scores[key] = {
            "rank": rank,
            "reciprocal_rank": 1 / rank if rank and rank <= 10 else 0,
            "ndcg_3": dcg(gains) / dcg(ideal),
            "relevant": len(relevant),
            "recalled_1": len(set(ranked[:1]) & relevant),
            "recalled_3": len(set(ranked[:3]) & relevant),
        }

    def quality(keys):
        subset = [scores[key] for key in sorted(keys)]
        if not subset:
            return {"queries": 0}
        result = {
            "queries": len(subset),
            "mrr_10": mean(row["reciprocal_rank"] for row in subset),
            "ndcg_3": mean(row["ndcg_3"] for row in subset),
        }
        for k in (1, 3):
            returned = [row[f"recalled_{k}"] for row in subset]
            result[f"recall_{k}"] = {
                "macro": mean(n / row["relevant"] for n, row in zip(returned, subset, strict=True)),
                "venues_found": sum(returned),
                "relevant_venues": sum(row["relevant"] for row in subset),
            }
            hits = sum(value > 0 for value in returned)
            result[f"hit_{k}"] = {"count": hits, "total": len(subset), "rate": hits / len(subset)}
        return result

    pairs = defaultdict(list)
    for key, query in queries.items():
        if query["pair"]:
            pairs[query["pair"]].append(key)
    comparisons = {}
    for pair, (first, second) in pairs.items():
        relevant = {venue for venue, grade in grades[first].items() if grade == 2}
        other = {venue for venue, grade in grades[second].items() if grade == 2}
        if not relevant or relevant != other:
            continue
        first_hits, second_hits = (
            {hit["venue_id"] for hit in results[key]["hits"][:3]} for key in (first, second)
        )
        first_rank, second_rank = (min(scores[key]["rank"] or 11, 11) for key in (first, second))
        comparisons[pair] = {
            "consistent": bool(first_hits & second_hits & relevant),
            "rank_degradation": abs(first_rank - second_rank),
            "both_missed": first_rank == second_rank == 11,
        }

    unsupported = results.keys() - answerable
    unsupported_with_candidates = {key for key in unsupported if results[key]["candidate_count"]}
    return {
        "overall": quality(answerable),
        "turkish_retrieval": quality({key for key in answerable if key[0] in "ACDF"}),
        "negation": quality({key for key in answerable if key.startswith("E")}),
        "per_query": scores,
        "paraphrase": {
            "consistent": sum(row["consistent"] for row in comparisons.values()),
            "pairs": len(comparisons),
            "mean_rank_degradation": mean(row["rank_degradation"] for row in comparisons.values())
            if comparisons else None,
            "details": comparisons,
        },
        "unanswerable": {
            "queries": len(unsupported),
            "raw_returned": sum(bool(results[key]["hits"]) for key in unsupported),
            "with_sql_candidates": len(unsupported_with_candidates),
            "raw_returned_with_sql_candidates": sum(
                bool(results[key]["hits"]) for key in unsupported_with_candidates
            ),
            "calibrated_fpr": None,
            "best_distances": {
                key: results[key]["hits"][0]["distance"] if results[key]["hits"] else None
                for key in sorted(unsupported)
            },
        },
    }


def dcg(values):
    return sum((2**grade - 1) / math.log2(i + 2) for i, grade in enumerate(values[:3]))


def prepare_db(db, corpus):
    from datetime import date

    if db.scalar(text("SELECT current_database()")) != "venue_embedding_benchmark":
        raise ValueError("Use a dedicated venue_embedding_benchmark database")
    # Each run owns one disposable schema, keeping the migrated public schema untouched.
    db.execute(text("CREATE SCHEMA embedding_run"))
    for table in ("places", "users", "visits", "reviews", "review_chunks"):
        db.execute(text(f"CREATE TABLE embedding_run.{table} (LIKE public.{table} INCLUDING ALL)"))
    db.execute(text("SET search_path TO embedding_run, public"))
    day = date(2025, 1, 1)
    db.add(User(id=1, display_name="Benchmark"))
    sources = []
    for venue in sorted(corpus["venues"], key=lambda row: row["id"]):
        venue_id = venue["id"]
        short_review = venue.get("short_review")
        db.add(Place(
            id=venue_id, name=venue["name"], district=venue["district"], category=venue["category"],
            city="İstanbul", address="Benchmark", overall_rating=4, last_visit_date=day,
            status="published", short_review=short_review,
        ))
        if short_review and short_review.strip():
            sources.append((venue_id, None, short_review))
        for review_id, body in enumerate(venue.get("reviews", ()), 1 + len(sources) * 1000):
            db.add(Visit(id=review_id, place_id=venue_id, visited_on=day))
            db.add(Review(id=review_id, visit_id=review_id, author_id=1, body=body))
            sources.append((venue_id, review_id, body))
    if not sources:
        raise ValueError("The benchmark requires at least one review source")
    return sources


class SharedBudget:
    def __init__(self, prompts, tokenizers):
        self.prompts = prompts
        self.tokenizers = tokenizers

    def document_fits(self, excerpt):
        return all(
            len(tokenizer(prompt + excerpt, truncation=False, verbose=False)["input_ids"]) <= TOKEN_LIMIT
            for prompt, tokenizer in zip(self.prompts, self.tokenizers, strict=True)
        )


def shared_budget():
    from huggingface_hub import snapshot_download
    from transformers import AutoTokenizer

    prompts, tokenizers = [], []
    for repo, (_, prompt) in MODELS.items():
        snapshot = Path(snapshot_download(
            repo, revision=REVISIONS[repo], local_files_only=True, token=False,
            allow_patterns=["*.json", "*.model", "*.txt", "*.tiktoken", "*.jinja", "*.vocab"],
            ignore_patterns=["onnx/*", "openvino/*"],
        ))
        if prompt is None:
            config = json.loads((snapshot / "config_sentence_transformers.json").read_text(encoding="utf-8"))
            configured = config.get("prompts") or {}
            prompt = next((configured[k] for k in ("document", "passage", "corpus") if k in configured), "")
        prompts.append(prompt.removesuffix("{text}"))
        tokenizers.append(AutoTokenizer.from_pretrained(snapshot, local_files_only=True, trust_remote_code=False))
    return SharedBudget(prompts, tokenizers)


def plan_chunks(db, sources):
    budget = shared_budget()
    chunks = []
    for venue_id, review_id, source in sources:
        for position, content in enumerate(_split(source, budget)):
            chunk = ReviewChunk(id=len(chunks) + 1, content=content, position=position)
            if review_id is None:
                chunk.place_id, chunk.source_field = venue_id, "short_review"
            else:
                chunk.review_id = review_id
            db.add(chunk)
            chunks.append({"id": chunk.id, "content": content, "source": source})
    return chunks


def measures(samples):
    return {
        "samples": len(samples), "p50": median(samples),
        "p95": quantiles(samples, n=100, method="inclusive")[94] if len(samples) > 1 else samples[0],
    }


def run_model(args, repo, queries, grades, candidates, chunks):
    import psutil
    import torch

    torch.set_num_threads(8)
    torch.set_num_interop_threads(1)
    query_prompt, document_prompt = MODELS[repo]
    os.environ["RAG_EMBEDDING_MODEL"] = repo
    os.environ["RAG_EMBEDDING_REVISION"] = REVISIONS[repo]
    for suffix, prompt in (("QUERY", query_prompt), ("DOCUMENT", document_prompt)):
        name = f"RAG_EMBEDDING_{suffix}_PROMPT"
        if prompt is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = prompt
    process = psutil.Process()
    start = perf_counter()
    baseline_rss = process.memory_info().rss
    provider = LocalModernBERTEmbeddingProvider.load(device=args.device)
    provider._model.float()
    provider._model.max_seq_length = TOKEN_LIMIT
    if provider._model.max_seq_length < TOKEN_LIMIT or provider._max_length < TOKEN_LIMIT:
        raise ValueError(f"{repo} cannot support the common token budget")
    provider._max_length = TOKEN_LIMIT
    # Benchmark vectors only exist in the isolated schema. Keep the token budget in their identity.
    provider.model_id += f":benchmark-{TOKEN_LIMIT}"
    gpu = provider.device.startswith("cuda")
    if gpu:
        torch.cuda.synchronize()
    load_seconds = perf_counter() - start
    idle_rss = process.memory_info().rss
    peak_rss = idle_rss
    stop = Event()

    def monitor_memory():
        nonlocal peak_rss
        while not stop.wait(0.02):
            peak_rss = max(peak_rss, process.memory_info().rss)

    monitor = Thread(target=monitor_memory, daemon=True)
    monitor.start()
    engine = create_database_engine()
    try:
        if gpu:
            torch.cuda.reset_peak_memory_stats()
        with engine.connect() as connection:
            connection.execute(text("SET search_path TO embedding_run, public"))
            connection.commit()
            with Session(connection, expire_on_commit=False) as db:
                rows = list(db.scalars(select(ReviewChunk).order_by(ReviewChunk.id)))
                if [row.id for row in rows] != [chunk["id"] for chunk in chunks]:
                    raise ValueError("Scratch chunks differ from the shared manifest")
                start = perf_counter()
                # The provider uses document batches of eight.
                vectors = provider.embed_documents([chunk["content"] for chunk in chunks])
                for row, chunk, vector in zip(rows, chunks, vectors, strict=True):
                    store_chunk_embedding(
                        row, vector, model_id=provider.model_id, dimensions=provider.dimensions,
                        source_text=chunk["source"],
                    )
                db.commit()
                indexing_seconds = perf_counter() - start
                timings = defaultdict(list)
                outcomes = {}

                def request(key, *, record=False):
                    query = queries[key]
                    entry = perf_counter()
                    vector = provider.embed_query(query["text"])
                    if gpu:
                        torch.cuda.synchronize()
                    embedded = perf_counter()
                    hits = search_chunks(db, vector, model_id=provider.model_id, limit=100, **query["filters"])
                    searched = perf_counter()
                    unique = {}
                    for hit in hits:
                        unique.setdefault(hit.place_id, {
                            "venue_id": hit.place_id, "chunk_id": hit.chunk_id, "distance": hit.cosine_distance,
                        })
                    elapsed = perf_counter() - entry
                    if record:
                        timings["embedding_ms"].append((embedded - entry) * 1000)
                        timings["search_ms"].append((searched - embedded) * 1000)
                        timings["end_to_end_ms"].append(elapsed * 1000)
                        outcomes[key] = {
                            "candidate_count": len(candidates[key]), "hits": list(unique.values())[:10],
                            "chunk_limit_reached": len(hits) == 100 and len(unique) < 10,
                        }
                    return elapsed * 1000

                first_query_ms = request(next(iter(queries)))
                for key in list(queries)[:10]:
                    request(key)
                rng = random.Random(SEED)
                for _ in range(args.rounds):
                    order = list(queries)
                    rng.shuffle(order)
                    for key in order:
                        request(key, record=True)
    finally:
        stop.set()
        monitor.join()
        engine.dispose()
    return {
        "repo": repo, "model_id": provider.model_id, "device": provider.device,
        "hardware": torch.cuda.get_device_name() if gpu else None,
        "torch": torch.__version__, "precision": "float32", "dimensions": provider.dimensions,
        "matrix_inputs": {"raw_pgvector_bytes_per_100k": 100_000 * (4 * provider.dimensions + 8)},
        "cold_model_load_s": load_seconds, "first_query_ms_after_indexing": first_query_ms,
        "timings": {key: measures(values) for key, values in timings.items()},
        "indexing_s": indexing_seconds, "chunks_per_second": len(chunks) / indexing_seconds,
        "model_process_memory_bytes": {
            "baseline_rss": baseline_rss, "idle_rss": idle_rss,
            "peak_rss": max(peak_rss, process.memory_info().rss), "rss_sample_interval_ms": 20,
            "peak_vram_allocated": torch.cuda.max_memory_allocated() if gpu else None,
            "peak_vram_reserved": torch.cuda.max_memory_reserved() if gpu else None,
        },
        "quality": summarize(queries, grades, outcomes),
        "queries": outcomes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    parser.add_argument("--rounds", choices=range(1, 21), type=int, default=10, metavar="1-20")
    parser.add_argument("--worker", choices=MODELS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        plan = json.loads(args.fixture.read_text(encoding="utf-8"))
        plan["grades"] = {
            key: {int(venue): grade for venue, grade in values.items()}
            for key, values in plan["grades"].items()
        }
        result = run_model(args, args.worker, **plan)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return

    from tempfile import TemporaryDirectory

    queries = read_queries(Path(__file__).resolve().parents[2] / "docs/rag-retrieval-evaluation.md")
    fixture = json.loads(args.fixture.read_text(encoding="utf-8"))
    grades = {key: {int(venue): grade for venue, grade in values.items()} for key, values in fixture["grades"].items()}
    if grades.keys() != queries.keys():
        raise ValueError("Judgments must cover all evaluation query IDs")
    engine = create_database_engine()
    with Session(engine) as db:
        sources = prepare_db(db, fixture)
        chunks = plan_chunks(db, sources)
        db.flush()
        candidates = {
            key: db.scalars(select(Place.id).where(
                *public_fields, *place_filter_conditions(**query["filters"]),
            ).order_by(Place.id)).all()
            for key, query in queries.items()
        }
        for key, values in grades.items():
            if values.keys() - set(candidates[key]) or set(values.values()) - {0, 1, 2}:
                raise ValueError(f"Invalid candidate IDs or grades for {key}")
        database = {
            "postgresql": db.scalar(text("SHOW server_version")),
            "pgvector": db.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")),
        }
        db.commit()
    report = {
        "provenance": fixture["provenance"], "fixture_sha256": digest(fixture),
        "query_sha256": digest(queries), "chunk_sha256": digest(chunks),
        "candidate_counts": {key: len(values) for key, values in candidates.items()},
        "database": database, "chunks": len(chunks), "venues": len(fixture["venues"]),
        "rounds": args.rounds, "seed": SEED, "token_limit": TOKEN_LIMIT,
        "document_batch": 8, "query_batch": 1, "cold_processes_per_model": 1,
        "models": {}, "errors": {},
    }
    try:
        with TemporaryDirectory() as directory:
            plan_path = Path(directory) / "plan.json"
            model_output = Path(directory) / "model.json"
            plan = {"queries": queries, "grades": grades, "candidates": candidates, "chunks": chunks}
            plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            for repo in MODELS:
                model_output.unlink(missing_ok=True)
                print(f"Benchmarking {repo} on {args.device}", flush=True)
                result = subprocess.run(
                    [sys.executable, "-m", "benchmarks.rag_embeddings", "--worker", repo,
                     "--fixture", str(plan_path), "--output", str(model_output),
                     "--device", args.device, "--rounds", str(args.rounds)],
                    check=False, capture_output=True, text=True, encoding="utf-8", errors="replace",
                    env={**os.environ, "PYTHONIOENCODING": "utf-8", "HF_HUB_OFFLINE": "1"},
                )
                if result.returncode:
                    report["errors"][repo] = result.stderr.splitlines()[-15:]
                    print(result.stderr, file=sys.stderr)
                else:
                    report["models"][repo] = json.loads(model_output.read_text(encoding="utf-8"))
                args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        with engine.begin() as connection:
            connection.execute(text("DROP SCHEMA embedding_run CASCADE"))
        engine.dispose()
    if report["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
