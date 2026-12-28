"""Ask the frozen questions through the chat API with the real hosted model and a disposable database."""
import argparse
import json
import logging
import os
import re
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock
from time import perf_counter, sleep

HERE = Path(__file__).resolve().parent
# Neurons per million input and output tokens, from Cloudflare's pricing page on 28 December 2026.
RATES = {
    "@cf/qwen/qwen3.8-27b": (40909, 290909),
    "@cf/google/gemma-4-26b-a4b-it": (9091, 27273),
    "@cf/zai-org/glm-4.7-flash": (5500, 36400),
}
LOWER = str.maketrans({"I": "ı", "İ": "i", "’": "'"})


def lower(text):
    return text.translate(LOWER).lower()


class Budget:
    """Keep estimated Neurons under a limit, across runs.

    Cloudflare documents a reset at 00:00 UTC, but refused this account after it, as others have reported in
    cloudflare/cloudflare-docs#34137. A rolling day with half an hour to spare is the cautious reading.
    """

    WINDOW = timedelta(hours=24, minutes=30)

    def __init__(self, limit, used, path):
        self.limit, self.path, self.lock, self.held = limit, path, Lock(), 0
        entries = [line.split() for line in path.read_text().splitlines()] if path.exists() else []
        start = datetime.now(timezone.utc) - self.WINDOW
        self.spent = max(sum(float(amount) for at, amount in entries if datetime.fromisoformat(at) > start), used)

    @staticmethod
    def cost(model, prompt, completion):
        rate = RATES[model]
        return (prompt * rate[0] + completion * rate[1]) / 1e6

    def worst(self, model):
        return self.cost(model, 4000, int(os.environ["RAG_HOSTED_LLM_MAX_COMPLETION_TOKENS"]))

    def hold(self, model):
        """Reserve the worst case of one turn, which is a call and its retry."""
        amount = 2 * self.worst(model)
        with self.lock:
            if self.spent + self.held + amount > self.limit:
                return 0
            self.held += amount
            return amount

    def release(self, amount):
        with self.lock:
            self.held -= amount

    def add(self, amount):
        with self.lock:
            self.spent += amount
            with self.path.open("a") as file:
                file.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {amount:.1f}\n")


def judge(expect, status, reply):
    """Return the reasons a reply misses its predefined outcome."""
    if status != 200:
        return [f"HTTP {status}"]
    problems = []
    ids = [source["venue_id"] for source in reply["sources"]]
    text = lower(" ".join([reply["answer"], *(source["snippet"] for source in reply["sources"])]))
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
    parser.add_argument("cases", choices=("development", "holdout", "owner"))
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--pause", type=float, default=0, help="Seconds to wait after each reply")
    parser.add_argument("--configs", default="", help="Comma-separated model=effort pairs to compare in turn")
    parser.add_argument("--only", default="", help="Comma-separated question ids")
    parser.add_argument("--limit", type=float, default=8500, help="Stop before this many Neurons in 24 hours")
    parser.add_argument("--used", type=float, default=0, help="Neurons used in the last 24 hours, when higher than recorded")
    args = parser.parse_args()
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

    if not factory.load_generation():
        raise SystemExit("Configure the hosted LLM before running")
    engine = create_database_engine()
    with Session(engine) as db:
        if db.scalar(select(Place.id).limit(1)) is not None:
            raise SystemExit("Expected an empty disposable catalogue")
        for place in json.loads((HERE / "catalogue.json").read_text(encoding="utf-8")):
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
    (HERE / "results").mkdir(exist_ok=True)
    budget = Budget(args.limit, args.used, HERE / "results" / "neurons.txt")

    class Usage(logging.Handler):
        def emit(self, record):
            text = str(record.msg)
            if text.startswith("Hosted completion"):
                calls.append(record.args)
                budget.add(budget.cost(os.environ["RAG_HOSTED_LLM_MODEL"], record.args[1] or 4000, record.args[2] or 1024))
            elif text.startswith("Assistant plan rejected"):
                rejected.append(record.args[0])
            elif text.startswith("Hosted provider"):
                statuses.append(f"{record.args[1]}/{record.args[2]}")
                if record.args[1] == 429 and record.args[2] != 3040:
                    refused.append(True)
            elif text.startswith("Assistant unavailable") and record.args[0] != "ProviderError":
                # A call that timed out has no usage report, but it may still have been charged.
                budget.add(budget.worst(os.environ["RAG_HOSTED_LLM_MODEL"]))

    for namespace in ("app.rag.providers.llm", "app.assistant", "app.rag.providers.http"):
        logging.getLogger(namespace).addHandler(Usage())
    cases = json.loads((HERE / f"{args.cases}.json").read_text(encoding="utf-8"))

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
            # A spent allowance ends the whole run. Two other failures end the run for this model.
            held = budget.hold(model) if not refused and len(failures) < 2 else 0
            if not held:
                break
            started = perf_counter()
            response = client.post("/api/v1/assistant/chat", json={
                "message": case["question"], "conversation": states.get(case.get("parent")) or {},
            })
            seconds = round(perf_counter() - started, 3)
            if response.status_code != 200:
                failures.append(case["id"])
            budget.release(held)
            reply = response.json()
            states[case["id"]] = reply.get("conversation")
            problems = judge(case["expect"], response.status_code, reply)
            rows.append({"run": number, **case, "http": response.status_code, "seconds": seconds,
                         "problems": problems, "reply": reply})
            sleep(args.pause)
        return rows

    configs = [pair.rsplit("=", 1) for pair in args.configs.split(",") if pair]
    configs = configs or [[os.environ["RAG_HOSTED_LLM_MODEL"], os.environ["RAG_HOSTED_LLM_REASONING_EFFORT"]]]
    with TestClient(app) as client:
        for model, effort in configs:
            # The application reads these settings on every request.
            os.environ.update(RAG_HOSTED_LLM_MODEL=model, RAG_HOSTED_LLM_REASONING_EFFORT=effort)
            before = budget.spent
            for log in (calls, rejected, statuses, failures):
                log.clear()
            planned = [(number, group) for number in range(1, args.repeat + 1) for group in conversations(cases)]
            # The first conversation runs alone, so that a refusal costs one request.
            rows = talk(client, *planned[0])
            with ThreadPoolExecutor(args.workers) as pool:
                jobs = [pool.submit(talk, client, *item) for item in planned[1:]]
                rows += [row for job in jobs for row in job.result()]
            for row in rows:
                print(json.dumps({"model": model, "effort": effort, **row}, ensure_ascii=False))
            if not rows:
                print(f"{model} not asked. Allowance refused: {bool(refused)}. "
                      f"Estimate: {budget.spent:.0f} of {args.limit:.0f} Neurons", file=sys.stderr)
                break
            times = sorted(row["seconds"] for row in rows)
            tokens = [call[2] or 0 for call in calls]
            summary = json.dumps({
                "model": model, "effort": effort,
                "passed": sum(not row["problems"] for row in rows), "total": len(rows), "not_asked": args.repeat * len(cases) - len(rows),
                "estimated_neurons": round(budget.spent - before), "estimated_neurons_24h": round(budget.spent),
                "failed_ids": [row["id"] for row in rows if row["problems"]],
                "http_errors": sum(row["http"] != 200 for row in rows),
                "median_seconds": statistics.median(times), "p95_seconds": times[max(0, -(-95 * len(times) // 100) - 1)],
                "max_seconds": times[-1], "completions": len(calls),
                "incomplete": sum(call[0] != "stop" for call in calls),
                "rejected": {kind: rejected.count(kind) for kind in set(rejected)},
                "provider_errors": {str(code): statuses.count(code) for code in set(statuses)},
                "max_prompt_tokens": max((call[1] or 0 for call in calls), default=None),
                "median_completion_tokens": statistics.median(tokens) if tokens else None,
                "max_completion_tokens": max(tokens, default=None),
                "total_prompt_tokens": sum(call[1] or 0 for call in calls),
                "total_cached_tokens": sum((call[3] or 0) if len(call) > 3 else 0 for call in calls),
                "total_completion_tokens": sum(tokens),
                # None when the provider does not report them.
                "reasoning_tokens": [call[4] for call in calls if len(call) > 4],
            })
            print(f'{{"summary": {summary}}}', flush=True)
            print(summary, file=sys.stderr)
    engine.dispose()


if __name__ == "__main__":
    main()
